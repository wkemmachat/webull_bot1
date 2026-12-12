"""Weekly Live report (LINE, Saturday morning Bangkok) and trading costs.

For each strategy with money in the mode:
  real      the week's time-weighted return of its real value (money added or taken out is not a gain or loss), and $
  backtest  the same strategy's backtest over the same days (bot code, real fee) — the gap shows whether Live follows it
Trading this week and since the first Live order:
  fees      what Webull charged (booked per fill)
  vs open   each fill against that day's opening price, which is where the daily backtests fill: the real cost of
            trading (spread, limit offset, timing, retries). Stored as a cost (positive = paid more on a buy / got less on a
            sell); shown to you as a result: − (red) = cost, + (green) = a better price than the open.
  vs our price  each fill against the market price the bot saw when it first sent that lot (orders.ref_price, saved from
            Dec 2026): the cost of trading itself (spread, limit offset, re-pricing), without the market's move since the open.
            "vs open" mostly measures that move (timing), so the per-ETF verdict uses "vs our price".
Reports are kept (last 26 per mode) and shown on the Portfolio page.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta

import pandas as pd

from . import brokers, db, ledger, marketdata as md, notify, perf
from . import strategies as S
from .markethours import NY

log = logging.getLogger("weekly")
KEEP = 26


def week_window(now: datetime) -> tuple[date, date]:
    """Monday – Friday (New York) of the current week; on a weekend the week that just ended."""
    d = now.astimezone(NY).date()
    if d.weekday() >= 5:
        d -= timedelta(days=d.weekday() - 4)
    start = d - timedelta(days=d.weekday())
    return start, min(d, start + timedelta(days=4))


def _span(days: list, vals: list, start: date, end: date):
    """(value before the week, value at the end of the week) from a dated series; None when the week has no data."""
    base = endv = None
    for d, v in zip(days, vals):
        if d < start:
            base = v
        if d <= end:
            endv = v
    if endv is None:
        return None
    if base is None:                                # started during the week: from its first value
        base = next((v for d, v in zip(days, vals) if d >= start), None)
    return (base, endv) if base else None


def _real(mode, sid, start, end):
    """(week return, $ result, first day used when the money started during the week else None)."""
    days, idx = perf.live_index(mode, sid)
    sp = _span(days, idx, start, end)
    first = None
    if sp and not any(d < start for d in days):
        first = next((d for d in days if d >= start), None)
    cl = perf._closes(mode, sid)
    usd = None
    if cl:
        before = [x for x in cl if x[0] < start]
        upto = [x for x in cl if x[0] <= end]
        if upto:
            a = before[-1] if before else next((x for x in cl if x[0] >= start), None)
            b = upto[-1]
            if a:
                usd = (b[1] - a[1]) - (b[2] - a[2]) if before else b[1] - b[2]
    return (sp[1] / sp[0] - 1 if sp else None), usd, first


def _backtest(s, start, end):
    from . import backtest
    try:
        r = backtest.run(strat=s)
    except Exception as e:
        log.warning("weekly backtest %s: %s", s.id, e)
        return None
    if not r.get("ok"):
        return None
    days = [datetime.utcfromtimestamp(t).date() for t in r["series"]["t"]]
    sp = _span(days, r["series"]["strategy"], start, end)
    return sp[1] / sp[0] - 1 if sp else None


_opens: dict = {}


def day_open(sym: str, d: date) -> float | None:
    """That day's regular-session opening price (stored daily bars, else a fresh download)."""
    key = (sym, d)
    if key in _opens:
        return _opens[key]
    px = None
    ts = pd.Timestamp(d).tz_localize("UTC")
    for getter in (lambda: md.load(sym, "1d"), lambda: md.fetch(sym, "1d", 40)):
        try:
            df = getter()
        except Exception as e:
            log.info("open %s %s: %s", sym, d, e)
            continue
        if df is not None and not df.empty and ts in df.index:
            px = float(df.loc[ts, "o"])
            break
    _opens[key] = px
    return px


SPLITS = (2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50)


def split_factor(avg: float, ref: float):
    """1 when a fill is within 35% of the open (a normal fill). When the stored open is split-adjusted and the fill was
    before the split, fill / open is close to the split ratio (3 for a 3-for-1, 1/4 for a 1-for-4 reverse split): that
    ratio. None when it is neither (a bad price), so the fill is left out of the vs-the-open figures."""
    r = avg / ref
    if 0.65 <= r <= 1.35:
        return 1
    for k in SPLITS:
        for kk in (k, 1 / k):
            if abs(r / kk - 1) <= 0.08:
                return kk
    return None


