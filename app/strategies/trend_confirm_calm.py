"""Confirmed trend + calm, read from the index fund (LTL, ProShares Ultra Communication Services, 2x XLC). Research "LTL 2x ETF
trading strategies" rounds 1–4 (12 Dec 2026): Strategy 2, kept after four rounds.

At each US close, from the signal fund's daily closes (XLC, dividends added back):
  trend  turns on after confirm closes in a row above its ma_days-day average, off after confirm closes in a row below it;
         otherwise it keeps its state (off at the start)
  calm   its vol_days-day volatility (daily changes, a year) at or below its calm_pct percentile of the last calm_lookback days;
         acts at once
  hold   trend AND calm → 100% of the traded fund (less the cash buffer) from the next open; otherwise cash
LTL's own prices are too thin to give signals. Backtest prices: LTL followed a telecom index until 17 Mar 2023; before real_from
it is modelled as 2 × XLC's daily move minus model_cost_pct a year (the fund's fee, the borrowed half and the real fund's
measured shortfall), so the backtest starts about a year after XLC listed (Jun 2018).
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import numpy as np
import pandas as pd

from .. import marketdata as md
from .. import markethours as mh
from .base import register
from .dollar_credit_calm import asof, gt
from .regime import NY, RANGE_DAYS, TV, RegimeStrategy, tv_url  # noqa: F401
from .staples_half import hyst

STATE_COLOR = {"in": "#7048E8", "jumpy": "#F5C76B", "out": "#4A5263"}
STATE_TEXT = {"in": "trend on (confirmed) and calm", "jumpy": "out · trend on but not calm", "out": "out · trend off"}
TV.update({"LTL": "AMEX:LTL", "XLC": "AMEX:XLC"})


def confirm(x: np.ndarray, k: int) -> np.ndarray:
    """On only after k True closes in a row, off only after k False closes in a row (the research's confirm)."""
    s = pd.Series(np.asarray(x, dtype=float))
    return hyst((s.rolling(k).min() == 1).values, (s.rolling(k).max() == 0).values)


def closes(d: dict, p) -> pd.DataFrame:
    sym = p["signal"]
    c = d[sym]["c"].astype(float)
    fr = pd.DataFrame(index=c.index)
    fr["sig"] = c
    fr["ma"] = c.rolling(int(p["ma_days"])).mean()
    fr["above"] = gt(c, fr["ma"])
    fr["trend"] = confirm(fr["above"].values, int(p["confirm"])) & fr["ma"].notna().values
    v = c.pct_change(fill_method=None).rolling(int(p["vol_days"])).std() * np.sqrt(252) * 100
    lim = v.rolling(int(p["calm_lookback"])).quantile(float(p["calm_pct"]) / 100)
    fr["vol"], fr["vol_lim"] = v, lim
    fr["calm"] = ((v <= lim) & v.notna() & lim.notna()).values
    fr["ok"] = (fr["ma"].notna() & lim.notna()).values
    fr["held"] = fr["trend"].values & fr["calm"].values & fr["ok"].values
    run = np.zeros(len(fr), dtype=int)                       # closes in a row on the same side of the average
    a = fr["above"].values
    for i in range(len(fr)):
        run[i] = (run[i - 1] + 1) if i > 0 and a[i] == a[i - 1] else 1
    fr["run"] = run
    return fr


@register
class TrendConfirmCalmStrategy(RegimeStrategy):
    type = "trend_confirm_calm"
    label = "Confirmed trend + calm, read from the index fund (sector 2x)"
    family = "regime"
    timeframe = "1D"
    description = ("Daily: holds the 2x fund while its index fund is in a confirmed uptrend (3 closes in a row above its 200-day "
                   "average to turn on, 3 below to turn off) and calm (20-day volatility at or below its 90th percentile of a "
                   "year, acting at once); cash otherwise.")
    PARAMS = [
        {"key": "trade", "label": "Trade with", "kind": "symbol", "default": "LTL", "group": "Symbols"},
        {"key": "signal", "label": "Read the signals from", "kind": "symbol", "default": "XLC", "group": "Symbols"},
        {"key": "ma_days", "label": "Trend: average (days)", "kind": "int", "default": 200, "min": 20, "max": 400, "group": "Trend"},
        {"key": "confirm", "label": "Trend: closes in a row to switch", "kind": "int", "default": 3, "min": 1, "max": 10, "group": "Trend"},
        {"key": "vol_days", "label": "Calm: volatility over (days)", "kind": "int", "default": 20, "min": 5, "max": 120, "group": "Calm"},
        {"key": "calm_pct", "label": "Calm: at or below its percentile", "kind": "float", "default": 90.0, "min": 50, "max": 100, "group": "Calm"},
        {"key": "calm_lookback", "label": "Calm: percentile of the last (days)", "kind": "int", "default": 252, "min": 60, "max": 1000, "group": "Calm"},
        {"key": "real_from", "label": "Backtest: the fund's own prices from (date)", "kind": "text", "default": "2023-03-20", "group": "Backtest",
         "help": "LTL followed a telecom index until 17 Mar 2023"},
        {"key": "model_cost_pct", "label": "Backtest: before that 2 × the index fund, minus (% a year)", "kind": "float", "default": 3.5,
         "min": 0, "max": 20, "group": "Backtest"},
        {"key": "cash_buffer_pct", "label": "Cash buffer %", "kind": "float", "default": 1.0, "min": 0, "max": 20, "group": "Money"},
        {"key": "rebalance_band_pct", "label": "Rebalance band %", "kind": "float", "default": 20.0, "min": 1, "max": 50, "group": "Money"},
    ]

    # ---------------------------------------------------------------- symbols
    def read_symbols(self):
        return list(dict.fromkeys([self.params["trade"], self.params["signal"]]))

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
    def inputs(self, now):
        from .hk_crash import HkCrashStrategy
        d = {}
        for s in self.read_symbols():
            df = md.daily_closed(s, now)
            if df is None or df.empty:
                raise md.DataError(f"No daily bars of {s}")
            df = df[~df.index.duplicated(keep="last")]
            if s == self.params["signal"]:
                d[s + "_raw"] = df
                df = HkCrashStrategy.dividend_adjusted(s, df)
            d[s] = df
        return d

    def next_session(self, last_day, now) -> date | None:
        dd = pd.Timestamp(last_day).date() + timedelta(days=1)
        for _ in range(10):
            if mh.is_trading_day(dd):
                return dd
            dd += timedelta(days=1)
        return None

    def frame(self, now, live=True, idx=None) -> pd.DataFrame:
        p = self.params
        d = self.inputs(now)
        cl = closes(d, p)
        if idx is None:
            idx = cl.index
            if live:
                nxt = self.next_session(idx[-1], now)
                if nxt is not None:
                    idx = idx.append(pd.DatetimeIndex([pd.Timestamp(nxt).tz_localize("UTC")]))
        fr = pd.DataFrame(index=idx)
        for k in ("sig", "ma", "vol", "vol_lim", "run"):
            fr[k] = asof(cl[k].astype(float), idx, strict=True)
        for k in ("above", "trend", "calm", "ok", "held"):
            fr[k] = np.nan_to_num(asof(cl[k].astype(float), idx, strict=True), nan=0.0).astype(bool)
        fr["close_t"] = asof(pd.Series(cl.index.view("int64") // 10**9, index=cl.index).astype(float), idx, strict=True)
        fr["w"] = np.where(fr["held"].values, 1.0, 0.0)
        fr["state"] = np.where(~fr["ok"].values, "", np.where(fr["held"].values, "in", np.where(fr["trend"].values, "jumpy", "out")))
        tr = d[p["trade"]].reindex(idx)
        for k in ("o", "h", "l", "c"):
            fr[k] = tr[k].astype(float).values
        if len(fr) < 5 or not fr["ok"].any():
            raise md.DataError(f"Need about {int(p['vol_days']) + int(p['calm_lookback']) + 2} daily closes of {p['signal']}")
        return fr

    # ---------------------------------------------------------------- live
    def target_w(self, w):
        w = float(w)
        return {self.params["trade"]: round(min(w, 1.0) * (1 - self.buffer()), 4)} if w > 1e-9 else {}

    def target_for(self, state, size=None):
        return self.target_w(size if size is not None else (1.0 if state == "in" else 0.0))

    def is_buy_signal(self, sig: dict) -> bool:
        return sig.get("kind") == "BUY"

    def signal_message(self, h):
        return f"{h['kind']} · {self.name}\n{h['text']}"

    def why(self, fr, i):
        p = self.params
        r = fr.iloc[i]
        a = fr.iloc[i - 1] if i > 0 else r
        s = p["signal"]
        if r["held"] and not a["held"]:
            lead = (f"{s} {p['confirm']} closes in a row above its {p['ma_days']}-day average" if not a["trend"]
                    else f"{s} calm again (volatility {r['vol']:.0f}% ≤ {r['vol_lim']:.0f}%)")
            return f"{lead} · buy {p['trade']} at the open"
        if a["held"] and not r["held"]:
            if not r["trend"]:
                return f"{s} {p['confirm']} closes in a row below its {p['ma_days']}-day average · sell at the open"
            return f"{s} not calm: volatility {r['vol']:.0f}% above its {p['calm_pct']:g}th percentile {r['vol_lim']:.0f}% · sell at the open"
        return STATE_TEXT.get(r["state"], r["state"])

    def evaluate(self, now):
        p = self.params
        fr = self.frame(now)
        fr = fr[fr["state"] != ""]
        if len(fr) < 3:
            return {"ok": False, "error": "Not enough history yet"}
        n = len(fr)
        live, last = n - 1, n - 2
        r, rl = fr.iloc[last], fr.iloc[live]
        w, sts = fr["w"].values, fr["state"].values
        hist = []
        for i in range(max(1, n - 600), n):
            if abs(w[i] - w[i - 1]) > 1e-9:
                hist.append({"t": min(self.close_ts(pd.Timestamp(int(fr["close_t"].iloc[i]), unit="s")), int(now.timestamp())),
                             "kind": "BUY" if w[i] > w[i - 1] else "SELL", "from": sts[i - 1], "to": sts[i], "price": None,
                             "text": self.why(fr, i)})
        nxt = fr.index[live].date()
        state = rl["state"]
        target = self.target_w(float(rl["w"]))
        cdate = pd.Timestamp(int(rl["close_t"]), unit="s").date()
        s = p["signal"]
        gap = (rl["sig"] / rl["ma"] - 1) * 100
        side = "above" if rl["above"] else "below"
        flip = int(rl["run"]) if bool(rl["above"]) != bool(rl["trend"]) else 0
        checks = [
            {"k": f"Trend · {s} vs its {p['ma_days']}-day average", "v": f"{rl['sig']:.2f} vs {rl['ma']:.2f} · {gap:+.2f}% · trend "
             + ("on" if rl["trend"] else "off"), "cls": "up" if rl["trend"] else "dn",
             "h": (f"{int(rl['run'])} close(s) {side} in a row; switches after {p['confirm']}" if flip else
                   f"Switches after {p['confirm']} closes in a row on the other side")},
            {"k": f"Calm · {s} {p['vol_days']}-day volatility ≤ its {p['calm_pct']:g}th percentile of {p['calm_lookback']} days",
             "v": f"{rl['vol']:.1f}% vs limit {rl['vol_lim']:.1f}%", "cls": "up" if rl["calm"] else "dn", "h": "Acts at once"}]
        tiles = [{"k": "in", "title": "In", "text": f"{s} trend confirmed on, and calm", "hold": f"100% {p['trade']}", "color": STATE_COLOR["in"]},
                 {"k": "jumpy", "title": "Out · not calm", "text": f"Trend on, but {s}'s volatility is above its limit", "hold": "cash",
                  "color": STATE_COLOR["jumpy"]},
                 {"k": "out", "title": "Out · trend off", "text": f"{p['confirm']} closes in a row below the average turned it off",
                  "hold": "cash", "color": STATE_COLOR["out"]}]

        def num(x):
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return None if x != x else x
        log_rows = []
        for i in range(n - 1, max(n - 31, 0), -1):
            q = fr.iloc[i]
            log_rows.append({"date": str(fr.index[i].date()), "close": num(q["c"]), "sig": num(q["sig"]), "gap": num((q["sig"] / q["ma"] - 1) * 100),
                             "trend": "on" if q["trend"] else "off", "vol": num(q["vol"]), "lim": num(q["vol_lim"]), "held": num(q["w"] * 100),
                             "state": q["state"], "changed": bool(i > 0 and abs(w[i] - w[i - 1]) > 1e-9), "from": sts[i - 1] if i > 0 else None})
        log_cols = [{"k": "close", "label": p["trade"], "fmt": "n2"}, {"k": "sig", "label": s, "fmt": "n2"},
                    {"k": "gap", "label": "vs avg %", "fmt": "n2"}, {"k": "trend", "label": "Trend"}, {"k": "vol", "label": "Vol %", "fmt": "n1"},
                    {"k": "lim", "label": "Limit %", "fmt": "n1"}, {"k": "held", "label": "Held %", "fmt": "n0"}]
        label = {"in": f"IN · 100% {p['trade']} · trend and calm", "jumpy": "OUT · cash · trend on, not calm",
                 "out": "OUT · cash · trend off"}[state]
        k = n - 1
        while k > 0 and abs(w[k - 1] - w[k]) < 1e-9:
            k -= 1
        bar_time = self.close_ts(pd.Timestamp(cdate))
        sig_t = self.close_ts(pd.Timestamp(int(fr["close_t"].iloc[k]), unit="s")) if k > 0 else bar_time
        return {"ok": True, "state": state, "label": label, "target": target, "bar_time": bar_time,
                "signal_time": min(sig_t, bar_time), "price": num(r["c"]), "checks": checks, "history": hist[-400:],
                "next_check": self.next_check(now),
                "detail": {"date": str(cdate), "next_session": str(nxt), "tiles": tiles, "log": log_rows, "log_cols": log_cols,
                           "checks": checks, "close": num(r["c"]), "state_text": STATE_TEXT[state],
                           "title": "Position · decided after each US close, traded at the next open"}}

    # ---------------------------------------------------------------- chart
    def chart(self, now, rng="8M"):
        p = self.params
        fr = self.frame(now, live=False).iloc[-RANGE_DAYS.get(rng, 168):]
        fr = fr[fr["c"].notna()]
        t = [int(pd.Timestamp(x).timestamp()) for x in fr.index]

        def ln(col, digits=4, mult=1.0):
            v = fr[col].values.astype(float)
            return [{"time": t[i], "value": round(float(v[i]) * mult, digits)} if not np.isnan(v[i]) else {"time": t[i]} for i in range(len(t))]

        w = fr["w"].values
        markers = []
        for i in range(1, len(fr)):
            if w[i] > w[i - 1] + 1e-9:
                markers.append({"time": t[i], "position": "belowBar", "color": "#2962FF", "shape": "arrowUp", "text": "Buy"})
            elif w[i] < w[i - 1] - 1e-9:
                markers.append({"time": t[i], "position": "aboveBar", "color": "#E040FB", "shape": "arrowDown",
                                "text": "Sell · " + ("trend" if not fr["trend"].iloc[i] else "not calm")})
        panes = [{"id": "calm", "title": f"Calm · {p['signal']} {p['vol_days']}-day volatility and its {p['calm_pct']:g}th percentile (%)",
                  "height": 70, "lines": [{"name": "Volatility", "color": "#B084F5", "width": 2, "data": ln("vol", 2)},
                                          {"name": "Limit", "color": "#F5C76B", "width": 1, "data": ln("vol_lim", 2)}], "hlines": []},
                 {"id": "size", "title": f"Money in {p['trade']} (%)", "height": 50, "step": True,
                  "lines": [{"name": "Held", "color": self.color, "width": 2, "area": True, "data": ln("w", 1, 100)}], "hlines": []}]
        main = {"id": "trade", "title": f"{p['trade']} · 1D", "subtitle": "Traded",
                "candles": [{"time": t[i], "open": round(float(fr["o"].iloc[i]), 4), "high": round(float(fr["h"].iloc[i]), 4),
                             "low": round(float(fr["l"].iloc[i]), 4), "close": round(float(fr["c"].iloc[i]), 4)} for i in range(len(fr))],
                "lines": [], "ribbon": [{"time": t[i], "color": STATE_COLOR.get(s, "#2A2E39"), "state": s} for i, s in enumerate(fr["state"].values)],
                "panes": panes, "markers": markers, "tv": tv_url(p["trade"]), "tv_symbol": TV.get(p["trade"], p["trade"])}
        d = self.inputs(now)
        x = d[p["signal"] + "_raw"]
        x = x[x.index >= fr.index[0]]
        xt = [int(pd.Timestamp(v).timestamp()) for v in x.index]
        adj = d[p["signal"]]["c"].astype(float)
        ma = (adj.rolling(int(p["ma_days"])).mean() * (d[p["signal"] + "_raw"]["c"].astype(float) / adj)).reindex(x.index)
        sig = {"id": "signal", "title": f"{p['signal']} · 1D", "subtitle": f"Signal — trend vs its {p['ma_days']}-day average "
               f"({p['confirm']} closes in a row to switch)",
               "candles": [{"time": xt[i], "open": round(float(x["o"].iloc[i]), 4), "high": round(float(x["h"].iloc[i]), 4),
                            "low": round(float(x["l"].iloc[i]), 4), "close": round(float(x["c"].iloc[i]), 4)} for i in range(len(xt))],
               "lines": [{"name": f"SMA {p['ma_days']}", "color": "#FF9800", "width": 2,
                          "data": [{"time": xt[i], "value": round(float(ma.iloc[i]), 4)} if ma.iloc[i] == ma.iloc[i] else {"time": xt[i]}
                                   for i in range(len(xt))]}],
               "markers": [], "panes": [], "tv": tv_url(p["signal"]), "tv_symbol": TV.get(p["signal"], p["signal"])}
        return {"charts": [main, sig], "states": STATE_COLOR}

    def describe(self):
        p = self.params
        s = p["signal"]
        return {"rules": [
            f"Trend (after each US close): turns on after {p['confirm']} closes in a row with {s} (dividends added back) above its "
            f"{p['ma_days']}-day average, off after {p['confirm']} closes in a row below it.",
            f"Calm: {s}'s {p['vol_days']}-day volatility at or below its {p['calm_pct']:g}th percentile of the last {p['calm_lookback']} days; "
            "acts at once.",
            f"Both → 100% {p['trade']} from the next open; otherwise cash. About one round trip a year."],
            "flow": f"{s} confirmed trend + calm → {p['trade']} · cash",
            "tv": f"{s} daily SMA{p['ma_days']}; Historical Volatility {p['vol_days']} (simple returns) vs its {p['calm_pct']:g}th percentile of "
                  f"{p['calm_lookback']}",
            "rule": f"{p['trade']}: {s} > SMA{p['ma_days']} ({p['confirm']} closes to switch) and vol{p['vol_days']} ≤ p{p['calm_pct']:g}; else cash"}

    # ---------------------------------------------------------------- backtest (backtest.py calls this)
    def backtest_run(self, now, cost, delay=0):
        from .. import backtest as BT
        from .momentum_calm import model_2x
        p = self.params
        for s in self.history_symbols():
            BT.ensure_signal_history(s)
        sym, s = p["trade"], p["signal"]
        real = BT.daily_tr(sym)
        cut = pd.Timestamp(p.get("real_from") or "2023-03-20").tz_localize("UTC")
        if real is not None and not real.empty:
            real = real[real.index >= cut]
        base = BT.daily_tr(s)
        tr = model_2x(real, {s: base}, {s: 1.0}, base.index, float(p["model_cost_pct"]) / 100) if base is not None and not base.empty else real
        if tr is None or tr.empty:
            raise BT.BacktestError(f"No daily prices of {sym}")
        cal = md.daily_closed(s, now)
        idx = cal.index[~cal.index.duplicated(keep="last")]
        idx = idx[idx >= tr.index[0]]
        fr = self.frame(now, live=False, idx=idx)
        tr = tr.reindex(fr.index)
        ok = fr["ok"].values & tr["o"].notna().values & tr["c"].notna().values
        if not ok.any():
            raise BT.BacktestError("Not enough overlapping history yet")
        first = int(np.argmax(ok))
        o_tr, c_tr = tr["o"].astype(float).values, tr["c"].astype(float).values
        W = fr["w"].values
        B = BT.Book(cost)
        buf, band = 1 - self.buffer(), self.rebalance_band()
        days, eq, expo, states = [], [], [], []
        cur, drift = 0.0, False
        for i in range(first, len(fr)):
            if np.isnan(o_tr[i]) or np.isnan(c_tr[i]):
                continue
            j = i - delay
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
        built = {}
        rf = real.index[0] if real is not None and not real.empty else None
        if rf is not None and str(rf.date()) > str(days[0]):
            built[sym] = str(rf.date())
        return {"days": days, "eq": eq, "expo": expo, "trades": B.trades, "fees": B.fees, "state": states, "built": built,
                "bench": {sym: tr.dropna(subset=["c"]), s: base}, "rf": BT.daily_tr(BT.RF_SYMBOL), "main": sym,
                "index": s, "data_from": str(days[0]),
                "data_note": f"{s} daily bars (dividends added back) · {sym} daily total-return prices from {built.get(sym) or days[0]}; "
                             f"before that 2 × {s} daily minus {p['model_cost_pct']:g}% a year (the fund followed a telecom index then)"}

    # ---------------------------------------------------------------- health check: independent recompute
    def check_table(self, now, rows=12):
        """The average, the 3-close trend and the volatility recomputed in plain Python for the last closes."""
        p = self.params
        d = self.inputs(now)
        cl = closes(d, p)
        c = [float(v) for v in d[p["signal"]]["c"].astype(float).values]
        nm, k, vd = int(p["ma_days"]), int(p["confirm"]), int(p["vol_days"])
        above = [False] * len(c)
        for i in range(nm - 1, len(c)):
            above[i] = c[i] > sum(c[i - nm + 1:i + 1]) / nm
        trend, on = [False] * len(c), False
        for i in range(len(c)):
            if i >= nm + k - 2 and all(above[i - j] for j in range(k)):
                on = True
            elif i >= nm + k - 2 and not any(above[i - j] for j in range(k)):
                on = False
            trend[i] = on
        cols = [p["signal"], "Above average · bot / check", "Trend · bot / check", "Vol % · bot", "Vol % · check"]
        out, worst = [], 0.0
        for i in range(len(c) - rows, len(c)):
            r = [c[j] / c[j - 1] - 1 for j in range(i - vd + 1, i + 1)]
            m = sum(r) / vd
            vol = (sum((q - m) ** 2 for q in r) / (vd - 1)) ** 0.5 * 252 ** 0.5 * 100
            row = cl.iloc[i]
            bad = bool(row["above"]) != above[i] or bool(row["trend"]) != trend[i] or abs(float(row["vol"]) - vol) > 1e-6
            worst = max(worst, 1.0 if bad else 0.0)
            yn = lambda b: "on" if b else "off"
            out.append({"t": int(pd.Timestamp(cl.index[i]).timestamp()),
                        "vals": [c[i], f"{yn(row['above'])} / {yn(above[i])}", f"{yn(row['trend'])} / {yn(trend[i])}", float(row["vol"]), vol],
                        "ok": not bad})
        return cols, out, worst
