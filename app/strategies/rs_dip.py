"""Relative strength + dips on a 2x country ETF (BRZU, 2x Brazil). Research "BRZU (2x Brazil)" round 2 (30 Nov 2026), S1+, kept
after round 3 found nothing better.

After each US close, from daily bars (signal at the close, trade at the next open):
  trend   EWZ/SPY above its rs_ma-day average, less than ext_cap_pct above it (over-extended runs lost), AND EWZ's MACD
          (12, 26, 9) above its signal line → trend_max_pct at most, sized vt_pct ÷ the traded ETF's 20-day volatility, in
          size_step steps (rounded down)
  dip     EWZ's 2-day RSI (Wilder) below dip_rsi, EWZ down dip_drop_pct or more over 3 days, AND SPY above its 200-day
          average → dip_pct; held until the RSI2 closes above exit_rsi or for max_days closes
  hold    the larger of the two; else cash
  vote    flat over Brazil's presidential election weekends (first and last Sunday of October every 4 years from 2002):
          the close two sessions before the Sunday decides 0 → sold at the Friday open, back from the Monday open.
Before BRZU was a 2x fund (2 Apr 2020; it was 3x) the backtest models it as 2 × EWZ's daily move minus model_cost_pct a year.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import numpy as np
import pandas as pd

from .. import marketdata as md
from .base import register
from .momentum_calm import model_2x
from .quantum_mix import rsi
from .regime import NY, RANGE_DAYS, TV, RegimeStrategy, tv_url  # noqa: F401

STATE_COLOR = {"trend": "#26A69A", "dip": "#F5C76B", "both": "#1C7ED6", "vote": "#8E3B46", "out": "#4A5263"}
STATE_TEXT = {"trend": "Brazil beating the US, MACD up", "dip": "dip buy (until the RSI2 recovers)", "both": "trend and dip",
              "vote": "out · election weekend", "out": "out · cash"}
TV.update({"BRZU": "AMEX:BRZU", "EWZ": "AMEX:EWZ"})
REAL_2X = date(2020, 4, 2)          # BRZU was 3x until 31 Mar 2020


def election_sundays(y0=2002, y1=2040) -> list:
    """Brazil's presidential election Sundays: the first and the last Sunday of October, every 4 years from 2002."""
    out = []
    for y in range(y0, y1 + 1, 4):
        d = date(y, 10, 1)
        first = d + timedelta(days=(6 - d.weekday()) % 7)
        last = date(y, 10, 31) - timedelta(days=(date(y, 10, 31).weekday() + 1) % 7)
        out += [first, last]
    return out


def deciding_close(sun: date) -> date:
    """The close that decides the election weekend: the US session before the last session before the Sunday (Thursday,
    usually): its weight 0 sells at the Friday open; Friday's close decides Monday's open as usual."""
    from .. import markethours as mh

    def prev_session(d):
        d -= timedelta(days=1)
        for _ in range(10):
            if mh.is_trading_day(d):
                return d
            d -= timedelta(days=1)
        return d
    return prev_session(prev_session(sun))


def macd(c: pd.Series, fast=12, slow=26, sig=9):
    m = c.ewm(span=fast, adjust=False).mean() - c.ewm(span=slow, adjust=False).mean()
    return m, m.ewm(span=sig, adjust=False).mean()


