"""Sold by hand (12 Dec 2026, your design): book a sale you made in the Webull app into the bot's books.

When Webull holds fewer shares of a symbol than the bot's books (you sold in the Webull app, for example while the server
was down), Positions shows "Sold outside the bot". For each such symbol:
  found     sales in Webull's order history from the last 7 days that the bot did not send (client order ids that do not
            start with "tsb" and are not in the bot's orders), filled, for that symbol: price and fee come from Webull
  typed     no such sale found (or the history cannot be read): you type the average price and fee from the Webull app
  split     the missing shares go to the strategies that held the symbol, in proportion to what each held (you can change
            it; the total can't be more than the missing shares, each no more than that strategy holds)

Booking changes the bot's books only (nothing is sent to Webull):
  - each strategy's active plan is cancelled (the next check makes a new one from the corrected books), and a done plan
    "by hand" with one filled SELL order per strategy is written, so Orders history and P&L show the sale
  - the strategy's shares go down and its cash goes up by qty × price, less its share of the fee
  - optionally the strategy is paused (no new buys, exits still run), so a strategy whose signal still says "hold" does not
    buy the shares back at the next open
  - with the pool on, a strategy that now holds nothing and whose signal is out gives its cash back at the next pool check
Refused while the bot has a sell order of that symbol working at Webull, and for a Webull order already booked.
"""
from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import datetime, timezone

from . import brokers, db, execution, ledger, notify
from . import strategies as S

log = logging.getLogger("handsale")
TOL = 1e-6
DAYS = 7
CACHE_S = 120
_CACHE: dict = {}


def _account(mode, max_age=20):
    from . import views
    return views.account(mode, max_age=max_age)


def _books(mode) -> dict:
    out = {}
    for r in db.rows("SELECT h.strategy, h.symbol, h.qty, s.name, s.color, s.control FROM holdings h LEFT JOIN strategies s "
                     "ON s.id=h.strategy WHERE h.mode=? AND h.qty>1e-9 ORDER BY h.symbol, h.qty DESC", (mode,)):
        b = out.setdefault(r["symbol"], {"bot": 0.0, "owners": []})
        b["bot"] += r["qty"]
        st = db.one("SELECT target FROM strategy_state WHERE strategy=?", (r["strategy"],))
        tgt = json.loads((st or {}).get("target") or "{}")
        b["owners"].append({"id": r["strategy"], "name": r["name"] or r["strategy"], "color": r["color"], "qty": r["qty"],
                            "control": r["control"] or "active", "signal_in": (tgt.get(r["symbol"]) or 0) > 0})
    return out


def split(owners: list, missing: float) -> list:
    """The missing shares across the strategies that held the symbol, in proportion to what each held (4 decimals; the
    rounding goes to the largest holder). All of each when the whole position is gone."""
    tot = sum(o["qty"] for o in owners)
    if tot <= 0:
        return [0.0 for _ in owners]
    if missing >= tot - TOL:
        return [round(o["qty"], 6) for o in owners]
    q = [round(missing * o["qty"] / tot, 4) for o in owners]
    i = max(range(len(owners)), key=lambda k: owners[k]["qty"])
    q[i] = round(min(owners[i]["qty"], q[i] + missing - sum(q)), 4)
    return q


def _ours(mode) -> set:
    return {r["client_order_id"] for r in db.rows("SELECT client_order_id FROM orders WHERE mode=? AND client_order_id IS NOT NULL",
                                                  (mode,))}


def _booked(mode, cid) -> bool:
    return bool(cid) and bool(db.one("SELECT 1 FROM orders WHERE mode=? AND (client_order_id=? OR client_order_id LIKE ?) LIMIT 1",
                                     (mode, cid, cid + "~%")))


