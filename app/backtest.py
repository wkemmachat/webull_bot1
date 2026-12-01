"""Backtest: run a strategy's own code over past prices and simulate what the bot would have held.

The signals come from exactly the code that trades (strategy.frame / strategy.compute), on the same bars the bot uses.
What is simulated (money starts at $10,000):
  * Daily strategies (QLD regime, 2x Semis, QLD + Trend + bear-dip): decided on the US close, traded at the NEXT
    open (like the research and the bot), rebalanced when a holding drifts more than the rebalance band.
  * 4H metals strategies: the signal is known when a 4H futures bar closes (+ Yahoo's delay); the trade happens at the
    bot's real start time (entries not before the Execution start time, e.g. 22:00 Bangkok; exits as soon as the US
    market is open), spread over the strategy's lots, priced from hourly ETF bars.
  * Prices are total return (dividends included), so T-bill ETFs earn their interest. Every trade pays the fee set in
    Settings → Backtest (default 0.11% per side: Webull Thailand charges 0.10% + 7% VAT = 0.107%, no minimum).
  * Not simulated: partial fills, the money guard, add/withdraw.
  * 20 years: the 2x ETFs started in 2006–2007 (QLD Jun 2006, ROM Jan 2007, USD Feb 2007) and BIL in May 2007. Before
    that, from Jan 2006, their daily prices are built from the index (2 × QQQ / IYW / SMH daily move minus the fund's
    0.95% fee and the cost of borrowing the second 1×; BIL = the T-bill rate), chained back from the first real close.
    So every daily strategy has a full 20 years; the result marks where real prices begin.
Results are cached in memory until the data or the settings change.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import db, marketdata as md, markethours as mh, metals
from . import strategies as S

log = logging.getLogger("backtest")
NY = ZoneInfo("America/New_York")
COST = 0.0011                     # default: Webull TH 0.10% commission + 7% VAT = 0.107% per side, rounded up
COST_MAX = 0.02
START_CASH = 10_000.0
REFRESH_S = 12 * 3600
RANGES = [("1Y", 1), ("3Y", 3), ("5Y", 5), ("10Y", 10), ("MAX", None)]
INDEX_FOR_METAL = {"GC": "GLD", "SI": "SLV"}
RF_SYMBOL = "BIL"
_cache: dict = {}
_lock = threading.Lock()

# Headline numbers of the research behind each default strategy (Docs → The strategies). One file holds them for
# the backtest, the expected returns and the docs: app/research/expected.json (reviewed once a year).
RESEARCH = {k: v["research"] for k, v in json.loads((Path(__file__).parent / "research" / "expected.json").read_text(encoding="utf-8"))
            ["strategies"].items() if v.get("research")}


class BacktestError(Exception):
    pass


# ---------------------------------------------------------------- data
def _yf():
    import yfinance as yf
    return yf


def _store(sym, tf, df, replace):
    rows = [(sym, tf, int(t.timestamp()), float(o), float(h), float(l), float(c), float(v or 0))
            for t, o, h, l, c, v in zip(df.index, df["o"].values, df["h"].values, df["l"].values, df["c"].values, df["v"].values)]
    with db.tx() as c:
        if replace:
            c.execute("DELETE FROM bars WHERE symbol=? AND tf=?", (sym, tf))
        c.executemany("INSERT INTO bars(symbol,tf,t,o,h,l,c,v) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol,tf,t) DO UPDATE "
                      "SET o=excluded.o,h=excluded.h,l=excluded.l,c=excluded.c,v=excluded.v", rows)
    db.set_state(f"bt_upd:{sym}:{tf}", int(time.time()))


def _fresh(sym, tf):
    return time.time() - (db.get_state(f"bt_upd:{sym}:{tf}") or 0) < REFRESH_S


def _norm(h, daily):
    h = h.rename(columns={"Open": "o", "High": "h", "Low": "l", "Close": "c", "Volume": "v"})
    if daily:
        h.index = pd.to_datetime([d.strftime("%Y-%m-%d") for d in h.index]).tz_localize("UTC")
    else:
        idx = h.index if h.index.tz is not None else h.index.tz_localize("America/New_York")
        h.index = idx.tz_convert("UTC")
    h = h[["o", "h", "l", "c", "v"]].astype(float)
    return h[(h.c > 0)].dropna(subset=["o", "c"])


# ---------------------------------------------------------------- 20 years: prices before an ETF existed
SYNTH = {"QLD": "QQQ", "USD": "SMH", "ROM": "IYW", "TECS": "IYW", "REW": "IYW", "QID": "QQQ"}   # leveraged ETF ← its index
SYNTH_LEV = {"TECS": -3.0, "REW": -2.0, "QID": -2.0}   # leverage when not 2x (TECS −3x tech from Dec 2008, REW −2x tech, QID −2x Nasdaq-100)
SYNTH_FROM = date(2006, 1, 3)               # with a year of indicator warm-up the backtests start about Oct 2006
SYNTH_FEE_Y = 0.0095
TBILL_Y = {2004: 0.014, 2005: 0.031, 2006: 0.047, 2007: 0.044}


def _tbill(y):
    return TBILL_Y.get(y, 0.04)


def lever_back(real: pd.DataFrame, idx: pd.DataFrame, lev=2.0, start=SYNTH_FROM) -> pd.DataFrame:
    """Daily bars of a 2x ETF before its first real bar, built from its index and chained back from the ETF's first
    close: each day 2 × the index move minus the fee and the borrowing cost of the extra 1×."""
    if real is None or real.empty or idx is None or idx.empty:
        return real
    first = real.index[0]
    u = idx[(idx.index >= pd.Timestamp(start).tz_localize("UTC")) & (idx.index <= first)]
    if len(u) < 2 or u.index[-1] != first:
        return real
    c = np.empty(len(u))
    c[-1] = float(real["c"].iloc[0])
    uc = u["c"].values.astype(float)
    for i in range(len(u) - 1, 0, -1):
        r = uc[i] / uc[i - 1] - 1
        drag = (SYNTH_FEE_Y + (lev - 1) * _tbill(u.index[i].year)) / 252
        c[i - 1] = c[i] / (1 + lev * r - drag)
    rows = []
    for i in range(len(u) - 1):
        if i == 0:
            o = h = lo = c[0]
        else:
            pc, upc = c[i - 1], uc[i - 1]
            o = pc * (1 + lev * (float(u["o"].iloc[i]) / upc - 1))
            h = pc * (1 + lev * (float(u["h"].iloc[i]) / upc - 1))
            lo = pc * (1 + lev * (float(u["l"].iloc[i]) / upc - 1))
        rows.append((u.index[i], o, max(h, lo, o, c[i]), min(h, lo, o, c[i]), c[i], 0.0))     # an inverse ETF's high is the index's low
    syn = pd.DataFrame(rows, columns=["t", "o", "h", "l", "c", "v"]).set_index("t")
    return pd.concat([syn, real])


def tbill_back(real: pd.DataFrame, cal: pd.DataFrame, start=SYNTH_FROM) -> pd.DataFrame:
    """BIL before May 2007: it grows at the T-bill rate (on the trading days of `cal`)."""
    if real is None or real.empty or cal is None or cal.empty:
        return real
    first = real.index[0]
    days = [t for t in cal.index if pd.Timestamp(start).tz_localize("UTC") <= t < first]
    if not days:
        return real
    v, out = float(real["c"].iloc[0]), []
    for t in reversed(days):
        v = v / (1 + _tbill(t.year) / 252)
        out.append((t, v, v, v, v, 0.0))
    syn = pd.DataFrame(out[::-1], columns=["t", "o", "h", "l", "c", "v"]).set_index("t")
    return pd.concat([syn, real])


def extended(sym, df, raw=False) -> pd.DataFrame:
    """sym's daily bars with the years before it existed filled in (see SYNTH). raw: unadjusted bars (signals)."""
    if sym in SYNTH:
        base = md.load(SYNTH[sym], "1d") if raw else daily_tr(SYNTH[sym])
        return lever_back(df, base, SYNTH_LEV.get(sym, 2.0))
    if sym == RF_SYMBOL and not raw:
        return tbill_back(df, daily_tr("QQQ"))
    return df