def signals(tr: pd.DataFrame, ewz: pd.DataFrame, spy: pd.DataFrame, p) -> pd.DataFrame:
    """One row per day of the traded ETF: the legs decided at that close and the weight held from the next open."""
    idx = tr.index
    fr = pd.DataFrame(index=idx)
    for k in ("o", "h", "l", "c"):
        fr[k] = tr[k].astype(float).values
    e = ewz["c"].astype(float)
    s = spy["c"].astype(float).reindex(e.index)
    rs = e / s
    rma = rs.rolling(int(p["rs_ma"])).mean()
    ext = rs / rma - 1
    m, sg = macd(e)
    r2 = rsi(e, 2)
    drop = e / e.shift(3) - 1
    sma200 = spy["c"].astype(float).rolling(200).mean()
    spy_up = (spy["c"].astype(float) > sma200).reindex(e.index)
    for name, ser in (("ext", ext), ("macd", m - sg), ("rsi2", r2), ("drop3", drop), ("ewz", e)):
        fr[name] = ser.reindex(idx).values
    fr["spy_up"] = spy_up.reindex(idx).fillna(False).astype(bool).values
    vol = (tr["c"].astype(float).pct_change(fill_method=None).rolling(20).std() * np.sqrt(252))
    fr["vol"] = vol.values
    ok = ~(np.isnan(fr["ext"].values) | np.isnan(fr["rsi2"].values) | np.isnan(fr["vol"].values) | np.isnan(fr["macd"].values)) \
        & sma200.reindex(idx).notna().values
    fr["ok"] = ok
    cap, step = float(p["ext_cap_pct"]) / 100, float(p["size_step_pct"]) / 100
    trend = ok & (fr["ext"].values > 0) & (fr["ext"].values < cap) & (fr["macd"].values > 0)
    raw = np.minimum(float(p["trend_max_pct"]) / 100, float(p["vt_pct"]) / 100 / np.where(fr["vol"].values > 0, fr["vol"].values, np.inf))
    size = np.floor(raw / step + 1e-9) * step if step > 0 else raw
    fr["trend"] = trend
    fr["tsize"] = np.where(trend, size, 0.0)
    # dip leg: enter on the signal, held until the RSI2 closes above exit_rsi or max_days closes
    n = len(fr)
    dip = np.zeros(n, dtype=bool)
    sig = ok & (fr["rsi2"].values < float(p["dip_rsi"])) & (fr["drop3"].values <= -float(p["dip_drop_pct"]) / 100) & fr["spy_up"].values
    fr["dip_sig"] = sig
    held, k = False, 0
    for i in range(n):
        if held:
            k += 1
            if fr["rsi2"].values[i] > float(p["exit_rsi"]) or k >= int(p["max_days"]):
                held = False
        if not held and sig[i]:
            held, k = True, 0
        dip[i] = held
    fr["dip"] = dip
    w = np.maximum(fr["tsize"].values, np.where(dip, float(p["dip_pct"]) / 100, 0.0))
    # election weekends: the close two sessions before the Sunday decides 0 (sold at the Friday open, back on Monday)
    vote = np.zeros(n, dtype=bool)
    if p.get("election_flat", True):
        pos = {d.date(): i for i, d in enumerate(idx)}
        for sun in election_sundays():
            dec = deciding_close(sun)
            if dec in pos:
                vote[pos[dec]] = True
    fr["vote"] = vote
    w = np.where(vote, 0.0, w)
    fr["w"] = np.where(ok, w, 0.0)
    fr["state"] = np.where(~ok, "", np.where(vote, "vote", np.where(dip & trend, "both", np.where(dip, "dip", np.where(fr["w"] > 0, "trend", "out")))))
    return fr


