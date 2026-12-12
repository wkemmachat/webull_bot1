"""Goal: a target amount by a date, and the top-up each month for an 80% chance (9 Dec 2026, your design).

How the top-up is found
  Paths: the pool backtest of today's members, its weekly returns from the first day most of them had history
  (pool.work_history: 80% of today's members; about Nov 2011 for the 18 Live members), cut in 26-week blocks and put
  together in new orders (block bootstrap keeps bad and good stretches whole). 2,000 paths with a fixed seed, so the
  number only moves when the data, the lineup, the pool's value or the goal move.
  A top-up c goes in at the start of each month to the target month. On each path the end value is
  value_now × growth + c × (sum of the growth after each top-up), which is straight in c, so each path needs exactly
  c_i = (target − value_now × growth) / (sum of growth after each top-up). The top-up for an 80% chance is the 80th
  percentile of the c_i: 8 of 10 paths end at or above the target.
  A bad month lowers the value, so next month's top-up rises a little (the gap is spread over the months left, not paid
  in one lump). It never says to take money out: the floor is $0.

Tracking
  Each month's suggestion is fixed the first time the month is seen (and sent on LINE with the monthly add reminder).
  It is worked out again in the month only when the lineup or the goal changes (logged). "Added" is the money given to
  the bot that month (Money page: Webull → bot) less money given back (bot → Webull); moves inside the bot do not count.
  "Chance after" a month: from the value at the start of the next month, if the top-ups had stayed at that month's
  suggestion; adding less than suggested shows as a lower chance.

Strategy check (9 Dec 2026)
  The backtest top-up assumes the strategies do as well as their history. The check compares live with the backtest over
  the same weeks (the Saturday weekly reports, today's members only, weighted by the money in each), from 13 weeks on.
  Only a shortfall counts; a short record is mostly luck, so believed = shortfall × weeks / (weeks + 26) (half at 6
  months). States: early (under 13 weeks), ok, watch (live below the normal range now, or a member holding money is
  Faded or Behind) and behind (below the normal range 13 weekly reports in a row). Cautious paths are the same blocks with
  each week's return lowered by the believed shortfall. In watch the backtest number stays and the cautious one is shown;
  in behind the card switches to the cautious number by itself (logged as before → after) and back when it clears.

Realistic plan (12 Dec 2026, the default; "Backtest" stays as a choice)
  Each strategy's evidence factor (app/research/expected.json "evidence"): how much of its backtest return survived an
  honest test in its research: walk-forward ÷ the same rules with hindsight over the same years; else the research's own
  planning figure ÷ its backtest; else 0.5. The pool's factor is the lower of the members' plain average and their
  average weighted by each member's share of the pool's money in the pool backtest, kept within 0.3–1.0.
  Plan = pool backtest a year × factor, at most 30% a year until the pool has 52 weekly Live reports. In that first year
  a "behind" strategy check lowers it further by the believed shortfall. From 52 weeks the cap comes off and Live counts:
  plan = evidence × (1 − t) + Live × t, t = weeks ÷ (weeks + 26), where Live is the backtest lowered by Live's own
  shortfall against it. Never above the backtest. The paths are the backtest's weeks with each week lowered so the
  long-run return is the plan (the same way as the cautious paths), so the ups and downs stay real.
"""
from __future__ import annotations

import logging
import math
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np

from . import db, perf, pool
from .config import DISPLAY_TZ

log = logging.getLogger("bot.goal")
TZ = ZoneInfo(DISPLAY_TZ)
NY = ZoneInfo("America/New_York")

CONF = 0.80              # the chance you asked for
PATHS = 2000
BLOCK = 26               # weeks per block (6 months)
SEED = 20261209
FAN_Q = (10, 20, 50, 80, 90)
MIN_WEEKS = 260          # at least 5 years of weekly history to draw from
EXTRA = 112              # paths run this many weeks past the goal (room for "a year or two later")
CHECK_WEEKS = 13         # the strategy check starts after this many weekly reports with today's members' money
HALF_TRUST = 26          # weeks of live record at which half of its shortfall is believed (believed = weeks / (weeks + 26))
BEHIND_STREAK = 13       # weeks in a row outside the normal range before the card switches to the cautious top-up
MAX_BELIEVED = 0.40      # never take more than 40% a year off the backtest's returns
FLAG_VALUE = 50.0        # a member counts as "holding money" above this
PLAN_CAP = 0.30          # realistic plan: at most 30% a year ...
CAP_WEEKS = 52           # ... until the pool has a year of Live weekly reports
DEFAULT_FACTOR = 0.5     # evidence factor of a member whose research has no honest test
FACTOR_MIN, FACTOR_MAX = 0.3, 1.0
PLANS = ("realistic", "backtest")
_CACHE: dict = {}