def real_from(sym, df) -> str | None:
    """First day of real prices when earlier ones were built (else None)."""
    if sym in SYNTH or sym == RF_SYMBOL:
        r = _raw_tr(sym)
        if r is not None and not r.empty and not df.empty and r.index[0] > df.index[0]:
            return str(r.index[0].date())
    return None


def daily_tr(sym) -> pd.DataFrame:
    """Daily total-return bars, with the years before a 2x ETF (or BIL) existed built from its index (see SYNTH)."""
    return extended(sym, _raw_tr(sym))


def _raw_tr(sym) -> pd.DataFrame:
    """Daily bars adjusted for splits AND dividends (total return). Downloaded in full (dividends rescale the past)."""
    if md.source() == "csv":
        try:
            return md._csv(sym, "1d")
        except Exception:
            return pd.DataFrame(columns=["o", "h", "l", "c", "v"])
    if not _fresh(sym, "1dtr"):
        try:
            h = _yf().Ticker(md.yahoo_ticker(sym)).history(period="max", interval="1d", auto_adjust=True, actions=False)
            if h is not None and not h.empty:
                _store(sym, "1dtr", _norm(h, True), replace=True)
        except Exception as e:
            log.warning("backtest daily %s: %s", sym, e)
    return md.load(sym, "1dtr")


def hourly_etf(sym) -> pd.DataFrame:
    """Hourly ETF bars of the last ~2 years (Yahoo's limit), for the intraday fill prices of the metals strategies."""
    if md.source() == "csv":
        return pd.DataFrame(columns=["o", "h", "l", "c", "v"])
    if not _fresh(sym, "1h"):
        try:
            h = _yf().Ticker(sym).history(period="729d", interval="1h", auto_adjust=False, prepost=False, actions=False)
            if h is not None and not h.empty:
                _store(sym, "1h", _norm(h, False), replace=False)
        except Exception as e:
            log.warning("backtest hourly %s: %s", sym, e)
    return md.load(sym, "1h")


def ensure_signal_history(sym):
    """The daily signal index needs a long history (the bot itself keeps ~6 years): download it all once a day."""
    if md.source() == "csv" or _fresh(sym, "1dmax"):
        return
    try:
        h = _yf().Ticker(md.yahoo_ticker(sym)).history(period="max", interval="1d", auto_adjust=False, actions=False)
        if h is not None and not h.empty:
            _store(sym, "1d", _norm(h, True), replace=False)
            db.set_state(f"bt_upd:{sym}:1dmax", int(time.time()))
    except Exception as e:
        log.warning("backtest signal history %s: %s", sym, e)


# ---------------------------------------------------------------- prices during a day
class Prices:
    """Daily total-return bars per symbol + optional hourly bars for prices at a given moment of a US session."""

    def __init__(self, daily: dict, hourly: dict | None = None):
        self.d = {}
        for s, df in daily.items():
            if df is None or df.empty:
                continue
            self.d[s] = _oc(df)
        self.h = {}
        for s, df in (hourly or {}).items():
            if df is None or df.empty:
                continue
            g = {}
            ny = df.index.tz_convert(NY)
            for t, tn, r in zip(df.index, ny, df.itertuples()):
                g.setdefault(tn.date(), []).append((t, float(r.o), float(r.c)))
            self.h[s] = g

    def has(self, s, day):
        return s in self.d and day in self.d[s]

    def open(self, s, day):
        return self.d[s][day][0]

    def close(self, s, day):
        return self.d[s][day][1]

    def at(self, s, t):
        """Price (on the total-return scale) at moment t of a US session."""
        tn = pd.Timestamp(t).tz_convert(NY)
        day = tn.date()
        o, c = self.d[s][day]
        bars = self.h.get(s, {}).get(day)
        if bars:
            last_raw = bars[-1][2]
            pick = bars[0]
            for b in bars:
                if b[0] <= t:
                    pick = b
            frac = min(1.0, max(0.0, (pd.Timestamp(t) - pick[0]).total_seconds() / 3600))
            raw = pick[1] + (pick[2] - pick[1]) * frac
            return c * raw / last_raw if last_raw else c
        b = mh.session_bounds(day, "CORE")
        if not b:
            return c
        f = min(1.0, max(0.0, (pd.Timestamp(t) - pd.Timestamp(b[0])).total_seconds() / (pd.Timestamp(b[1]) - pd.Timestamp(b[0])).total_seconds()))
        return o + (c - o) * f