def split_text(k) -> str:
    return f"{k:g}-for-1 split" if k >= 1 else f"1-for-{1 / k:g} reverse split"


REF_MAX_AGE = 1800        # a price older than 30 minutes when the lot was sent is not a fair "our price"
LAST_MAX_AGE = 120        # … and a last trade (no bid and ask) older than 2 minutes is not either (from 13 Dec 2026)
MIN_VERDICT = 20          # fills with our price before an ETF gets a verdict
CHEAP, COSTLY = 0.001, 0.003


def _arrivals(mode, since_ts: int) -> dict:
    """(plan, lot, symbol, side) → the price the bot saw when it FIRST sent that lot. A retry keeps the first try's price,
    so re-pricing a lot that did not fill counts as a cost."""
    out = {}
    for r in db.rows("SELECT plan_id, lot, symbol, side, ref_price, ref_time, ref_kind, COALESCE(submitted_at, updated_at) t FROM orders "
                     "WHERE mode=? AND ref_price>0 AND COALESCE(submitted_at, updated_at)>=? ORDER BY retry, id",
                     (mode, since_ts - 86400)):
        k = (r["plan_id"], r["lot"], r["symbol"], r["side"])
        if k in out:
            continue
        fresh = not r["ref_time"] or not r["t"] or r["t"] - r["ref_time"] <= REF_MAX_AGE
        if r["ref_kind"] == "last" and r["ref_time"] and r["t"] and r["t"] - r["ref_time"] > LAST_MAX_AGE:
            fresh = False                               # no bid and ask, only an old last trade (11 Dec: BIB's was 0.7% off the market)
        out[k] = r["ref_price"] if fresh else None
    return out


def fills(mode, since_ts: int, until_ts: int | None = None, sid: str | None = None) -> list:
    q = ("SELECT id, plan_id, lot, strategy, symbol, side, applied_qty q, applied_value v, COALESCE(fee,0) fee, submitted_at, updated_at "
         "FROM orders WHERE mode=? AND applied_qty>0 AND COALESCE(submitted_at, updated_at)>=?")
    args = [mode, since_ts]
    if until_ts:
        q += " AND COALESCE(submitted_at, updated_at)<=?"
        args.append(until_ts)
    if sid:
        q += " AND strategy=?"
        args.append(sid)
    out = []
    arr = _arrivals(mode, since_ts)
    for r in db.rows(q + " ORDER BY submitted_at", args):
        t = r["submitted_at"] or r["updated_at"]
        d = datetime.fromtimestamp(t, NY).date()
        avg = r["v"] / r["q"] if r["q"] else None
        ref = day_open(r["symbol"], d)
        split = None
        if ref and avg:
            k = split_factor(avg, ref)
            if k is None:
                ref = None                              # too far from the open to be a real fill price: left out
            elif k != 1:
                ref, split = ref * k, k                 # stored opens are split-adjusted; the fill was before the split
        cost = None
        if ref and avg:
            cost = (avg - ref) * r["q"] if r["side"] == "BUY" else (ref - avg) * r["q"]
        px = arr.get((r["plan_id"], r["lot"], r["symbol"], r["side"]))
        if px and avg and not 0.8 <= avg / px <= 1.25:
            px = None                                   # a split or a bad price, not a trading cost
        acost = None
        if px and avg:
            acost = (avg - px) * r["q"] if r["side"] == "BUY" else (px - avg) * r["q"]
        out.append({"id": r["id"], "strategy": r["strategy"], "symbol": r["symbol"], "side": r["side"], "qty": r["q"],
                    "avg": avg, "value": r["v"], "fee": r["fee"], "day": str(d), "open": ref, "cost": cost, "split": split,
                    "cost_pct": cost / (ref * r["q"]) if cost is not None and ref else None,
                    "ref": px, "arr": acost, "arr_pct": acost / (px * r["q"]) if acost is not None else None})
    return out