@register
class RsDipStrategy(RegimeStrategy):
    type = "rs_dip"
    label = "Relative strength + dips (2x country ETF)"
    family = "regime"
    timeframe = "1D"
    description = ("Daily: holds a 2x country ETF while the country beats the US (ratio above its average, not over-extended) with "
                   "its MACD up, sized by volatility; buys sharp dips while the US market is in an uptrend; cash otherwise.")
    PARAMS = [
        {"key": "trade", "label": "Trade with", "kind": "symbol", "default": "BRZU", "group": "Symbols"},
        {"key": "signal", "label": "Country ETF (signals)", "kind": "symbol", "default": "EWZ", "group": "Symbols"},
        {"key": "bench", "label": "Against", "kind": "symbol", "default": "SPY", "group": "Symbols"},
        {"key": "rs_ma", "label": "Relative strength: above its average of (days)", "kind": "int", "default": 50, "min": 10, "max": 200, "group": "Trend"},
        {"key": "ext_cap_pct", "label": "…but less than (%) above it", "kind": "float", "default": 14.0, "min": 1, "max": 100, "group": "Trend"},
        {"key": "trend_max_pct", "label": "Trend size: at most (%)", "kind": "float", "default": 75.0, "min": 5, "max": 100, "group": "Trend"},
        {"key": "vt_pct", "label": "Trend size: volatility target (%)", "kind": "float", "default": 60.0, "min": 5, "max": 200, "group": "Trend"},
        {"key": "size_step_pct", "label": "Trend size: steps of (%)", "kind": "float", "default": 25.0, "min": 0, "max": 50, "group": "Trend"},
        {"key": "dip_rsi", "label": "Dip: RSI2 below", "kind": "float", "default": 10.0, "min": 1, "max": 50, "group": "Dip"},
        {"key": "dip_drop_pct", "label": "Dip: down over 3 days at least (%)", "kind": "float", "default": 5.0, "min": 0, "max": 30, "group": "Dip"},
        {"key": "dip_pct", "label": "Dip size (%)", "kind": "float", "default": 75.0, "min": 5, "max": 100, "group": "Dip"},
        {"key": "exit_rsi", "label": "Dip: sell when RSI2 closes above", "kind": "float", "default": 70.0, "min": 20, "max": 99, "group": "Dip"},
        {"key": "max_days", "label": "Dip: at most (days)", "kind": "int", "default": 10, "min": 1, "max": 60, "group": "Dip"},
        {"key": "election_flat", "label": "Flat over Brazil's election weekends", "kind": "bool", "default": True, "group": "Dip"},
        {"key": "model_cost_pct", "label": "Backtest: 2 × EWZ before 2x (Apr 2020), minus (% a year)", "kind": "float", "default": 3.2, "min": 0,
         "max": 30, "group": "Backtest"},
        {"key": "cash_buffer_pct", "label": "Cash buffer %", "kind": "float", "default": 1.0, "min": 0, "max": 20, "group": "Money"},
        {"key": "rebalance_band_pct", "label": "Rebalance band %", "kind": "float", "default": 20.0, "min": 1, "max": 50, "group": "Money"},
    ]

    # ---------------------------------------------------------------- symbols
    def read_symbols(self):
        p = self.params
        return list(dict.fromkeys([p["trade"], p["signal"], p["bench"]]))

    def data_needs(self):
        return [(s, "1d") for s in self.read_symbols()]

    def history_symbols(self):
        return self.read_symbols()

    def bench_extra(self):
        return [self.params["signal"]]

    def trade_symbols(self):
        return [self.params["trade"]]

    def benchmark_symbol(self):
        return self.params["trade"]

    def cash_target(self):
        return {}

    def parking(self):
        return {}

    def park_text(self):
        return "cash"

    # ---------------------------------------------------------------- the days
    def frame(self, now, tr=None) -> pd.DataFrame:
        from .hk_crash import HkCrashStrategy
        p = self.params
        d = {}
        for s in self.read_symbols():
            df = md.daily_closed(s, now)
            if df is None or df.empty:
                raise md.DataError(f"No daily bars of {s}")
            df = df[~df.index.duplicated(keep="last")]
            d[s] = HkCrashStrategy.dividend_adjusted(s, df) if s != p["trade"] else df
        t = tr if tr is not None else d[p["trade"]]
        fr = signals(t, d[p["signal"]], d[p["bench"]], p)
        if len(fr) < 5 or not fr["ok"].any():
            raise md.DataError(f"Need 200 daily bars of {p['bench']} and {int(p['rs_ma']) + 30} of {p['signal']}")
        return fr

    # ---------------------------------------------------------------- live
    def target_w(self, w):
        w = float(w)
        return {self.params["trade"]: round(min(w, 1.0) * (1 - self.buffer()), 4)} if w > 1e-9 else {}

    def target_for(self, state, size=None):
        return self.target_w(size or 0.0)

    def is_buy_signal(self, sig: dict) -> bool:
        return sig.get("kind") == "BUY"

    def signal_message(self, h):
        return f"{h['kind']} · {self.name}\n{h['text']}"

    def why(self, fr, i):
        p = self.params
        r = fr.iloc[i]
        a = fr.iloc[i - 1] if i > 0 else r
        w0, w1 = float(a["w"]), float(r["w"])
        if r["vote"]:
            return "Brazil votes this weekend: flat from the next open, back from Monday"
        if r["dip"] and not a["dip"]:
            return (f"Dip: {p['signal']} RSI2 {r['rsi2']:.1f} < {p['dip_rsi']:g}, {r['drop3'] * 100:+.1f}% over 3 days, {p['bench']} above its "
                    f"200-day average · {p['dip_pct']:g}% at the next open")
        if a["dip"] and not r["dip"]:
            return f"Dip over (RSI2 {r['rsi2']:.0f} > {p['exit_rsi']:g} or {p['max_days']} days) · " + (f"trend {w1 * 100:.0f}%" if w1 else "sell at the next open")
        if r["trend"] and not a["trend"]:
            return (f"Trend on: {p['signal']}/{p['bench']} {r['ext'] * 100:+.1f}% vs its {p['rs_ma']}-day average, MACD above signal · "
                    f"{r['tsize'] * 100:.0f}% (volatility {r['vol'] * 100:.0f}%)")
        if a["trend"] and not r["trend"]:
            if r["ext"] >= float(p["ext_cap_pct"]) / 100:
                return f"Over-extended: {p['signal']}/{p['bench']} {r['ext'] * 100:+.1f}% above its average (cap {p['ext_cap_pct']:g}%) · sell at the next open"
            if r["ext"] <= 0:
                return f"Brazil behind the US: {p['signal']}/{p['bench']} below its {p['rs_ma']}-day average · sell at the next open"
            return f"{p['signal']} MACD below its signal line · sell at the next open"
        if abs(w1 - w0) > 1e-9:
            return f"Size {w0 * 100:.0f}% → {w1 * 100:.0f}% (volatility {r['vol'] * 100:.0f}%)"
        return STATE_TEXT.get(r["state"], r["state"])

    def evaluate(self, now):
        p = self.params
        fr = self.frame(now)
        fr = fr[fr["state"] != ""]
        if fr.empty:
            return {"ok": False, "error": "Not enough history yet"}
        last = fr.iloc[-1]
        state = last["state"]
        w, sts = fr["w"].values, fr["state"].values
        hist = []
        for i in range(max(1, len(fr) - 600), len(fr)):
            if abs(w[i] - w[i - 1]) > 1e-9:
                hist.append({"t": self.close_ts(fr.index[i]), "kind": "BUY" if w[i] > w[i - 1] else "SELL", "from": sts[i - 1], "to": sts[i],
                             "price": float(fr["c"].iloc[i]), "text": self.why(fr, i)})
        k = len(fr) - 1
        while k > 0 and abs(w[k - 1] - w[k]) < 1e-9:
            k -= 1
        nxt = [d for d in election_sundays() if d >= fr.index[-1].date()][:1]
        checks = [
            {"k": f"Relative strength · {p['signal']}/{p['bench']} vs its {p['rs_ma']}-day average", "v": f"{last['ext'] * 100:+.1f}%",
             "cls": "up" if 0 < last["ext"] < float(p["ext_cap_pct"]) / 100 else "dn", "h": f"Above 0 and below +{p['ext_cap_pct']:g}% (over-extended)"},
            {"k": f"MACD · {p['signal']} (12, 26, 9)", "v": "above its signal" if last["macd"] > 0 else "below its signal", "cls": "up" if last["macd"] > 0 else "dn"},
            {"k": f"Trend size · {p['vt_pct']:g}% ÷ {p['trade']} 20-day volatility", "v": f"{last['vol'] * 100:.0f}% a year → "
             f"{min(float(p['trend_max_pct']) / 100, float(p['vt_pct']) / 100 / max(last['vol'], 1e-9)) * 100:.0f}% (in {p['size_step_pct']:g}% steps, at most "
             f"{p['trend_max_pct']:g}%)"},
            {"k": f"Dip · {p['signal']} RSI2 · 3 days · {p['bench']} vs SMA200",
             "v": f"{last['rsi2']:.1f} · {last['drop3'] * 100:+.1f}% · {'above' if last['spy_up'] else 'below'}" + (" · in a dip" if last["dip"] else ""),
             "cls": "warn" if last["dip"] else "", "h": f"RSI2 < {p['dip_rsi']:g}, down {p['dip_drop_pct']:g}%+ over 3 days, {p['bench']} above its 200-day average"},
            {"k": "Election weekends", "v": f"next: {nxt[0]:%d %b %Y}" if nxt else "—", "h": "Flat from the Friday open, back from the Monday open"}]
        tiles = [{"k": "trend", "title": "In · Brazil leads", "text": f"{p['signal']}/{p['bench']} above its average (not over +{p['ext_cap_pct']:g}%), MACD up",
                  "hold": f"up to {p['trend_max_pct']:g}% {p['trade']} by volatility", "color": STATE_COLOR["trend"]},
                 {"k": "dip", "title": "In · dip", "text": f"{p['signal']} RSI2 < {p['dip_rsi']:g} after a {p['dip_drop_pct']:g}% 3-day drop, US uptrend",
                  "hold": f"{p['dip_pct']:g}% {p['trade']} until RSI2 > {p['exit_rsi']:g} (≤ {p['max_days']} days)", "color": STATE_COLOR["dip"]},
                 {"k": "vote", "title": "Out · election weekend", "text": "Brazil's presidential vote", "hold": "cash", "color": STATE_COLOR["vote"]},
                 {"k": "out", "title": "Out", "text": "No trend, no dip", "hold": "cash", "color": STATE_COLOR["out"]}]

        def num(x):
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return None if x != x else x
        log_rows = []
        for i in range(len(fr) - 1, max(len(fr) - 31, 0), -1):
            r = fr.iloc[i]
            log_rows.append({"date": str(fr.index[i].date()), "close": num(r["c"]), "rs": num(r["ext"] * 100), "macd": "up" if r["macd"] > 0 else "down",
                             "rsi2": num(r["rsi2"]), "vol": num(r["vol"] * 100), "held": num(r["w"] * 100), "state": r["state"],
                             "changed": bool(i > 0 and abs(w[i] - w[i - 1]) > 1e-9), "from": sts[i - 1] if i > 0 else None})
        log_cols = [{"k": "close", "label": p["trade"], "fmt": "n2"}, {"k": "rs", "label": "RS vs avg %", "fmt": "n1"}, {"k": "macd", "label": "MACD"},
                    {"k": "rsi2", "label": "RSI2", "fmt": "n1"}, {"k": "vol", "label": "Vol %", "fmt": "n0"}, {"k": "held", "label": "Held %", "fmt": "n0"}]
        pct = round(float(last["w"]) * 100)
        label = {"trend": f"IN · {pct}% {p['trade']} · trend", "dip": f"IN · {pct}% {p['trade']} · dip", "both": f"IN · {pct}% {p['trade']} · trend + dip",
                 "vote": "OUT · cash · election weekend", "out": "OUT · cash"}[state]
        return {"ok": True, "state": state, "label": label, "target": self.target_w(last["w"]),
                "bar_time": self.close_ts(fr.index[-1]), "signal_time": self.close_ts(fr.index[k]), "price": num(last["c"]),
                "checks": checks, "history": hist[-400:], "next_check": self.next_check(now),
                "detail": {"date": str(fr.index[-1].date()), "tiles": tiles, "log": log_rows, "log_cols": log_cols, "checks": checks,
                           "close": num(last["c"]), "state_text": STATE_TEXT[state], "title": "Position · decided after each US close"}}

    # ---------------------------------------------------------------- chart
    def chart(self, now, rng="8M"):
        p = self.params
        fr = self.frame(now).iloc[-RANGE_DAYS.get(rng, 168):]
        t = [int(pd.Timestamp(x).timestamp()) for x in fr.index]

        def ln(col, digits=4, mult=1.0):
            v = fr[col].values.astype(float)
            return [{"time": t[i], "value": round(float(v[i]) * mult, digits)} if not np.isnan(v[i]) else {"time": t[i]} for i in range(len(t))]

        w = fr["w"].values
        markers = []
        for i in range(1, len(fr)):
            if w[i] > w[i - 1] + 1e-9:
                markers.append({"time": t[i], "position": "belowBar", "color": "#2962FF", "shape": "arrowUp", "text": "Buy · " + fr["state"].iloc[i]})
            elif w[i] < w[i - 1] - 1e-9:
                markers.append({"time": t[i], "position": "aboveBar", "color": "#E040FB", "shape": "arrowDown", "text": "Sell" if w[i] == 0 else "Trim"})
        panes = [{"id": "rs", "title": f"{p['signal']}/{p['bench']} vs its {p['rs_ma']}-day average (%)", "height": 80,
                  "lines": [{"name": "RS vs average", "color": "#5B8DEF", "width": 2, "data": ln("ext", 2, 100)}],
                  "hlines": [{"value": 0, "label": "0"}, {"value": float(p["ext_cap_pct"]), "label": f"cap {p['ext_cap_pct']:g}%"}]},
                 {"id": "rsi", "title": f"RSI2 · {p['signal']}", "height": 60, "lines": [{"name": "RSI2", "color": "#F5C76B", "width": 1, "data": ln("rsi2", 1)}],
                  "hlines": [{"value": float(p["dip_rsi"]), "label": f"{p['dip_rsi']:g}"}, {"value": float(p["exit_rsi"]), "label": f"{p['exit_rsi']:g}"}]},
                 {"id": "size", "title": f"Money in {p['trade']} (%)", "height": 60, "step": True,
                  "lines": [{"name": "Held", "color": self.color, "width": 2, "area": True, "data": ln("w", 1, 100)}], "hlines": []}]
        main = {"id": "trade", "title": f"{p['trade']} · 1D", "subtitle": "Traded",
                "candles": [{"time": t[i], "open": round(float(fr["o"].iloc[i]), 4), "high": round(float(fr["h"].iloc[i]), 4),
                             "low": round(float(fr["l"].iloc[i]), 4), "close": round(float(fr["c"].iloc[i]), 4)} for i in range(len(fr))],
                "lines": [], "ribbon": [{"time": t[i], "color": STATE_COLOR.get(s, "#2A2E39"), "state": s} for i, s in enumerate(fr["state"].values)],
                "panes": panes, "markers": markers, "tv": tv_url(p["trade"]), "tv_symbol": TV.get(p["trade"], p["trade"])}
        df = md.daily_closed(p["signal"], now)
        df = df[~df.index.duplicated(keep="last")]
        df = df[df.index.isin(fr.index)]
        st = [int(pd.Timestamp(x).timestamp()) for x in df.index]
        sig = {"id": "signal", "title": f"{p['signal']} · 1D", "subtitle": "Signal — relative strength, MACD and dips",
               "candles": [{"time": st[i], "open": round(float(df["o"].iloc[i]), 4), "high": round(float(df["h"].iloc[i]), 4),
                            "low": round(float(df["l"].iloc[i]), 4), "close": round(float(df["c"].iloc[i]), 4)} for i in range(len(df))],
               "lines": [], "markers": [], "panes": [], "tv": tv_url(p["signal"]), "tv_symbol": TV.get(p["signal"], p["signal"])}
        return {"charts": [main, sig], "states": STATE_COLOR}

    def describe(self):
        p = self.params
        return {"rules": [
            f"Trend (after each US close): {p['signal']}/{p['bench']} above its {p['rs_ma']}-day average but less than {p['ext_cap_pct']:g}% above it, and "
            f"{p['signal']}'s MACD (12, 26, 9) above its signal line → up to {p['trend_max_pct']:g}% {p['trade']}, sized {p['vt_pct']:g}% ÷ its 20-day "
            f"volatility in {p['size_step_pct']:g}% steps.",
            f"Dip: {p['signal']}'s 2-day RSI below {p['dip_rsi']:g} after a {p['dip_drop_pct']:g}% fall over 3 days, with {p['bench']} above its 200-day "
            f"average → {p['dip_pct']:g}% until the RSI2 closes above {p['exit_rsi']:g} or {p['max_days']} days pass.",
            "Holds the larger of the two; flat over Brazil's presidential election weekends; otherwise cash. Orders at the next open."],
            "flow": f"{p['signal']}/{p['bench']} + {p['signal']} MACD + RSI2 → {p['trade']} · cash",
            "tv": f"{p['signal']}/{p['bench']}: SMA{p['rs_ma']}; {p['signal']}: MACD 12/26/9, RSI 2; {p['bench']}: SMA200",
            "rule": f"{p['trade']}: {p['signal']}/{p['bench']} > SMA{p['rs_ma']} (< +{p['ext_cap_pct']:g}%) & MACD up → ≤{p['trend_max_pct']:g}% by vol; "
                    f"RSI2 < {p['dip_rsi']:g} dip → {p['dip_pct']:g}%; else cash"}

    # ---------------------------------------------------------------- backtest (backtest.py calls this)
    def backtest_run(self, now, cost, delay=0):
        from .. import backtest as BT
        p = self.params
        for s in self.history_symbols():
            BT.ensure_signal_history(s)
        sym = p["trade"]
        real = BT.daily_tr(sym)
        u = pd.Timestamp(REAL_2X).tz_localize("UTC")
        real = real[real.index >= u] if real is not None and not real.empty else real
        ewz = BT.daily_tr(p["signal"])
        tr = model_2x(real, {p["signal"]: ewz}, {p["signal"]: 1.0}, ewz.index, float(p["model_cost_pct"]) / 100)
        fr = self.frame(now, tr=tr)
        trr = tr.reindex(fr.index)
        ok = fr["ok"].values & trr["o"].notna().values & trr["c"].notna().values
        if not ok.any():
            raise BT.BacktestError("Not enough overlapping history yet")
        first = int(np.argmax(ok))
        o_tr, c_tr = trr["o"].astype(float).values, trr["c"].astype(float).values
        W = fr["w"].values
        B = BT.Book(cost)
        buf, band = 1 - self.buffer(), self.rebalance_band()
        days, eq, expo, states = [], [], [], []
        cur, drift = 0.0, False
        for i in range(first, len(fr)):
            j = i - 1 - delay
            d = fr.index[i].date()
            t_open = datetime.combine(d, dtime(9, 30), NY)
            if j >= first:
                want = float(W[j])
                if abs(want - cur) > 1e-9:
                    kind = "START" if not B.trades else ("BUY" if want > cur else "SELL")
                    B.rebalance({sym: want * buf} if want > 0 else {}, {sym: o_tr[i]}, t_open, self.why(fr, j), kind)
                    cur = want
                elif drift and cur > 0:
                    B.rebalance({sym: cur * buf}, {sym: o_tr[i]}, t_open,
                                f"rebalance: the holding drifted more than {band * 100:g} points from its target", "REBALANCE")
            aw = B.weights({sym: c_tr[i]}).get(sym, 0.0)
            drift = abs(aw - cur * buf) > band
            days.append(d)
            eq.append(B.value({sym: c_tr[i]}))
            expo.append(aw)
            states.append(fr["state"].iloc[i])
        return {"days": days, "eq": eq, "expo": expo, "trades": B.trades, "fees": B.fees, "state": states,
                "built": {sym: str(REAL_2X)} if days and days[0] < REAL_2X else {},
                "bench": {sym: trr.dropna(subset=["c"]), p["signal"]: ewz}, "rf": BT.daily_tr(BT.RF_SYMBOL), "main": sym,
                "index": p["signal"], "data_from": str(days[0]),
                "data_note": f"{p['signal']} and {p['bench']} daily bars, dividends added back (signals) · {sym} daily total-return prices from "
                             f"{REAL_2X:%d %b %Y} (it was 3x before); earlier: 2 × {p['signal']} daily minus {p['model_cost_pct']:g}% a year"}

    # ---------------------------------------------------------------- health check: independent recompute
    def check_table(self, now, rows=12):
        """Relative strength vs its average and the 3-day change, recomputed in plain Python."""
        from .hk_crash import HkCrashStrategy
        p = self.params
        fr = self.frame(now)
        e = HkCrashStrategy.dividend_adjusted(p["signal"], md.daily_closed(p["signal"], now))
        s = HkCrashStrategy.dividend_adjusted(p["bench"], md.daily_closed(p["bench"], now))
        days = [x for x in e.index if x in s.index]
        rs = [float(e["c"][x]) / float(s["c"][x]) for x in days]
        pos = {x: i for i, x in enumerate(days)}
        n = int(p["rs_ma"])
        cols = ["RS vs average · bot / check", "3-day change · bot / check", "Held %"]
        out, worst = [], 0.0
        fr = fr[fr["ok"]]
        for dd in fr.index[-rows:]:
            if dd not in pos:
                continue
            i = pos[dd]
            ext = rs[i] / (sum(rs[i - n + 1:i + 1]) / n) - 1
            ch = float(e["c"][days[i]]) / float(e["c"][days[i - 3]]) - 1
            r = fr.loc[dd]
            diff = max(abs(ext - r["ext"]), abs(ch - r["drop3"]))
            worst = max(worst, diff)
            out.append({"t": int(pd.Timestamp(dd).timestamp()),
                        "vals": [f"{r['ext'] * 100:+.2f}% / {ext * 100:+.2f}%", f"{r['drop3'] * 100:+.2f}% / {ch * 100:+.2f}%", float(r["w"]) * 100],
                        "ok": diff < 1e-9})
        return cols, out, worst