# ---------------------------------------------------------------- the account being simulated
class Book:
    def __init__(self, cost=COST):
        self.cash, self.sh, self.cost, self.trades, self.fees = START_CASH, {}, cost, [], 0.0

    def value(self, px):
        return self.cash + sum(q * px[s] for s, q in self.sh.items() if q)

    def weights(self, px):
        v = self.value(px)
        return {s: q * px[s] / v for s, q in self.sh.items() if q} if v > 0 else {}

    def rebalance(self, target, px, t, why, kind):
        v = self.value(px)
        before = {s: round(w, 4) for s, w in self.weights(px).items() if w > 0.0005}
        traded = 0.0
        for s in set(self.sh) | set(target):
            want = target.get(s, 0.0) * v / px[s]
            dq = want - self.sh.get(s, 0.0)
            if abs(dq * px[s]) < 0.01:
                continue
            traded += abs(dq * px[s])
            self.cash -= dq * px[s]
            self.sh[s] = want
        fee = traded * self.cost
        self.cash -= fee
        self.fees += fee
        self.sh = {s: q for s, q in self.sh.items() if abs(q) > 1e-12}
        self.trades.append({"t": int(pd.Timestamp(t).timestamp()), "kind": kind, "why": why, "from": before,
                            "to": {s: round(w, 4) for s, w in target.items() if w > 0.0005},
                            "prices": {s: round(px[s], 4) for s in set(before) | set(target) if s in px}, "value": round(v - fee, 2)})


# ---------------------------------------------------------------- daily strategies
def _run_daily(strat, now, cost, delay=0):
    p = strat.params
    sig = p.get("signal") or p["trade"]                 # Trend + IBS-dip reads its signal from the traded ETF itself
    for s in (strat.history_symbols() if hasattr(strat, "history_symbols") else [sig]):
        ensure_signal_history(s)
    early = {}
    for s in {sig} | set(strat.history_symbols() if hasattr(strat, "history_symbols") else []):
        if s in SYNTH:
            ensure_signal_history(SYNTH[s])
            raw = md.load(s, "1d")
            ext = extended(s, raw, raw=True)
            if ext is not None and len(ext) > len(raw):
                early[s] = ext
    md.set_early(early or None)
    try:
        fr = strat.frame(now)
    finally:
        md.set_early(None)
    fr = fr[fr["state"] != ""]
    sized = "size" in fr.columns                        # position size decided by the strategy (volatility cap)
    sizes = {pd.Timestamp(t).date(): float(v) for t, v in zip(fr.index, fr["size"].values)} if sized else {}
    extra = strat.bench_extra() if hasattr(strat, "bench_extra") else []
    syms = [s for s in strat.trade_symbols() if s]
    daily = {s: daily_tr(s) for s in set(syms) | {sig, RF_SYMBOL} | set(extra)}
    for s in syms:
        if daily[s] is None or daily[s].empty:
            raise BacktestError(f"No price history for {s}")
    P = Prices(daily)
    trade = p["trade"]
    days = [pd.Timestamp(t).date() for t in daily[trade].index]
    first = max(min(P.d[s]) for s in syms)
    states = {pd.Timestamp(t).date(): s for t, s in zip(fr.index, fr["state"].values)}
    days = [d for d in days if d >= first and d in states and all(P.has(s, d) for s in syms)]
    if len(days) < 30:
        raise BacktestError("Not enough overlapping history yet")
    band = strat.rebalance_band()
    B = Book(cost)
    eq, expo, held_state = [], [], []
    pending, last_state, last_target = None, None, None
    due = 0                                          # stress test: `delay` extra days before an order fills (0 = the next open)
    for i, d in enumerate(days):
        if pending is not None and i >= due:
            px = {s: P.open(s, d) for s in syms}
            B.rebalance(pending[0], px, datetime.combine(d, datetime.min.time(), NY).replace(hour=9, minute=30), pending[1], pending[2])
            pending = None
        pxc = {s: P.close(s, d) for s in syms}
        v = B.value(pxc)
        eq.append(v)
        w = B.weights(pxc)
        hs = strat.hedge_sym() if hasattr(strat, "hedge_sym") else ""
        expo.append(w.get(trade, 0.0) + (w.get(hs, 0.0) if hs else 0.0))    # a bear hedge counts as money at work
        st = states[d]
        held_state.append(st)
        if hasattr(strat, "target_at"):              # split mixes: the day's target straight from the frame
            target = strat.target_at(d, st, sizes.get(d))
        else:
            target = strat.target_for(st, sizes[d]) if sized else strat.target_for(st)
        if target != last_target:                    # like the bot: a plan only when the target changes (trend ↔ dip: no trade)
            kind = "START" if last_target is None else ("BUY" if target.get(trade, 0) > last_target.get(trade, 0) else "SELL")
            why = f"{sig} close {fr.loc[pd.Timestamp(d).tz_localize('UTC'), 'c']:,.2f}: state {last_state or 'start'} → {st}"
            if last_state is not None:
                try:
                    why = strat.why(fr, fr.index.get_loc(pd.Timestamp(d).tz_localize("UTC")))
                except Exception:
                    pass
            pending = (target, why, kind)
            due = i + 1 + delay
            last_target = target
        last_state = st
        if pending is not None and pending[2] != "REBALANCE":
            continue
        if pending is None and w and max(abs(w.get(k, 0.0) - target.get(k, 0.0)) for k in set(w) | set(target)) > band:
            pending = (target, f"rebalance: a holding drifted more than {band * 100:g}% from its target", "REBALANCE")
            due = i + 1 + delay                      # a rebalance already waiting keeps its day (matters only when late)
    built = {s: real_from(s, daily[s]) for s in set(syms) | {sig}}
    built = {s: d for s, d in built.items() if d and d > str(days[0])}
    return {"days": days, "eq": eq, "expo": expo, "trades": B.trades, "fees": B.fees, "state": held_state,
            "built": built,
            "bench": {trade: daily[trade], sig: daily[sig], **{s: daily[s] for s in extra if daily.get(s) is not None and not daily[s].empty}},
            "rf": daily.get(RF_SYMBOL), "main": trade, "index": extra[0] if extra else sig,
            "data_from": str(days[0]), "data_note": f"{sig} daily bars (signal) · {', '.join(syms)} daily total-return prices"
                                                     + (f" · size from {p['vol_symbol']} volatility" if sized and p.get("vol_symbol") else "")
                                                     + ("".join(f" · {s} before {d}: built from {SYNTH.get(s, 'the T-bill rate')}"
                                                                + (f" × {SYNTH_LEV.get(s, 2.0):g}" if s in SYNTH else "") for s, d in sorted(built.items())))}