def cost_summary(fl: list) -> dict:
    traded = sum(f["value"] for f in fl)
    fees = sum(f["fee"] for f in fl)
    known = [f for f in fl if f["cost"] is not None]
    cost = sum(f["cost"] for f in known)
    base = sum(f["open"] * f["qty"] for f in known)
    ak = [f for f in fl if f.get("arr") is not None]
    acost = sum(f["arr"] for f in ak)
    abase = sum(f["ref"] * f["qty"] for f in ak)
    return {"fills": len(fl), "traded": round(traded, 2), "fees": round(fees, 2), "fee_pct": fees / traded if traded else None,
            "cost": round(cost, 2), "cost_pct": cost / base if base else None, "unknown": len(fl) - len(known),
            "arr_fills": len(ak), "arr": round(acost, 2), "arr_pct": acost / abase if abase else None}


def verdict(c: dict) -> str | None:
    """cheap / watch / costly from the cost vs our price (a cost per trade, fees not included); None until MIN_VERDICT fills."""
    if (c.get("arr_fills") or 0) < MIN_VERDICT or c.get("arr_pct") is None:
        return None
    return "cheap" if c["arr_pct"] < CHEAP else "costly" if c["arr_pct"] > COSTLY else "watch"


def by_etf(fl: list) -> list:
    """Trading costs per ETF, most traded first, each with its verdict."""
    by = {}
    for f in fl:
        by.setdefault(f["symbol"], []).append(f)
    out = [{"symbol": k, **cost_summary(v)} for k, v in by.items()]
    for r in out:
        r["verdict"] = verdict(r)
    return sorted(out, key=lambda r: -r["traded"])


def closed_trades(mode: str, wk: list) -> list:
    """The week's sells with their result after fees (the same numbers as the Dashboard's Traded card), best first."""
    from . import traded
    sells = [f for f in wk if f["side"] == "SELL"]
    keys = {(f["strategy"], f["symbol"]) for f in sells}
    if not keys:
        return []
    days = sorted({date.fromisoformat(f["day"]) for f in sells})
    out = []
    for (sid, sym, d), r in traded.results(mode, keys, days).items():
        st = S.get(sid)
        out.append({"id": sid, "name": (st.name if st else sid).split(" (")[0], "symbol": sym, "day": str(d), **r})
    return sorted(out, key=lambda x: -x["pnl"])


def build(mode: str, now: datetime | None = None) -> dict:
    now = now or md.now_utc()
    start, end = week_window(now)
    t0 = int(datetime.combine(start, datetime.min.time(), NY).timestamp())
    t1 = int(datetime.combine(end + timedelta(days=1), datetime.min.time(), NY).timestamp())
    rows = []
    for s in S.all_instances():
        v = ledger.value(mode, s.id)
        if abs(v["value"]) < 0.5 and not v["positions"]:
            continue
        real, usd, first = _real(mode, s.id, start, end)
        bt = _backtest(s, first + timedelta(days=1) if first else start, end)   # same days as the real money
        rows.append({"id": s.id, "name": s.name, "color": s.color, "value": round(v["value"], 2), "real": real,
                     "usd": round(usd, 2) if usd is not None else None, "backtest": bt,
                     "gap": (real - bt) if real is not None and bt is not None else None})
    rows.sort(key=lambda r: -r["value"])
    acc_ret, acc_usd, _ = _real(mode, "*", start, end)
    wk = fills(mode, t0, t1)
    for f in wk:
        st = S.get(f["strategy"])
        f["name"] = st.name if st else f["strategy"]
    first = db.one("SELECT MIN(submitted_at) t FROM orders WHERE mode=? AND applied_qty>0", (mode,))
    all_f = fills(mode, int(first["t"] or 0)) if first and first["t"] else []
    by = {}
    for f in all_f:
        by.setdefault(f["strategy"], []).append(f)
    since = [{"id": k, "name": (S.get(k).name if S.get(k) else k), **cost_summary(v)} for k, v in by.items()]
    since.sort(key=lambda r: -r["traded"])
    worst = max((f for f in wk if f.get("arr_pct") is not None), key=lambda f: f["arr_pct"], default=None)
    return {"mode": mode, "week": f"{start.isoformat()}", "from": str(start), "to": str(end), "at": int(time.time()),
            "value": round(sum(r["value"] for r in rows), 2), "ret": acc_ret, "usd": round(acc_usd, 2) if acc_usd is not None else None,
            "strategies": rows, "fills": wk, "week_costs": cost_summary(wk), "since": since,
            "since_costs": cost_summary(all_f), "etf": by_etf(all_f), "since_from": datetime.fromtimestamp(first["t"], NY).date().isoformat()
            if first and first["t"] else None, "worst": worst, "closed": closed_trades(mode, wk)}


