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
    value = float(pool.view(mode)["total"] or 0)
    weeks, tops, keys = schedule(today, by)
    G = paths(r, weeks + EXTRA)                       # the same paths as the card, so the preview matches it
    s = need(G, value, target, weeks, tops)
    return {"target": target, "by": by, "suggest": s, "months_left": len(keys), "put_in": s * len(keys), "value": round(value, 2),
            "chance_none": chance(G, value, target, weeks, tops, 0.0)}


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
    if value is None:
        value = float(pool.view(mode)["total"] or 0)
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
    key = (mode, g["target"], g["by"], cur, today, round(value, -1), _members_key(members), len(r), float(r[-1]))
    res = _CACHE.get(key)
    if res is None:
        res = compute(r, value, g["target"], g["by"], today)
        if len(_CACHE) > 50:
            _CACHE.clear()
        _CACHE[key] = res
    out.update(res, history_from=frm)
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
        months[cur] = snap = {"suggest": res["suggest"], "t": int(time.time()), "members": mk, "value": round(value, 2)}
        dirty = True
    elif snap.get("members") != mk:
        g.setdefault("events", []).append({"t": int(time.time()), "month": cur, "kind": "lineup",
                                           "note": f"Lineup changed: ${snap['suggest']:,.0f} became ${res['suggest']:,.0f}",
                                           "old": snap["suggest"], "new": res["suggest"]})
        snap.update(suggest=res["suggest"], members=mk, t=int(time.time()))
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
    return f"\n🎯 Goal {tt} by {by}: top up ${v['this_month']:,.0f} this month for an 80% chance.{why}"
