"""Split execution: turn a strategy's target into lots of limit orders sent a few minutes apart.

A PLAN moves one strategy from what it holds to its target (e.g. SGOV → AGQ, or 100% QLD → 25% QLD + 74% BIL).
It has N rounds spaced M minutes apart from a start time (a set Bangkok time, or as soon as the market is
open). In every round the sells go first, then the buys, so cash is freed before it is spent:
  step 2k   = round k sells (fixed share counts decided when the plan is made)
  step 2k+1 = round k buys  (sized when sent: the strategy's free cash toward each symbol's target)
Lots are limit orders slightly through the market. A lot that does not fill within the interval is
cancelled and re-sent at a fresh price, up to `retries` times; then LINE is told (critical).

Order states: scheduled → sending → submitted → filled | partial | cancelled | failed | skipped
(unknown = the broker call failed: the bot looks the order up by its client order id before ever
sending a replacement). Everything that sends orders or books fills runs under one lock.
"""
from __future__ import annotations

import json
import logging
import math
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from . import brokers, db, ledger, marketdata as md, markethours as mh, notify, testtrade
from . import strategies as S

log = logging.getLogger("execution")
OPEN = ("scheduled", "sending", "submitted", "unknown")
WORKING = ("sending", "submitted", "unknown")
EQUITY_EVERY_S = 30 * 60
_LOCK = threading.RLock()


def _ts(dt):
    return int(dt.timestamp())


