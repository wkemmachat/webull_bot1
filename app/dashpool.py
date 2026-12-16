"""Dashboard when the strategy pool is on (Dashboard v2, 28 Nov 2026).

Built around the questions you ask when you open it:
  1. Does anything need me?            → attention: problems only (the routine checks shrink to one green line)
  2. How much, and how is it doing?    → the pool's value, its real (time-weighted) return, profit, money put in
  3. Is it working as expected?        → this month, the fall from the top and money at work, each against the normal
                                         range of the pool's own backtest of today's members
  4. What happens next?                → tonight's decisions and the orders planned for the next open
Everything else (members, where the money is, who made the profit, month by month) sits below.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from . import db, execution, ledger, notify, perf, pool
from . import marketdata as md
from . import strategies as S

log = logging.getLogger("dashpool")
NY = ZoneInfo("America/New_York")
TOO_EARLY_DAYS = 20               # trading days of the pool's own record before it is compared with the backtest


def _month_rows(days, idx, pool_day):
    """Real return per calendar month from the time-weighted index (the last month runs to today)."""
    out, prev_end, cur, start_v, n, d0, d1 = [], 1.0, None, 1.0, 0, None, None
    for d, x in zip(days[1:], idx[1:]):
        k = (d.year, d.month)
        if cur is None:
            cur, start_v, d0 = k, prev_end, d
        if k != cur:
            out.append({"y": cur[0], "m": cur[1], "ret": prev_end / start_v - 1, "n": n, "d0": str(d0), "d1": str(d1)})
            cur, start_v, n, d0 = k, prev_end, 0, d
        prev_end, n, d1 = x, n + 1, d
    if cur is not None:
        out.append({"y": cur[0], "m": cur[1], "ret": prev_end / start_v - 1, "partial": True, "n": n, "d0": str(d0), "d1": str(d1)})
    for r in out:
        r["before_pool"] = pool_day is not None and (r["y"], r["m"]) < (pool_day.year, pool_day.month)
        r["mixed"] = pool_day is not None and (r["y"], r["m"]) == (pool_day.year, pool_day.month) and pool_day.day > 1
    return out


def _attention(mode, d, pv, check):
    """Problems that need you (each with what to do), and the routine checks that are fine (one line)."""
    items, ok = [], []
    for x in d.get("logins") or []:
        if x["status"] != "ok":
            ended = x["status"] == "ended"
            items.append({"level": "err" if ended or x["days_left"] <= 1 else "warn",
                          "title": f"Webull {x['label']} login {'has ended' if ended else 'ends in ' + str(max(1, round(x['days_left']))) + ' day(s)'}",
                          "text": "No orders can be sent after it ends. Renew it while the US market is closed.",
                          "action": {"label": "Renew now", "href": "#/webull"}})
        elif x.get("mode") == mode:
            ok.append(f"Webull login · {int(x['days_left'])} days left")
    if d.get("account_error"):
        items.append({"level": "err", "title": "Webull account not readable", "text": str(d["account_error"])[:160],
                      "action": {"label": "Webull page", "href": "#/webull"}})
    if d.get("bp_wait"):
        items.append({"level": "warn", "title": "Buys are waiting for Webull's buying power",
                      "text": "Webull lets the bot use less than the cash right now; the buys go ahead once it is back.",
                      "action": {"label": "Money", "href": "#/money"}})
    h = d.get("health") or None
    if h:
        c = h["counts"]
        if c.get("error") or c.get("warn"):
            first = h.get("first") or {}
            items.append({"level": "err" if c.get("error") else "warn",
                          "title": f"Cross-check: {first.get('title') or 'a problem'}", "text": (first.get("detail") or "")[:180],
                          "action": {"label": "Health check", "href": "#/health"}})
        else:
            ok.append(f"Cross-check · {c.get('ok', 0)} ok")
    for m in pv.get("waiting") or []:
        w = m.get("wait") or {}
        # only a real shortage of free cash is a warning; a group cap or the inverse limit is your own setting and the
        # Waiting lane already explains it (16 Dec 2026: USD 1+ at the Semiconductors cap showed "waited for money")
        if w.get("since") and time.time() - w["since"] > 86400 and (w.get("why") or "free cash") == "free cash":
            items.append({"level": "warn", "title": f"{m['name'].split(' · ')[0]} has waited over a day for money",
                          "text": f"Only ${pv['free']:,.0f} is free (smallest trade ${pv['min_usd']:,.0f}). Add money, or lower the trade size.",
                          "action": {"label": "Pool settings", "href": "#/money"}})
    ln = d.get("line") or {}
    if ln.get("failed_24h"):
        items.append({"level": "warn", "title": f"{ln['failed_24h']} LINE message(s) failed in the last 24 h", "text": "Check the LINE page.",
                      "action": {"label": "LINE", "href": "#/line"}})
    elif ln.get("configured"):
        bg = ln.get("budget") or {}
        ok.append(f"LINE · {ln.get('sent_24h', 0)} sent in 24 h" + (f" · {bg['used']}/{bg['cap']} this month" if bg.get("cap") else ""))
    bg = ln.get("budget") or {}
    if ln.get("configured") and bg.get("state") in ("low", "stop", "full"):
        items.append({"level": "err" if bg["state"] == "full" else "warn",
                      "title": f"LINE: {bg['used']} of {bg['cap']} messages used this month",
                      "text": bg.get("text", "") + ". Everything still shows on the site.",
                      "action": {"label": "LINE", "href": "#/line"}})
    b = d.get("backup")
    if b:
        items.append({"level": "warn", "title": "No backup downloaded for " + (f"{b['days']} days" if b.get("last") else "a while"),
                      "text": "Keep a copy off the server.", "action": {"label": "Download backup", "href": "/api/backup"}})
    bt = check.get("bt") or {}
    worst = ((bt.get("all") or {}).get("maxdd"))
    if check.get("fall") is not None and worst is not None and check["fall"] * 100 < worst:
        items.append({"level": "warn", "title": "The fall from the top is past the backtest's worst",
                      "text": f"{check['fall'] * 100:.1f}% now; the worst fall in this mix's backtest was {worst:.1f}%. Nothing is broken by itself; worth a look.",
                      "action": {"label": "Backtest", "href": "#/backtest"}})
    hb = db.get_state("heartbeat") or {}
    if hb.get("last"):
        ok.insert(0, "Bot running · " + datetime.fromtimestamp(hb["last"], timezone.utc).astimezone(ZoneInfo("Asia/Bangkok")).strftime("%H:%M"))
    return {"items": items, "ok": ok}


# realistic expectations (Reality check, 6 Dec 2026): studies of backtested strategies going live keep about a quarter to a
# third of the backtest's edge, so this pool plans with +15% to +30% a year and a fall of up to 50%; judged at the review
EXPECT = {"lo": 15, "hi": 30, "fall": 50, "review": "2027-06-07",
          "doc": "https://claude.ai/artifact/5zBURg2rSGDmJc5yPGfmJq"}


def _track(mode: str):
    """Live against its own backtest, same strategies and days: the stored weekly reports compounded, each week weighted
    by the money in each strategy. None before the first report."""
    from . import weekly
    live = bt = 1.0
    weeks, first = 0, None
    for r in reversed(weekly.stored(mode)):
        ss = [x for x in r.get("strategies") or [] if x.get("real") is not None and x.get("backtest") is not None and (x.get("value") or 0) > 50]
        w = sum(x["value"] for x in ss)
        if w <= 0:
            continue
        live *= 1 + sum(x["value"] * x["real"] for x in ss) / w
        bt *= 1 + sum(x["value"] * x["backtest"] for x in ss) / w
        weeks += 1
        first = first or r.get("from")
    if not weeks:
        return None
    gap = (live - bt) * 100
    return {"live": live - 1, "bt": bt - 1, "weeks": weeks, "from": first,
            "verdict": "ahead" if gap > 5 else "behind" if gap < -5 else "following"}


def expect(mode: str, total: float) -> dict:
    e = {**EXPECT}
    for k in ("lo", "hi", "fall"):
        v = db.get_setting(f"expect_{k}")
        if v not in (None, ""):
            e[k] = float(v)
    e["review"] = db.get_setting("expect_review") or e["review"]
    e["fall_usd"] = round(total * e["fall"] / 100, 0) if total else None
    try:
        e["track"] = _track(mode)
    except Exception as ex:
        log.warning("live vs backtest track: %s", ex)
        e["track"] = None
    return e


FULL_MONTH_DAYS = 18      # trading days for a month to count as a full month (judged against the normal one-month range)
SHORT_DAYS = 5            # fewer trading days: too short to say anything
EARLY_MONTHS = 3          # the year's verdict counts from 3 months in


def _g(r: float, months: float) -> float:
    """A yearly rate over `months` months."""
    return (1 + r) ** (months / 12) - 1


def _band(bands: list, k: int):
    """The backtest's normal range over k months: the 10th and 90th percentile of its k-month returns (fractions)."""
    b = next((x for x in bands or [] if x[0] == k), None)
    return [b[1] / 100, b[3] / 100] if b else None