def found(mode, symbol, broker=None) -> tuple[list, str | None]:
    """Filled sales of symbol in the last DAYS days that the bot did not send: ([{cid, order_id, qty, avg, fee, t}], error)."""
    key = (mode,)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < CACHE_S:
        rows, err = hit[1], hit[2]
    else:
        try:
            broker = broker or brokers.get(mode)
            if not hasattr(broker, "order_history"):
                rows, err = [], None
            else:
                rows, err = broker.order_history(DAYS), None
        except Exception as e:
            rows, err = [], f"Couldn't read Webull's order history: {str(e)[:160]}"
        _CACHE[key] = (time.time(), rows, err)
    ours = _ours(mode)
    out = []
    for r in rows:
        cid = r.get("cid") or ""
        if r.get("symbol") != symbol or r.get("side") != "SELL" or (r.get("qty") or 0) <= 0 or not r.get("avg"):
            continue
        if cid.startswith("tsb") or cid in ours:
            continue
        ref = cid or r.get("order_id")
        out.append({"cid": ref, "order_id": r.get("order_id"), "qty": r["qty"], "avg": r["avg"], "fee": r.get("fee") or 0.0,
                    "t": r.get("t"), "booked": _booked(mode, ref)})
    out.sort(key=lambda x: -(x["t"] or 0))
    return out, err


def view(mode) -> dict:
    """Positions → "Sold outside the bot": each symbol where Webull holds less than the bot's books."""
    acct, err = _account(mode)
    if err or not acct:
        return {"rows": [], "error": err}
    pos = acct.get("positions") or {}
    rows = []
    for sym, b in _books(mode).items():
        have = float((pos.get(sym) or {}).get("qty") or 0.0)
        miss = b["bot"] - have
        if miss <= TOL:
            continue
        sp = split(b["owners"], miss)
        cands, herr = found(mode, sym)
        open_c = [c for c in cands if not c["booked"]]
        best = min(open_c, key=lambda c: (abs(c["qty"] - miss), -(c["t"] or 0))) if open_c else None
        working = db.one("SELECT COUNT(*) n FROM orders WHERE mode=? AND symbol=? AND side='SELL' AND status IN ('sending','submitted','unknown')",
                         (mode, sym))["n"]
        rows.append({"symbol": sym, "bot": round(b["bot"], 6), "account": have, "missing": round(miss, 6),
                     "owners": [{**o, "split": q} for o, q in zip(b["owners"], sp)], "found": cands, "best": best,
                     "history_error": herr, "working": working})
    return {"rows": rows, "error": None, "days": DAYS}


