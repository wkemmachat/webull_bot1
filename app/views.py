"""Data for each page of the web app (the API in main.py returns these as JSON)."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import brokers, db, dip, execution, health, ledger, marketdata as md, markethours as mh, metals, notify, perf, testtrade, idle, moneyops
from . import strategies as S
from .config import APP_NAME, DISPLAY_TZ, SCHEDULER_ENABLED

log = logging.getLogger("views")

TZ = ZoneInfo(DISPLAY_TZ)
NY = ZoneInfo("America/New_York")


def account(mode, max_age=60):
    key = f"acct_cache:{mode}"
    c = db.get_state(key)
    if c and time.time() - c.get("_at", 0) < max_age:
        return c, None
    try:
        a = brokers.get(mode).account()
        a["_at"] = int(time.time())
        db.set_state(key, a)
        return a, None
    except Exception as e:
        return (c if c else None), str(e)


def market_status(now=None):
    now = now or md.now_utc()
    open_ = mh.is_open(now, "CORE")
    if open_:
        cl = mh.current_close(now, "CORE")
        return {"open": True, "text": f"US market open · closes {cl.astimezone(TZ).strftime('%H:%M')}", "next": int(cl.timestamp())}
    nx = mh.next_open(now, "CORE")
    pre = mh.is_open(now, "ALL")
    when = nx.astimezone(TZ)
    day = "" if when.date() == now.astimezone(TZ).date() else when.strftime("%a ")
    return {"open": False, "text": f"US market {'pre/after hours' if pre else 'closed'} · opens {day}{when.strftime('%H:%M')}",
            "next": int(nx.timestamp())}


def topbar():
    s = db.get_settings()
    now = md.now_utc()
    modes = brokers.enabled_modes(s)
    conn = {}
    for m in ("test", "live"):
        st = db.get_state(brokers.conn_key(m)) or {}
        conn[m] = {"status": st.get("status") or "not connected", "enabled": m in modes}
    lt = db.get_state("last_tick") or {}
    return {"app": APP_NAME, "modes": modes, "conn": conn, "market": market_status(now), "paused": s.get("trading_paused") == "1",
            "scheduler": {"enabled": SCHEDULER_ENABLED, "last": lt.get("at"), "ok": bool(lt.get("at")) and time.time() - lt["at"] < 180},
            "bkk": now.astimezone(TZ).strftime("%H:%M"), "ny": now.astimezone(NY).strftime("%H:%M"),
            "issues": _issue_counts(), "data_source": md.source()}


def _issue_counts():
    rep = health.latest()
    plans = db.one("SELECT COUNT(*) n FROM plans WHERE status='active'")["n"]
    by_mode = {r["mode"]: r["n"] for r in db.rows("SELECT mode, COUNT(*) n FROM plans WHERE status='active' GROUP BY mode")}
    return {"health": (rep["counts"]["warn"] + rep["counts"]["error"]) if rep else 0, "plans": plans, "plans_by_mode": by_mode,
            "add": (n_add := _add_count()), "add_by_mode": _add_by_mode(n_add), "etfwatch": _safe(_etf_badge, {})}


def _add_by_mode(n: int) -> dict:
    """The add-window badge per mode: none where the pool is on, because extra money then goes to the pool's free cash
    and funds the next member trade that starts, never a trade that is already open (12 Dec 2026, your choice)."""
    from . import pool
    out = {}
    for m in ("paper", "test", "live"):
        try:
            out[m] = 0 if pool.cfg(m).get("on") else n
        except Exception:
            out[m] = n
    return out


def _etf_badge():
    from . import etfwatch
    return etfwatch.badge()


def _add_count():
    """Strategies in the add window (85th percentile+, the add signal works or is mixed, not stopped): the green badge on
    Dashboard in the menu, the same strategies as the Dashboard's "Good places for extra money now"."""
    n = 0
    for s in S.all_instances():
        if (s.row or {}).get("control") == "stopped":
            continue
        d = dip.get(s.id)
        if d and d["pct"] >= dip.DEEP and d.get("verdict") in ("good", "safer", "mixed"):
            n += 1
    return n


def _state(sid):
    r = db.one("SELECT * FROM strategy_state WHERE strategy=?", (sid,))
    if not r:
        return {}
    r["target"] = json.loads(r["target"] or "{}")
    r["detail"] = json.loads(r["detail"] or "{}")
    return r