def _p(x, d=1, sign=True):
    if x is None:
        return "—"
    return f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"


def _closed_lines(cl) -> list:
    """Closed trades this week: count, wins and losses, total after fees, then the best and the worst (or the one)."""
    if cl is None:                                     # a report stored before this section existed
        return []
    if not cl:
        return ["", "Closed trades this week: none"]
    usd = lambda x: f"{'+' if x >= 0 else '−'}${abs(x):,.2f}"
    n = lambda k, one, many: f"{k} {one if k == 1 else many}"
    win = sum(1 for c in cl if c["pnl"] > 0.005)
    loss = sum(1 for c in cl if c["pnl"] < -0.005)
    part = sum(1 for c in cl if not c["closed"])
    counts = " · ".join(x for x in (n(win, "win", "wins") if win else "", n(loss, "loss", "losses") if loss else "") if x)
    head = (f"Closed trades this week: {len(cl)}" + (f" ({part} part sold)" if part else "")
            + (f" · {counts}" if counts else "") + f" · {usd(sum(c['pnl'] for c in cl))} after fees")

    def one(c):
        pct = f" ({c['pct'] * 100:+.1f}%)".replace("-", "−") if c.get("pct") is not None else ""
        held = c.get("held_days")
        held = "" if held is None else " · held under a day" if held == 0 else f" · held {held} day{'s' if held != 1 else ''}"
        return f"{c['name']} {usd(c['pnl'])}{pct}{held}" + ("" if c["closed"] else " · part sold")

    if len(cl) == 1:
        return ["", head, "• " + one(cl[0])]
    return ["", head, "• Best: " + one(cl[0]), "• Worst: " + one(cl[-1])]


def text(r: dict) -> str:
    a, b = date.fromisoformat(r["from"]), date.fromisoformat(r["to"])
    head = f"Weekly report · {brokers.MODE_LABEL.get(r['mode'], r['mode'])} · {a.day} {a:%b} – {b.day} {b:%b}"
    lines = [head, f"Strategies ${r['value']:,.0f} · this week {_p(r['ret'])}"
             + (f" ({'+' if r['usd'] >= 0 else '−'}${abs(r['usd']):,.0f})" if r["usd"] is not None else "")
             + " · money added or taken out not counted", "", "Real vs backtest this week:"]
    for s in r["strategies"]:
        gap = f" · gap {s['gap'] * 100:+.1f} pts".replace("-", "−") if s["gap"] is not None else ""
        lines.append(f"• {s['name']}: {_p(s['real'])} vs {_p(s['backtest'])}{gap}")
    lines += _closed_lines(r.get("closed"))
    wc, sc = r["week_costs"], r["since_costs"]
    usd = lambda x: f"{'−' if x > 0 else '+'}${abs(x):,.2f}"        # a cost is shown as −
    few = lambda c: f"{c['arr_fills']} of {c['fills']} fills" + (", too few to judge" if c["arr_fills"] < MIN_VERDICT else "")
    lines += ["", f"Trading this week: {wc['fills']} fill(s), ${wc['traded']:,.0f} traded"
              + (f" · fees ${wc['fees']:,.2f} ({_p(wc['fee_pct'], 3, False)})" if wc["fills"] else "")
              + (f" · cost vs our price {usd(wc['arr'])} ({_p(-wc['arr_pct'], 2)}, {few(wc)})" if wc.get("arr_fills") else "")
              + (f" · timing vs the open {usd(wc['cost'])} ({_p(-wc['cost_pct'], 2)})"
                 if wc["fills"] and wc["cost_pct"] is not None else "")]
    flag = [e for e in r.get("etf") or [] if e.get("verdict") == "costly"]
    if flag:
        lines.append("Costly to trade: " + ", ".join(f"{e['symbol']} {_p(-e['arr_pct'], 2)} a fill ({e['arr_fills']} fills)"
                                                    for e in flag) + " · Portfolio page → Trading cost by ETF")
    w = r.get("worst")
    if w and w.get("arr_pct") and w["arr_pct"] > COSTLY:
        lines.append(f"Costliest fill: {w['name']} {w['side'].lower()} {brokers.qty_text(round(w['qty'], 4))} {w['symbol']} "
                     f"@ ${w['avg']:,.2f} vs our price ${w['ref']:,.2f} ({_p(-w['arr_pct'], 2)})")
    if sc["fills"]:
        lines.append(f"Since {r['since_from']}: fees ${sc['fees']:,.2f}"
                     + (f" · cost vs our price {usd(sc['arr'])} ({_p(-sc['arr_pct'], 2)}, {few(sc)})" if sc.get("arr_fills") else "")
                     + f" · timing vs the open {usd(sc['cost'])} ({_p(-sc['cost_pct'], 2)}) on ${sc['traded']:,.0f} traded")
    lines.append("(− = a cost, + = a better price. Cost vs our price: each fill against the price when the bot sent it — "
                 "the real cost of trading. Timing vs the open: mostly how the market moved after 09:30.)")
    return "\n".join(lines)