def _add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:            # 29 Feb
        return d.replace(year=d.year + n, day=28)


BASES = (("typ", "Backtest typical year"), ("avg", "Backtest 10-year average"))


def _basis(r: float, real: float, mo: float, months: list, bands: list, total: float) -> dict:
    """One yardstick (a yearly rate from the backtest): expected a month, a year and by now, each month's result, the
    year's verdict and what the rest of the year needs."""
    exp_now = _g(r, mo)
    k = int(round(mo))
    rng = _band(bands, k) if k >= 1 else None
    if mo < EARLY_MONTHS:
        verdict = "early"
    elif rng and real < rng[0]:
        verdict = "below_range"
    elif rng and real > rng[1]:
        verdict = "above_range"
    else:
        verdict = "below" if real < exp_now else "ahead"
    one = _band(bands, 1)
    rows = []
    for m in months:
        f = 1.0 if m["full"] else min(m["n"] / 21, 1.0)
        ex = _g(r, f)
        v = m["ret"]
        if m["n"] < SHORT_DAYS and not m["full"]:
            res = "short"
        elif m["full"] and one and v < one[0]:
            res = "below_range"
        elif m["full"] and one and v > one[1]:
            res = "above_range"
        else:
            res = "below" if v < ex else "ahead"
        rows.append({"exp": ex, "result": res})
    return {"rate": r, "month": _g(r, 1), "month_usd": round(total * _g(r, 1)), "year_usd": round(total * r), "exp_now": exp_now,
            "need": (1 + r) / (1 + real) - 1, "verdict": verdict, "where": "below" if real < exp_now else "ahead", "rows": rows,
            "path": [[j, round(_g(r, j) * 100, 2)] for j in range(13)]}