def book(mode, symbol, splits, price, fee=0.0, t=None, source=None, pause=None) -> dict:
    """Book a sale made by hand. splits: [{"id": sid, "qty": shares}]; price: average price; fee: total fee; t: epoch
    seconds or "YYYY-MM-DD" (default now); source: the Webull order found ({cid, order_id}) or None; pause: strategy ids
    to pause after booking."""
    symbol = str(symbol or "").upper().strip()
    try:
        price, fee = float(price), float(fee or 0)
    except (TypeError, ValueError):
        raise ValueError("Price and fee must be numbers")
    if price <= 0:
        raise ValueError("Enter the average price of the sale")
    if fee < 0:
        raise ValueError("The fee can't be negative")
    if isinstance(t, str) and t:
        try:
            t = int(datetime.fromisoformat(t[:10]).replace(hour=21, tzinfo=timezone.utc).timestamp())
        except ValueError:
            raise ValueError("Day must be YYYY-MM-DD")
    t = int(t or time.time())
    if t > time.time() + 3600:
        raise ValueError("The day of the sale can't be in the future")
    parts = []
    for x in splits or []:
        try:
            q = round(float(x.get("qty") or 0), 6)
        except (TypeError, ValueError):
            raise ValueError("Shares must be numbers")
        if q > 0:
            parts.append((str(x.get("id")), q))
    if not parts:
        raise ValueError("Enter the shares sold for at least one strategy")
    if len({p[0] for p in parts}) != len(parts):
        raise ValueError("Each strategy once")
    cid = (source or {}).get("cid") or None
    if cid and _booked(mode, cid):
        raise ValueError("That Webull order is already booked")
    with execution._LOCK:
        acct, err = _account(mode, max_age=0)
        if err or not acct:
            raise ValueError(f"Can't read the account to check the shares: {err or 'no answer'}")
        have = float(((acct.get("positions") or {}).get(symbol) or {}).get("qty") or 0.0)
        books = _books(mode).get(symbol) or {"bot": 0.0, "owners": []}
        miss = books["bot"] - have
        total = sum(q for _, q in parts)
        if miss <= TOL:
            raise ValueError(f"Webull holds all the shares the bot's books have for {symbol}: nothing to book")
        if total > miss + 1e-4:
            raise ValueError(f"{total:g} is more than the {miss:g} {symbol} missing at Webull")
        held = {o["id"]: o for o in books["owners"]}
        for sid, q in parts:
            if sid not in held:
                raise ValueError(f"{sid} holds no {symbol} in the bot's books")
            if q > held[sid]["qty"] + 1e-6:
                raise ValueError(f"{held[sid]['name']} holds only {held[sid]['qty']:g} {symbol}")
        if db.one("SELECT COUNT(*) n FROM orders WHERE mode=? AND symbol=? AND side='SELL' AND status IN ('sending','submitted','unknown')",
                  (mode, symbol))["n"]:
            raise ValueError(f"The bot has a {symbol} sell order working at Webull: wait until it finishes, then book")
        for sid, _ in parts:                              # the next check makes a new plan from the corrected books
            for p in db.rows("SELECT id FROM plans WHERE mode=? AND strategy=? AND status='active'", (mode, sid)):
                execution.cancel_plan(p["id"], "sold by hand in Webull")
        base = cid or f"hand{mode[0]}{int(time.time())}{secrets.token_hex(2)}"
        oid = (source or {}).get("order_id") or "by hand"
        how = "found in Webull's order history" if cid else "typed in"
        now = int(time.time())
        booked = []
        with db.tx() as c:
            for k, (sid, q) in enumerate(parts):
                f = round(fee * q / total, 4)
                val = q * price
                summ = json.dumps({"fills": [{"side": "SELL", "symbol": symbol, "qty": q, "avg": price, "value": val, "inside": 0.0}],
                                   "retried": 0})
                cur = c.execute("INSERT INTO plans(mode,strategy,reason,status,created_at,start_at,finished_at,target,note,lots,"
                                "interval_min,summary) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                (mode, sid, "by hand", "done", now, t, now, "{}", f"Sold by hand in the Webull app ({how})", 1, 0, summ))
                pid = cur.lastrowid
                c.execute("INSERT INTO orders(plan_id,mode,strategy,step,lot,lots,symbol,side,qty,plan_qty,limit_price,session,"
                          "scheduled_at,status,client_order_id,broker_order_id,submitted_at,filled_qty,avg_price,applied_qty,"
                          "applied_value,fee,error,retry,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (pid, mode, sid, 0, 1, 1, symbol, "SELL", q, q, price, "CORE", t, "filled",
                           base if k == 0 else f"{base}~{k}", oid, t, q, price, q, val, f, None, 0, t))
                ledger.book_fill_c(c, mode, sid, symbol, "SELL", q, val)
                if f > 0:
                    c.execute("UPDATE ledger SET cash=cash-?, updated_at=? WHERE mode=? AND strategy=?", (f, now, mode, sid))
                booked.append({"id": sid, "name": held[sid]["name"], "qty": q, "value": round(val - f, 2), "fee": f, "plan_id": pid})
        paused = []
        for sid in pause or []:
            r = S.row(sid)
            if r and sid in held and (r.get("control") or "active") == "active":
                S.update(sid, control="paused")
                paused.append(sid)
        _CACHE.pop((mode,), None)
    for b in booked:
        db.add_event("warn", "orders", f"{b['name']}: sale made by hand booked",
                     f"SELL {b['qty']:g} {symbol} at ${price:,.2f} ({how}), fee ${b['fee']:,.2f}; nothing sent to Webull"
                     + (" · strategy paused" if b["id"] in paused else ""), strategy=b["id"], mode=mode)
    notify.send("system", f"{brokers.MODE_LABEL.get(mode, mode)} · booked a sale made by hand: SELL {total:g} {symbol} at "
                f"${price:,.2f} ({', '.join(b['name'].split(' · ')[0] + ' ' + format(b['qty'], 'g') for b in booked)})."
                + (" Paused: " + ", ".join(held[s]["name"] for s in paused) + "." if paused else ""))
    return {"ok": True, "booked": booked, "paused": paused, "symbol": symbol, "price": price}