# ---------------------------------------------------------------- 4H metals strategies
def _exec_start(want, avail, cfg):
    sess = cfg.get("session") or "CORE"
    if want:
        return mh.start_time(avail, cfg["start_mode"], cfg["start_time"], sess)
    if cfg.get("exit_mode", "asap") == "asap":
        return mh.next_open(avail, sess)
    return mh.start_time(avail, cfg["start_mode"], cfg["start_time"], sess)


METAL_NAME = {"GC": "gold", "SI": "silver"}


def _run_metals(strat, now, cost, cfg, late=0):
    """The metals backtest on the long history: before the bot's own Yahoo futures bars (about 2 years), OANDA hourly spot
    from 2006, scaled to the futures price at the join (metals.long_history; live signals never use it)."""
    with metals.long_history():
        r = _run_metals_bars(strat, now, cost, cfg, late)
        first = (metals.series(strat.sym, now) or {}).get("first_real")
    if first is not None:
        d0 = pd.Timestamp(first).tz_convert(NY).date()
        if r["days"] and d0 > r["days"][0]:
            r["built"] = {f"{strat.sym}=F": str(d0)}
            r["built_from"] = f"OANDA hourly spot {METAL_NAME.get(strat.sym, strat.sym)}, scaled to the futures price"
            r["data_note"] = (f"{strat.sym}=F hourly futures → 4H bars from {d0} (Yahoo keeps about 2 years); before that OANDA "
                              f"hourly spot {METAL_NAME.get(strat.sym, strat.sym)} from 2006, scaled to the futures price · "
                              f"{', '.join(r['syms'])} daily total-return prices (hourly where Yahoo has them)")
    return r


