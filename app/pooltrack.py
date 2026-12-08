"""Live vs backtest per pool member (Money page, 8 Dec 2026).

Two separate questions, two columns:
  execution      the member's real return against its own backtest over the same days. The weekly reports already hold
                 both per strategy and week (the backtest from the day the money started, with the rules running that
                 week), so they are compounded over the weeks the member had money. A gap here is fills, costs or timing,
                 not the market.
  still working  the member's backtest over the last 12 months against its own 12-month history (pool.member_health):
                 weak = in its worst quarter, faded = below zero and in its worst tenth. This is how a fading edge shows
                 before live history is long enough.

The normal range of a gap comes from the reports themselves: the spread of weekly gaps over all members and weeks
(90% band, growing with the square root of the weeks). Before 4 weeks with money: too early. Outside the range: watch;
outside it after 13 weeks (3 months): behind.
"""
from __future__ import annotations

import math

import numpy as np

from . import pool, weekly
from . import strategies as S

MIN_VALUE = 50.0          # a week counts for a member only with at least this much money in it
EARLY_WEEKS = 4           # about 20 trading days
BEHIND_WEEKS = 13         # about 3 months
Z90 = 1.645
SIGMA_DEFAULT = 0.02      # weekly gap spread until there are enough weeks to measure it
SIGMA_MIN_N = 8
BAND_MIN = 0.02


def _short(name: str) -> str:
    return (name or "").split(" (")[0]


def compound(reports: list) -> tuple[dict, list, dict]:
    """reports: stored weekly reports (newest first). Returns per member {live, bt, weeks, from, to}, every weekly gap,
    and the pool's own compounded live and backtest (value-weighted) over the same reports."""
    per, gaps = {}, []
    pl = pb = 1.0
    pw, pfrom = 0, None
    for r in reversed(reports or []):
        ss = [x for x in r.get("strategies") or [] if x.get("real") is not None and x.get("backtest") is not None
              and (x.get("value") or 0) > MIN_VALUE]
        for x in ss:
            p = per.setdefault(x["id"], {"live": 1.0, "bt": 1.0, "weeks": 0, "from": r.get("from"), "to": None, "name": x.get("name")})
            p["live"] *= 1 + x["real"]
            p["bt"] *= 1 + x["backtest"]
            p["weeks"] += 1
            p["to"] = r.get("to")
            p["name"] = x.get("name") or p["name"]
            gaps.append(x["real"] - x["backtest"])
        w = sum(x["value"] for x in ss)
        if w > 0:
            pl *= 1 + sum(x["value"] * x["real"] for x in ss) / w
            pb *= 1 + sum(x["value"] * x["backtest"] for x in ss) / w
            pw += 1
            pfrom = pfrom or r.get("from")
    for p in per.values():
        p["live"] -= 1
        p["bt"] -= 1
    return per, gaps, {"live": pl - 1, "bt": pb - 1, "weeks": pw, "from": pfrom}


def sigma(gaps: list) -> float:
    if len(gaps) < SIGMA_MIN_N:
        return SIGMA_DEFAULT
    return max(float(np.std(gaps, ddof=1)), 0.005)


def band(sig: float, weeks: int) -> float:
    return max(BAND_MIN, Z90 * sig * math.sqrt(max(weeks, 1)))


def verdict(gap: float, weeks: int, b: float) -> str:
    if weeks < EARLY_WEEKS:
        return "early"
    if gap > b:
        return "ahead"
    if gap < -b:
        return "behind" if weeks >= BEHIND_WEEKS else "watch"
    return "inline"


ORDER = {"behind": 0, "watch": 1, "inline": 2, "ahead": 3, "early": 4, "none": 5}


def view(mode: str) -> dict:
    c = pool.cfg(mode)
    members = list(c["members"])
    reports = weekly.stored(mode)
    per, gaps, tot = compound(reports)
    sig = sigma(gaps)
    health, h_ready = {}, False
    if members:
        bt = pool.backtest(members, pool.slot_pct(c), float(c["cap_pct"]), float(c["min_pct"]))
        if bt.get("ready"):                       # an error still ends the wait: no health to show
            health, h_ready = (bt.get("health") or {}) if not bt.get("error") else {}, True
    rows = []
    for sid in members:
        s = S.get(sid)
        p = per.get(sid)
        h = health.get(sid)
        row = {"id": sid, "name": _short(s.name if s else (p or {}).get("name") or sid), "color": s.color if s else None,
               "health": h}
        if p:
            gap = p["live"] - p["bt"]
            b = band(sig, p["weeks"])
            row.update(live=p["live"], bt=p["bt"], gap=gap, band=b, weeks=p["weeks"], days=p["weeks"] * 5, frm=p["from"], to=p["to"],
                       verdict=verdict(gap, p["weeks"], b))
        else:
            row.update(live=None, bt=None, gap=None, band=None, weeks=0, days=0, frm=None, to=None, verdict="none")
        rows.append(row)
    rows.sort(key=lambda r: (ORDER[r["verdict"]], r["gap"] if r["gap"] is not None else 0))
    pg = tot["live"] - tot["bt"] if tot["weeks"] else None
    pb = band(sig / max(math.sqrt(max(len(members), 1)), 1), tot["weeks"]) if tot["weeks"] else None
    last = reports[0] if reports else None
    return {"mode": mode, "rows": rows, "pool": tot | {"gap": pg, "band": pb,
                                                     "verdict": verdict(pg, tot["weeks"], pb) if pg is not None else "none"},
            "sigma": sig, "gaps_n": len(gaps), "to": last.get("to") if last else None, "health_ready": h_ready or not members,
            "early_weeks": EARLY_WEEKS, "behind_weeks": BEHIND_WEEKS}