def plan(e: dict, days: list, idx: list, months: list, total: float, bt: dict | None, today: date | None = None) -> dict | None:
    """Expected vs real, from the pool backtest of today's members only (8 Dec 2026, your choice): two yardsticks, the
    backtest's typical year (the middle of all its 12-month stretches since its start) and its 10-year average a year.
    Per yardstick: expected a month, a year and by now in % and $ on today's money, each month's result and the current
    year of the Live record against it, and what the rest of the year needs. The normal range is the backtest's own
    10th–90th percentile over that many months; the fall to be ready for is the backtest's worst."""
    if len(idx) < 2:
        return None
    bt = bt if bt and bt.get("ready") and not bt.get("error") else {}
    ranges, periods, allp = bt.get("ranges") or {}, bt.get("periods") or {}, bt.get("all") or {}
    bands = ranges.get("bands") or []
    start = days[0]
    today = today or days[-1]
    yr = 0
    while _add_years(start, yr + 1) <= today:
        yr += 1
    ys, ye = _add_years(start, yr), _add_years(start, yr + 1)
    base = 1.0
    for d, x in zip(days, idx):
        if d <= ys:
            base = x
    real = idx[-1] / base - 1
    mo = max((today - ys).days, 0) / 365.25 * 12
    one = _band(bands, 1)
    rows = []
    for r in months:
        y, m = r["y"], r["m"]
        if date(y, m, 28) < start.replace(day=1):
            continue
        n = r.get("n") or 0
        first = (y, m) == (start.year, start.month) and start.day > 3
        full = not r.get("partial") and not first and n >= FULL_MONTH_DAYS
        rows.append({"y": y, "m": m, "ret": r["ret"], "n": n, "full": full, "partial": bool(r.get("partial")), "first": first,
                     "d0": r.get("d0"), "d1": r.get("d1"), "range": one if full else None})
    rates = {"typ": ranges.get("y_p50"), "avg": (periods.get("10Y") or {}).get("cagr")}
    bases = {}
    for key, label in BASES:
        if rates[key] is not None:
            bases[key] = _basis(rates[key] / 100, real, mo, rows, bands, total) | {"label": label}
    curve = [[(d - ys).days, round((x / base - 1) * 100, 2)] for d, x in zip(days, idx) if d >= ys]
    if not curve or curve[0][0] > 0:
        curve.insert(0, [0, 0.0])
    band = [[0, 0.0, 0.0]] + [[j, round(x[0] * 100, 2), round(x[1] * 100, 2)] for j in range(1, 13) if (x := _band(bands, j))]
    worst = allp.get("maxdd")
    return {"bases": bases, "pending": not bases, "total": round(total, 2), "start": str(start), "year_no": yr + 1, "year_start": str(ys),
            "year_end": str(ye), "year_days": (ye - ys).days, "months_in": round(mo, 2), "real": real,
            "range_now": _band(bands, int(round(mo))) if mo >= 0.5 else None, "range_year": _band(bands, 12),
            "bad_year": ranges.get("y_p10"), "since": (allp.get("from") or "")[:4] or None, "months": rows, "curve": curve,
            "band": band if len(band) > 1 else None, "worst": worst, "worst_usd": round(total * -worst / 100) if worst is not None else None,
            "review": e.get("review"), "doc": e.get("doc"), "track": e.get("track")}