def _run_metals_bars(strat, now, cost, cfg, late=0):
    p = strat.params
    se = metals.series(strat.sym, now)
    adj4, raw4 = se["adj4"], se["raw4"]
    if len(adj4) < strat.warmup() + 20:
        raise BacktestError(f"Not enough 4H bars yet ({len(adj4)})")
    res = strat.compute(adj4)
    want = res["want"].values
    ends = pd.to_datetime(raw4["end"], utc=True)
    delay = timedelta(minutes=metals.delay_min() + 2, hours=4 * late)   # stress test: `late` 4H bars later
    etf, cash = p["etf"], p["cash_etf"]
    syms = [s for s in (etf, cash) if s]
    tmap = None
    if hasattr(strat, "bar_targets"):            # sized or two-ETF targets (metal_trend_sized): one code per distinct target
        keys, codes = {}, []
        for t in strat.bar_targets(res):
            codes.append(keys.setdefault(json.dumps(t, sort_keys=True), len(keys)))
        tmap = {v: json.loads(k) for k, v in keys.items()}
        want = np.array(codes)
        syms = list(dict.fromkeys(syms + [s for t in tmap.values() for s in t]))
    idx_sym = INDEX_FOR_METAL.get(strat.sym)
    daily = {s: daily_tr(s) for s in set(syms) | {RF_SYMBOL, idx_sym} if s}
    for s in syms:
        if daily[s] is None or daily[s].empty:
            raise BacktestError(f"No price history for {s}")
    hourly = {s: hourly_etf(s) for s in syms}
    P = Prices({s: daily[s] for s in syms}, hourly)
    w0 = strat.warmup()
    t0 = ends.iloc[w0]
    target_long = {etf: round(1 - strat.buffer(), 4)}
    target_flat = strat.cash_target()
    lots, interval = int(cfg.get("lots") or 10), float(cfg.get("interval_min") or 10)
    # decisions: when each new signal can be acted on
    dec = []
    for i in range(w0, len(want)):
        if i == w0 or want[i] != want[i - 1]:
            dec.append((ends.iloc[i] + delay, int(want[i]), i))
    B = Book(cost)
    held = None
    fills = []
    k = 0
    while k < len(dec):
        avail, w, i = dec[k]
        if held is not None and w == held:
            k += 1
            continue
        if tmap is None:
            entry = bool(w)
        else:                                       # buys (any weight up) wait for the entry time; pure sells go at once
            was = tmap[held] if held is not None else {}
            entry = any(v > was.get(s2, 0.0) + 1e-9 for s2, v in tmap[w].items())
        start = _exec_start(entry, avail, cfg)
        j = k
        while j + 1 < len(dec) and dec[j + 1][0] <= start:        # a newer signal arrived before the orders went out
            j += 1
        if j != k:
            k = j
            continue
        times = mh.spread_lots(start, lots, interval, cfg.get("session") or "CORE")
        if times[-1] > pd.Timestamp(now):
            break
        fills.append((start, times, w, i, entry))
        held = w
        k += 1
    # walk the trading days, applying fills in time order
    first_day = pd.Timestamp(t0).tz_convert(NY).date()
    days = [pd.Timestamp(t).date() for t in daily[etf].index]
    days = [d for d in days if d >= first_day and all(P.has(s, d) for s in syms)]
    if len(days) < 20:
        raise BacktestError("Not enough overlapping ETF history yet")
    eq, expo, st = [], [], []
    fi = 0
    cur = None
    band = strat.rebalance_band()
    drift = False
    for d in days:
        # sized targets (below 99%) drift: like the bot, rebalance when a holding is more than the band off its target
        if drift and cur is not None and not (fi < len(fills) and pd.Timestamp(fills[fi][0]).tz_convert(NY).date() <= d):
            B.rebalance(tmap[cur], {s: P.open(s, d) for s in syms}, datetime.combine(d, datetime.min.time(), NY).replace(hour=9, minute=30),
                        f"rebalance: a holding drifted more than {band * 100:g}% from its target", "REBALANCE")
        drift = False
        while fi < len(fills) and pd.Timestamp(fills[fi][0]).tz_convert(NY).date() <= d:
            start, times, w, i, entry = fills[fi]
            fd = pd.Timestamp(start).tz_convert(NY).date()
            if fd == d:
                ok_times = [t for t in times if pd.Timestamp(t).tz_convert(NY).date() == d] or [start]
                px = {s: float(np.mean([P.at(s, t) for t in ok_times])) for s in syms}
            else:                                   # the start day is missing from the ETF data: use this day's open
                px = {s: P.open(s, d) for s in syms}
            if True:
                if all(s in px for s in syms):
                    why = strat.reason(res, i, float(se["factor4"].iloc[i]), raw4)
                    tgt = (target_long if w else target_flat) if tmap is None else tmap[w]
                    B.rebalance(tgt, px, start, why, "BUY" if entry else ("SELL" if cur is not None else "START"))
                    cur = w
            fi += 1
        pxc = {s: P.close(s, d) for s in syms}
        eq.append(B.value(pxc))
        if tmap is not None and cur is not None:
            wd, tg = B.weights(pxc), tmap[cur]
            drift = bool(wd) and max(abs(wd.get(s2, 0.0) - tg.get(s2, 0.0)) for s2 in set(wd) | set(tg)) > band
        if tmap is None:
            expo.append(B.weights(pxc).get(etf, 0.0))
            st.append("long" if cur else "flat")
        else:
            expo.append(sum(v for s2, v in B.weights(pxc).items() if s2 != cash))
            st.append("long" if cur is not None and any(v > 0 for v in tmap[cur].values()) else "flat")
    bench = {etf: daily[etf]}
    if idx_sym and daily.get(idx_sym) is not None and not daily[idx_sym].empty:
        bench[idx_sym] = daily[idx_sym]
    return {"days": days, "eq": eq, "expo": expo, "trades": B.trades, "fees": B.fees, "state": st, "bench": bench,
            "rf": daily.get(RF_SYMBOL), "main": etf, "index": idx_sym if idx_sym in bench else None,
            "data_from": str(days[0]), "syms": syms,
            "data_note": f"{strat.sym}=F hourly futures → 4H bars (Yahoo keeps about 2 years) · {', '.join(syms)} hourly + daily total-return prices"}


# ---------------------------------------------------------------- momentum basket (C2-7)
COST_2X_SPREAD, COST_2X_MODEL_Y = 0.0005, 0.069   # single-stock 2x ETFs: wider spread on top of the fee · modelled 2x yearly drag


def _oc(df):
    """{day: (open, close)}, read straight from the columns (a per-row pandas loop was most of a backtest's time)."""
    if df is None or df.empty:
        return {}
    idx = df.index
    if isinstance(idx, pd.DatetimeIndex):
        days = idx.date.tolist()
    elif type(idx[0]) is date:
        days = list(idx)
    else:
        days = [pd.Timestamp(t).date() for t in idx]
    return dict(zip(days, zip(df["o"].to_numpy(float).tolist(), df["c"].to_numpy(float).tolist())))