def stored(mode) -> list:
    return db.get_state(f"weekly:{mode}") or []


def send(mode: str, now: datetime | None = None, line: bool = True) -> dict:
    r = build(mode, now)
    r["text"] = text(r)
    keep = [x for x in stored(mode) if x.get("week") != r["week"]]
    db.set_state(f"weekly:{mode}", ([{k: v for k, v in r.items() if k != "fills"} | {"fills": r["fills"][-60:]}] + keep)[:KEEP])
    if line:
        notify.send("weekly", r["text"])
    return r


def repair_stored():
    """Once (21 Nov 2026 fix): recompute the vs-the-open figures of the stored reports with the split check. Everything
    else in a stored report (values, returns) stays as it was sent. No LINE."""
    if db.get_state("weekly_split_fix"):
        return
    for mode in brokers.MODE_LABEL:
        reps = stored(mode)
        if not reps:
            continue
        first = db.one("SELECT MIN(submitted_at) t FROM orders WHERE mode=? AND applied_qty>0", (mode,))
        for r in reps:
            try:
                start, end = date.fromisoformat(r["from"]), date.fromisoformat(r["to"])
                t0 = int(datetime.combine(start, datetime.min.time(), NY).timestamp())
                t1 = int(datetime.combine(end + timedelta(days=1), datetime.min.time(), NY).timestamp())
                wk = fills(mode, t0, t1)
                for f in wk:
                    st = S.get(f["strategy"])
                    f["name"] = st.name if st else f["strategy"]
                all_f = fills(mode, int(first["t"]), r.get("at")) if first and first["t"] else []
                by = {}
                for f in all_f:
                    by.setdefault(f["strategy"], []).append(f)
                since = [{"id": k, "name": (S.get(k).name if S.get(k) else k), **cost_summary(v)} for k, v in by.items()]
                since.sort(key=lambda x: -x["traded"])
                r.update({"fills": wk[-60:], "week_costs": cost_summary(wk), "since": since, "since_costs": cost_summary(all_f),
                          "worst": max((f for f in wk if f["cost_pct"] is not None), key=lambda f: f["cost_pct"], default=None)})
                r["text"] = text(r)
            except Exception as e:
                log.exception("weekly repair %s %s", mode, r.get("week"))
                db.add_event("warn", "server", "Weekly report repair skipped one week", f"{mode} {r.get('week')}: {e}"[:300])
        db.set_state(f"weekly:{mode}", reps)
    db.set_state("weekly_split_fix", int(time.time()))


def modes_to_report(settings=None) -> list:
    on = brokers.enabled_modes(settings)
    real = [m for m in on if m != "paper"]
    return real or on


RETRY_S = 30 * 60


def job(now: datetime, week: str) -> bool:
    """Saturday from 09:00 Bangkok (after Friday's US close), once per week, for the modes that are on. Each mode is
    marked sent only once its report is stored, so an error or a restart in the middle tries again (every 30 minutes)
    instead of losing the week (the 23-27 Nov 2026 report was lost that way). True when every mode is done."""
    done = True
    for m in modes_to_report():
        key = f"job:weekly:{m}"
        if db.get_state(key) == week:
            continue
        try:
            if any(abs(ledger.value(m, s.id)["value"]) > 0.5 for s in S.all_instances()):
                send(m, now)
            db.set_state(key, week)
        except Exception as e:
            done = False
            log.exception("weekly report %s", m)
            db.add_event("error", "server", "Weekly report failed (tries again in 30 minutes)", str(e)[:300], mode=m)
    return done