def work(pv: dict, bt: dict) -> dict:
    """Money at work today against the pool backtest of today's members: the split (bets on a rise / bets on a fall /
    cash), how many members are in a trade and where today's share ranks among the backtest's days."""
    T = pv["total"] or 0
    inv = float((pv.get("inverse") or {}).get("value") or 0)
    in_t = float(pv["in_trades"] or 0)
    holding = [m for m in pv["members"] if (m.get("value") or 0) > 0.5]
    share = in_t / T if T > 0 else None
    h = (bt or {}).get("work") if (bt or {}).get("ready") else None
    out = {"share": share, "in_trades": round(in_t, 2), "total": round(T, 2), "rise": round(max(in_t - inv, 0), 2), "fall": round(inv, 2),
           "cash": round(max(T - in_t, 0), 2), "holding": len(holding), "members": len(pv["members"]),
           "out": sum(1 for m in pv["members"] if (m.get("value") or 0) <= 0.5), "hist": None}
    if h:
        rank = pool.rank_work(h["q"], share) if share is not None else None
        level = None
        if rank is not None:
            level = "light" if rank < 25 else "heavy" if rank > 75 else "normal"
        out["hist"] = {k: h[k] for k in ("from", "avg", "npos", "p25", "p75", "periods", "bt_now", "bt_npos")} | {"rank": rank, "level": level}
    return out


def build(mode: str, d: dict) -> dict:
    """The extra Dashboard data when the pool is on. d is views.dashboard()'s result (value, account, health, …)."""
    c = pool.cfg(mode)
    pv = pool.view(mode)
    b = d["bot"]
    t0 = pool.since(mode, c)
    pool_day = datetime.fromtimestamp(t0, timezone.utc).astimezone(NY).date() if t0 else None
    out = {"pool": pv, "since": t0}
    try:
        days, idx = perf.real_index(mode, "*", b["value"], b["net_in"])
    except Exception as e:
        log.warning("real index: %s", e)
        days, idx = [], []
    check = {"fall": None, "month": None, "since_ret": None, "since_days": 0}
    if len(idx) >= 2:
        hi = max(idx)
        check["fall"] = idx[-1] / hi - 1 if hi > 0 else None
        months = _month_rows(days, idx, pool_day)
        out["months"] = months
        if months:
            check["month"] = months[-1]["ret"]
        if pool_day:
            base = next((x for dd, x in zip(reversed(days[1:]), reversed(idx[1:])) if dd < pool_day), 1.0)
            check["since_ret"] = idx[-1] / base - 1
            check["since_days"] = len({dd for dd in days[1:] if dd >= pool_day})
        out["curve"] = [[str(dd), round((x - 1) * 100, 2)] for dd, x in zip(days[1:], idx[1:])]
    check["too_early"] = check["since_days"] < TOO_EARLY_DAYS
    check["work"] = (pv["in_trades"] / pv["total"]) if pv["total"] > 0 else None
    bt = pool.backtest(list(c["members"]), pool.slot_pct(c), float(c["cap_pct"]), float(c["min_pct"])) if c["members"] else {}
    check["bt"] = {k: bt.get(k) for k in ("ready", "done", "of", "error", "ranges", "all", "periods", "fixed", "idle", "slot_pct")}
    out["check"] = check
    out["expect"] = expect(mode, pv["total"])
    try:
        out["plan"] = plan(out["expect"], days, idx, out.get("months") or [], pv["total"], bt, today=md.now_utc().astimezone(NY).date())
    except Exception as e:
        log.warning("expected vs real: %s", e)
        out["plan"] = None
    try:
        out["work"] = work(pv, bt)
    except Exception as e:
        log.warning("money at work: %s", e)
        out["work"] = None
    out["btchart"] = {k: bt.get(k) for k in ("ready", "weekly", "zone", "all", "periods")} if bt.get("ready") and not bt.get("error") else None
    try:
        from . import poolalert
        out["alerts"] = poolalert.view(mode, bt if bt.get("ready") else None)
    except Exception as e:
        log.warning("pool alerts view: %s", e)
        out["alerts"] = None
    out["attention"] = _attention(mode, d, pv, check)
    plans = []
    for p in d.get("plans") or []:
        st = db.get_state(f"pooltrade:{mode}:{p['strategy']}") or {}
        buys = sorted({o["symbol"] for o in p["orders"] if o["side"] == "BUY"})
        sells = sorted({o["symbol"] for o in p["orders"] if o["side"] == "SELL"})
        plans.append({"strategy": p["strategy"], "name": p["name"], "color": p.get("color"), "state": p["state"], "start_at": p["start_at"], "lots": p["lots"],
                      "interval": p["interval_min"], "buys": buys, "sells": sells,
                      "amount": st.get("amount") if buys and st.get("t", 0) >= (p["created_at"] or 0) - 600 else None})
    out["plans"] = plans
    return out