def _run_basket(strat, now, cost, delay=0):
    from . import basket
    p = strat.params
    sig = p["signal"]
    ensure_signal_history(sig)
    fr = strat.frame(now)
    fr = fr[fr["state"] != ""]
    states = {pd.Timestamp(t).date(): s for t, s in zip(fr.index, fr["state"].values)}
    R = basket.ranks()
    weeks = sorted(R["week"].unique())
    if not weeks:
        raise BacktestError("No Nasdaq-100 ranking data")
    pool_syms = sorted(set(R.loc[R["rank"] <= p["pool"], "symbol"]))
    stock = {s: _oc(basket.prices(s)) for s in pool_syms}
    park = strat.parking()
    lev2 = p["leverage"] == "2x"
    emap = strat.etf_map() if lev2 else {}
    daily = {s: daily_tr(s) for s in set(park) | {RF_SYMBOL, sig, "QLD"}}
    pk = {s: _oc(daily.get(s)) for s in park}
    if "SGOV" in pk and RF_SYMBOL in daily:                 # SGOV exists only since 2020: T-bills via BIL before
        bil = _oc(daily[RF_SYMBOL])
        pk["SGOV"] = {**{d: v for d, v in bil.items() if not pk["SGOV"] or d < min(pk["SGOV"])}, **pk["SGOV"]}
    rf = _oc(daily.get(RF_SYMBOL))
    real = {}
    for st_, etf in emap.items():
        if st_ in stock:
            e = _oc(daily_tr(etf))
            if len(e) > 12:
                d0 = sorted(e)[10]                         # used from 10 trading days after launch (as the research)
                real[st_] = (etf, d0, e)
    days = [pd.Timestamp(t).date() for t in fr.index]
    days = [d for d in days if d > weeks[0] and all(d in pk[s] for s in pk)]
    if len(days) < 30:
        raise BacktestError("Not enough overlapping history yet")
    picks_cache = {}

    def picks_for(d):
        w = max(x for x in weeks if x <= d)
        if w not in picks_cache:
            picks_cache[w] = basket.momentum_list(d, p["pool"], p["hold"], p["lookback"])[1]
        return picks_cache[w]

    def name(s):
        return emap.get(s, s) if lev2 else s

    def ret(s, d, prev, part):
        """Return of holding stock s (through its instrument) over part 'on' (prev close → open) or 'id' (open → close)."""
        if s in real and d >= real[s][1] and d in real[s][2] and prev in real[s][2]:
            o, c = real[s][2][d]
            return (o / real[s][2][prev][1] - 1) if part == "on" else (c / o - 1)
        px = stock[s]
        if d not in px:
            return None
        o, c = px[d]
        base = px[prev][1] if prev in px else last_c.get(s)
        if part == "on" and not base:
            return None
        r = (o / base - 1) if part == "on" else (c / o - 1)
        if not lev2 or s not in emap:
            return r
        rfd = (rf[d][1] / rf[prev][1] - 1) if (d in rf and prev in rf) else 0.04 / 252
        return 2 * r if part == "on" else 2 * r - (rfd + COST_2X_MODEL_Y / 252)

    def cost_of(s):
        return cost + COST_2X_SPREAD if (lev2 and s in emap and s not in park) else cost

    last_day = {s: max(v) for s, v in stock.items() if v}
    last_c = {}                                             # last close seen of each stock (bridges a missing day)

    def delisted(s, d):
        """No price on day d: delisted (sold at the last close) only if the stock never trades again."""
        return d >= last_day.get(s, d)

    pos, cash, fees, trades = {}, START_CASH, 0.0, []
    eq, expo, sts = [], [], []
    pending, last_on, held_list = None, None, None
    due = 0                                                 # stress test: `delay` extra days before an order fills
    buf = strat.buffer()
    hold = max(1, p["hold"])
    for i, d in enumerate(days):
        prev = days[i - 1] if i else None
        if prev:
            for s in list(pos):
                r = ret(s, d, prev, "on") if s not in park else (pk[s][d][0] / pk[s][prev][1] - 1 if prev in pk[s] else 0.0)
                if r is None:
                    if s not in park and delisted(s, d):        # no price any more (delisted): sold at the last close
                        cash += pos.pop(s)
                    continue                                # a missing day (holiday, data gap): held unchanged
                pos[s] *= 1 + r
        if pending is not None and i >= due:
            before = {name(k) if k not in park else k: v for k, v in pos.items()}
            E = cash + sum(pos.values())
            on, lst, why, kind = pending
            for s in [k for k in pos if k not in park and (not on or k not in lst)]:
                fee = pos[s] * cost_of(s)
                cash += pos.pop(s) - fee
                fees += fee
            old_park = {k: pos.pop(k) for k in list(pos) if k in park}
            cash += sum(old_park.values())
            if on:
                for s in lst:
                    if s in pos:
                        continue
                    amt = min(E * (1 - buf) / hold, cash - buf * E)
                    if amt <= 1:
                        break
                    fee = amt * cost_of(s)
                    pos[s] = amt - fee
                    cash -= amt
                    fees += fee
            spare = max(0.0, cash - buf * E)
            tot = sum(park.values()) or 1
            for k, w in park.items():
                new = spare * w / tot
                fee = abs(new - old_park.get(k, 0.0)) * cost
                pos[k] = new - fee
                cash -= new
                fees += fee
            E2 = cash + sum(pos.values())
            trades.append({"t": int(pd.Timestamp(datetime.combine(d, datetime.min.time())).tz_localize(NY).replace(hour=9, minute=30).timestamp()),
                           "kind": kind, "why": why, "from": {k: round(v / E, 4) for k, v in before.items() if v / E > 0.0005},
                           "to": {(name(k) if k not in park else k): round(v / E2, 4) for k, v in pos.items() if v / E2 > 0.0005},
                           "prices": {}, "value": round(E2, 2)})
            pending = None
        for s in list(pos):
            if s in park:
                o, c = pk[s][d]
                pos[s] *= c / o
            else:
                r = ret(s, d, d, "id") if d in stock.get(s, {}) or s in real else None
                if r is None:
                    if delisted(s, d):
                        cash += pos.pop(s)
                    continue
                pos[s] *= 1 + r
        for s in stock:
            if d in stock[s]:
                last_c[s] = stock[s][d][1]
        E = cash + sum(pos.values())
        eq.append(E)
        expo.append(sum(v for k, v in pos.items() if k not in park) / E if E > 0 else 0.0)
        stt = states.get(d, "out")
        sts.append(stt)
        on = stt in ("trend", "dip")
        lst = picks_for(d) if on else []
        held_stocks = {k for k in pos if k not in park}
        if last_on is None or on != last_on:
            kind = "START" if last_on is None else ("BUY" if on else "SELL")
            try:
                why = strat.why(fr, fr.index.get_loc(pd.Timestamp(d).tz_localize("UTC"))) if last_on is not None else f"start · signal {stt}"
            except Exception:
                why = f"signal {stt}"
            pending, due = (on, lst, why, kind), i + 1 + delay
        elif on and set(lst) != held_stocks and (pending is None or (pending[0], list(pending[1])) != (on, list(lst))):
            gone, new = sorted(held_stocks - set(lst)), sorted(set(lst) - held_stocks)
            pending = (on, lst, f"list change: out {', '.join(name(x) for x in gone) or '—'} · in {', '.join(name(x) for x in new) or '—'}", "LIST")
            due = i + 1 + delay                             # the same list already waiting keeps its day
        last_on = on
        held_list = lst
    bench = {sig: daily[sig]}
    if lev2 and daily.get("QLD") is not None and not daily["QLD"].empty:
        bench["QLD"] = daily["QLD"]
    note = ("Nasdaq-100 weekly ranking: research file (Oct 2016 – Oct 2026), then the bot's own · stock prices: research "
            "(Alpaca, total return) then Yahoo")
    if lev2:
        note += (" · 2x: real ETF prices from 10 trading days after launch, before that 2× the stock's daily move minus "
                 "T-bill + 6.9% a year; stocks without a 2x ETF held 1x")
    return {"days": days, "eq": eq, "expo": expo, "trades": trades, "fees": fees, "state": sts, "bench": bench,
            "rf": daily.get(RF_SYMBOL), "main": "stocks", "index": sig, "vs": "QLD" if "QLD" in bench else sig,
            "parking": list(park), "data_from": str(days[0]), "data_note": note,
            "holding": [name(s) for s in (held_list or [])]}