def _state_class(s, st):
    if not st.get("ok"):
        return "err"
    if s.family == "regime":
        return {"2x": "info", "1x": "info", "0.5x": "warn", "off": "", "trend": "ok", "dip": "warn", "volatile": "", "out": ""}.get(st.get("state"), "")
    return "ok" if st.get("state") == "long" else ""


_SPARK: dict = {}


def _spark(mode, sid, days=30):
    """The card's 30-day line, kept until the strategy's equity records change (every 30 minutes)."""
    key = (mode, sid, days, perf.equity_key(mode, sid))
    if key not in _SPARK:
        if len(_SPARK) > 2000:
            _SPARK.clear()
        _SPARK[key] = [round(p["value"], 2) for p in execution.equity_series(mode, sid, days, 40)]
    return list(_SPARK[key])


_CARD_TL = threading.local()          # per request: the Dashboard adds up how long each piece of the strategy cards takes
# (15 Dec 2026: was one global dict; two Dashboard loads at once (phone + computer) cleared each other's and gave Error 500)


def _ct(name, fn):
    ms = getattr(_CARD_TL, "ms", None)
    if ms is None:
        return fn()
    t = time.perf_counter()
    try:
        return fn()
    finally:
        ms[name] = ms.get(name, 0) + (time.perf_counter() - t) * 1000


def strategy_card(mode, s, prices=None):
    st = _ct("state", lambda: _state(s.id))
    v = _ct("value", lambda: ledger.value(mode, s.id, prices))
    ap = _ct("plan", lambda: execution.active_plan(mode, s.id))
    d = _ct("describe", lambda: s.describe())
    nc = (st.get("detail") or {}).get("next_check")
    state_label = st.get("label") if st.get("ok") else f"error: {st.get('error') or 'not evaluated yet'}"
    label, activity = state_label, None
    if ap:
        q = execution.plans_view(mode, sid=s.id, limit=1)
        p = q[0] if q else None
        if p and p["state"] == "queued":
            at = datetime.fromtimestamp(p["start_at"], TZ).strftime("%H:%M")
            activity = {"kind": "queued", "text": f"Plan starts {at}"}
            label = f"{label} · plan queued {at}"
        elif p:
            activity = {"kind": "running", "text": "Plan running"}
            label = f"{label} · plan running"
    waiting = _ct("waiting", lambda: execution.waiting_for_buy(mode, s)) if (v.get("hold_cash") and not ap) else None
    if waiting:
        activity = {"kind": "waiting", "text": f"${v['waiting_cash']:,.0f} waits for a buy signal"}
        label = f"{label} · ${v['waiting_cash']:,.0f} waits for a buy signal"
    cfg = _ct("exec_cfg", lambda: execution.exec_cfg(s))
    dipv, addv = _ct("dip", lambda: dip.get(s.id)), _ct("add", lambda: _add_brief(s.id))
    realv = _ct("real", lambda: _real(mode, s.id, v["value"], v["net_in"]))
    execv = _ct("exec_describe", lambda: execution.describe_cfg(cfg))
    sparkv = _ct("spark", lambda: _spark(mode, s.id))
    todayv = _ct("today", lambda: perf.today_pnl(mode, s.id, v["value"], v["net_in"] or 0))
    ddv = _ct("dd", lambda: perf.card_summary(s.id))
    ss = _ct("single_stock", lambda: s.params.get("leverage") == "2x" and mode != "paper" and execution.single_stock_refused(mode))
    return {"id": s.id, "name": s.name, "color": s.color, "type": s.type, "family": s.family, "timeframe": s.timeframe,
            "control": s.row.get("control"), "line_on": bool(s.row.get("line_on")), "flow": d.get("flow"), "rule": d.get("rule"),
            "dip": dipv, "add": addv,
            # stopped and empty in this mode: the pages hide it unless "Show stopped" is on
            "idle": s.row.get("control") == "stopped" and not ap and abs(v["value"] or 0) < 0.5 and not v["positions"],
            "state": st.get("state"), "label": label, "state_label": state_label, "activity": activity,
            "state_cls": _state_class(s, st),
            "waiting_since": waiting, "ok": bool(st.get("ok")),
            "signal_time": st.get("signal_time"), "bar_time": st.get("bar_time"), "next_check": nc,
            "value": v["value"], "net_in": v["net_in"], "pnl": v["pnl"], "ret": v["ret"], "cash": v["cash"],
            "real": realv,
            "positions": v["positions"], "target": st.get("target") or {}, "plan": bool(ap), "exec": execv,
            "spark": sparkv, "today": todayv,
            "dd": ddv,
            "notice": ("Webull Thailand refuses leveraged ETFs on single stocks for your account (50M THB rule), so in this mode "
                       "the strategy holds the stocks themselves: it works like C2-7 Momentum 1x, not 2x."
                       if ss else None)}


