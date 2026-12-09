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
    res = numbers(r, value, target, by, today, sc)      # the same numbers as the card, so the preview matches it
    return {"target": target, "by": by, "suggest": res["suggest"], "months_left": res["months_left"], "put_in": res["put_in"],
            "value": round(value, 2), "chance_none": res["chance_none"], "basis": res["basis"], "before": res.get("before"),
            "cautious": res.get("cautious"), "state": (sc or {}).get("state")}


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
            "trust": trust, "believed": believed, "streak": streak, "flagged": flagged, "half_trust": HALF_TRUST}


def numbers(r: np.ndarray, value: float, target: float, by: str, today: date, sc: dict | None) -> dict:
    """The card's numbers by the backtest, and with the cautious paths when the check is watch or behind: in behind the
    cautious paths drive everything (top-up, paths, moves, other ways) and the backtest top-up is kept as "before"."""
    key = (round(value, -1), target, by, today, len(r), float(r[-1]), float(r.sum()), round((sc or {}).get("believed", 0), 4),
           (sc or {}).get("state"))
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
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
        g = float(np.prod(1 + rc) ** (52 / len(rc)) - 1)
        res["cagr"] = {"backtest": float(np.prod(1 + r) ** (52 / len(r)) - 1), "cautious": g}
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
    res = numbers(r, value, g["target"], g["by"], today, sc)
    out.update(res, history_from=frm, check=sc)
    # this month's top-up: fixed the first time the month is seen; again on a lineup or goal change
    mk = _members_key(members)
    months = g.setdefault("months", {})
    snap, dirty = months.get(cur), False
    if snap is None:
        prev = _add_months(cur, -1)
        if prev in months and months[prev].get("after") is None and months[prev].get("suggest") is not None:
            try:          # chance after last month: from today's value, as if top-ups had stayed at last month's suggestion
                w, t, _ = schedule(today, g["by"])
                months[prev]["after"] = chance(paths(r, w + EXTRA), value, g["target"], w, t, months[prev]["suggest"])
            except Exception as e:
                log.warning("goal chance after: %s", e)
        months[cur] = snap = {"suggest": res["suggest"], "t": int(time.time()), "members": mk, "value": round(value, 2),
                              "basis": res["basis"], "before": res.get("before")}
        dirty = True
    elif snap.get("members") != mk:
        g.setdefault("events", []).append({"t": int(time.time()), "month": cur, "kind": "lineup",
                                           "note": f"Lineup changed: ${snap['suggest']:,.0f} became ${res['suggest']:,.0f}",
                                           "old": snap["suggest"], "new": res["suggest"]})
        snap.update(suggest=res["suggest"], members=mk, t=int(time.time()), basis=res["basis"], before=res.get("before"))
        dirty = True
    elif snap.get("basis", "backtest") != res["basis"]:
        to_c = res["basis"] == "cautious"
        note = (f"Switched to cautious: ${snap['suggest']:,.0f} → ${res['suggest']:,.0f}" if to_c
                else f"Back to the backtest number: ${snap['suggest']:,.0f} → ${res['suggest']:,.0f}")
        g.setdefault("events", []).append({"t": int(time.time()), "month": cur, "kind": "switch", "note": note,
                                           "old": snap["suggest"], "new": res["suggest"]})
        snap.update(suggest=res["suggest"], t=int(time.time()), basis=res["basis"], before=res.get("before"))
        dirty = True
    if dirty:
        db.set_state(_key(mode), g)
    got = added(mode, cur)
    out.update(this_month=snap["suggest"], added_now=got, to_go=max(snap["suggest"] - got, 0.0),
               events=g.get("events", [])[-12:], log=_log(mode, g, cur, value))
    return out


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
    return f"\n🎯 Goal {tt} by {by}: top up ${v['this_month']:,.0f} this month for an 80% chance.{why}{extra}"