# ---------------------------------------------------------------- statistics
def _stats(t, v, rf=None, expo=None):
    v = np.asarray(v, dtype=float)
    if len(v) < 2 or v[0] <= 0:
        return None
    r = v[1:] / v[:-1] - 1
    yrs = max((t[-1] - t[0]).days / 365.25, 1 / 365.25)
    total = v[-1] / v[0] - 1
    cagr = (v[-1] / v[0]) ** (1 / yrs) - 1 if v[-1] > 0 else -1.0
    peak = np.maximum.accumulate(v)
    dd = v / peak - 1
    k = int(np.argmin(dd))
    pk = int(np.argmax(v[:k + 1])) if k > 0 else 0
    rec = None
    if dd[k] < 0:
        after = np.where(v[k:] >= v[pk])[0]
        rec = t[k + after[0]] if len(after) else None
    ex = r - (rf if rf is not None and len(rf) == len(r) else 0)
    sd = float(np.std(r, ddof=1)) if len(r) > 2 else 0.0
    sharpe = float(np.mean(ex) / np.std(ex, ddof=1) * math.sqrt(252)) if len(r) > 2 and np.std(ex, ddof=1) > 0 else None
    out = {"from": str(t[0]), "to": str(t[-1]), "years": round(yrs, 2), "total": round(total * 100, 2), "cagr": round(cagr * 100, 2),
           "vol": round(sd * math.sqrt(252) * 100, 2), "sharpe": round(sharpe, 2) if sharpe is not None else None,
           "maxdd": round(float(dd[k]) * 100, 2), "dd_peak": str(t[pk]), "dd_trough": str(t[k]), "dd_recovered": str(rec) if rec else None,
           "end_value": round(float(v[-1] / v[0] * START_CASH), 2)}
    if expo is not None:
        out["exposure"] = round(float(np.mean(np.asarray(expo) > 0.005)) * 100, 1)
    return out


def _round_trips(trades, main, parking=None):
    """In → out pairs of the main (leveraged) ETF — or, for a basket, of any stock — with the result of each."""
    out, entry = [], None

    def isin(w):
        if parking is not None:
            return sum(v for k, v in w.items() if k not in parking) > 0.005
        return w.get(main, 0) > 0.005
    for tr in trades:
        was, now_ = isin(tr["from"]), isin(tr["to"])
        if not was and now_:
            entry = tr
        elif was and not now_ and entry:
            out.append({"in": entry["t"], "out": tr["t"], "ret": round((tr["value"] / entry["value"] - 1) * 100, 2),
                        "days": round((tr["t"] - entry["t"]) / 86400, 1)})
            entry = None
    return out


def _series_on(days, df):
    m = {pd.Timestamp(t).date(): float(c) for t, c in zip(df.index, df["c"].values)}
    out, last = [], None
    for d in days:
        last = m.get(d, last)
        out.append(last)
    first = next((x for x in out if x), None)
    return [None if x is None else x / first * START_CASH for x in out] if first else [None] * len(days)