# ---------------------------------------------------------------- profit & loss by strategy (Dashboard)
PNL_DAYS = {"today": 1.2, "1w": 7, "1m": 30, "3m": 90, "all": None}


def pnl_breakdown(mode, period="all", points=160):
    """Each strategy's part of the Dashboard's Today / Since start numbers (and of 1W / 1M / 3M), worked out exactly like the
    Dashboard: P&L = value change minus money moved in or out. The rows add up to the total, and the total is the Dashboard
    number. Also the running P&L of each strategy over the period, for the stacked chart."""
    period = period if period in PNL_DAYS else "all"
    days = PNL_DAYS[period]
    strats = S.all_instances()
    syms = set()
    for s in strats:
        syms |= set(ledger.get(mode, s.id)["holdings"])
    prices = md.prices(syms)
    vals = {s.id: ledger.value(mode, s.id, prices) for s in strats}
    now = int(time.time())
    t0, start = None, {}
    if days:
        t0 = perf.today_start(mode) if period == "today" else None                 # the same start as the Dashboard's Today
        if t0 is None:
            r = db.one("SELECT MIN(t) t FROM equity WHERE mode=? AND strategy='*' AND t>=?", (mode, now - int(days * 86400)))
            t0 = r["t"] if r else None
        if t0 is not None:
            start = {x["strategy"]: x for x in db.rows("SELECT strategy, value, capital FROM equity WHERE mode=? AND t=?", (mode, t0))}
    rows, base_tot = [], 0.0
    for s in strats:
        v = vals[s.id]
        val, net = v["value"] or 0.0, v["net_in"] or 0.0
        if days:
            if t0 is None:
                pnl, base = None, 0.0
            else:
                r0 = start.get(s.id) or {"value": 0.0, "capital": 0.0}
                flow = net - (r0["capital"] or 0.0)
                pnl = (val - (r0["value"] or 0.0)) - flow
                base = (r0["value"] or 0.0) + max(flow, 0.0)
                base_tot += (r0["value"] or 0.0) + flow
        else:
            pnl, base = val - net, (v["cap_in"] or 0.0)
            base_tot += net
        held = [p for p in v["positions"].values() if p.get("qty")]
        open_ = sum(p["value"] - p["cost"] for p in held if p.get("cost") is not None)
        no_money = abs(val) < 0.5 and not held
        if no_money and (pnl is None or abs(pnl) < 0.005):
            rows.append({"id": s.id, "name": s.name, "color": s.color, "empty": True})
            continue
        rows.append({"id": s.id, "name": s.name, "color": s.color, "control": s.row.get("control"),
                     "value": round(val, 2) + 0.0, "net_in": round(net, 2) + 0.0, "_pnl": pnl,               # + 0.0: no "−$0.00"
                     "cap_in": v["cap_in"] or 0.0, "pnl": round(pnl, 2) if pnl is not None else None,
                     "pct": (pnl / base) if pnl is not None and base > 0.5 else None,
                     "open": round(open_, 2) if held else 0.0, "no_money": no_money, "empty": False})
    from . import pool
    pool_cash = None
    if pool.on(mode):                      # the pool's free cash is the bot's money too: part of the base of the %, no P&L of its own
        pool_cash = ledger.pool_cash(mode)
        if not days:
            base_tot += pool_cash
        elif t0 is not None:
            star = db.one("SELECT value FROM equity WHERE mode=? AND strategy='*' AND t=?", (mode, t0))
            base_tot += max(0.0, (star["value"] if star else 0.0) - sum((x["value"] or 0.0) for k, x in start.items() if k != "*"))
    live = [r for r in rows if not r["empty"]]
    total = sum(r.pop("_pnl") or 0.0 for r in live) if (days is None or t0 is not None) else None    # unrounded, = the Dashboard
    for r in live:
        r["pts"] = (r["pnl"] / base_tot) if r["pnl"] is not None and base_tot > 0.5 else None
        if days is None:
            r["realised"] = round(r["pnl"] - r["open"], 2)
    # running P&L per strategy over the period, on the snapshot times (every 30 minutes), thinned to `points`
    since = t0 if days else 0
    snap = db.rows("SELECT t, strategy, value, capital FROM equity WHERE mode=? AND strategy!='*' AND t>=? ORDER BY t", (mode, since))
    by_t = {}
    for x in snap:
        by_t.setdefault(x["t"], {})[x["strategy"]] = (x["value"] or 0.0) - (x["capital"] or 0.0)
    ts = sorted(by_t)
    # every holding is a US-listed ETF: values taken outside the regular session use thin pre-market / after-hours prices and
    # make spikes, so the chart keeps the start of the period and regular-session snapshots (plus 15 minutes for the close)
    def regular(t):
        dt = datetime.fromtimestamp(t, timezone.utc)
        b = mh.session_bounds(dt.astimezone(NY).date())
        return bool(b) and b[0] <= dt <= b[1] + timedelta(minutes=15)
    ts = ts[:1] + [t for t in ts[1:] if regular(t)]
    step = max(1, -(-len(ts) // points))
    keep = ts[::step]
    if ts and keep[-1] != ts[-1]:
        keep.append(ts[-1])
    ids = [r["id"] for r in live]
    base0 = {sid: (by_t[ts[0]].get(sid, 0.0) if (days and ts) else 0.0) for sid in ids}
    series = {"t": keep + [now], "lines": {}}
    for sid in ids:
        last = 0.0
        line = []
        for t in keep:
            if sid in by_t[t]:
                last = by_t[t][sid] - base0[sid]
            line.append(round(last, 2))
        line.append(next(r["pnl"] for r in live if r["id"] == sid) or 0.0)          # now, from live prices
        series["lines"][sid] = line
    return {"mode": mode, "period": period, "since": t0 if days else None, "total": round(total, 2) if total is not None else None,
            "pct": (total / base_tot) if total is not None and base_tot > 0.5 else None, "rows": live, "pool_cash": pool_cash,
            "empty": [r["name"] for r in rows if r["empty"]], "series": series}


def _traded(mode):
    from . import marketdata as md, traded
    try:
        return traded.build(mode, md.now_utc())
    except Exception:
        log.exception("traded")
        return None


def _backup_reminder():
    from . import engine
    try:
        return engine.backup_reminder()
    except Exception:
        return None


class _Timer:
    """How long each part of a page took on the server (wall time), and the CPU this request used. Wall far above CPU means
    waiting: Webull, Yahoo, or the bot's own background work holding the processor."""

    def __init__(self):
        self.t0 = self.last = time.perf_counter()
        self.c0 = time.thread_time()
        self.parts = {}

    def mark(self, name):
        now = time.perf_counter()
        self.parts[name] = self.parts.get(name, 0) + round((now - self.last) * 1000)
        self.last = now

    def done(self) -> dict:
        wall = round((time.perf_counter() - self.t0) * 1000)
        out = {"wall_ms": wall, "cpu_ms": round((time.thread_time() - self.c0) * 1000), "parts": self.parts,
               "card_parts": getattr(self, "card_parts", None), "cards_n": getattr(self, "cards_n", None)}
        if wall > 3000:
            log.warning("slow dashboard %s ms: %s", wall, out)
        return out


def dashboard(mode):
    tm = _Timer()
    acct, err = account(mode)
    tm.mark("account")
    strats = S.all_instances()
    syms = set()
    for s in strats:
        syms |= set(ledger.get(mode, s.id)["holdings"])
    prices = md.prices(syms)
    tm.mark("prices")
    _CARD_TL.ms = ms = {}
    try:
        cards = [strategy_card(mode, s, prices) for s in strats]
        tm.card_parts = {k: round(v) for k, v in sorted(ms.items(), key=lambda kv: -kv[1])}
    finally:
        _CARD_TL.ms = None
    tm.mark("cards")
    bot_v = sum(c["value"] for c in cards)
    bot_in = sum(c["net_in"] for c in cards)
    from . import pool
    pool_on = pool.on(mode)
    un = ledger.pool_cash(mode)
    if pool_on:                                            # the pool's free cash is the bot's money (no gain or loss of its own)
        bot_v, bot_in = bot_v + un, bot_in + un
    series = execution.equity_series(mode, "*", 90)
    # today's gain leaves out money added or withdrawn today; it counts from the previous session's last record, like the
    # strategy cards, so the cards' Today add up to it (a rolling 1.2 days only when that record is missing)
    t0 = perf.today_start(mode)
    r0 = db.one("SELECT value, capital FROM equity WHERE mode=? AND strategy='*' AND t=?", (mode, t0)) if t0 else None
    if r0 is None:
        day_ago = execution.equity_series(mode, "*", 1.2)
        r0 = {"value": day_ago[0]["value"], "capital": day_ago[0]["capital"]} if day_ago else None
    today = ((bot_v - r0["value"]) - (bot_in - (r0["capital"] or 0))) if r0 else None
    base_today = (r0["value"] + (bot_in - (r0["capital"] or 0))) if r0 else None
    not_bot = (acct["total"] - bot_v - (0 if pool_on else un)) if acct and acct.get("total") is not None else None
    tm.mark("series")
    plans = execution.plans_view(mode, status=None, limit=50)
    active = [p for p in plans if p["status"] == "active"]
    tm.mark("plans")
    rep = health.latest()
    events = db.rows("SELECT * FROM events WHERE level IN ('info','warn','error') AND source NOT IN ('login') ORDER BY id DESC LIMIT 7")
    bench = series[-1]["bench"] if series else None
    from . import exposure
    try:
        expo = exposure.of_cards(cards)
    except Exception as e:                                 # never breaks the Dashboard
        log.warning("exposure: %s", e)
        expo = None
    tm.mark("events_exposure")
    from . import holdings
    try:
        hold = holdings.build(mode, acct, err)
    except Exception as e:                                 # never breaks the Dashboard
        log.warning("holdings: %s", e)
        hold = None
    tm.mark("holdings")
    trd = _traded(mode)
    tm.mark("traded")
    bpw, bkp, real = _bp_wait_view(mode, acct), _backup_reminder(), _real(mode, "*", bot_v, bot_in)
    tm.mark("real")
    line, nxt = notify.summary(), _safe(lambda: next_up(mode, strats, active), [])
    tm.mark("line_next")
    out = {"mode": mode, "account": acct, "account_error": err, "strategies": cards, "exposure": expo, "holdings": hold,
            "bp_wait": bpw,
            "backup": bkp,
            "traded": trd,
            "bot": {"value": bot_v, "net_in": bot_in, "pnl": bot_v - bot_in, "ret": (bot_v / bot_in - 1) if bot_in else None,
                    "today": today, "today_pct": (today / base_today) if today is not None and base_today else None,
                    "real": real,
                    "bench_ret": (bench / series[-1]["capital"] - 1) if bench and series and series[-1]["capital"] else None},
            "unassigned": un, "not_bot": not_bot, "series": series, "plans": active[:12], "health": rep and {"t": rep["t"], "counts": rep["counts"],
                                                                                       "first": next((i for i in rep["items"] if i["status"] != "ok"), None)},
            "line": line, "next": nxt, "events": events, "logins": _logins()}
    if pool_on:                                            # Dashboard v2 (pool): see dashpool.py
        from . import dashpool
        try:
            out["dash"] = _finite(dashpool.build(mode, out))
        except Exception as e:                             # never breaks the Dashboard: it falls back to the old layout
            log.exception("dashboard (pool)")
            out["dash_error"] = str(e)[:200]
        tm.mark("pool_dashboard")
    try:
        from . import etfwatch
        out["etfwatch"] = etfwatch.brief()
    except Exception as e:
        log.warning("etf watch: %s", e)
    tm.mark("etfwatch")
    out["timing"] = tm.done()
    return out


def _safe(fn, default):
    """A side panel that fails must not take the whole Dashboard down."""
    try:
        return fn()
    except Exception:
        log.exception("dashboard part")
        return default


def _finite(o):
    """NaN / infinity → None: JSON cannot carry them, and one would fail the whole response."""
    if isinstance(o, float):
        return o if o == o and o not in (float("inf"), float("-inf")) else None
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    return o


def _logins():
    from . import tokenwatch
    try:
        return tokenwatch.logins()
    except Exception:
        return []


def next_up(mode, strats, active):
    now = md.now_utc()
    items = []
    for p in active:
        if p["state"] == "queued" and p["start_at"]:
            items.append({"t": p["start_at"], "title": f"{p['name']} · plan starts",
                          "sub": f"{p['lots']} lot(s) every {p['interval_min']:g} min · {_plan_text(p)}"})
    ne = metals.next_bar_end(now)
    if ne and any(s.family == "signal" for s in strats):
        items.append({"t": ne + metals.delay_min() * 60, "title": "4H bar close · metals check",
                      "sub": ", ".join(s.name.split(" · ")[0] for s in strats if s.family == "signal")})
    regs = [s for s in strats if s.family == "regime"]
    if regs:
        t = regs[0].next_check(now)
        if t:
            items.append({"t": t, "title": "Daily decision (after the US close)", "sub": ", ".join(s.name for s in regs)
                          + " · trades from the next open, only on a change"})
    ht = db.get_setting("health_time_ny") or "16:45"
    d = now.astimezone(NY).date()
    h, m = (int(x) for x in ht.split(":"))
    for k in range(0, 4):
        cand = datetime.combine(d + timedelta(days=k), datetime.min.time().replace(hour=h, minute=m), NY)
        if cand > now:
            items.append({"t": int(cand.timestamp()), "title": "Daily cross-check", "sub": "Books vs Webull, orders, data, LINE, backup"})
            break
    nd = notify.next_digest_at(now)        # 28 Nov: parsing its text ("Mon 08:00" over the weekend pause) broke the Dashboard
    if nd:
        items.append({"t": int(nd.timestamp()), "title": "LINE digest", "sub": "Everything set to 'Digest' since the last one"})
    items.sort(key=lambda x: x["t"])
    return items[:6]


def _plan_text(p):
    sells = {}
    buys = set()
    for o in p["orders"]:
        if o["side"] == "SELL":
            sells[o["symbol"]] = sells.get(o["symbol"], 0) + (o["plan_qty"] or 0)
        else:
            buys.add(o["symbol"])
    parts = [f"sell {q:.0f} {s}" for s, q in sells.items()] + [f"buy {s}" for s in sorted(buys)]
    return ", ".join(parts)


def strategies_list(mode):
    from . import notify
    notify.sync_auto()
    strats = S.all_instances()
    syms = set()
    for s in strats:
        syms |= set(ledger.get(mode, s.id)["holdings"])
    prices = md.prices(syms)
    archived = [r for r in S.rows(include_archived=True) if r["archived"]]
    return {"strategies": [strategy_card(mode, s, prices) for s in strats],
            "archived": [{"id": r["id"], "name": r["name"], "color": r["color"]} for r in archived], "line_auto": notify.line_auto()}


def _pool_info(mode, sid):
    from . import pool
    try:
        return pool.strategy_info(mode, sid)
    except Exception:
        return {"on": False}


def strategy_detail(mode, sid):
    s = S.get(sid)
    if not s:
        return None
    card = strategy_card(mode, s)
    st = _state(sid)
    sig = db.rows("SELECT * FROM signals WHERE strategy=? ORDER BY t DESC LIMIT 25", (sid,))
    cfg = execution.exec_cfg(s)
    tgt = st.get("target") or {}
    v = ledger.value(mode, sid)
    hold = []
    for sym in sorted(set(v["positions"]) | set(tgt)):
        p = v["positions"].get(sym) or {"qty": 0, "value": 0, "price": None}
        hold.append({"symbol": sym, "qty": p["qty"], "value": p["value"], "price": p["price"],
                     "now": p["value"] / v["value"] if v["value"] else 0, "target": tgt.get(sym, 0)})
    hold.append({"symbol": "Cash", "qty": None, "value": v["cash"], "now": v["cash"] / v["value"] if v["value"] else 0,
                 "target": max(0.0, 1 - sum(tgt.values()))})
    return {"mode": mode, "card": card, "row": {**s.row, "params": s.params}, "describe": s.describe(), "state": st,
            "signals": sig, "holdings": hold, "exec": cfg, "exec_text": execution.describe_cfg(cfg),
            "type": next((t for t in S.types_public() if t["type"] == s.type), None),
            "idle": idle.view(mode, s, st), "dip": dip.get(sid), "add": _add_full(sid), "money_fall": _money_fall(mode, sid),
            "pool": _pool_info(mode, sid),
            "plans": execution.plans_view(mode, sid=sid, limit=5), "money": [m for m in ledger.moves(mode, 200) if m["strategy"] == sid or m["other"] == sid][:10]}


def _bp_wait_view(mode, acct):
    """Buys waiting for Webull's buying power (execution._wait_for_bp): the Dashboard banner."""
    w = execution.bp_wait(mode)
    if not w:
        return None
    names = [(S.row(x) or {}).get("name", x) for x in (w.get("sids") or [])]
    bp = (acct or {}).get("buying_power")
    return {"since": w.get("at"), "bp": bp if bp is not None else w.get("bp"), "cash": (acct or {}).get("cash") or w.get("cash"),
            "names": names, "resume_at": (w.get("bp") or 0) + execution.BP_RESUME_USD}


def _add_brief(sid):
    try:
        from . import addmoney
        return addmoney.brief(sid)
    except Exception:
        return None


def _add_full(sid):
    """Good time to add money? (addmoney.py): the odds from the strategy's backtest and where it is today."""
    try:
        from . import addmoney
        return addmoney.get(sid)
    except Exception:
        return None


def _real(mode, sid, value, net_in):
    """{ret, since, fall, high_day}: the time-weighted result of the real money (see perf.real_return), or None."""
    if abs(value or 0) < 0.5 and abs(net_in or 0) < 0.5:
        return None
    try:
        return perf.real_return(mode, sid, value, net_in)
    except Exception as e:                                 # never breaks a page
        log.warning("real return %s: %s", sid, e)
        return None


def _money_fall(mode, sid):
    try:
        return dip.money_fall(mode, sid)
    except Exception as e:                                 # never breaks the strategy page
        log.warning("money fall %s: %s", sid, e)
        return None


def money(mode):
    acct, err = account(mode)
    strats = S.all_instances(include_archived=True)
    rows = []
    syms = set()
    for s in strats:
        syms |= set(ledger.get(mode, s.id)["holdings"])
    prices = md.prices(syms)
    for s in strats:
        v = ledger.value(mode, s.id, prices)
        if s.row.get("archived") and not v["value"] and not v["cap_in"]:
            continue
        rows.append({"id": s.id, "name": s.name, "color": s.color, "cap_in": v["cap_in"], "cap_out": v["cap_out"], "net_in": v["net_in"],
                     "value": v["value"], "pnl": v["pnl"], "ret": v["ret"], "cash": v["cash"], "control": s.row.get("control")})
    tot = sum(r["value"] for r in rows)
    for r in rows:
        r["share"] = r["value"] / tot if tot else 0
    un = ledger.pool_cash(mode)
    names = {s.id: s.name for s in strats}
    mv = ledger.moves(mode, 60)
    for m in mv:
        m["name"], m["other_name"] = names.get(m["strategy"], m["strategy"]), names.get(m["other"])
    for r in rows:
        L = ledger.get(mode, r["id"])
        r["waiting"] = ledger.waiting_cash(L) if (L["hold_cash"] and execution.waiting_for_buy(mode, S.get(r["id"]), L)) else 0
    cash = (acct or {}).get("cash")
    total = (acct or {}).get("total")
    outside = ledger.outside_cash(mode, cash)
    not_bot = (total - tot - un) if total is not None else None
    floor = float(db.get_setting(f"protect_floor_{mode}") or 0)
    gb = db.get_state(f"guard_block:{mode}") or {}
    fund = {"protect_floor": floor, "guard_block": gb if gb and time.time() - gb.get("at", 0) < 86400 else None,
            "account_total": total, "account_cash": cash, "allocated": tot + un, "strategies": tot, "pool": un,
            "outside_cash": outside, "not_bot": not_bot, "own_shares": (not_bot - outside) if (not_bot is not None and outside is not None) else None,
            "buying_power": (acct or {}).get("buying_power"), "bp_wait": execution.bp_wait(mode)}
    mv = [m for m in mv if (m.get("ccy") or "USD") == "USD"]            # HKD moves are listed in the HKD block
    from . import pool
    return {"mode": mode, "account": acct, "account_error": err, "rows": rows, "total": tot, "unassigned": un, "fund": fund, "moves": mv,
            "new_money_start": db.get_setting("new_money_start") or "now", "hkd": moneyops.hkd_view(mode, acct), "pool": pool.view(mode)}


def positions(mode):
    acct, err = account(mode, max_age=20)
    books = {}
    for r in db.rows("SELECT h.strategy, h.symbol, h.qty, s.name, s.color FROM holdings h LEFT JOIN strategies s ON s.id=h.strategy "
                     "WHERE h.mode=? AND h.qty>1e-9 ORDER BY h.symbol", (mode,)):
        b = books.setdefault(r["symbol"], {"symbol": r["symbol"], "bot": 0.0, "owners": []})
        b["bot"] += r["qty"]
        b["owners"].append({"id": r["strategy"], "name": r["name"] or r["strategy"], "color": r["color"], "qty": r["qty"]})
    pos = (acct or {}).get("positions") or {}
    rows = []
    for sym, b in books.items():
        p = pos.get(sym) or {}
        have = p.get("qty", 0.0)
        px = p.get("last") or md.prices([sym]).get(sym)
        rows.append({**b, "account": have, "price": px, "value": b["bot"] * (px or 0), "diff": have - b["bot"] if acct else None,
                     "status": "match" if acct and abs(have - b["bot"]) < 1e-6 else ("extra" if acct and have > b["bot"] else
                                                                                     ("missing" if acct else "unknown"))})
    mine = [{"symbol": k, "qty": v.get("qty"), "value": v.get("value"), "price": v.get("last")} for k, v in pos.items() if k not in books]
    strat_cash = ledger.strategies_cash(mode)
    cash = (acct or {}).get("cash")
    return {"mode": mode, "account_error": err, "rows": rows, "not_bot": mine, "account": acct,
            "cash": {"account": cash, "strategies": strat_cash, "unassigned": ledger.pool_cash(mode),
                     "outside": ledger.outside_cash(mode, cash)},
            "checked_at": (acct or {}).get("_at")}


def execution_settings():
    s = db.get_settings()
    strats = S.all_instances()
    return {"defaults": {k: s.get(k) for k in ("exec_lots", "exec_interval_min", "exec_start_mode", "exec_start_time", "exec_exit_mode",
                                               "exec_session", "exec_limit_offset_pct", "exec_sell_offset_pct", "exec_retries", "exec_min_lot_usd",
                                               "exec_min_trade_usd", "exec_max_order_usd", "new_money_start", "exec_cross", "exec_gap_wait_pct")},
            "strategies": [{"id": x.id, "name": x.name, "color": x.color, "family": x.family, "override": x.row.get("exec") or {},
                            "type_defaults": x.EXEC_DEFAULTS, "effective": execution.exec_cfg(x), "text": execution.describe_cfg(execution.exec_cfg(x))}
                           for x in strats],
            "fractional": fractional_view(s), "calendar": calendar(), "timeline": timeline()}


def fractional_view(s=None):
    s = s if s is not None else db.get_settings()
    out = {}
    for m in ("live", "test", "paper"):
        st = execution.fractional_setting(m, s)
        lim = testtrade.fraction_status(m).get("LIMIT") if m != "paper" else None
        out[m] = {"on": st["on"], "source": st["source"], "value": s.get(f"exec_fractional_{m}") or "",
                  "test": ({"ok": bool(lim.get("ok")), "at": lim.get("at"), "symbol": lim.get("symbol")} if lim else None),
                  "refused": execution.fraction_refused(m)}
    return out


def calendar():
    out = []
    today = datetime.now(NY).date()
    for d in sorted(mh.HOLIDAYS | mh.EARLY_CLOSE):
        if today <= d <= today + timedelta(days=120):
            out.append({"date": d.strftime("%a %d %b %Y"), "kind": "early close" if d in mh.EARLY_CLOSE else "closed"})
    return out


def timeline():
    """Tonight in Bangkok time: US session band, queued plans, 4H closes, regime decision."""
    now = md.now_utc()
    start = now.astimezone(TZ).replace(hour=18, minute=0, second=0, microsecond=0)
    if now.astimezone(TZ).hour < 6:
        start -= timedelta(days=1)
    end = start + timedelta(hours=12)
    out = {"start": int(start.timestamp()), "end": int(end.timestamp()), "session": None, "items": [], "marks": []}
    d = start.astimezone(NY).date()
    for k in (0, 1):
        b = mh.session_bounds(d + timedelta(days=k), "CORE")
        if b and b[1] > start and b[0] < end:
            out["session"] = [int(b[0].timestamp()), int(b[1].timestamp())]
            break
    for mode in brokers.enabled_modes():
        for p in execution.plans_view(mode, limit=20):
            if p["status"] != "active" or not p["window"]:
                continue
            out["items"].append({"from": p["window"][0], "to": p["window"][1] + int((p["interval_min"] or 10) * 60),
                                 "label": f"{p['name'].split(' · ')[0]} · {p['lots']} lots", "color": p["color"], "mode": mode})
    t = start
    for _ in range(6):
        ne = metals.next_bar_end(t)
        if not ne or ne > end.timestamp():
            break
        out["marks"].append({"t": ne, "label": "4H " + datetime.fromtimestamp(ne, TZ).strftime("%H:%M")})
        t = datetime.fromtimestamp(ne + 60, timezone.utc)
    return out