def _dt(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def _q(n):
    return ",".join("?" * n)


def _f(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def exec_cfg(strat, settings=None) -> dict:
    s = settings or db.get_settings()
    base = {"lots": int(_f(s.get("exec_lots"), 10)), "interval_min": _f(s.get("exec_interval_min"), 10),
            "start_mode": s.get("exec_start_mode", "time"), "start_time": s.get("exec_start_time", "22:00"),
            "exit_mode": s.get("exec_exit_mode", "asap"), "session": s.get("exec_session", "CORE")}
    if strat is not None:
        base.update({k: v for k, v in (strat.EXEC_DEFAULTS or {}).items() if v not in (None, "")})
        base.update({k: v for k, v in (strat.row.get("exec") or {}).items() if v not in (None, "")})
    base["lots"] = max(1, min(60, int(_f(base["lots"], 10))))
    base["interval_min"] = max(0.5, min(120, _f(base["interval_min"], 10)))
    if base["session"] not in ("CORE", "ALL"):
        base["session"] = "CORE"
    base.update({"offset": _f(s.get("exec_limit_offset_pct"), 0.10) / 100, "sell_offset": _f(s.get("exec_sell_offset_pct"), 0.5) / 100,
                 "retries": int(_f(s.get("exec_retries"), 3)),
                 "min_lot_usd": _f(s.get("exec_min_lot_usd"), 200), "min_trade_usd": _f(s.get("exec_min_trade_usd"), 100),
                 "max_order_usd": _f(s.get("exec_max_order_usd"), 25000), "gap_wait": _f(s.get("exec_gap_wait_pct"), 3.0) / 100})
    return base


def describe_cfg(c) -> str:
    when = f"from {c['start_time']} BKK" if c["start_mode"] == "time" else "from the market open"
    return f"{c['lots']} lots × {c['interval_min']:g} min {when}"


# ---------------------------------------------------------------- plans
def active_plan(mode, sid):
    return db.one("SELECT * FROM plans WHERE mode=? AND strategy=? AND status='active' ORDER BY id DESC LIMIT 1", (mode, sid))


def _split(q, n: int) -> list:
    """Whole shares spread over n lots (the first lots take the extra share); a fraction goes on the last lot."""
    whole = int(math.floor(q + 1e-9))
    base, rem = divmod(whole, n)
    out = [base + (1 if k < rem else 0) for k in range(n)]
    f = round(q - whole, 6)
    if f > EPS:
        out[-1] = round(out[-1] + f, 6)
    return out


# ---------------------------------------------------------------- fractional shares
# Webull TH accepts fractional LIMIT orders through the API (Go-live fractional test, 27 Oct 2026: 0.5 QLD bought and sold).
# With the setting on, every lot still buys whole shares; only the last lot of a symbol adds the leftover fraction, so the
# money does not wait as cash. Sells sell what the strategy holds, fractions included. If Webull ever refuses a fractional
# order for an ETF, that ETF goes back to whole shares (per account) and LINE says so once.
FRAC_DP = 2                     # buys: shares to 0.01 (Webull reports fractional fills with 2 decimals)
SELL_DP = 4                     # sells: 4 decimals at most. 27 Nov 2026 (Live): Webull failed sells of 1.278945 / 0.957786 /
                                # 0.433269 GLD (6 decimals, books split by strategy); 4 decimals filled in Oct (1.6581 QLD)
MIN_FRACTION_USD = 5.0          # smallest order that is less than one share
EPS = 1e-6
BP_RESUME_USD = 100.0           # buys waiting for Webull buying power resume once it is this much higher than when they stopped
BP_FIT = 0.97                   # a buy refused for buying power is sent again using at most 97% of what Webull frees
BP_CHECK_S = 180                # while waiting: read Webull's buying power at most every 3 minutes
MARKETABLE_EXTRA = 0.005        # an order for less than one share must be marketable at Webull: 0.5% through the bid / ask


def _down(x, dp) -> float:
    """Round a share count down to dp decimals (0 = whole shares); whole results come back as int."""
    x = max(0.0, float(x or 0))
    if dp <= 0:
        return int(math.floor(x + 1e-9))
    m = 10 ** dp
    v = math.floor(x * m + 1e-5) / m
    return int(round(v)) if abs(v - round(v)) < 1e-9 else v


def is_fraction(q) -> bool:
    return q is not None and abs(float(q) - round(float(q))) > 1e-9


def qs(q) -> str:
    """Share count for messages: 5 · 5.3721."""
    return brokers.qty_text(q or 0)


def fractional_default(mode) -> bool:
    lim = testtrade.fraction_status(mode).get("LIMIT")
    return bool(lim and lim.get("ok"))


def fractional_setting(mode, settings=None) -> dict:
    """{'on': bool, 'source': 'set' | 'test' | 'live'}. Unset: Live/Test follow their Go-live fractional test, Paper follows Live."""
    s = settings if settings is not None else db.get_settings()
    v = s.get(f"exec_fractional_{mode}")
    if v in ("1", "0"):
        return {"on": v == "1", "source": "set"}
    if mode == "paper":
        return {"on": fractional_setting("live", s)["on"], "source": "live"}
    return {"on": fractional_default(mode), "source": "test"}


def fraction_refused(mode) -> dict:
    return db.get_state(f"frac_refused:{mode}") or {}


def fractional_on(mode, symbol=None, settings=None) -> bool:
    if not fractional_setting(mode, settings)["on"]:
        return False
    return not (symbol and symbol in fraction_refused(mode))


def _sell_dp(mode, symbol, q, settings=None) -> int:
    """Sells keep fractions when fractions are on, or when the strategy already holds a fraction (bought while on)."""
    if symbol in fraction_refused(mode):
        return 0
    return SELL_DP if (fractional_on(mode, symbol, settings) or is_fraction(q)) else 0


def refuse_fraction(mode, symbol, err, strat=None):
    b = fraction_refused(mode)
    if symbol in b:
        return
    b[symbol] = {"at": int(time.time()), "code": getattr(err, "code", None), "msg": str(err)[:300]}
    db.set_state(f"frac_refused:{mode}", b)
    name = strat.name if strat is not None else ""
    txt = (f"Webull refused a fractional order for {symbol}: {str(err)[:160]}. The bot now buys and sells whole shares of "
           f"{symbol} in this account (the lot is sent again as whole shares). Execution → Fractional shares can reset it.")
    db.add_event("warn", "orders", f"Fractional order refused: {symbol}", txt, strategy=strat.id if strat else None, mode=mode)
    notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · {name + ': ' if name else ''}{txt}", strategy=strat.id if strat else None)


def reset_fraction_refusals(mode):
    db.set_state(f"frac_refused:{mode}", {})


def _insert_order(c, plan_id, mode, sid, step, lot, lots, symbol, side, when, session, plan_qty=None, retry=0, qty=None):
    c.execute("INSERT INTO orders(plan_id,mode,strategy,step,lot,lots,symbol,side,qty,plan_qty,session,scheduled_at,status,updated_at,retry) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (plan_id, mode, sid, step, lot, lots, symbol, side, qty, plan_qty, session, _ts(when), "scheduled", int(time.time()), retry))


def build_plan(mode, strat, target: dict, reason: str, now, broker=None, buys=True, sell_override: dict | None = None,
               on_done: dict | None = None, note: str = "", signal_id=None, settings=None, goal: dict | None = None,
               rest: dict | None = None):
    """Create a plan that moves `strat` toward `target`. Returns plan id, or None when nothing needs trading.
    rest: {symbol: {limit, until}} — a buy of that symbol is ONE order at that fixed limit, resting until `until` (the session's
    close): not re-priced, not retried (a day limit order, e.g. the CWEB small-crash buy)."""
    c_ = exec_cfg(strat, settings)
    broker = broker or brokers.get(mode)
    L = ledger.get(mode, strat.id)
    syms = set(L["holdings"]) | set(target)
    px = {}
    for s in syms:
        try:
            px[s] = broker.quote(s)["price"]
        except Exception as e:
            log.warning("plan %s: no price for %s: %s", strat.id, s, e)
            return None
    E = ledger.tradable_cash(L) + sum(q * px[s] for s, q in L["holdings"].items())   # cash waiting for a buy signal left out
    settings = settings if settings is not None else db.get_settings()
    frac = {s: fractional_on(mode, s, settings) for s in syms}
    sells = {}
    if sell_override is not None:
        for s, q in sell_override.items():
            q = _down(min(float(q), L["holdings"].get(s, float(q))), _sell_dp(mode, s, q, settings))
            if q > EPS:
                sells[s] = q
    else:
        for s, held in L["holdings"].items():
            if s in target:
                keep = _down(target[s] * E / px[s], FRAC_DP if frac[s] else 0)
                q = _down(held - keep, SELL_DP if frac[s] else 0)
            else:
                q = _down(held, _sell_dp(mode, s, held, settings))     # leaving the symbol: everything, fractions included
            if q > EPS and (q * px[s] >= c_["min_trade_usd"] or s not in target):
                sells[s] = q
    need = {}
    if buys:
        for s, w in target.items():
            v = w * E - L["holdings"].get(s, 0) * px[s]
            if v >= max(c_["min_trade_usd"], MIN_FRACTION_USD if frac[s] else px[s]):
                need[s] = v
    if not sells and not need:
        return None
    sell_v = sum(q * px[s] for s, q in sells.items())
    trade_v = max(sell_v, sum(need.values()))
    lots = max(1, min(c_["lots"], int(trade_v // max(1.0, c_["min_lot_usd"]))))
    rest = {s: v for s, v in (rest or {}).items() if s in need} or None
    if rest:
        lots = 1                                         # one resting order, not lots
    cash_like = set(strat.cash_target()) | {strat.params.get("off_symbol")} - {None}
    exitish = not need or all(s in cash_like for s in need) or reason in ("stop", "withdraw", "move")
    smode = c_["start_mode"] if (not exitish or c_["exit_mode"] == "same") else "asap"
    sess = c_["session"]
    start = mh.start_time(now, smode, c_["start_time"], sess)
    resume = (lambda t: mh.start_time(t, smode, c_["start_time"], sess)) if smode == "time" else None
    times = mh.spread_lots(start, lots, c_["interval_min"], sess, resume)
    with db.tx() as c:
        cur = c.execute("INSERT INTO plans(mode,strategy,reason,status,created_at,start_at,target,note,on_done,lots,interval_min,signal_id,goal,rest) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (mode, strat.id, reason, "active", int(time.time()), _ts(start), json.dumps(target), note,
                         json.dumps(on_done) if on_done else None, lots, c_["interval_min"], signal_id,
                         json.dumps(goal) if goal is not None else None, json.dumps(rest) if rest else None))
        pid = cur.lastrowid
        split = {s: _split(q, lots) for s, q in sells.items()}
        for k, t in enumerate(times):
            for s in sorted(sells):
                if split[s][k] > EPS:
                    _insert_order(c, pid, mode, strat.id, 2 * k, k + 1, lots, s, "SELL", t, sess, plan_qty=split[s][k])
            for s in sorted(need, key=lambda x: -need[x]):
                _insert_order(c, pid, mode, strat.id, 2 * k + 1, k + 1, lots, s, "BUY", t, sess)
    parts = [f"sell {qs(q)} {s}" for s, q in sells.items()] + [f"buy ≈${v:,.0f} {s}" + (f" with a day limit at ${rest[s]['limit']:,.2f}" if rest and s in rest else "")
                                                               for s, v in need.items()]
    db.add_event("info", "orders", f"{strat.name}: plan created ({reason})",
                 f"{', '.join(parts)} · {lots} lot(s) every {c_['interval_min']:g} min from {local(start)}", strategy=strat.id, mode=mode)
    return pid


def rest_of(plan, symbol, side):
    """The fixed day limit of a plan's buy of `symbol` (build_plan rest), or None."""
    if side != "BUY" or not plan or not plan.get("rest"):
        return None
    try:
        r = (json.loads(plan["rest"]) or {}).get(symbol)
    except (TypeError, ValueError):
        return None
    return r if r and r.get("limit") else None


def local(dt) -> str:
    return dt.astimezone(mh.BKK).strftime("%a %d %b %H:%M")


def cancel_plan(plan_id, reason="cancelled", broker=None) -> bool:
    with _LOCK:
        p = db.one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if not p or p["status"] != "active":
            return False
        try:
            broker = broker or brokers.get(p["mode"])
        except Exception:
            broker = None
        for o in db.rows("SELECT * FROM orders WHERE plan_id=? AND status IN ('submitted','unknown')", (plan_id,)):
            try:
                if broker and o["client_order_id"]:
                    broker.cancel(o["client_order_id"])
            except Exception as e:
                log.warning("cancel %s: %s", o["client_order_id"], e)
        now = int(time.time())
        with db.tx() as c:
            c.execute("UPDATE orders SET status='cancelled', error=?, updated_at=? WHERE plan_id=? AND status='scheduled'",
                      (reason, now, plan_id))
            c.execute("UPDATE plans SET status='cancelled', note=COALESCE(note,'') || ?, finished_at=? WHERE id=?",
                      (f" · {reason}", now, plan_id))
            c.execute("UPDATE money SET status='cancelled', note=COALESCE(note,'') || ' · plan cancelled' WHERE plan_id=? AND status='pending'",
                      (plan_id,))
        db.add_event("warn", "orders", f"Plan #{plan_id} cancelled", reason, strategy=p["strategy"], mode=p["mode"])
        return True


def start_now(plan_id) -> bool:
    with _LOCK:
        p = db.one("SELECT * FROM plans WHERE id=? AND status='active'", (plan_id,))
        if not p:
            return False
        rows = db.rows("SELECT id, step FROM orders WHERE plan_id=? AND status='scheduled' ORDER BY step, id", (plan_id,))
        sess = "CORE"
        start = mh.next_open(md.now_utc(), sess)
        rounds = sorted({r["step"] // 2 for r in rows})
        times = mh.spread_lots(start, len(rounds), p["interval_min"] or 10, sess) if rounds else []
        when = dict(zip(rounds, times))
        with db.tx() as c:
            for r in rows:
                c.execute("UPDATE orders SET scheduled_at=?, updated_at=? WHERE id=?", (_ts(when[r["step"] // 2]), int(time.time()), r["id"]))
            c.execute("UPDATE plans SET start_at=? WHERE id=?", (_ts(start), plan_id))
        return True


def respace(plan_id, new_start, interval, session):
    rows = db.rows("SELECT id, step FROM orders WHERE plan_id=? AND status='scheduled' ORDER BY step, scheduled_at, id", (plan_id,))
    if not rows:
        return
    rounds = sorted({r["step"] // 2 for r in rows})
    times = dict(zip(rounds, mh.spread_lots(new_start, len(rounds), interval, session)))
    with db.tx() as c:
        for r in rows:
            c.execute("UPDATE orders SET scheduled_at=MAX(scheduled_at, ?), updated_at=? WHERE id=?",
                      (_ts(times[r["step"] // 2]), int(time.time()), r["id"]))


# ---------------------------------------------------------------- sending
def _pending_sell(mode, symbol, sid=None):
    q = (f"SELECT COALESCE(SUM(COALESCE(qty,0)-COALESCE(applied_qty,0)),0) q FROM orders WHERE mode=? AND symbol=? AND side='SELL' "
         f"AND status IN ({_q(len(WORKING))})")
    args = [mode, symbol, *WORKING]
    if sid:
        q += " AND strategy=?"
        args.append(sid)
    return db.one(q, tuple(args))["q"]


def _pending_buy(mode, sid, symbol=None):
    q = (f"SELECT COALESCE(SUM((COALESCE(qty,0)-COALESCE(applied_qty,0))*COALESCE(limit_price,0)),0) v FROM orders "
         f"WHERE mode=? AND strategy=? AND side='BUY' AND status IN ({_q(len(WORKING))})")
    args = [mode, sid, *WORKING]
    if symbol:
        q += " AND symbol=?"
        args.append(symbol)
    return db.one(q, tuple(args))["v"]


def _limit(q, side, offset):
    if side == "BUY":
        return round((q.get("ask") or q["price"]) * (1 + offset), 2)
    return round((q.get("bid") or q["price"]) * (1 - offset), 2)


STALE_EXTRA = 0.005      # no trade yet in today's session (thin ETF at the open): the last price is yesterday's close
CHASE_STEP = 0.005       # each retry of a lot moves the limit this much further (a limit only caps the price paid)
CHASE_CAP = 0.02         # never more than this beyond the lot's first limit
STALE_CAP = 0.05         # … or this when the quote is old (a thin ETF: no trade for minutes, so its last price may be off)
STALE_QUOTE_S = 300      # a quote whose last trade is older than this, during the session, is old
OWN_FILL_S = 1800        # the bot's own fill of the symbol this recent is a price too


def own_fill(mode, symbol, after: int):
    """(price, time) of the bot's latest fill of `symbol` in this mode since `after`: strategy lots and Go-live test
    trades. The fill is the market's real price at that moment."""
    best = None
    r = db.one("SELECT avg_price p, updated_at t FROM orders WHERE mode=? AND symbol=? AND filled_qty>0 AND avg_price>0 "
               "AND updated_at>=? ORDER BY updated_at DESC LIMIT 1", (mode, symbol, after))
    if r and r["p"]:
        best = (float(r["p"]), int(r["t"]))
    t = db.one("SELECT bought, buy_value, sold, sell_value, updated_at t FROM test_trades WHERE mode=? AND symbol=? "
               "AND bought>0 AND updated_at>=? ORDER BY updated_at DESC LIMIT 1", (mode, symbol, after))
    if t and (best is None or t["t"] > best[1]):
        px = t["sell_value"] / t["sold"] if (t["sold"] or 0) > 0 else t["buy_value"] / t["bought"]
        if px > 0:
            best = (round(float(px), 4), int(t["t"]))
    return best


def fresh_quote(mode, symbol, q: dict, now) -> tuple:
    """(quote, old): the quote, or the bot's own fill when that is newer. A thin ETF's quote (Yahoo's last 1-minute bar,
    or Webull's last trade) can be minutes old while the bot has just traded at another price: 27 Nov, AIBU's quote said
    $46.69 a minute after the bot bought at $45.30, so a sell limit from the quote sat above the market.
    old: the quote's last trade is over STALE_QUOTE_S old during the session, so retries may move further (STALE_CAP)."""
    ts = now.timestamp()
    qt = int(q.get("time") or 0)
    f = own_fill(mode, symbol, int(ts) - OWN_FILL_S) if mode else None
    if f and f[1] > qt:
        return {**q, "price": f[0], "bid": None, "ask": None, "time": f[1], "source": "own fill"}, False
    old = bool(qt) and ts - qt > STALE_QUOTE_S and bool(mh.current_close(now, "CORE"))
    return q, old


def ref_price(q: dict, now) -> tuple:
    """The market price the bot saw when it sent a lot (the "arrival" price): the middle of bid and ask when the quote has
    both, else its last trade. Trading cost by ETF compares each fill with it, so the market's move since the open is
    not counted as a cost. (None, None) when there is no price."""
    try:
        bid, ask = float(q.get("bid") or 0), float(q.get("ask") or 0)
        px = (bid + ask) / 2 if bid > 0 and ask >= bid else float(q.get("price") or 0)
    except (TypeError, ValueError):
        return None, None
    if px <= 0:
        return None, None
    return round(px, 4), int(q.get("time") or now.timestamp())


GAP_WAIT_S = 60          # a lot that meets a blown-out quote waits this long, then looks again …
GAP_WAIT_MAX = 5         # … at most this many times, then goes out as usual


def quote_gap(q: dict):
    """(gap as a fraction of the middle, bid, ask) when the quote has a real bid and ask, else (None, None, None)."""
    try:
        bid, ask = float(q.get("bid") or 0), float(q.get("ask") or 0)
    except (TypeError, ValueError):
        return None, None, None
    if bid <= 0 or ask < bid:
        return None, None, None
    return (ask - bid) / ((ask + bid) / 2), bid, ask


def gap_wait(mode, o, q, cfg, now) -> bool:
    """Blow-out guard (12 Dec 2026): thin ETFs' quotes blow out for a few seconds (LTL 22.41 / 23.87 at 10:00 on 2 Dec, back to
    23.10 / 23.15 three seconds later). When a lot is due and the gap is above the setting, it waits a minute and looks again
    (at most GAP_WAIT_MAX times, then it goes out as usual). Returns True when the lot waits. Busy ETFs never get near it."""
    lim = float(cfg.get("gap_wait") or 0)
    if lim <= 0:
        return False
    gap, bid, ask = quote_gap(q)
    k = f"gapwait:{o['id']}"
    n = int(db.get_state(k) or 0)
    if gap is None or gap <= lim:
        if n:
            db.add_event("info", "orders", f"{o['symbol']} lot {o['lot']}/{o['lots']} sent: quote gap {gap * 100:.1f}% ({bid:,.2f} / {ask:,.2f})"
                         if gap is not None else f"{o['symbol']} lot {o['lot']}/{o['lots']} sent", f"after waiting {n} min for a normal quote",
                         strategy=o["strategy"], mode=mode)
            db.set_state(k, None)
        return False
    if n >= GAP_WAIT_MAX:
        db.add_event("warn", "orders", f"{o['symbol']} lot {o['lot']}/{o['lots']} sent after {n} min: quote gap still {gap * 100:.1f}%",
                     f"{bid:,.2f} / {ask:,.2f}", strategy=o["strategy"], mode=mode)
        db.set_state(k, None)
        return False
    db.set_state(k, n + 1)
    db.run("UPDATE orders SET scheduled_at=? WHERE id=?", (int(now.timestamp()) + GAP_WAIT_S, o["id"]))
    db.add_event("info", "orders", f"{o['symbol']} lot {o['lot']}/{o['lots']} waited 1 min: quote gap {gap * 100:.1f}% ({bid:,.2f} / {ask:,.2f})",
                 f"Wait {n + 1} of {GAP_WAIT_MAX}; the setting is {lim * 100:g}% (Settings → Execution)", strategy=o["strategy"], mode=mode)
    return True


def lot_limit(o, q, side, offset, now):
    """The limit for a lot: through the quote by `offset`; wider when the quote has no trade yet today; on a retry at least
    CHASE_STEP × retries beyond the lot's first limit (capped at CHASE_CAP), so a lot whose price ran away still fills.
    Webull fills a buy limit at the best ask at or below it, so a higher limit does not mean a worse price by itself."""
    q, old = fresh_quote(o.get("mode"), o["symbol"], q, now)
    cap = STALE_CAP if old else CHASE_CAP
    base = _limit(q, side, offset)
    sign = 1 if side == "BUY" else -1
    b = mh.session_bounds(now.astimezone(mh.NY).date(), o.get("session") or "CORE")
    t = q.get("time") or 0
    fill = q.get("source") == "own fill"       # a fill was at the ask or the bid, not through the spread: room as for an old quote
    if (fill or (b and t and t < b[0].timestamp())) and not q.get("ask" if side == "BUY" else "bid"):
        base = round(base * (1 + sign * STALE_EXTRA), 2)
    if (o.get("retry") or 0) > 0:
        first = db.one("SELECT limit_price FROM orders WHERE plan_id=? AND lot=? AND symbol=? AND side=? AND retry=0 AND limit_price>0",
                       (o["plan_id"], o["lot"], o["symbol"], side))
        if first and first["limit_price"]:
            f0 = float(first["limit_price"])
            want = f0 * (1 + sign * min(CHASE_STEP * o["retry"], cap))
            base = max(base, round(want, 2)) if side == "BUY" else min(base, round(want, 2))
    return base


def _claim(oid, cid):
    with db.tx() as c:
        n = c.execute("UPDATE orders SET status='sending', client_order_id=?, submitted_at=?, updated_at=? WHERE id=? AND status='scheduled'",
                      (cid, int(time.time()), int(time.time()), oid)).rowcount
    return n == 1


def _release(oid):
    db.run("UPDATE orders SET status='scheduled', client_order_id=NULL, submitted_at=NULL WHERE id=? AND status='sending'", (oid,))


FEE_RESERVE = 0.0011            # Webull TH: 0.10% + 7% VAT per trade


def _buy_qty(mode, strat, plan, o, limit, broker, cash_buffer):
    """Size a buy lot: free cash shared across the plan's buy symbols by what each still needs, spread over the lots left."""
    L = ledger.get(mode, strat.id)
    target = json.loads(plan["target"] or "{}")
    buys = [r["symbol"] for r in db.rows("SELECT DISTINCT symbol FROM orders WHERE plan_id=? AND side='BUY'", (plan["id"],))]
    px = {}
    for s in set(L["holdings"]) | set(buys):
        px[s] = limit if s == o["symbol"] else broker.quote(s)["price"]
    cash = ledger.tradable_cash(L)
    E = cash + sum(q * px[s] for s, q in L["holdings"].items())
    need = {}
    for s in buys:
        need[s] = max(0.0, target.get(s, 0) * E - L["holdings"].get(s, 0) * px[s] - _pending_buy(mode, strat.id, s))
    cash_keep = max(0.0, (1 - sum(target.values())) * E) if target else 0.0
    free = max(0.0, cash - _pending_buy(mode, strat.id) - cash_keep * 0.5)
    tot = sum(need.values())
    if tot <= 0 or free <= 0:
        return 0
    alloc = min(need[o["symbol"]], free * need[o["symbol"]] / tot)
    left = db.one("SELECT COUNT(*) n FROM orders WHERE plan_id=? AND symbol=? AND side='BUY' AND status IN ('scheduled','sending')",
                  (plan["id"], o["symbol"]))["n"]
    value = alloc / max(1, left)
    if limit <= 0:
        return 0
    q = int(math.floor(value / limit + 1e-9))
    if left <= 1 and fractional_on(mode, o["symbol"]):
        # last lot with fractions: whole shares plus the leftover fraction, keeping Webull's fee inside the free cash
        qf = _down(min(value, free / (1 + FEE_RESERVE)) / limit, FRAC_DP)
        return max(q, qf) if qf * limit * (1 + FEE_RESERVE) <= free + 1e-6 else q
    # last lot: whole shares leave up to one share of cash unbought (a $380 ETF on $10,000 = 3.8%). Round to the nearest
    # share when the extra one still fits in the free cash with Webull's fee (0.107%) on top.
    if left <= 1 and value - q * limit > 0.5 * limit and (q + 1) * limit * (1 + FEE_RESERVE) <= free:
        q += 1
    return q


def _inflight_buys(mode) -> float:
    """Value of buy orders sent to Webull whose fills the bot has not booked yet. Webull takes the cash for a fill at once,
    the bot books it when it next reads the order (seconds to a minute later): until then the account's cash is lower
    than the bot's books by this much, which is not money that left the account."""
    r = db.one(f"SELECT COALESCE(SUM(MAX(0, COALESCE(qty,0) - COALESCE(applied_qty,0)) * COALESCE(limit_price,0)), 0) v "
               f"FROM orders WHERE mode=? AND side='BUY' AND status IN ({_q(len(WORKING))})", (mode, *WORKING))
    return float(r["v"] or 0)


def _buys_sent_since(mode, read_at) -> float:
    """Value of buys sent to Webull at or after an account read and not booked as filled yet: Webull's buying power
    from that read does not count them (a fill clears the cached read, so filled buys are in a newer one)."""
    if not read_at:
        return 0.0
    r = db.one(f"SELECT COALESCE(SUM(MAX(0, COALESCE(qty,0) - COALESCE(applied_qty,0)) * COALESCE(limit_price,0)), 0) v "
               f"FROM orders WHERE mode=? AND side='BUY' AND status IN ({_q(len(WORKING))}) AND submitted_at>=?",
               (mode, *WORKING, int(read_at)))
    return float(r["v"] or 0)


def bp_wait(mode):
    """Buys waiting for Webull's buying power ({at, bp, cash, sids, ...}) or None."""
    return db.get_state(f"bpwait:{mode}") or None


class Guard:
    """Hard limit for buys, checked against Webull's own numbers right before each order:
      1. the bot's cash in its books (strategies + bot unassigned) must not be more than the account's cash — less the buy
         orders already sent whose fills the bot has not booked yet (Webull took that cash a moment ago);
      2. after the order, account cash must stay at or above the protected floor (Money page);
      3. the order must fit in Webull's buying power. When the buying power is below the account's cash (Webull does not let
         all of it be used yet, e.g. a sale that has not settled), it is shared between the strategies that are buying by
         their cash, so the first lot due does not take it all.
    Any money that is not the bot's therefore stays untouched even if the books were wrong. After a refusal `kind` says why:
    'account', 'books', 'floor' or 'bp' (buying power)."""

    def __init__(self, mode, acct, settings):
        self.mode, self.ok = mode, acct is not None and acct.get("cash") is not None
        self.cash = float(acct["cash"]) if self.ok else None
        bp = (acct or {}).get("buying_power")
        self.bp = float(bp) if bp is not None else None
        if self.bp is not None:                            # Webull's figure was read up to 15 s ago (brokers.ACCOUNT_CACHE_S):
            self.bp -= _buys_sent_since(mode, (acct or {}).get("_read_at"))   # buys sent since then are not in it yet
        try:
            self.floor = max(0.0, float(settings.get(f"protect_floor_{mode}") or 0))
        except ValueError:
            self.floor = 0.0
        self.bot_cash = ledger.bot_cash(mode) if self.ok else None
        self.inflight = _inflight_buys(mode) if self.ok else 0.0
        self.kind, self.fair, self.given = None, None, {}

    def bp_limited(self) -> bool:
        return self.ok and self.bp is not None and self.bp < self.cash - self.floor - 1.0

    def share_fairly(self, mode):
        """Buying power below the cash: each strategy with buys waiting may use bp × its cash ÷ their cash together."""
        if not self.bp_limited():
            return
        cash = {}
        for r in db.rows("SELECT DISTINCT o.strategy FROM orders o JOIN plans p ON p.id=o.plan_id WHERE o.mode=? AND o.side='BUY' "
                         "AND o.status='scheduled' AND p.status='active'", (mode,)):
            c = ledger.tradable_cash(ledger.get(mode, r["strategy"]))
            if c > 1:
                cash[r["strategy"]] = c
        tot = sum(cash.values())
        if len(cash) > 1 and tot > self.bp:
            self.fair = {k: max(0.0, self.bp) * v / tot for k, v in cash.items()}

    def allow(self, value, sid=None):
        """(allowed_value, reason). allowed_value may be smaller than asked; 0 = block."""
        self.kind = None
        if not self.ok:
            self.kind = "account"
            return 0.0, "cannot read the account cash"
        if self.bot_cash - self.inflight > self.cash + 1.0:
            self.kind = "books"
            return 0.0, (f"the bot's books show ${self.bot_cash:,.2f} cash but the account has ${self.cash:,.2f} "
                         "(money left the account?)")
        room = self.cash - self.floor
        bp_lim = self.bp_limited()
        if bp_lim:
            room = self.bp
            if self.fair is not None and sid in self.fair:
                room = min(room, max(0.0, self.fair[sid] - self.given.get(sid, 0.0)))
        if room <= 0:
            self.kind = "bp" if bp_lim else "floor"
            return 0.0, (f"Webull's buying power is ${max(self.bp, 0):,.2f} while the account holds ${self.cash:,.2f} cash" if bp_lim
                         else f"account cash ${self.cash:,.2f} is at the protected floor ${self.floor:,.2f}")
        if value <= room:
            return value, None
        self.kind = "bp" if bp_lim else "floor"
        return room, (f"only ${room:,.2f} of Webull's buying power is free for it (account cash ${self.cash:,.2f})" if bp_lim
                      else f"only ${room:,.2f} above the protected floor / buying power")

    def spent(self, value, sid=None):
        if self.ok:
            self.cash -= value
            self.bot_cash -= value
            if self.bp is not None:
                self.bp -= value
            if sid:
                self.given[sid] = self.given.get(sid, 0.0) + value


def _blocked(mode, o, strat, why, kind=None):
    if kind == "bp":
        _wait_for_bp(mode, o, strat, why)
        return
    db.run("UPDATE orders SET status='skipped', qty=0, error=?, updated_at=? WHERE id=?",
           (f"blocked by the money guard: {why}"[:300], int(time.time()), o["id"]))
    db.add_event("error", "orders", f"Buy blocked: {o['symbol']} for {strat.name}", why, strategy=strat.id, mode=mode)
    db.set_state(f"guard_block:{mode}", {"at": int(time.time()), "why": why})
    last = db.get_state(f"guard_alert:{mode}", 0)
    if time.time() - last > 3600:
        notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · BUY BLOCKED by the money guard: {why}. "
                    "No money outside the bot's allocation was used. Check the Money page.", critical=True)
        db.set_state(f"guard_alert:{mode}", int(time.time()))


def _wait_for_bp(mode, o, strat, why):
    """Webull's buying power is below the account's cash: the lot is skipped (no order), the strategy waits, and one event
    and one LINE message say so for the whole wait — not one per lot. process() reads the buying power every few minutes
    and resumes the buys when it is back (_bp_watch)."""
    db.run("UPDATE orders SET status='skipped', qty=0, error=?, updated_at=? WHERE id=?",
           (f"waiting for Webull buying power: {why}"[:300], int(time.time()), o["id"]))
    w = bp_wait(mode)
    if w:
        if strat.id not in w["sids"]:
            w["sids"].append(strat.id)
        w["blocked"] = w.get("blocked", 0) + 1
        db.set_state(f"bpwait:{mode}", w)
        return
    acct = (db.get_state(f"bpacct:{mode}") or {})
    w = {"at": int(time.time()), "bp": acct.get("bp"), "cash": acct.get("cash"), "sids": [strat.id], "blocked": 1, "why": why}
    db.set_state(f"bpwait:{mode}", w)
    txt = (f"Webull lets the bot use only ${max(0, acct.get('bp') or 0):,.2f} of the account's ${acct.get('cash') or 0:,.2f} cash "
           "right now (buying power), so buys wait. The bot checks every few minutes and buys as soon as Webull frees the money. "
           "Most often this is money from a sale that has not settled yet; the Webull app shows it. Nothing is sold or lost.")
    db.add_event("warn", "orders", "Buys wait for Webull buying power", txt, strategy=strat.id, mode=mode)
    notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · {txt}", critical=False)


def _bp_watch(mode, broker, acct=None):
    """While buys wait for buying power: read it every BP_CHECK_S; resume when it is BP_RESUME_USD higher than when the
    wait started, or no longer below the cash."""
    w = bp_wait(mode)
    if not w:
        return
    if acct is None:
        if time.time() - (db.get_state(f"bpchk:{mode}") or 0) < BP_CHECK_S:
            return
        db.set_state(f"bpchk:{mode}", int(time.time()))
        try:
            acct = broker.account()
        except brokers.BrokerError as e:
            log.warning("buying power check %s: %s", mode, e)
            return
    _note_acct(mode, acct)
    bp, cash = acct.get("buying_power"), acct.get("cash")
    try:
        floor = max(0.0, float(db.get_setting(f"protect_floor_{mode}") or 0))
    except ValueError:
        floor = 0.0
    if bp is not None and cash is not None and float(bp) < float(w.get("bp") or 0) + BP_RESUME_USD and float(bp) < float(cash) - floor - 1:
        return
    db.set_state(f"bpwait:{mode}", None)
    for sid in w.get("sids") or []:
        db.set_state(f"noplan:{mode}:{sid}", None)           # top-ups are planned again on the next round
    names = ", ".join((S.row(x) or {}).get("name", x) for x in (w.get("sids") or []))
    txt = (f"Webull's buying power is back (${float(bp or 0):,.2f}), so the waiting buys go ahead now" + (f": {names}." if names else "."))
    db.add_event("info", "orders", "Buys resume: buying power is back", txt, mode=mode)
    notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · {txt}", critical=False)


def _note_acct(mode, acct):
    if acct and acct.get("cash") is not None:
        db.set_state(f"bpacct:{mode}", {"at": int(time.time()), "cash": float(acct["cash"]),
                                        "bp": float(acct["buying_power"]) if acct.get("buying_power") is not None else None})


def _marketable(q, side, limit) -> float:
    """Webull fills an order for less than one share only at a marketable price: a buy at or above the ask, a sell at or
    below the bid. A limit through the market still fills at the best price there."""
    if side == "BUY":
        return max(limit, round((q.get("ask") or q["price"]) * (1 + MARKETABLE_EXTRA), 2))
    return min(limit, round((q.get("bid") or q["price"]) * (1 - MARKETABLE_EXTRA), 2))


def _needs_marketable(e) -> bool:
    t = f"{getattr(e, 'code', '') or ''} {e}".upper()
    return "QUANTITY_TOO_SMALL" in t or "MARKETABLE PRICE" in t


def _bp_refusal(e) -> bool:
    t = f"{getattr(e, 'code', '') or ''} {e}".upper()
    return "BUYING_POWER" in t or "INSUFFICIENT BUYING POWER" in t


def _bp_refused(mode, o, qty, limit, e, strat, plan, broker, now, settings, dp):
    """Webull refused a buy for buying power (OPENAPI_ORDER_BUYING_POWER_NOT_ENOUGH). That is about money, not about
    fractional shares (bot 1.0 switched the ETF to whole shares for good: repair_bp_refusals). Read Webull's buying power
    again and send the lot once more sized to fit it (BP_FIT of it) a minute later; when not even a small lot fits, the
    strategy's buys wait for buying power (_wait_for_bp) like a money-guard stop."""
    if hasattr(broker, "invalidate_account"):
        broker.invalidate_account()
    bp = None
    try:
        acct = broker.account()
        _note_acct(mode, acct)
        bp = acct.get("buying_power")
        bp = float(bp) - _buys_sent_since(mode, acct.get("_read_at")) if bp is not None else None
    except brokers.BrokerError as x:
        log.warning("buying power after a refusal %s: %s", mode, x)
    # the retry's limit may be up to CHASE_CAP higher (lot_limit): size it so it still fits at that price
    fit = _down(min(qty, max(0.0, bp) * BP_FIT / (limit * (1 + CHASE_CAP))), dp) if bp is not None and limit > 0 else 0
    if plan["status"] == "active" and fit < qty - EPS and not _too_small("BUY", fit, limit):
        db.add_event("warn", "orders", f"Buy resized for Webull buying power: {o['symbol']}",
                     f"{strat.name}: Webull refused {qs(qty)} {o['symbol']} (${qty * limit:,.2f}) for buying power; it frees "
                     f"${bp:,.2f}, so the lot is sent again as {qs(fit)} shares in a minute.", strategy=strat.id, mode=mode)
        _retry(o, fit, now, f"refused for buying power: {e}", int(_f(settings.get("exec_retries"), 3)))
        return
    why = (f"Webull refused {qs(qty)} {o['symbol']} (${qty * limit:,.2f}) for buying power"
           + (f"; it frees ${max(0.0, bp):,.2f}" if bp is not None else ""))
    _wait_for_bp(mode, o, strat, why)


def repair_bp_refusals():
    """Bot 1.0 took Webull's "Insufficient Buying Power" on a fractional lot as "no fractions for this ETF" and switched it
    to whole shares for good (Live: USD on 6 Nov, QLD on 23 Nov 2026). Fractions were never the problem: undo it."""
    for m in brokers.MODES:
        b = fraction_refused(m)
        bad = [k for k, v in b.items() if "BUYING_POWER" in f"{v.get('code') or ''} {v.get('msg') or ''}".upper()
               or "INSUFFICIENT BUYING POWER" in (v.get("msg") or "").upper()]
        if not bad:
            continue
        for k in bad:
            b.pop(k, None)
        db.set_state(f"frac_refused:{m}", b)
        db.add_event("info", "orders", f"Fractional shares back on: {', '.join(bad)}",
                     "Webull had refused a buy for buying power, and the bot took it as \"no fractional shares for this ETF\". "
                     "Fractions were never the problem, so they are on again; a buying-power refusal now resizes the lot to "
                     "what Webull frees, or the buys wait for buying power.", mode=m)


def repair_marketable_refusals():
    """Bot 1.0 took Webull's "a fractional order below 1 share must be at a marketable price" as "no fractions for this ETF"
    and switched it to whole shares for good. That refusal was about the price (now always marketable): undo it."""
    for m in brokers.MODES:
        b = fraction_refused(m)
        bad = [k for k, v in b.items() if "QUANTITY_TOO_SMALL" in f"{v.get('code') or ''} {v.get('msg') or ''}".upper()
               or "MARKETABLE PRICE" in (v.get("msg") or "").upper()]
        if not bad:
            continue
        for k in bad:
            b.pop(k, None)
        db.set_state(f"frac_refused:{m}", b)
        db.add_event("info", "orders", f"Fractional shares back on: {', '.join(bad)}",
                     "Webull had refused a sell of less than one share because its limit was not at the market price. Such orders "
                     "are now always priced at the market, so fractions stay on for this ETF.", mode=m)


# ---------------------------------------------------------------- settling opposite orders inside the bot
# Two strategies share one Webull account. On a day one of them sells a symbol another one buys (2x Semis regime
# buys USD while USD Trend + IBS-dip sells USD), sending both to Webull would pay the fee and the spread twice
# for no change in the account. Instead the bot moves the shares between the two strategies' books at one price
# (the middle of bid/ask, else the last price) with no fee, and only the rest goes to Webull as usual.
# The account's shares and cash do not change, so the strategies' books still add up to Webull's numbers.
CROSS_NOTE = "settled inside the bot"


def cross_on(settings) -> bool:
    return str((settings or {}).get("exec_cross", "1")) != "0"


def _xprice(q) -> float:
    b, a = q.get("bid"), q.get("ask")
    if b and a and 0 < b <= a and (a - b) / a < 0.01:
        return round((a + b) / 2, 4)
    return float(q["price"])


def _sell_left(mode, plan_id, sid, sym):
    """Shares a plan still has to sell of sym (its waiting sell lots), within what the strategy holds."""
    rows = db.rows("SELECT * FROM orders WHERE plan_id=? AND symbol=? AND side='SELL' AND status='scheduled' "
                   "ORDER BY scheduled_at DESC, id DESC", (plan_id, sym))
    want = sum((r["qty"] if r["qty"] else (r["plan_qty"] or 0)) for r in rows)
    held = ledger.get(mode, sid)["holdings"].get(sym, 0.0)
    return max(0.0, min(want, held - _pending_sell(mode, sym, sid))), rows


def _buy_left(mode, sid, plan, sym, px, broker):
    """(shares the plan still wants of sym, shares its free cash pays for) at price px."""
    L = ledger.get(mode, sid)
    target = json.loads(plan["target"] or "{}")
    prices = {s: (px if s == sym else broker.quote(s)["price"]) for s in L["holdings"]}
    cash = ledger.tradable_cash(L)
    E = cash + sum(q * prices[s] for s, q in L["holdings"].items())
    need = max(0.0, target.get(sym, 0) * E - L["holdings"].get(sym, 0) * px - _pending_buy(mode, sid, sym))
    cash_keep = max(0.0, (1 - sum(target.values())) * E) if target else 0.0
    free = max(0.0, cash - _pending_buy(mode, sid) - cash_keep * 0.5)
    return need / px, min(need, free) / px


def cross(mode, now, broker, settings=None) -> list:
    """Settle waiting sells against waiting buys of the same symbol from other strategies (see above).
    Runs before send_due: once either side's lot is due, during the regular session."""
    settings = settings if settings is not None else db.get_settings()
    if not cross_on(settings) or settings.get("trading_paused") == "1":
        return []
    close = mh.current_close(now, "CORE")
    if close is None or (close - now) < timedelta(minutes=3):
        return []
    from . import hk
    rows = db.rows("SELECT o.* FROM orders o JOIN plans p ON p.id=o.plan_id WHERE o.mode=? AND o.status='scheduled' "
                   "AND p.status='active' AND o.scheduled_at<=? ORDER BY o.scheduled_at, o.id", (mode, _ts(close)))
    book = {}
    for r in rows:
        if hk.is_hk(r["symbol"]) or r["symbol"] in blocked_symbols(mode):
            continue
        book.setdefault(r["symbol"], {"SELL": {}, "BUY": {}})[r["side"]].setdefault((r["strategy"], r["plan_id"]), []).append(r)
    done = []
    for sym, d in book.items():
        for (ssid, spid), srows in d["SELL"].items():
            for (bsid, bpid), brows in d["BUY"].items():
                if ssid == bsid or min(r["scheduled_at"] for r in srows + brows) > _ts(now):
                    continue                               # same strategy, or neither side is due yet
                try:
                    x = _cross_pair(mode, now, broker, settings, sym, ssid, spid, bsid, bpid)
                except Exception as e:
                    log.warning("cross %s %s→%s: %s", sym, ssid, bsid, e)
                    x = None
                if x:
                    done.append(x)
    return done


def _cross_pair(mode, now, broker, settings, sym, ssid, spid, bsid, bpid):
    splan, bplan = db.one("SELECT * FROM plans WHERE id=?", (spid,)), db.one("SELECT * FROM plans WHERE id=?", (bpid,))
    sst, bst = S.get(ssid), S.get(bsid)
    if not splan or not bplan or splan["status"] != "active" or bplan["status"] != "active" or sst is None or bst is None:
        return None
    px = _xprice(broker.quote(sym))
    if not px or px <= 0:
        return None
    sell_q, srows = _sell_left(mode, spid, ssid, sym)
    _, buy_q = _buy_left(mode, bsid, bplan, sym, px, broker)
    frac = fractional_on(mode, sym, settings)
    qty = _down(min(sell_q, buy_q), SELL_DP if frac else 0)
    if qty <= EPS or qty * px < MIN_FRACTION_USD:
        return None
    val = round(qty * px, 6)
    brow = db.one("SELECT * FROM orders WHERE plan_id=? AND symbol=? AND side='BUY' AND status='scheduled' ORDER BY scheduled_at, id LIMIT 1",
                  (bpid, sym))
    if not brow or not srows:
        return None
    srow = srows[-1]                                          # the earliest waiting sell lot
    t = int(time.time())
    tag = secrets.token_hex(3)
    cuts, left, planned = [], qty, 0.0                       # the last waiting sell lots give up their shares first
    for r in srows:
        if left <= EPS:
            break
        rq = r["qty"] if r["qty"] else (r["plan_qty"] or 0)
        cut = min(left, rq)
        left = round(left - cut, 6)
        cuts.append((r, round(rq - cut, 6)))
        if r["retry"] == 0:
            planned += cut                                    # a retry's shares are already in its first lot's plan
    with db.tx() as c:
        for side, pid, sid, other, r, pq in (("SELL", spid, ssid, bsid, srow, round(planned, 6)), ("BUY", bpid, bsid, ssid, brow, None)):
            c.execute("INSERT INTO orders(plan_id,mode,strategy,step,lot,lots,symbol,side,qty,plan_qty,limit_price,session,scheduled_at,"
                      "status,client_order_id,broker_order_id,filled_qty,avg_price,applied_qty,applied_value,fee,error,updated_at,"
                      "retry,cross_with) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (pid, mode, sid, r["step"], r["lot"], r["lots"], sym, side, qty, pq, px, r["session"], _ts(now), "filled",
                       f"int{mode[0]}{pid}{side[0]}{tag}", "internal", qty, px, qty, val, 0.0, None, t, 0, other))
            ledger.book_fill_c(c, mode, sid, sym, side, qty, val)
        for r, new in cuts:
            keep_plan = r["plan_qty"] if r["retry"] else (new if new > EPS else 0)
            if new <= EPS:
                c.execute("UPDATE orders SET status='skipped', qty=0, plan_qty=?, error=?, updated_at=? WHERE id=?",
                          (keep_plan, f"{CROSS_NOTE} with {bst.name}", t, r["id"]))
            else:
                c.execute("UPDATE orders SET plan_qty=?, qty=?, updated_at=? WHERE id=?",
                          (keep_plan, new if r["qty"] else None, t, r["id"]))
    need, _ = _buy_left(mode, bsid, bplan, sym, px, broker)
    if need * px < max(_f(settings.get("exec_min_trade_usd"), 100), MIN_FRACTION_USD if frac else px):
        db.run("UPDATE orders SET status='skipped', qty=0, error=?, updated_at=? WHERE plan_id=? AND symbol=? AND side='BUY' "
               "AND status='scheduled'", (f"{CROSS_NOTE} with {sst.name}", t, bpid, sym))
    saved = val * 2 * (FEE_RESERVE + _f(settings.get("exec_limit_offset_pct"), 0.10) / 100)
    msg = (f"{qs(qty)} {sym} @ ${px:,.2f} (${val:,.2f}) moved from {sst.name} to {bst.name} without a Webull order: one sold what "
           f"the other bought. No fee; about ${saved:,.2f} of fees and spread saved. Webull's account does not change.")
    for sid in (ssid, bsid):
        db.add_event("info", "orders", f"Settled inside the bot: {qs(qty)} {sym}", msg, strategy=sid, mode=mode)
    notify.send("lot_filled", f"{brokers.MODE_LABEL[mode]} · {msg}", strategy=bsid)
    log.info("cross %s: %s %s %s→%s @ %s", mode, qty, sym, ssid, bsid, px)
    return {"symbol": sym, "qty": qty, "price": px, "from": ssid, "to": bsid, "value": val}


def send_due(mode, now, broker, settings, positions=None, acct=None):
    if settings.get("trading_paused") == "1":
        return []
    guard = Guard(mode, acct, settings) if acct is not None or mode != "paper" else None
    if acct is not None:
        _note_acct(mode, acct)
    if guard is not None:
        guard.share_fairly(mode)
    due = db.rows("SELECT * FROM orders WHERE mode=? AND status='scheduled' AND scheduled_at<=? ORDER BY scheduled_at, step, id",
                  (mode, _ts(now)))
    sent = []
    for o in due:
        o = db.one("SELECT * FROM orders WHERE id=?", (o["id"],))
        if o["status"] != "scheduled":
            continue
        plan = db.one("SELECT * FROM plans WHERE id=?", (o["plan_id"],))
        if not plan or plan["status"] != "active":
            continue
        if db.one(f"SELECT COUNT(*) n FROM orders WHERE plan_id=? AND step<? AND status IN ({_q(len(OPEN))})",
                  (o["plan_id"], o["step"], *OPEN))["n"]:
            continue                               # this round's sells (or the previous round) first
        strat = S.get(o["strategy"])
        if strat is None:
            continue
        c_ = exec_cfg(strat, settings)
        sess = o["session"] or c_["session"]
        close = mh.current_close(now, sess)
        if close is None or (close - now) < timedelta(minutes=3):
            respace(o["plan_id"], mh.next_open(now + timedelta(minutes=5), sess), plan["interval_min"] or c_["interval_min"], sess)
            continue
        cid = f"tsb{mode[0]}{o['plan_id']}x{o['id']}r{o['retry']}{secrets.token_hex(2)}"[:32]
        if not _claim(o["id"], cid):
            continue
        try:
            q = broker.quote(o["symbol"])
            off = max(c_["offset"], c_["sell_offset"]) if o["side"] == "SELL" else c_["offset"]
            limit = lot_limit(o, q, o["side"], off, now)
            ref_px, ref_t = ref_price(q, now)
            ref_kind = "mid" if quote_gap(q)[0] is not None else "last"
            rl = rest_of(plan, o["symbol"], o["side"])
            if rl:
                if now.timestamp() >= float(rl.get("until") or 0):
                    db.run("UPDATE orders SET status='skipped', qty=0, error=?, updated_at=? WHERE id=?",
                           ("its day (day limit) is over", int(time.time()), o["id"]))
                    continue
                limit = round(float(rl["limit"]), 2)            # a day limit: this price, not the market's
            elif gap_wait(mode, o, q, c_, now):
                _release(o["id"])
                continue
        except Exception as e:
            _release(o["id"])
            log.warning("no price for %s: %s (next minute)", o["symbol"], e)
            continue
        L = ledger.get(mode, o["strategy"])
        if o["side"] == "SELL":
            dp = _sell_dp(mode, o["symbol"], o["qty"] if o["qty"] else o["plan_qty"], settings)
        else:
            dp = FRAC_DP if fractional_on(mode, o["symbol"], settings) else 0
        if o["side"] == "SELL":
            held = L["holdings"].get(o["symbol"], 0.0)
            avail = max(0.0, held - _pending_sell(mode, o["symbol"], o["strategy"]))
            if positions is not None:
                real = ((positions.get(o["symbol"]) or {}).get("qty") or 0.0) - _pending_sell(mode, o["symbol"])
                avail = min(avail, max(0.0, real))
            want = o["qty"] if o["qty"] else o["plan_qty"]
            last_lot = not db.one("SELECT COUNT(*) n FROM orders WHERE plan_id=? AND symbol=? AND side='SELL' AND status='scheduled' AND id<>?",
                                  (o["plan_id"], o["symbol"], o["id"]))["n"]
            qty = _down(avail, dp) if (last_lot and plan["reason"] in ("stop",)) else min(_down(avail, dp), _down(want or 0, dp))
        else:
            try:
                qty = _buy_qty(mode, strat, plan, o, limit, broker, c_)
            except Exception as e:
                _release(o["id"])
                log.warning("sizing %s: %s", o["symbol"], e)
                continue
            if o["qty"]:
                qty = min(qty, _down(o["qty"], dp))
        if c_["max_order_usd"] > 0 and qty * limit > c_["max_order_usd"]:
            qty = _down(c_["max_order_usd"] / limit, dp)
        if o["side"] == "BUY" and guard is not None and not _too_small(o["side"], qty, limit):
            allowed, why = guard.allow(qty * limit, strat.id)
            if allowed < qty * limit:
                q2 = _down(allowed / limit, dp)
                if _too_small("BUY", q2, limit):
                    _blocked(mode, o, strat, why or "no room", guard.kind)
                    continue
                db.add_event("warn", "orders", f"Buy reduced by the money guard: {o['symbol']}", f"{qs(qty)} → {qs(q2)} shares · {why}",
                             strategy=strat.id, mode=mode)
                qty = q2
        if _too_small(o["side"], qty, limit):
            db.run("UPDATE orders SET status='skipped', qty=0, limit_price=?, error=?, updated_at=? WHERE id=?",
                   (limit, "nothing to trade (less than 1 share)" if dp == 0 or qty <= EPS else
                    f"nothing to trade (less than ${MIN_FRACTION_USD:g} as a fraction)", int(time.time()), o["id"]))
            continue
        if is_fraction(qty) and qty < 1:
            limit = _marketable(q, o["side"], limit)           # Webull: under one share only at a marketable price
        db.run("UPDATE orders SET qty=?, limit_price=?, ref_price=?, ref_time=?, ref_kind=?, updated_at=? WHERE id=?",
               (qty, limit, ref_px, ref_t, ref_kind, int(time.time()), o["id"]))
        if o["lot"] == 1 and o["step"] in (0, 1) and o["retry"] == 0:
            first = db.one("SELECT COUNT(*) n FROM orders WHERE plan_id=? AND status NOT IN ('scheduled','skipped')", (o["plan_id"],))["n"]
            if first <= 1:
                notify.send("plan_start", f"{brokers.MODE_LABEL[mode]} · {strat.name}: plan started — {plan['lots']} lot(s) every "
                            f"{plan['interval_min']:g} min", strategy=strat.id)
        if o["side"] == "BUY" and guard is not None:
            guard.spent(qty * limit, strat.id)
        try:
            res = broker.place(o["symbol"], o["side"], qty, limit, sess, cid)
            new, err = "submitted", None
            db.run("UPDATE orders SET broker_order_id=? WHERE id=?", (str((res or {}).get("order_id") or ""), o["id"]))
        except brokers.BrokerRejected as e:            # refused for sure: nothing was placed
            if o["side"] == "BUY" and guard is not None:
                guard.spent(-qty * limit, strat.id)
            db.run("UPDATE orders SET status='failed', error=?, updated_at=? WHERE id=? AND status='sending'",
                   (f"refused: {e}"[:300], int(time.time()), o["id"]))
            sent.append(o["id"])
            if _needs_marketable(e):                   # a price matter, not "no fractions": send again at the market price
                if plan["status"] == "active":
                    _retry(o, qty, now, f"refused: {e}", int(_f(settings.get("exec_retries"), 3)))
                continue
            if o["side"] == "BUY" and _bp_refusal(e):      # a money matter, not "no fractions": resize to fit, or wait
                _bp_refused(mode, o, qty, limit, e, strat, plan, broker, now, settings, dp)
                continue
            if is_fraction(qty) and o["symbol"] not in fraction_refused(mode):
                refuse_fraction(mode, o["symbol"], e, strat)          # whole shares from now on for this ETF
                whole = int(math.floor(qty + 1e-9))
                if whole >= 1 and plan["status"] == "active":
                    _retry(o, whole, now, f"fractional order refused: {e}", int(_f(settings.get("exec_retries"), 3)) + 1)
                continue
            if e.permanent:
                block_symbol(mode, o["symbol"], e.code, str(e), strat)
                cancel_plan(o["plan_id"], f"Webull refuses {o['symbol']}: {e.code}", broker)
            elif plan["status"] == "active":
                _retry(o, qty, now, f"refused: {e}", int(_f(settings.get("exec_retries"), 3)))
            continue
        except brokers.BrokerError as e:
            new, err = "unknown", str(e)[:300]
        db.run("UPDATE orders SET status=?, error=?, updated_at=? WHERE id=? AND status='sending'", (new, err, int(time.time()), o["id"]))
        sent.append(o["id"])
        poll(mode, now, broker, only_id=o["id"])
        if o["side"] == "SELL" and guard is not None and guard.ok:     # cash from a sale is the strategy's again
            got = db.one("SELECT COALESCE(applied_value,0) v FROM orders WHERE id=?", (o["id"],))["v"]
            guard.cash += got
            guard.bot_cash += got
    return sent


def _too_small(side, qty, limit) -> bool:
    """Nothing to send: no shares, or a buy of less than one share worth under MIN_FRACTION_USD."""
    if qty is None or qty <= EPS:
        return True
    return side == "BUY" and qty < 1 and qty * (limit or 0) < MIN_FRACTION_USD


def _worth_retry(mode, o, left) -> bool:
    if left >= 1 - 1e-9:
        return True
    if left <= EPS or o["symbol"] in fraction_refused(mode):
        return False
    if o["side"] == "SELL":
        return True                                   # the rest of a fractional sell
    return fractional_on(mode, o["symbol"]) and left * (o["limit_price"] or 0) >= MIN_FRACTION_USD


def _retry(o, qty_left, now, why, retries):
    strat_name = (S.row(o["strategy"]) or {}).get("name", o["strategy"])
    if o["retry"] + 1 > retries:
        notify.send("lot_failed", f"{brokers.MODE_LABEL[o['mode']]} · {strat_name}: {o['side']} {qs(qty_left)} {o['symbol']} failed "
                    f"{retries + 1} times ({why}). Please check Webull.", strategy=o["strategy"], critical=True)
        db.add_event("error", "orders", f"Lot failed: {o['side']} {qs(qty_left)} {o['symbol']}", why, strategy=o["strategy"], mode=o["mode"])
        return
    when = mh.next_open(now + timedelta(minutes=1), o["session"] or "CORE")
    with db.tx() as c:
        # one replacement per lot: skip when this order was already retried, or another order for the same lot is still open
        # (an old order whose status is read late — e.g. after a restart — must not add a second copy of the lot)
        dup = c.execute(f"SELECT COUNT(*) n FROM orders WHERE plan_id=? AND step=? AND symbol=? AND side=? AND id<>? "
                        f"AND (retry>? OR status IN ({_q(len(OPEN))}))",
                        (o["plan_id"], o["step"], o["symbol"], o["side"], o["id"], o["retry"], *OPEN)).fetchone()["n"]
        if dup:
            return
        _insert_order(c, o["plan_id"], o["mode"], o["strategy"], o["step"], o["lot"], o["lots"], o["symbol"], o["side"], when,
                      o["session"], plan_qty=qty_left, retry=o["retry"] + 1, qty=qty_left)


# ---------------------------------------------------------------- symbols the broker refuses


def _session_over(o, now) -> bool:
    """Has the trading session this order was sent in closed (plus 5 minutes)?"""
    sent = _dt(o["submitted_at"] or _ts(now))
    close = mh.current_close(sent, o["session"] or "CORE")
    if close is None:                                      # sent outside the session: the next one counts
        nxt = mh.next_open(sent, o["session"] or "CORE")
        close = mh.current_close(nxt, o["session"] or "CORE")
    return close is not None and now >= close + timedelta(minutes=5)


def blocked_symbols(mode) -> dict:
    b = db.get_state(f"blocked_sym:{mode}") or {}
    return b                    # kept until you press "try again" (Orders) or a Test trade of the symbol passes


def single_stock_etfs() -> set:
    """Every single-stock leveraged ETF the strategies know (the 2x ETF lists of the momentum strategies)."""
    out = set()
    for s in S.all_instances():
        if hasattr(s, "etf_map"):
            out |= set(s.etf_map().values())
    return out


def single_stock_refused(mode) -> bool:
    """Webull refused a single-stock leveraged ETF for this account (needs 50M THB+): a rule for the account, not one ETF."""
    return any((v or {}).get("code") == brokers.SINGLE_STOCK_LEV_CODE for v in blocked_symbols(mode).values())


def block_symbol(mode, symbol, code, msg, strat=None):
    b = blocked_symbols(mode)
    first = symbol not in b
    b[symbol] = {"code": code, "msg": msg[:300], "at": int(time.time()), "hint": brokers.PERMANENT_HINTS.get(code, "")}
    if code == brokers.SINGLE_STOCK_LEV_CODE:           # an account rule: every single-stock 2x ETF is refused, not only this one
        for x in single_stock_etfs() - set(b):
            b[x] = {"code": code, "msg": f"same Webull rule as {symbol}", "at": int(time.time()),
                    "hint": brokers.PERMANENT_HINTS.get(code, ""), "rule": True}
    db.set_state(f"blocked_sym:{mode}", b)
    if first:
        name = strat.name if strat else ""
        db.add_event("error", "orders", f"Webull refuses {symbol}", f"{msg} · {brokers.PERMANENT_HINTS.get(code, '')}",
                     strategy=strat.id if strat else None, mode=mode)
        tail = (" The bot now holds the stocks themselves instead of their 2x ETFs, in this mode." if code == brokers.SINGLE_STOCK_LEV_CODE
                else f" The bot stops trading {symbol} until you fix it and press 'Try again' on the Orders page (or a Test trade of it passes).")
        notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · Webull refuses {symbol}{' (' + name + ')' if name else ''}: {msg}\n"
                    f"{brokers.PERMANENT_HINTS.get(code, '')}{tail}",
                    strategy=strat.id if strat else None, critical=True)


def unblock_symbols(mode, symbols=None, keep_rules=False):
    """Try refused symbols again: the given ones; without them every refusal, or with keep_rules every one that is not an
    account rule (12 Dec 2026: the Orders page's "try again" no longer clears the account rules with it)."""
    b = blocked_symbols(mode)
    if symbols:
        keep = {k: v for k, v in b.items() if k not in set(symbols)}
    else:
        keep = {k: v for k, v in b.items() if keep_rules and (v or {}).get("code") in brokers.ACCOUNT_RULES}
    db.set_state(f"blocked_sym:{mode}", keep)
    return sorted(set(b) - set(keep))


def dismiss_blocked(mode, symbols):
    """Hide refusals from the red box; they stay blocked, so the bot sends nothing Webull would refuse."""
    b = blocked_symbols(mode)
    for k in symbols or []:
        if k in b:
            b[k] = {**b[k], "dismissed": int(time.time())}
    db.set_state(f"blocked_sym:{mode}", b)


_LAST_CHECK: dict = {}       # order id -> last time its status was asked (or seen in the open-orders list)
_LAST_OK: dict = {}          # order id -> last time Webull answered for it
_UNSEEN_ALERTED: set = set()
_COOLDOWN: dict = {}         # mode -> no status calls before this time (after "too many requests")
COOLDOWN_S = 3
UNSEEN_ALERT_S = 120


def poll(mode, now, broker, only_id=None, settings=None):
    """Read the working orders' status from the broker. Oldest-checked first, so an order Webull did not answer for
    (too many requests) is first in line next time. One open-orders call tells which orders are still open: those are
    only asked about once they are due to be cancelled and re-priced; the rest (filled, cancelled, refused) are read."""
    settings = settings or db.get_settings()
    retries = int(_f(settings.get("exec_retries"), 3))
    q = f"SELECT * FROM orders WHERE mode=? AND status IN ({_q(len(WORKING))})" + (" AND id=?" if only_id else "")
    args = (mode, *WORKING, only_id) if only_id else (mode, *WORKING)
    rows = sorted(db.rows(q, args), key=lambda r: _LAST_CHECK.get(r["id"], 0))
    if not rows:
        return
    if not only_id and time.time() < _COOLDOWN.get(mode, 0):
        return
    still_open = None
    if not only_id and hasattr(broker, "open_ids") and any(r["status"] == "submitted" and r["client_order_id"] for r in rows):
        try:
            still_open = broker.open_ids()
        except brokers.RateLimited:
            _COOLDOWN[mode] = time.time() + COOLDOWN_S
            _unseen_alerts(mode, now)
            return
        except brokers.BrokerError as e:
            log.info("open orders %s: %s", mode, e)
    for o in rows:
        plan = db.one("SELECT * FROM plans WHERE id=?", (o["plan_id"],))
        err = o["error"] or ""
        # only a refused PLACE settles an order; a refused CANCEL ("status cannot be modified") means the order is
        # already final at Webull (filled or cancelled): its real status is read below
        rej = brokers.parse_rejection(err) if "HTTP Status" in err and "place order" in err and not err.startswith("cancel failed") else None
        if rej and o["status"] in ("unknown", "submitted") and not (o["applied_qty"] or 0):
            # an older bot version kept refused orders open: settle them now
            db.run("UPDATE orders SET status='failed', error=?, updated_at=? WHERE id=?", (f"refused: {rej}"[:300], int(time.time()), o["id"]))
            if rej.permanent:
                block_symbol(mode, o["symbol"], rej.code, str(rej), S.get(o["strategy"]))
                if plan and plan["status"] == "active":
                    cancel_plan(plan["id"], f"Webull refuses {o['symbol']}: {rej.code}", broker)
            elif plan and plan["status"] == "active":
                _retry(o, o["qty"] or 0, now, f"refused: {rej}", retries)
            continue
        interval = (plan or {}).get("interval_min") or 10
        timeout = timedelta(minutes=max(1.5, interval - 0.5))
        rl = rest_of(plan, o["symbol"], o["side"])
        if rl:
            timeout = timedelta(days=1)                   # a day limit rests until the session's close (cancelled 2 min before)
        age = now - _dt(o["submitted_at"] or _ts(now))
        if o["status"] == "sending" and age < timedelta(minutes=2):
            continue
        if still_open is not None and o["status"] == "submitted" and o["client_order_id"] in still_open and age <= timeout:
            _LAST_CHECK[o["id"]] = _LAST_OK[o["id"]] = time.time()   # still open at Webull and not due for re-pricing
            continue
        _LAST_CHECK[o["id"]] = time.time()
        try:
            st = broker.order(o["client_order_id"])
        except brokers.RateLimited as e:
            _COOLDOWN[mode] = time.time() + COOLDOWN_S
            log.warning("order status %s: Webull says too many requests; the next orders are read in %ss (%s)",
                        o["client_order_id"], COOLDOWN_S, str(e)[:120])
            break
        except brokers.BrokerError as e:
            if o["status"] in ("unknown", "sending") or "not found" in str(e):
                checks = (o["checks"] or 0) + 1
                db.run("UPDATE orders SET checks=?, error=?, updated_at=? WHERE id=?", (checks, str(e)[:300], int(time.time()), o["id"]))
                if checks >= 3 and age >= timedelta(minutes=3):
                    db.run("UPDATE orders SET status='failed', updated_at=? WHERE id=?", (int(time.time()), o["id"]))
                    if plan and plan["status"] == "active":
                        _retry(o, o["qty"] or 0, now, f"not placed: {e}", retries)
            else:
                log.warning("order status %s: %s", o["client_order_id"], e)
            continue
        _LAST_OK[o["id"]] = time.time()
        filled = float(st.get("filled_qty") or 0)
        if (st.get("status") or "").upper() == "FILLED" and is_fraction(o["qty"]) and abs(filled - float(o["qty"])) < 0.01:
            # Webull fills the exact fractional quantity but reports it rounded to 2 decimals (1.6581 → "1.66"):
            # a FILLED order filled what was asked
            filled = float(o["qty"])
        avg = st.get("avg_price") or o["limit_price"] or 0
        dq = filled - (o["applied_qty"] or 0)
        if dq > 1e-9:
            dv = filled * avg - (o["applied_value"] or 0)
            with db.tx() as c:
                n = c.execute("UPDATE orders SET applied_qty=?, applied_value=? WHERE id=? AND applied_qty=?",
                              (filled, filled * avg, o["id"], o["applied_qty"] or 0)).rowcount
            if n == 1:
                ledger.book_fill(mode, o["strategy"], o["symbol"], o["side"], dq, dv)
                if hasattr(broker, "invalidate_account"):
                    broker.invalidate_account()                   # the next money check reads the new balance
                notify.send("lot_filled", f"{brokers.MODE_LABEL[mode]} · {o['side']} {qs(dq)} {o['symbol']} @ ${avg:,.2f} "
                            f"(lot {o['lot']}/{o['lots']})", strategy=o["strategy"])
        fee = float(st.get("fee") or 0.0)
        if fee > (o["fee"] or 0) + 1e-9:                  # broker fees come out of the strategy's cash, not yours
            with db.tx() as c:
                n = c.execute("UPDATE orders SET fee=? WHERE id=? AND COALESCE(fee,0)=?", (fee, o["id"], o["fee"] or 0)).rowcount
                if n == 1:
                    c.execute("UPDATE ledger SET cash=cash-?, updated_at=? WHERE mode=? AND strategy=?",
                              (fee - (o["fee"] or 0), int(time.time()), mode, o["strategy"]))
        status = (st.get("status") or "SUBMITTED").upper()
        new = None
        if status == "FILLED":
            new = "filled"
        elif status in ("CANCELLED", "CANCELED", "FAILED", "REJECTED", "EXPIRED"):
            new = "partial" if filled > 0 else ("cancelled" if status in ("CANCELLED", "CANCELED", "EXPIRED") else "failed")
        else:
            new = "submitted" if o["status"] != "submitted" else None
            close = mh.current_close(now, o["session"] or "CORE")
            stop = age > timeout or close is None or (close - now) < timedelta(minutes=2) or not plan or plan["status"] != "active"
            if stop:
                try:
                    broker.cancel(o["client_order_id"])
                except brokers.BrokerError as e:
                    log.warning("cancel %s: %s", o["client_order_id"], e)
                    if "CANNOT_OPERATE" in str(e) and _session_over(o, now):
                        # a DAY order cannot fill after its session closed: it expired, whatever Webull's detail says
                        new = "partial" if filled > 0 else "cancelled"
                        db.run("UPDATE orders SET error=? WHERE id=?",
                               ("expired: day order from a closed session (Webull would not cancel it)", o["id"]))
                        db.add_event("info", "orders", f"Old order treated as expired: {o['side']} {qs(o['qty'])} {o['symbol']}",
                                     f"Sent {local(_dt(o['submitted_at'] or _ts(now)))}; its trading session is over, so it can no "
                                     f"longer fill. Filled before: {qs(filled)}.", strategy=o["strategy"], mode=mode)
                        status = "EXPIRED"
                    else:
                        checks = (o["checks"] or 0) + 1
                        db.run("UPDATE orders SET checks=?, error=? WHERE id=?", (checks, f"cancel failed: {e}"[:300], o["id"]))
                        if checks == 5:
                            notify.send("lot_failed", f"{brokers.MODE_LABEL[mode]} · Could not cancel {o['side']} {qs(o['qty'])} "
                                        f"{o['symbol']} (lot {o['lot']}/{o['lots']}): {e}. The bot will not send a replacement "
                                        "while it may still be open. Please check it in the Webull app.", strategy=o["strategy"], critical=True)
        db.run("UPDATE orders SET filled_qty=?, avg_price=?, status=COALESCE(?,status), updated_at=? WHERE id=?",
               (filled, avg if filled else o["avg_price"], new, int(time.time()), o["id"]))
        if new in ("partial", "cancelled", "failed"):
            left = (o["qty"] or 0) - filled
            if rl:
                db.add_event("info", "orders", f"Day limit not filled: {o['symbol']}" if filled <= 0 else f"Day limit partly filled: {o['symbol']}",
                             f"Buy {qs(o['qty'])} {o['symbol']} at ${o['limit_price'] or 0:,.2f}: filled {qs(filled)}; the rest is not sent again "
                             "(a day limit is for its day only)", strategy=o["strategy"], mode=mode)
            elif _worth_retry(mode, o, left) and plan and plan["status"] == "active":
                _retry(o, left, now, f"order {status.lower()} with {qs(left)} left", retries)


def _unseen_alerts(mode, now):
    """An order Webull has not answered for in 2 minutes: one Logs entry and one LINE message (the bot keeps asking)."""
    for o in db.rows(f"SELECT * FROM orders WHERE mode=? AND status='submitted'", (mode,)):
        if o["id"] in _UNSEEN_ALERTED or not o["submitted_at"]:
            continue
        seen = _LAST_OK.get(o["id"], o["submitted_at"])
        if time.time() - o["submitted_at"] > UNSEEN_ALERT_S and time.time() - seen > UNSEEN_ALERT_S:
            _UNSEEN_ALERTED.add(o["id"])
            mins = int((time.time() - seen) // 60)
            txt = (f"{brokers.MODE_LABEL[mode]} · No answer from Webull for {mins} min about {o['side']} {qs(o['qty'])} {o['symbol']} "
                   f"(lot {o['lot']}/{o['lots']}): too many requests or a connection problem. The bot keeps asking; the Webull app "
                   "shows whether it filled.")
            db.add_event("warn", "orders", f"Order status not read for {mins} min: {o['side']} {qs(o['qty'])} {o['symbol']}", txt,
                         strategy=o["strategy"], mode=mode)
            notify.send("lot_failed", txt, strategy=o["strategy"])


def dedupe_retries() -> int:
    """Keep one waiting order per lot. Bot 1.0's one-time re-check (repair_cancel_refusals) could give a lot several
    replacement orders when old orders were read as expired after the session; they would all have been sent at the
    next open. The newest attempt of each lot stays, the extra copies are marked skipped."""
    rows = db.rows("SELECT o.id, o.plan_id, o.step, o.symbol, o.side, o.retry, o.mode, o.strategy FROM orders o JOIN plans p ON p.id=o.plan_id "
                   "WHERE p.status='active' AND o.status='scheduled' ORDER BY o.plan_id, o.step, o.symbol, o.side, o.retry DESC, o.id DESC")
    seen, extra = set(), []
    for r in rows:
        k = (r["plan_id"], r["step"], r["symbol"], r["side"])
        if k in seen:
            extra.append(r)
        else:
            seen.add(k)
    if extra:
        with db.tx() as c:
            for r in extra:
                c.execute("UPDATE orders SET status='skipped', qty=0, error=?, updated_at=? WHERE id=?",
                          ("duplicate replacement for the same lot (removed)", int(time.time()), r["id"]))
        for (mode, sid), n in {(r["mode"], r["strategy"]): sum(1 for x in extra if (x["mode"], x["strategy"]) == (r["mode"], r["strategy"]))
                               for r in extra}.items():
            db.add_event("warn", "orders", f"Removed {n} duplicate waiting order(s)",
                         "Several replacement orders were waiting for the same lot; only the newest one is kept, so the lot is "
                         "bought or sold once.", strategy=sid, mode=mode)
    return len(extra)


def repair_fraction_fills():
    """Once (27 Oct 2026): the first fractional orders were booked with Webull's rounded fill (1.3439 sold, booked 1.34).
    Book the small difference where the strategy still holds the symbol, so the books match the account again."""
    if db.get_state("repair_fraction_fills"):
        return []
    out = []
    for o in db.rows("SELECT * FROM orders WHERE status='filled' AND qty IS NOT NULL AND applied_qty IS NOT NULL"):
        q, a = float(o["qty"]), float(o["applied_qty"] or 0)
        d = q - a
        if not is_fraction(q) or not (1e-9 < abs(d) < 0.01):
            continue
        avg = (o["applied_value"] or 0) / a if a else (o["limit_price"] or 0)
        held = ledger.get(o["mode"], o["strategy"])["holdings"].get(o["symbol"], 0.0)
        # SELL more than booked / BUY less than booked → the strategy holds less: only while it still holds that much
        less = (o["side"] == "SELL" and d > 0) or (o["side"] == "BUY" and d < 0)
        if less and held < abs(d) - 1e-9:
            out.append(f"{o['side']} {o['symbol']} #{o['id']}: {qs(abs(d))} already settled by a later sale")
            continue
        ledger.book_fill(o["mode"], o["strategy"], o["symbol"], "SELL" if less else "BUY", abs(d), abs(d) * avg)
        db.run("UPDATE orders SET filled_qty=?, applied_qty=?, applied_value=? WHERE id=?", (q, q, q * avg, o["id"]))
        out.append(f"{o['side']} {o['symbol']} #{o['id']}: booked {qs(q)} (was {qs(a)})")
    db.set_state("repair_fraction_fills", int(time.time()))
    if out:
        db.add_event("warn", "orders", "Fractional fills corrected to Webull's exact quantity", "; ".join(out)[:900])
    return out


def repair_cancel_refusals():
    """Bot 1.0 (24 Oct) wrongly marked orders as refused when Webull refused to CANCEL them (OPENAPI_ORDER_CANNOT_OPERATE,
    i.e. the order was already final). Read those orders again so a fill that really happened is booked."""
    if db.get_state("repair_cancel_refusals"):
        return 0
    rows = db.rows("SELECT id FROM orders WHERE status='failed' AND error LIKE '%ORDER_CANNOT_OPERATE%' AND client_order_id IS NOT NULL "
                   "AND COALESCE(applied_qty,0)=0")
    for r in rows:
        db.run("UPDATE orders SET status='submitted', checks=0, error='re-checking (was marked refused by mistake)' WHERE id=?", (r["id"],))
    db.set_state("repair_cancel_refusals", int(time.time()))
    if rows:
        db.add_event("warn", "orders", f"Re-checking {len(rows)} order(s) wrongly marked refused",
                     "Webull had refused to cancel them because they were already final; their real status is read again and any fill is booked.")
    return len(rows)


def finish_plans(mode):
    for p in db.rows("SELECT * FROM plans WHERE mode=? AND status='active'", (mode,)):
        if db.one(f"SELECT COUNT(*) n FROM orders WHERE plan_id=? AND status IN ({_q(len(OPEN))})", (p["id"], *OPEN))["n"]:
            continue
        rows = db.rows("SELECT * FROM orders WHERE plan_id=? AND filled_qty>0", (p["id"],))
        parts, inside = {}, {}
        for o in rows:
            k = (o["side"], o["symbol"])
            q, v = parts.get(k, (0.0, 0.0))
            parts[k] = (q + o["filled_qty"], v + o["filled_qty"] * (o["avg_price"] or 0))
            if o.get("cross_with"):
                inside[k] = inside.get(k, 0.0) + o["filled_qty"]
        summary = [{"side": s, "symbol": sym, "qty": q, "avg": v / q if q else None, "value": v, "inside": inside.get((s, sym), 0.0)}
                   for (s, sym), (q, v) in parts.items()]
        retried = db.one("SELECT COUNT(*) n FROM orders WHERE plan_id=? AND retry>0", (p["id"],))["n"]
        db.run("UPDATE plans SET status='done', finished_at=?, summary=? WHERE id=?",
               (int(time.time()), json.dumps({"fills": summary, "retried": retried}), p["id"]))
        strat = S.get(p["strategy"])
        name = strat.name if strat else p["strategy"]
        if p["reason"] not in ("withdraw", "move"):
            ledger.set_applied_target(mode, p["strategy"], json.loads(p.get("goal") or p["target"] or "{}"))
        od = json.loads(p["on_done"] or "null")
        if od:
            _on_done(mode, p, od)
        if p["reason"] == "stop":
            row = S.row(p["strategy"])
            if row and row["control"] == "stopping":
                S.update(p["strategy"], control="stopped")
        txt = "\n".join(f"{x['side']} {qs(x['qty'])} {x['symbol']} @ ${x['avg']:,.2f} avg"
                        + (f" ({qs(x['inside'])} {CROSS_NOTE})" if x["inside"] else "") for x in summary if x["qty"])
        db.add_event("info", "orders", f"{name}: plan #{p['id']} done", txt or "nothing filled", strategy=p["strategy"], mode=mode)
        if summary:
            notify.send("plan_done", f"{brokers.MODE_LABEL[mode]} · {name} · plan done ({p['reason']})\n{txt}"
                        + (f"\n{retried} lot(s) needed a retry" if retried else ""), strategy=p["strategy"])


def _on_done(mode, plan, od):
    from . import moneyops
    try:
        moneyops.after_plan(mode, plan, od)
    except Exception as e:
        log.exception("after plan")
        db.add_event("error", "money", "Money step after plan failed", str(e), strategy=plan["strategy"], mode=mode)


# ---------------------------------------------------------------- deciding when to trade
def _drift(mode, strat, target, prices):
    w, tot = ledger.weights(mode, strat.id, prices)
    if tot <= 0:
        return 0.0
    keys = set(w) | set(target)
    return max((abs(w.get(k, 0.0) - target.get(k, 0.0)) for k in keys), default=0.0)


def finish_stops():
    """A strategy set to Stop & sell becomes Stopped once no mode holds its shares or runs a plan for it. Its stop plan
    normally does this when it finishes; this covers a strategy that had nothing to sell, or whose stop plan was cancelled."""
    out = []
    for r in S.rows():
        if r.get("control") != "stopping":
            continue
        held = db.one("SELECT COUNT(*) n FROM holdings WHERE strategy=? AND qty>1e-9", (r["id"],))["n"]
        running = db.one("SELECT COUNT(*) n FROM plans WHERE strategy=? AND status='active'", (r["id"],))["n"]
        if held or running:
            continue
        S.update(r["id"], control="stopped")
        db.add_event("info", "strategy", f"{r['name']}: stopped", "Nothing left to sell in any mode, so Stop & sell is complete. "
                     "Money still in it stays as cash until you withdraw it or set the strategy back to Active.", strategy=r["id"])
        out.append(r["id"])
    return out


def waiting_for_buy(mode, strat, L=None):
    """None if the strategy may buy; else the time since when it has been waiting for its next BUY signal."""
    L = L or ledger.get(mode, strat.id)
    since = L.get("hold_cash") or 0
    if not since:
        return None
    for sig in db.rows("SELECT * FROM signals WHERE strategy=? AND t>? ORDER BY t", (strat.id, since)):
        if strat.is_buy_signal(sig):
            return None
    return since


def reconcile(mode, strat, ev, now, broker, settings):
    """Start, keep or replace this strategy's plan so its holdings follow its target."""
    if not ev or not ev.get("ok"):
        return None
    row = strat.row
    control = row.get("control", "active")
    if control == "stopped":
        return None
    L = ledger.get(mode, strat.id)
    if (L["cap_in"] or 0) <= 0 and L["cash"] <= 0 and not L["holdings"]:
        return None
    if control != "stopping" and ledger.move_rest_pending(mode, strat.id, ev["target"]):
        return None                                     # Move as shares: wait for the rest (cash) before trading, so the
                                                        # shares just received are not sold and bought back (same signal)
    target = dict(ev["target"])
    if hasattr(strat, "fallback_for"):                  # e.g. a 2x ETF Webull refuses → hold the stock itself
        blk0 = blocked_symbols(mode)
        for sym in [x for x in target if x in blk0]:
            alt = strat.fallback_for(sym)
            if alt and alt not in blk0:
                target[alt] = round(target.get(alt, 0) + target.pop(sym), 4)
    reason = "signal"
    from . import pool
    buys = control == "active" and not pool.no_buys(mode, strat.id)   # strategy pool: only members buy
    if control == "stopping":
        target, reason, buys = {}, "stop", False
    if L["hold_cash"] and control == "active" and waiting_for_buy(mode, strat, L) is None:
        # "Add money → wait for the next BUY signal": the buy came, so the waiting cash joins the strategy now
        amt = ledger.waiting_cash(L)
        ledger.end_wait(mode, strat.id)
        L = ledger.get(mode, strat.id)
        db.add_event("info", "money", f"{strat.name}: buy signal — ${amt:,.2f} waiting cash is invested now", "", strategy=strat.id, mode=mode)
        notify.send("money", f"{brokers.MODE_LABEL[mode]} · {strat.name}: buy signal, so the ${amt:,.2f} that was waiting in cash "
                    "is invested now.", strategy=strat.id)
        ap0 = active_plan(mode, strat.id)
        if ap0 and ap0["reason"] not in ("withdraw", "move"):
            cancel_plan(ap0["id"], "waiting cash joins the plan", broker)   # re-plan with all the money
        ledger.set_applied_target(mode, strat.id, None)
    ap = active_plan(mode, strat.id)
    tkey = json.dumps(target, sort_keys=True)
    if ap:
        if ap["reason"] in ("withdraw", "move") or json.dumps(json.loads(ap.get("goal") or ap["target"] or "{}"), sort_keys=True) == tkey:
            return None
        cancel_plan(ap["id"], "the target changed", broker)
    applied = L["applied_target"]
    changed = applied is None or json.dumps(json.loads(applied), sort_keys=True) != tkey
    rest = ev.get("rest") if buys else None
    if not changed:
        if rest:
            return None                                 # a day limit is working (or did not fill): no market top-up today
        if buys and bp_wait(mode):
            return None                                 # buys wait for Webull's buying power: no top-up plans until it is back
        cool = db.get_state(f"noplan:{mode}:{strat.id}")
        if cool and cool.get("k") == tkey and time.time() - cool.get("t", 0) < 1800:
            return None
        syms = set(L["holdings"]) | set(target)
        prices = md.prices(syms)
        if any(prices.get(s) is None for s in syms):
            return None
        if _drift(mode, strat, target, prices) <= strat.rebalance_band():
            return None
        reason = "rebalance" if reason == "signal" else reason
    blk = blocked_symbols(mode)
    if buys and any(s in blk for s in target if target.get(s, 0) > 0):
        return None                                     # Webull refuses one of the target symbols: wait (see block_symbol)
    goal = None
    if buys and hasattr(strat, "adjust_target"):
        # basket strategies keep what they hold (no top-ups / trims) and only buy what is new; the plan remembers the goal
        syms = set(L["holdings"]) | set(target)
        prices = md.prices(syms) if syms else {}
        if any(prices.get(s) is None for s in syms):
            return None
        w, _ = ledger.weights(mode, strat.id, prices)
        goal, target = target, strat.adjust_target(target, w)
    pid = build_plan(mode, strat, target, reason, now, broker, buys=buys, settings=settings, goal=goal, rest=rest)
    if pid is None:
        if changed:
            ledger.set_applied_target(mode, strat.id, goal if goal is not None else target)
        db.set_state(f"noplan:{mode}:{strat.id}", {"k": tkey, "t": int(time.time())})
    return pid


# ---------------------------------------------------------------- equity + benchmark
def record_equity(mode, now=None, force=False):
    key = f"eq_last:{mode}"
    if not force and time.time() - (db.get_state(key) or 0) < EQUITY_EVERY_S:
        return None
    t = _ts(now or md.now_utc())
    led = ledger.all_for(mode)
    if not led:
        return None
    syms = set()
    strats = {s.id: s for s in S.all_instances(include_archived=True)}
    for sid, L in led.items():
        syms |= set(L["holdings"])
        if sid in strats and strats[sid].benchmark_symbol():
            syms.add(strats[sid].benchmark_symbol())
    prices = md.prices(syms)
    bench = db.get_state(f"bench:{mode}") or {}
    tot_v = tot_c = tot_b = 0.0
    rows = []
    for sid, L in led.items():
        net = (L["cap_in"] or 0) - (L["cap_out"] or 0)
        v = L["cash"]
        for s, q in L["holdings"].items():
            if prices.get(s) is None:
                return None
            v += q * prices[s]
        b = bench.get(sid) or {}
        bs = strats[sid].benchmark_symbol() if sid in strats else None
        bpx = prices.get(bs) if bs else None
        if bs and bpx:
            if b.get("sym") != bs:
                b = {"sym": bs, "shares": 0.0, "net": 0.0}
            if abs(net - b.get("net", 0.0)) > 0.005:
                b["shares"] = max(0.0, b["shares"] + (net - b["net"]) / bpx)
                b["net"] = net
            bench[sid] = b
            bv = b["shares"] * bpx
        else:
            bv = net
        rows.append((mode, t, sid, v, net, bv))
        tot_v, tot_c, tot_b = tot_v + v, tot_c + net, tot_b + bv
    from . import pool
    if pool.on(mode):                                     # the pool's free cash is the bot's money too (no gain or loss)
        pc = ledger.pool_cash(mode)
        tot_v, tot_c, tot_b = tot_v + pc, tot_c + pc, tot_b + pc
    rows.append((mode, t, "*", tot_v, tot_c, tot_b))
    with db.tx() as c:
        c.executemany("INSERT OR REPLACE INTO equity(mode,t,strategy,value,capital,bench) VALUES(?,?,?,?,?,?)", rows)
    db.set_state(f"bench:{mode}", bench)
    db.set_state(key, int(time.time()))
    return tot_v


def equity_series(mode, sid="*", days=90, max_points=400):
    since = int(time.time()) - int(days * 86400)
    r = db.rows("SELECT t, value, capital, bench FROM equity WHERE mode=? AND strategy=? AND t>=? ORDER BY t", (mode, sid, since))
    step = max(1, math.ceil(len(r) / max_points))
    pts = r[::step]
    if r and pts[-1] is not r[-1]:
        pts.append(r[-1])
    return pts


# ---------------------------------------------------------------- the pass every tick
def orders_busy(now=None) -> bool:
    """Is there order work right now (an order at the broker, or a lot due)? The fast order loop runs only then."""
    t = _ts(now or md.now_utc())
    return bool(db.one(f"SELECT 1 x FROM orders WHERE status IN ({_q(len(WORKING))}) OR (status='scheduled' AND scheduled_at<=?) LIMIT 1",
                       (*WORKING, t)))


def process(now=None, settings=None):
    if not _LOCK.acquire(blocking=False):
        return {"busy": True}
    try:
        s = settings or db.get_settings()
        now = now or md.now_utc()
        out = {}
        try:
            repair_cancel_refusals()
            repair_fraction_fills()
            repair_marketable_refusals()
            repair_bp_refusals()
            dedupe_retries()
        except Exception as e:
            log.warning("repair: %s", e)
        modes = brokers.enabled_modes(s)
        for m in brokers.MODES:
            busy = db.one(f"SELECT COUNT(*) n FROM orders WHERE mode=? AND status IN ({_q(len(OPEN))})", (m, *OPEN))["n"]
            if m not in modes and not busy and not testtrade.working(m):
                continue
            try:
                broker = brokers.get(m, s)
                ok, why = broker.ready()
                if not ok:
                    out[m] = {"ready": False, "why": why}
                    due = db.one("SELECT COUNT(*) n FROM orders WHERE mode=? AND status='scheduled' AND scheduled_at<=?", (m, _ts(now)))["n"]
                    last = db.get_state(f"not_ready_alert:{m}", 0)
                    if due and time.time() - last > 6 * 3600:
                        notify.send("broker", f"{brokers.MODE_LABEL[m]}: {due} lot(s) are due but Webull is not connected: {why}",
                                    critical=True)
                        db.set_state(f"not_ready_alert:{m}", int(time.time()))
                    continue
                poll(m, now, broker, settings=s)
                _unseen_alerts(m, now)
                try:
                    cross(m, now, broker, s)               # opposite orders of two strategies: settled inside the bot first
                except Exception as e:
                    log.warning("cross %s: %s", m, e)
                positions, acct = None, None
                due_sides = {r["side"] for r in db.rows("SELECT DISTINCT side FROM orders WHERE mode=? AND status='scheduled' "
                                                        "AND scheduled_at<=?", (m, _ts(now)))}
                if due_sides:
                    try:
                        acct = broker.account()            # fresh numbers for the money guard and the sell check
                        positions = (acct.get("positions") or {}) if m != "paper" else None
                    except brokers.BrokerError as e:
                        log.warning("account for the money guard: %s", e)
                        positions = {} if m != "paper" else None
                sent = send_due(m, now, broker, s, positions, acct)
                try:
                    _bp_watch(m, broker, acct)             # buys waiting for Webull's buying power: resume when it is back
                except Exception as e:
                    log.warning("buying power watch %s: %s", m, e)
                finish_plans(m)
                try:
                    testtrade.tick(m, now)
                except Exception as e:
                    log.warning("test trades %s: %s", m, e)
                try:
                    record_equity(m, now)
                except Exception as e:
                    log.warning("equity %s: %s", m, e)
                out[m] = {"ready": True, "sent": len(sent)}
            except Exception as e:
                log.exception("execution %s", m)
                out[m] = {"ready": False, "why": str(e)}
        db.set_state("exec_last", int(time.time()))
        return out
    finally:
        _LOCK.release()


def plans_view(mode, status=None, limit=30, sid=None):
    q, args = "SELECT * FROM plans WHERE mode=?", [mode]
    if status == "queued":
        q += " AND status='active' AND id NOT IN (SELECT plan_id FROM orders WHERE status NOT IN ('scheduled'))"
    elif status == "running":
        q += " AND status='active' AND id IN (SELECT plan_id FROM orders WHERE status NOT IN ('scheduled'))"
    elif status == "done":
        q += " AND status IN ('done','cancelled')"
    if sid:
        q += " AND strategy=?"
        args.append(sid)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    out = db.rows(q, tuple(args))
    names = {r["id"]: r for r in S.rows(include_archived=True)}
    for p in out:
        p["orders"] = db.rows("SELECT id,step,lot,lots,symbol,side,qty,plan_qty,limit_price,scheduled_at,submitted_at,status,filled_qty,"
                              "avg_price,error,retry,client_order_id,updated_at,cross_with FROM orders WHERE plan_id=? ORDER BY step, scheduled_at, id",
                              (p["id"],))
        r = names.get(p["strategy"]) or {}
        p["name"], p["color"] = r.get("name", p["strategy"]), r.get("color")
        for o in p["orders"]:
            if o.get("cross_with"):
                o["cross_name"] = (names.get(o["cross_with"]) or {}).get("name", o["cross_with"])
        p["target"] = json.loads(p["target"] or "{}")
        p["summary"] = json.loads(p["summary"] or "null")
        sched = [o["scheduled_at"] for o in p["orders"] if o["scheduled_at"]]
        p["window"] = [min(sched), max(sched)] if sched else None
        p["state"] = ("queued" if p["status"] == "active" and all(o["status"] == "scheduled" for o in p["orders"])
                      else "running" if p["status"] == "active" else p["status"])
    return out


def fills_view(mode, sid=None, side=None, limit=50, offset=0, since=None):
    q = ("SELECT o.id, o.plan_id, o.strategy, o.symbol, o.side, o.filled_qty, o.avg_price, o.updated_at, o.lot, o.lots, o.retry, "
         "p.reason, p.note, o.cross_with FROM orders o JOIN plans p ON p.id=o.plan_id WHERE o.mode=? AND o.filled_qty>0")
    args = [mode]
    if sid:
        q += " AND o.strategy=?"
        args.append(sid)
    if side in ("BUY", "SELL"):
        q += " AND o.side=?"
        args.append(side)
    if since:
        q += " AND o.updated_at>=?"
        args.append(int(since))
    total = db.one(q.replace("SELECT o.id, o.plan_id, o.strategy, o.symbol, o.side, o.filled_qty, o.avg_price, o.updated_at, o.lot, "
                             "o.lots, o.retry, p.reason, p.note, o.cross_with", "SELECT COUNT(*) n"), tuple(args))["n"]
    q += " ORDER BY o.updated_at DESC, o.id DESC LIMIT ? OFFSET ?"
    rows = db.rows(q, (*args, limit, offset))
    names = {r["id"]: r for r in S.rows(include_archived=True)}
    for r in rows:
        x = names.get(r["strategy"]) or {}
        r["name"], r["color"] = x.get("name", r["strategy"]), x.get("color")
        r["value"] = (r["filled_qty"] or 0) * (r["avg_price"] or 0)
        if r.get("cross_with"):
            r["cross_name"] = (names.get(r["cross_with"]) or {}).get("name", r["cross_with"])
    return {"rows": rows, "total": total}