def _build(strat, now, cost, delay=0):
    from . import execution
    cfg = execution.exec_cfg(strat)
    if hasattr(strat, "backtest_run"):                   # a strategy that trades inside the day (CWEB crash buys) simulates itself
        r = strat.backtest_run(now, cost, delay)
    elif strat.type == "momentum_basket":
        r = _run_basket(strat, now, cost, delay)
    elif strat.family == "regime":
        r = _run_daily(strat, now, cost, delay)
    else:
        r = _run_metals(strat, now, cost, cfg, late=delay)
    days, eq = r["days"], r["eq"]
    t = [int(datetime.combine(d, datetime.min.time(), timezone.utc).timestamp()) for d in days]
    strat_v = [x / eq[0] * START_CASH for x in eq]
    bench = {s: _series_on(days, df) for s, df in r["bench"].items()}
    rf = None
    if r.get("rf") is not None and not r["rf"].empty:
        rv = _series_on(days, r["rf"])
        if all(x is not None for x in rv):
            rf = np.asarray(rv[1:]) / np.asarray(rv[:-1]) - 1
    # per range
    stats, last = {}, days[-1]
    for key, yrs in RANGES:
        if yrs is None:
            i0 = 0
        else:
            cut = (pd.Timestamp(last) - pd.DateOffset(years=yrs)).date()
            if days[0] > cut + timedelta(days=20):
                continue
            i0 = next(i for i, d in enumerate(days) if d >= cut)
        dd_ = days[i0:]
        st = {"strategy": _stats(dd_, strat_v[i0:], rf[i0:] if rf is not None else None, r["expo"][i0:])}
        for s, v in bench.items():
            vv = v[i0:]
            if all(x is not None for x in vv):
                st[s] = _stats(dd_, vv, rf[i0:] if rf is not None else None)
        t0 = t[i0]
        trs = [x for x in r["trades"] if x["t"] >= t0 and x["kind"] != "START"]
        rts = [x for x in _round_trips(r["trades"], r["main"], r.get("parking")) if x["in"] >= t0]
        st["strategy"]["trades"] = len(trs)
        st["strategy"]["per_year"] = round(len(trs) / max(st["strategy"]["years"], 0.1), 1)
        st["strategy"]["round_trips"] = len(rts)
        st["strategy"]["win_rate"] = round(sum(1 for x in rts if x["ret"] > 0) / len(rts) * 100, 1) if rts else None
        st["strategy"]["avg_trip"] = round(float(np.mean([x["ret"] for x in rts])), 2) if rts else None
        stats[key] = st
    # calendar years
    years = []
    yset = sorted({d.year for d in days})
    for y in yset:
        ix = [i for i, d in enumerate(days) if d.year == y]
        i0 = ix[0] - 1 if ix[0] > 0 else ix[0]
        row = {"year": y, "partial": ix[0] == 0 or y == days[-1].year}
        row["strategy"] = round((strat_v[ix[-1]] / strat_v[i0] - 1) * 100, 2)
        for s, v in bench.items():
            if v[ix[-1]] is not None and v[i0] is not None:
                row[s] = round((v[ix[-1]] / v[i0] - 1) * 100, 2)
        years.append(row)
    peak = np.maximum.accumulate(np.asarray(strat_v))
    dd = (np.asarray(strat_v) / peak - 1) * 100
    return {"ok": True, "strategy": strat.id, "name": strat.name, "family": strat.family, "main": r["main"], "index": r["index"],
            "series": {"t": t, "strategy": [round(x, 2) for x in strat_v], "dd": [round(float(x), 2) for x in dd],
                       "expo": [round(float(x), 3) for x in r["expo"]],
                       "bench": {s: [None if x is None else round(x, 2) for x in v] for s, v in bench.items()}},
            "stats": stats, "ranges": [k for k, _ in RANGES if k in stats], "years": years,
            "trades": [x for x in r["trades"]][-1500:], "round_trips": _round_trips(r["trades"], r["main"], r.get("parking"))[-200:],
            "vs": r.get("vs") or r["main"], "parking": r.get("parking"), "holding": r.get("holding"),
            "fees": round(r["fees"], 2), "cost_pct": cost * 100, "cost_2x_pct": (cost + COST_2X_SPREAD) * 100, "data": {"from": r["data_from"], "to": str(days[-1]), "note": r["data_note"], "built": r.get("built") or {}, "built_from": r.get("built_from"),
                                                                          "source": md.source()},
            "exec": {k: cfg.get(k) for k in ("lots", "interval_min", "start_mode", "start_time", "exit_mode")},
            "generated_at": int(time.time())}


def _research(strat):
    r = RESEARCH.get(strat.id)
    if not r:
        return None
    from .strategies import DEFAULTS
    seed = next((d for d in DEFAULTS if d[0] == strat.id), None)
    same = bool(seed) and type(strat).merge_params(seed[4]) == strat.params and strat.row.get("type") == seed[1]
    return {**r, "same_settings": same}


def _key(strat, cost, delay=0):
    from . import execution
    # the result changes only when this strategy's own prices change (another symbol's new hourly bar no longer throws it
    # away) or a New York day closes; it used to be thrown away every hour, so a strategy page often waited for a backtest
    try:
        syms = sorted({x for x, _ in strat.data_needs()} | {x for x in strat.trade_symbols() if x})
    except Exception:
        syms = []
    ny = md.now_utc().astimezone(md.NY)
    closed = ny.strftime("%H:%M") >= "16:05"                                     # today's daily bar counts after 16:05
    day = f"{ny.date()}{'c' if closed else 'o'}"
    cut = int(datetime(ny.year, ny.month, ny.day, tzinfo=timezone.utc).timestamp()) + (86400 if closed else 0)
    stamp = []
    for tf in ("1d", "1dtr", "1h"):
        lim = cut if tf != "1h" else 2 ** 40               # daily: only closed bars (today's moving bar must not reset it)
        if syms:
            q = "SELECT COUNT(*) n, MAX(t) mx, ROUND(SUM(c), 4) sc FROM bars WHERE tf=? AND t<? AND symbol IN (%s)" % ",".join("?" * len(syms))
            x = db.one(q, (tf, lim, *syms))
        else:
            x = db.one("SELECT COUNT(*) n, MAX(t) mx, ROUND(SUM(c), 4) sc FROM bars WHERE tf=? AND t<?", (tf, lim))
        stamp.append((tf, x["n"], x["mx"], x["sc"]))
    raw = json.dumps([strat.id, strat.row.get("type"), strat.params, execution.exec_cfg(strat), cost, stamp, syms, day]
                     + ([delay] if delay else []), sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()


def cost_setting() -> float:
    """Fee per side used by every backtest (Settings → Backtest), as a fraction."""
    try:
        v = float(db.get_setting("backtest_cost_pct") or COST * 100) / 100
    except (TypeError, ValueError):
        v = COST
    return min(max(v, 0.0), COST_MAX)


def run(sid=None, params=None, now=None, cost=None, strat=None, delay=0):
    """Backtest a saved strategy, optionally with other settings (`params`, not saved). cost: fee per side (fraction);
    None = the Settings value. delay: stress test only — every order this much later: trading days for daily and weekly
    strategies, 4H bars for the 4-hour metals."""
    if cost is None:
        cost = cost_setting()
    if strat is None:
        row = S.row(sid)
        if not row:
            raise BacktestError("No such strategy")
        if params:
            row = dict(row)
            row["params"] = {**row["params"], **params}
        strat = S.instance(row)
    now = now or md.now_utc()
    key = _key(strat, cost, delay)
    with _lock:
        hit = _cache.get(key)
        if hit:
            return hit
    t0 = time.time()
    try:
        out = _build(strat, now, cost, delay)
    except (BacktestError, md.DataError) as e:
        out = {"ok": False, "strategy": strat.id, "name": strat.name, "error": str(e)}
    out["research"] = _research(strat)
    out["custom"] = bool(params)
    out["ms"] = int((time.time() - t0) * 1000)
    with _lock:
        if len(_cache) > 120:                             # 18 strategies × the normal run and its stress tests
            _cache.clear()
        _cache[key] = out
    return out