def _key(mode: str) -> str:
    return f"goal:{mode}"


def get(mode: str) -> dict | None:
    g = db.get_state(_key(mode))
    return g if g and g.get("target") else None


def _mk(y: int, m: int) -> str:
    return f"{y:04d}-{m:02d}"


def _add_months(ym: str, n: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    k = y * 12 + (m - 1) + n
    return _mk(k // 12, k % 12 + 1)


def _months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def check(target: float, by: str, today: date | None = None) -> tuple[float, str, date]:
    """Check a target and month; returns them cleaned up with today's date."""
    target = float(target)
    if not (1_000 <= target <= 1e10):
        raise ValueError("Enter a target between $1,000 and $10,000,000,000")
    try:
        datetime.strptime(by, "%Y-%m")
    except ValueError:
        raise ValueError("Pick the month to reach the target")
    today = today or datetime.now(TZ).date()
    cur = _mk(today.year, today.month)
    if by < cur:
        raise ValueError("Pick a month from this month on")
    if _months_between(cur, by) > 600:
        raise ValueError("Pick a month within 50 years")
    return target, by, today


def save(mode: str, target: float, by: str, today: date | None = None) -> dict:
    """Set or change the goal: target in dollars, by = 'YYYY-MM' (the end of that month)."""
    target, by, today = check(target, by, today)
    cur = _mk(today.year, today.month)
    g = db.get_state(_key(mode)) or {}
    changed = g.get("target") != target or g.get("by") != by
    g.update(target=target, by=by, conf=CONF)
    g.setdefault("start", cur)
    g.setdefault("months", {})
    g.setdefault("events", [])
    if changed:
        if g.get("set_at"):
            g["events"].append({"t": int(time.time()), "month": cur, "kind": "goal", "note": f"Goal changed to ${target:,.0f} by {by}"})
            g["months"].pop(cur, None)        # this month's suggestion is worked out again for the new goal
        g["set_at"] = int(time.time())
    db.set_state(_key(mode), g)
    return g


def preview(mode: str, target: float, by: str) -> dict:
    """The top-up for an 80% chance for a target and month, before saving (the goal form)."""
    target, by, today = check(target, by, datetime.now(TZ).date())
    c = pool.cfg(mode)
    members = list(c["members"])
    if not members:
        return {"error": "The pool has no members"}
    bt = pool.backtest(members, pool.slot_pct(c), float(c["cap_pct"]), float(c["min_pct"]))
    if not bt.get("ready"):
        return {"pending": True}
    if bt.get("error"):
        return {"error": bt["error"]}
    r, _frm = returns(bt)
    if len(r) < 60:
        return {"error": "Not enough backtest history for today's members"}
    pv = pool.view(mode)
    value = float(pv["total"] or 0)
    try:
        sc = strategy_check(mode, members, bt, pv.get("members"))
    except Exception as e:
        log.warning("goal strategy check: %s", e)
        sc = None
    g = get(mode) or {}
    pl = plan_rate(r, evidence(members, bt.get("use")), sc) if g.get("plan", "realistic") == "realistic" else None
    res = numbers(r, value, target, by, today, sc, pl)      # the same numbers as the card, so the preview matches it
    return {"target": target, "by": by, "suggest": res["suggest"], "months_left": res["months_left"], "put_in": res["put_in"],
            "value": round(value, 2), "chance_none": res["chance_none"], "basis": res["basis"], "before": res.get("before"),
            "cautious": res.get("cautious"), "state": (sc or {}).get("state")}


def plan_of(mode: str) -> str:
    g = get(mode) or {}
    return g.get("plan") if g.get("plan") in PLANS else "realistic"


def set_plan(mode: str, plan: str) -> dict:
    if plan not in PLANS:
        raise ValueError("Plan must be realistic or backtest")
    g = get(mode)
    if not g:
        raise ValueError("Set a goal first")
    g["plan"] = plan
    db.set_state(_key(mode), g)
    return g


def clear(mode: str):
    db.set_state(_key(mode), {})


# ------------------------------------------------------------------------------------------------ the paths
def returns(bt: dict) -> tuple[np.ndarray, str | None]:
    """Weekly returns of the pool backtest from the first day most of today's members had history."""
    w = (bt or {}).get("weekly") or []
    t = np.array([x[0] for x in w], dtype=float)
    v = np.array([x[1] for x in w], dtype=float)
    if len(v) < 3:
        return np.array([]), None
    r = v[1:] / v[:-1] - 1
    frm = ((bt.get("work") or {}).get("from"))
    if frm:
        t0 = datetime.fromisoformat(frm).timestamp()
        keep = t[1:] >= t0
        if keep.sum() >= MIN_WEEKS:
            return r[keep], frm
    nz = np.flatnonzero(np.abs(r) > 1e-12)
    r = r[nz[0]:] if len(nz) else r
    return r, None


def paths(r: np.ndarray, weeks: int, n: int = PATHS, block: int = BLOCK, seed: int = SEED) -> np.ndarray:
    """n paths of weekly growth (1 + return), `weeks` long, from `block`-week blocks of r in new orders."""
    weeks = max(int(weeks), 1)
    block = min(block, max(len(r) - 1, 1))
    nb = math.ceil(weeks / block)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, len(r) - block + 1, size=(n, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[:, :weeks]
    return 1.0 + r[idx]


def _setup(G: np.ndarray, weeks: int, tops: list) -> tuple[np.ndarray, np.ndarray]:
    """On each path: growth over the whole horizon, and the sum of the growth after each top-up week."""
    g = G[:, :weeks]
    suf = np.cumprod(g[:, ::-1], axis=1)[:, ::-1]                      # suf[:, k] = growth from week k to the end
    suf = np.concatenate([suf, np.ones((len(g), 1))], axis=1)          # a top-up in the last week grows by 1
    ks = [min(max(k, 0), weeks) for k in tops]
    return suf[:, 0], suf[:, ks].sum(axis=1)


def need(G: np.ndarray, value: float, target: float, weeks: int, tops: list, conf: float = CONF) -> float:
    """The monthly top-up for `conf` of paths to end at or above target (0 if no top-up is needed)."""
    a, b = _setup(G, weeks, tops)
    ci = np.where(b > 0, (target - value * a) / np.where(b > 0, b, 1), np.inf)
    k = max(math.ceil(conf * len(ci)) - 1, 0)                         # the smallest c with conf of the paths at or above target
    c = float(np.partition(np.maximum(ci, 0), k)[k])
    return 0.0 if c <= 0 else math.ceil(c / 10) * 10


def chance(G: np.ndarray, value: float, target: float, weeks: int, tops: list, c: float) -> float:
    a, b = _setup(G, weeks, tops)
    return float(np.mean(value * a + c * b >= target))


def fan(G: np.ndarray, value: float, weeks: int, tops: list, c: float, marks: list) -> list:
    """Percentiles (10/20/50/80/90) of the value at each mark (week numbers), topping up c at each top-up week."""
    x = np.full(len(G), float(value))
    ts, out, mk = set(tops), [], {m: i for i, m in enumerate(marks)}
    res = [None] * len(marks)
    for k in range(weeks + 1):
        if k in ts:
            x = x + c
        if k in mk:
            res[mk[k]] = [round(float(np.percentile(x, q))) for q in FAN_Q]
        if k < weeks:
            x = x * G[:, k]
    return res


def schedule(today: date, by: str) -> tuple[int, list, list]:
    """(weeks to the end of the target month, the top-up weeks: now and the 1st of each month to the target month,
    the month keys)."""
    y, m = int(by[:4]), int(by[5:7])
    end = date(y + (m == 12), m % 12 + 1, 1)
    weeks = max(1, round((end - today).days / 7))
    cur = _mk(today.year, today.month)
    keys = [_add_months(cur, j) for j in range(_months_between(cur, by) + 1)]
    tops = [0] + [round((date(int(k[:4]), int(k[5:7]), 1) - today).days / 7) for k in keys[1:]]
    return weeks, tops, keys


# ------------------------------------------------------------------------------------------------ the numbers
def compute(r: np.ndarray, value: float, target: float, by: str, today: date) -> dict:
    """Everything the card shows for a value and goal (no state)."""
    weeks, tops, keys = schedule(today, by)
    G = paths(r, weeks + EXTRA)
    c = need(G, value, target, weeks, tops)
    nxt = tops[1] if len(tops) > 1 else None
    out = {"suggest": c, "months_left": len(keys), "weeks": weeks, "chance_none": chance(G, value, target, weeks, tops, 0.0),
           "chance": chance(G, value, target, weeks, tops, c), "put_in": c * len(keys)}
    marks = sorted({min(k * 52, weeks) for k in range(1, math.ceil(weeks / 52) + 1)} | {weeks})
    out["fan"] = {"weeks": [0] + marks, "q": FAN_Q, "rows": [[round(value)] * len(FAN_Q)] + fan(G, value, weeks, tops, c, marks)}
    out["track"] = track(G, value, weeks, tops, c) | {"months": keys + ([_add_months(by, 1)] if keys[-1] == by else [])}
    # next month's top-up after a flat / +10% / −10% month, and after −10% then −5% (the gap spread over the months left)
    moves = {}
    if nxt is not None and len(tops) > 2:
        rest = [k - nxt for k in tops[1:]]
        for name, mult in (("flat", 1.0), ("up", 1.10), ("down", 0.90)):
            moves[name] = need(G[:, nxt:], value * mult + c, target, weeks - nxt, rest)
        if len(tops) > 3:
            n2 = tops[2]
            v2 = (value * 0.90 + c) * 0.95 + moves["down"]
            moves["down2"] = need(G[:, n2:], v2, target, weeks - n2, [k - n2 for k in tops[2:]])
    out["moves"] = moves
    # other ways to the same chance: later dates, lower targets
    alts = []
    for add in (12, 24):
        b2 = _add_months(by, add)
        w2, t2, _ = schedule(today, b2)
        G2 = paths(r, w2 + EXTRA)                   # the paths that goal would use, so picking it shows the same number
        alts.append({"target": target, "by": b2, "suggest": need(G2, value, target, w2, t2)})
    for f in (0.75, 0.5):
        t = round(target * f, -3) if target >= 10_000 else round(target * f)
        alts.append({"target": t, "by": by, "suggest": need(G, value, t, weeks, tops)})
    out["alts"] = alts
    return out


def lowered(r: np.ndarray, short: float) -> np.ndarray:
    """Weekly returns with `short` a year taken off (on the log scale, so the ups and downs stay the same)."""
    return np.exp(np.log1p(r) - math.log1p(short) / 52) - 1 if short > 0 else r


def cagr(r: np.ndarray) -> float:
    return float(np.exp(np.log1p(r).sum() * 52 / len(r)) - 1) if len(r) else 0.0


_EV: dict = {}


def _evidence_file() -> dict:
    from .expected import FILE
    try:
        mt = FILE.stat().st_mtime
        if _EV.get("mt") != mt:
            import json
            _EV.update(mt=mt, d=json.loads(FILE.read_text(encoding="utf-8")).get("strategies") or {})
    except Exception as e:
        log.warning("evidence file: %s", e)
        _EV.setdefault("d", {})
    return _EV.get("d") or {}


def evidence(members: list, use: dict | None = None) -> dict:
    """Each member's evidence factor and money use, the plain and the money-weighted average, and the one used (the lower)."""
    from . import strategies as S
    spec = _evidence_file()
    rows = []
    for sid in members or []:
        e = (spec.get(sid) or {}).get("evidence") or {}
        st = S.get(sid)
        f = float(e.get("factor", DEFAULT_FACTOR))
        rows.append({"id": sid, "name": (st.name if st else sid), "factor": f, "kind": e.get("kind", "default"),
                     "note": e.get("note", "No honest test recorded for this strategy: the default 0.5."),
                     "use": (use or {}).get(sid)})
    if not rows:
        return {"rows": [], "equal": DEFAULT_FACTOR, "money": None, "factor": DEFAULT_FACTOR, "which": "equal"}
    eq = sum(x["factor"] for x in rows) / len(rows)
    w = sum(x["use"] or 0 for x in rows)
    money = sum((x["use"] or 0) * x["factor"] for x in rows) / w if w > 0 else None
    which = "money" if money is not None and money < eq else "equal"
    f = min(max(money if which == "money" else eq, FACTOR_MIN), FACTOR_MAX)
    rows.sort(key=lambda x: (-x["factor"], x["name"]))
    return {"rows": rows, "equal": eq, "money": money, "factor": f, "which": which}


def plan_rate(r: np.ndarray, ev: dict, sc: dict | None) -> dict:
    """The realistic yearly return: backtest × evidence, capped in the first Live year (and braked when behind), then
    blended with Live. Never above the backtest."""
    sc = sc or {}
    bt = cagr(r)
    f = ev["factor"]
    evid = bt * f if bt > 0 else bt
    pw = int(sc.get("pool_weeks") or 0)
    out = {"backtest": bt, "factor": f, "evidence": evid, "cap": PLAN_CAP, "cap_weeks": CAP_WEEKS, "pool_weeks": pw,
           "capped": False, "braked": 0.0, "t": 0.0, "live": None}
    if pw < CAP_WEEKS:
        rate = min(evid, PLAN_CAP)
        out["capped"] = evid > PLAN_CAP
        b = float(sc.get("believed") or 0)
        if sc.get("state") == "behind" and b > 0:
            rate = (1 + rate) / (1 + b) - 1
            out["braked"] = b
        out["stage"] = "cap"
    else:
        w = int(sc.get("weeks") or 0)
        t = w / (w + HALF_TRUST) if w else 0.0
        live = (1 + bt) / (1 + max(float(sc.get("short") or 0), -0.9)) - 1 if w else evid
        rate = evid * (1 - t) + live * t
        out.update(t=t, live=live, stage="live")
    out["rate"] = min(rate, bt)
    return out


def plan_returns(r: np.ndarray, plan: dict | None) -> np.ndarray:
    """The backtest's weeks, each lowered so the long-run return is the plan's (unchanged without a plan)."""
    if not plan:
        return r
    cut = (1 + cagr(r)) / (1 + plan["rate"]) - 1 if plan["rate"] > -0.99 else 0.0
    return lowered(r, cut) if cut > 1e-9 else r


def track(G: np.ndarray, value: float, weeks: int, tops: list, c: float) -> dict:
    """The chart: at the start of each month (before its top-up) and at the end, the 10th / 50th / 90th percentile of
    the value topping up c a month, and the middle with no top-ups."""
    x = np.full(len(G), float(value))
    x0 = np.full(len(G), float(value))
    ts = sorted(set(tops))
    marks = ts + ([weeks] if weeks not in ts else [])
    lo, mid, hi, none = [], [], [], []
    j = 0
    for k in range(weeks + 1):
        if j < len(marks) and k == marks[j]:
            p = np.percentile(x, (10, 50, 90))
            lo.append(round(float(p[0])))
            mid.append(round(float(p[1])))
            hi.append(round(float(p[2])))
            none.append(round(float(np.median(x0))))
            j += 1
        if k in ts:
            x = x + c
        if k < weeks:
            x = x * G[:, k]
            x0 = x0 * G[:, k]
    return {"lo": lo, "mid": mid, "hi": hi, "none": none}


def strategy_check(mode: str, members: list, bt: dict, pv_members: list | None = None, reports: list | None = None) -> dict:
    """Live against its own backtest for today's members: state, shortfall a year, how much of it is believed, flagged
    members (holding money and Faded or Behind)."""
    from . import pooltrack, weekly
    from . import strategies as S
    reports = weekly.stored(mode) if reports is None else reports
    mem = set(members or [])
    weeks, live, btv, streak, gaps = 0, 1.0, 1.0, 0, []
    per, all_gaps, _tot = pooltrack.compound(reports)
    sig = pooltrack.sigma(all_gaps)
    for r in reversed(reports or []):
        ss = [x for x in r.get("strategies") or [] if x.get("id") in mem and x.get("real") is not None
              and x.get("backtest") is not None and (x.get("value") or 0) > pooltrack.MIN_VALUE]
        w = sum(x["value"] for x in ss)
        if w <= 0:
            continue
        live *= 1 + sum(x["value"] * x["real"] for x in ss) / w
        btv *= 1 + sum(x["value"] * x["backtest"] for x in ss) / w
        weeks += 1
        band = pooltrack.band(sig / math.sqrt(max(len(mem), 1)), weeks)
        streak = streak + 1 if (live - btv) < -band else 0
    short = ((btv / live) ** (52 / weeks) - 1) if weeks and live > 0 else 0.0
    # the pool's Live clock (realistic plan's first-year cap): weekly reports with any strategy holding money, members or not,
    # so a lineup change does not restart it
    pool_weeks = sum(1 for r in reports or [] if any((x.get("value") or 0) > pooltrack.MIN_VALUE for x in r.get("strategies") or []))
    trust = weeks / (weeks + HALF_TRUST) if weeks else 0.0
    believed = min(max(short, 0.0) * trust, MAX_BELIEVED) if weeks >= CHECK_WEEKS else 0.0
    health = (bt or {}).get("health") or {}
    money = {m["id"]: m.get("value") or 0 for m in (pv_members or [])}
    flagged = []
    for sid in members or []:
        p = per.get(sid)
        verdict = None
        if p:
            b = pooltrack.band(sig, p["weeks"])
            verdict = pooltrack.verdict(p["live"] - p["bt"], p["weeks"], b)
        h = (health.get(sid) or {}).get("state")
        if money.get(sid, 0) > FLAG_VALUE and (h == "faded" or verdict == "behind"):
            st = S.get(sid)
            flagged.append({"id": sid, "name": (st.name if st else sid).split(" (")[0], "money": round(money[sid], 2),
                            "flag": "Behind" if verdict == "behind" else "Faded"})
    if weeks < CHECK_WEEKS:
        state = "early"
    elif streak >= BEHIND_STREAK and believed > 0:
        state = "behind"
    elif (streak > 0 and believed > 0) or flagged:
        state = "watch"
    else:
        state = "ok"
    return {"state": state, "weeks": weeks, "need_weeks": CHECK_WEEKS, "live": live - 1, "bt": btv - 1, "short": short,
            "trust": trust, "believed": believed, "streak": streak, "flagged": flagged, "half_trust": HALF_TRUST,
            "pool_weeks": pool_weeks}


def numbers(r: np.ndarray, value: float, target: float, by: str, today: date, sc: dict | None, plan: dict | None = None) -> dict:
    """The card's numbers. With a realistic plan (plan_rate) the paths are the backtest lowered to the plan's return and
    the backtest top-up is kept as "before". Without one, the backtest numbers and the cautious ones when the check is
    watch or behind: in behind the cautious paths drive everything and the backtest top-up is kept as "before"."""
    key = (round(value, -1), target, by, today, len(r), float(r[-1]), float(r.sum()), round((sc or {}).get("believed", 0), 4),
           (sc or {}).get("state"), round(plan["rate"], 5) if plan else None)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    if plan is not None:
        bt = cagr(r)
        weeks, tops, _ = schedule(today, by)
        before = need(paths(r, weeks + EXTRA), value, target, weeks, tops)
        rp = plan_returns(r, plan)
        res = compute(rp, value, target, by, today) | {"basis": "realistic", "before": before, "plan": plan}
        res["cagr"] = {"backtest": bt, "plan": cagr(rp)}
    else:
        res = compute(r, value, target, by, today)
        res["basis"] = "backtest"
        st, b = (sc or {}).get("state"), (sc or {}).get("believed", 0)
        if st in ("watch", "behind") and b > 0:
            rc = lowered(r, b)
            weeks, tops, _ = schedule(today, by)
            Gc = paths(rc, weeks + EXTRA)
            stay = chance(Gc, value, target, weeks, tops, res["suggest"])
            if st == "behind":
                before = res["suggest"]
                res = compute(rc, value, target, by, today) | {"basis": "cautious", "before": before, "stay": stay}
            else:
                res["cautious"] = {"suggest": need(Gc, value, target, weeks, tops), "stay": stay}
            res["cagr"] = {"backtest": cagr(r), "cautious": cagr(rc)}
    if len(_CACHE) > 80:
        _CACHE.clear()
    _CACHE[key] = res
    return res


def added(mode: str, ym: str) -> float:
    """Money given to the bot in a month (Webull → bot) less money given back (bot → Webull), Bangkok months."""
    y, m = int(ym[:4]), int(ym[5:7])
    a = int(datetime(y, m, 1, tzinfo=TZ).timestamp())
    b = int(datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ).timestamp())
    row = db.one("SELECT COALESCE(SUM(CASE WHEN kind='to_bot' THEN COALESCE(done_amount, amount) ELSE 0 END),0) AS i, "
                 "COALESCE(SUM(CASE WHEN kind='to_webull' THEN COALESCE(done_amount, amount) ELSE 0 END),0) AS o "
                 "FROM money WHERE mode=? AND status='done' AND kind IN ('to_bot','to_webull') AND t>=? AND t<?", (mode, a, b))
    return round(float(row["i"] or 0) - float(row["o"] or 0), 2)


def _month_end_values(mode: str) -> dict:
    """The bot's value at the last close of each month (NY trading days), and each month's time-weighted return."""
    vals = {}
    for d, v, _c, _t in perf._closes(mode, "*"):
        vals[_mk(d.year, d.month)] = v
    rets = {}
    try:
        days, idx = perf.real_index(mode, "*")
        prev, cur, start = 1.0, None, 1.0
        for d, x in zip(days[1:], idx[1:]):
            k = _mk(d.year, d.month)
            if k != cur:
                cur, start = k, prev
            rets[k] = x / start - 1
            prev = x
    except Exception as e:
        log.warning("goal month returns: %s", e)
    return {"value": vals, "ret": rets}


def _members_key(members) -> str:
    return ",".join(sorted(members or []))


def view(mode: str, now: datetime | None = None, value: float | None = None, bt: dict | None = None, members=None) -> dict:
    """The Goal card: the goal, this month's top-up (fixed for the month; worked out again on a lineup or goal change),
    today's numbers, the paths, the moves, other ways and the month-by-month log."""
    g = get(mode)
    local = (now or datetime.now(TZ)).astimezone(TZ)
    today = local.date()
    cur = _mk(today.year, today.month)
    if not g:
        return {"set": False, "month": cur, "default_by": _add_months(cur, 60)}
    c = pool.cfg(mode)
    members = list(members if members is not None else c["members"])
    if bt is None:
        bt = pool.backtest(members, pool.slot_pct(c), float(c["cap_pct"]), float(c["min_pct"])) if members else {"ready": True, "error": "no members"}
    pvm = None
    if value is None:
        pv = pool.view(mode)
        value, pvm = float(pv["total"] or 0), pv.get("members")
    out = {"set": True, "target": g["target"], "by": g["by"], "start": g.get("start", cur), "conf": CONF, "month": cur,
           "value": round(value, 2), "members": len(members), "events": g.get("events", [])[-12:]}
    if g["by"] < cur:
        out["over"] = True
        return out | {"log": _log(mode, g, cur, value)}
    if not bt.get("ready"):
        return out | {"pending": True, "done": bt.get("done"), "of": bt.get("of")}
    if bt.get("error"):
        return out | {"error": bt["error"]}
    r, frm = returns(bt)
    if len(r) < 60:
        return out | {"error": "Not enough backtest history for today's members"}
    try:
        sc = strategy_check(mode, members, bt, pvm)
    except Exception as e:
        log.warning("goal strategy check: %s", e)
        sc = None
    plan_name = g.get("plan") if g.get("plan") in PLANS else "realistic"
    ev = evidence(members, bt.get("use"))
    pl = plan_rate(r, ev, sc) if plan_name == "realistic" else None
    res = numbers(r, value, g["target"], g["by"], today, sc, pl)
    out.update(res, history_from=frm, check=sc, plan_name=plan_name, evidence=ev,
               plan_info=pl or plan_rate(r, ev, sc))
    # this month's top-up: fixed the first time the month is seen; again on a lineup or goal change
    mk = _members_key(members)
    months = g.setdefault("months", {})
    snap, dirty = months.get(cur), False
    if snap is None:
        prev = _add_months(cur, -1)
        if prev in months and months[prev].get("after") is None and months[prev].get("suggest") is not None:
            try:          # chance after last month: from today's value, as if top-ups had stayed at last month's suggestion
                w, t, _ = schedule(today, g["by"])
                months[prev]["after"] = chance(paths(plan_returns(r, pl), w + EXTRA), value, g["target"], w, t, months[prev]["suggest"])
            except Exception as e:
                log.warning("goal chance after: %s", e)
        months[cur] = snap = {"suggest": res["suggest"], "t": int(time.time()), "members": mk, "value": round(value, 2),
                              "basis": res["basis"], "before": res.get("before"), "expect": _expect(res)}
        dirty = True
    elif snap.get("members") != mk:
        g.setdefault("events", []).append({"t": int(time.time()), "month": cur, "kind": "lineup",
                                           "note": f"Lineup changed: ${snap['suggest']:,.0f} became ${res['suggest']:,.0f}",
                                           "old": snap["suggest"], "new": res["suggest"]})
        snap.update(suggest=res["suggest"], members=mk, t=int(time.time()), basis=res["basis"], before=res.get("before"),
                    expect=_expect(res))
        dirty = True
    elif snap.get("basis", "backtest") != res["basis"]:
        a, b = snap.get("basis", "backtest"), res["basis"]
        amt = f"${snap['suggest']:,.0f} → ${res['suggest']:,.0f}"
        if "realistic" in (a, b):
            note = f"Plan changed to {'realistic' if b == 'realistic' else 'the backtest'}: {amt}"
        elif b == "cautious":
            note = f"Switched to cautious: {amt}"
        else:
            note = f"Back to the backtest number: {amt}"
        g.setdefault("events", []).append({"t": int(time.time()), "month": cur, "kind": "switch", "note": note,
                                           "old": snap["suggest"], "new": res["suggest"]})
        snap.update(suggest=res["suggest"], t=int(time.time()), basis=res["basis"], before=res.get("before"), expect=_expect(res))
        dirty = True
    if dirty:
        db.set_state(_key(mode), g)
    got = added(mode, cur)
    out["on_track"] = _on_track(months.get(_add_months(cur, -1)), value - got)
    out.update(this_month=snap["suggest"], added_now=got, to_go=max(snap["suggest"] - got, 0.0),
               events=g.get("events", [])[-12:], log=_log(mode, g, cur, value))
    return out


def _expect(res: dict) -> list | None:
    """Where the plan expects the value at the start of next month, before its top-up: 10th / 50th / 90th percentile."""
    t = res.get("track") or {}
    try:
        return [t["lo"][1], t["mid"][1], t["hi"][1]]
    except (KeyError, IndexError):
        return None


def _on_track(prev: dict | None, value: float) -> dict:
    """Today's value (less this month's top-ups) against last month's plan for now: behind under its 10th percentile,
    ahead over its 90th, else on track."""
    e = (prev or {}).get("expect")
    if not e:
        return {"state": "first"}
    lo, mid, hi = e
    st = "behind" if value < lo else "ahead" if value > hi else "on"
    return {"state": st, "lo": lo, "mid": mid, "hi": hi, "value": round(value, 2), "vs_mid": (value / mid - 1) if mid else None}


def _log(mode: str, g: dict, cur: str, value: float) -> list:
    """From the goal's first month to this month: pool return, suggested, added, difference, value at the end, chance after."""
    start = g.get("start", cur)
    me = _month_end_values(mode)
    rows = []
    k = start
    while k <= cur:
        s = (g.get("months") or {}).get(k) or {}
        a = added(mode, k)
        sug = s.get("suggest")
        ev = [e for e in g.get("events", []) if e.get("month") == k]
        rows.append({"month": k, "ret": me["ret"].get(k), "suggest": sug, "added": a, "diff": (a - sug) if sug is not None else None,
                     "basis": s.get("basis", "backtest") if sug is not None else None,
                     "value": round(value, 2) if k == cur else me["value"].get(k), "after": s.get("after"), "now": k == cur,
                     "events": [e["note"] for e in ev]})
        k = _add_months(k, 1)
    return rows[::-1]


def month_line(mode: str, bt: dict | None = None) -> str:
    """One line for the monthly add reminder on LINE ('' without a goal)."""
    try:
        v = view(mode, bt=bt)
    except Exception as e:
        log.warning("goal line: %s", e)
        return ""
    if not v.get("set") or v.get("pending") or v.get("error") or v.get("over") or v.get("this_month") is None:
        return ""
    t = v["target"]
    tt = f"${t / 1e6:,.2f}M" if t >= 1e6 else f"${t:,.0f}"
    by = datetime.strptime(v["by"], "%Y-%m").strftime("%b %Y")
    prev = next((r for r in v["log"] if not r["now"]), None)
    why = ""
    if prev and prev.get("suggest") is not None:
        d = v["this_month"] - prev["suggest"]
        if abs(d) >= 10:
            why = f" ${abs(d):,.0f} {'more' if d > 0 else 'less'} than last month."
    sc = v.get("check") or {}
    if v.get("basis") == "cautious" and v.get("before") is not None:
        fl = ", ".join(f"{f['name'].split(' ·')[0]} {f['flag']}" for f in sc.get("flagged", []))
        return (f"\n🎯 Goal {tt} by {by}: top up ${v['this_month']:,.0f} this month (was ${v['before']:,.0f}). Live has trailed its "
                f"backtest for {sc.get('streak', 0)} weeks, so the cautious number is used.{(' ' + fl + '.') if fl else ''}")
    extra = ""
    if sc.get("state") == "watch" and v.get("cautious"):
        extra = f" Watch: live trails its backtest; if that continues it would be ${v['cautious']['suggest']:,.0f}."
    plan = ""
    if v.get("basis") == "realistic" and v.get("plan"):
        plan = f" Realistic plan: {v['plan']['rate'] * 100:.0f}% a year (backtest {v['plan']['backtest'] * 100:.0f}%)."
    return f"\n🎯 Goal {tt} by {by}: top up ${v['this_month']:,.0f} this month for an 80% chance.{plan}{why}{extra}"
