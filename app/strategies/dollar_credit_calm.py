"""Weak dollar + healthy credit + calm emerging markets, with a fast sell on a volatility spike (EET, ProShares Ultra MSCI
Emerging Markets, 2x). Research "EET 2x ETF trading strategies" rounds 1–4 (12 Dec 2026): Strategy 1 with the fast calm sell
("S1 + fast sell"; Strategy 4 without its half-size Strategy 2 leg).

After each US close, on the US trading days (EEM's calendar):
  dollar  DXY (ICE dollar index, Yahoo DX-Y.NYB) below its dollar_ma-day average, OR below its close dollar_back days earlier
  credit  LQD ÷ IEF (dividends added back) above its credit_ma-day average
  calm    EEM's vol_days-day volatility (daily changes, dividends added back, a year) at or below its calm_pct percentile
          of the last calm_lookback days
  buy     out and all three checks true → 100% EET (less the cash buffer) from the next open
  fast    in and the calm check fails → sell at the next open
  slow    in and slow_days closes in a row with any check false → sell at the next open
  else    cash
Backtest prices: EET's own total-return bars from real_from (the research's start of real prices, 4 Jun 2009); before that
2 × EEM's daily move minus model_cost_pct a year (the fund's fee and the cost of the borrowed half).
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import numpy as np
import pandas as pd

from .. import marketdata as md
from .. import markethours as mh
from .base import register
from .regime import NY, RANGE_DAYS, TV, RegimeStrategy, tv_url  # noqa: F401

DXY = "DX-Y.NYB"
STATE_COLOR = {"in": "#0B7285", "grace": "#F5C76B", "out": "#4A5263"}
STATE_TEXT = {"in": "weak dollar, healthy credit, calm", "grace": "held · a check is off, counting bad closes",
              "out": "out · cash"}
TV.update({"EET": "AMEX:EET", "EEM": "AMEX:EEM", DXY: "TVC:DXY", "LQD": "AMEX:LQD", "IEF": "NASDAQ:IEF"})


def asof(series: pd.Series, idx, strict=False) -> np.ndarray:
    """series' last value at or before (strictly before) each date of idx."""
    s = series.dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    if s.empty:
        return np.full(len(idx), np.nan)
    pos = np.searchsorted(s.index.values, pd.DatetimeIndex(idx).values, side="left" if strict else "right") - 1
    return np.where(pos >= 0, s.values[np.clip(pos, 0, None)], np.nan)


def gt(a: pd.Series, b: pd.Series) -> np.ndarray:
    """a > b, False where either is missing (as in the research)."""
    return ((a > b) & a.notna() & b.notna()).values


def machine(entry, exit_now, exit_slow, k_slow) -> np.ndarray:
    """In when `entry`; out when `exit_now`, or after k_slow closes in a row of `exit_slow` (the research's z4.machine)."""
    n = len(entry)
    out = np.zeros(n, dtype=bool)
    bad = np.zeros(n, dtype=int)
    st, rs = False, 0
    for t in range(n):
        rs = rs + 1 if exit_slow[t] else 0
        if not st:
            if entry[t]:
                st, rs = True, 0
        elif exit_now[t] or rs >= k_slow:
            st = False
        out[t] = st
        bad[t] = rs if st else 0
    return out, bad


def closes(d: dict, p) -> pd.DataFrame:
    """One row per US close (EEM's calendar): the three checks and the state at that close."""
    eem = d["EEM"]["c"].astype(float)
    cal = eem.index
    fr = pd.DataFrame(index=cal)
    dxy = pd.Series(asof(d[DXY]["c"].astype(float), cal), index=cal)
    fr["dxy"] = dxy
    fr["dxy_ma"] = dxy.rolling(int(p["dollar_ma"])).mean()
    fr["dxy_back"] = dxy.shift(int(p["dollar_back"]))
    d_ma, d_back = gt(fr["dxy_ma"], dxy), gt(fr["dxy_back"], dxy)
    fr["d_ma"], fr["d_back"] = d_ma, d_back
    fr["dollar"] = d_ma | d_back
    cr = pd.Series(asof(d["LQD"]["c"].astype(float), cal) / asof(d["IEF"]["c"].astype(float), cal), index=cal)
    fr["cr"] = cr
    fr["cr_ma"] = cr.rolling(int(p["credit_ma"])).mean()
    fr["credit"] = gt(cr, fr["cr_ma"])
    v = eem.pct_change(fill_method=None).rolling(int(p["vol_days"])).std() * np.sqrt(252) * 100
    lim = v.rolling(int(p["calm_lookback"])).quantile(float(p["calm_pct"]) / 100)
    fr["vol"], fr["vol_lim"] = v, lim
    fr["calm"] = ((v <= lim) & v.notna() & lim.notna()).values
    fr["ok"] = (fr["dxy_ma"].notna() & fr["dxy_back"].notna() & fr["cr_ma"].notna() & lim.notna()).values
    raw = fr["dollar"].values & fr["credit"].values & fr["calm"].values
    fr["raw"] = raw
    held, bad = machine(raw, ~fr["calm"].values, ~raw, int(p["slow_days"]))
    held &= fr["ok"].values
    fr["held"], fr["bad"] = held, np.where(held, bad, 0)
    return fr


def signals(idx, d: dict, p) -> pd.DataFrame:
    """One row per US session: what holds from its open, decided at the US close before it."""
    cl = closes(d, p)
    fr = pd.DataFrame(index=idx)
    for k in ("dxy", "dxy_ma", "dxy_back", "cr", "cr_ma", "vol", "vol_lim", "bad"):
        fr[k] = asof(cl[k].astype(float), idx, strict=True)
    for k in ("d_ma", "d_back", "dollar", "credit", "calm", "raw", "held", "ok"):
        fr[k] = np.nan_to_num(asof(cl[k].astype(float), idx, strict=True), nan=0.0).astype(bool)
    fr["close_t"] = asof(pd.Series(cl.index.view("int64") // 10**9, index=cl.index).astype(float), idx, strict=True)
    fr["w"] = np.where(fr["held"].values, 1.0, 0.0)
    all3 = fr["dollar"].values & fr["credit"].values & fr["calm"].values
    fr["state"] = np.where(~fr["ok"].values, "", np.where(fr["held"].values, np.where(all3, "in", "grace"), "out"))
    return fr


@register
class DollarCreditCalmStrategy(RegimeStrategy):
    type = "dollar_credit_calm"
    label = "Weak dollar + credit + calm, fast sell on a volatility spike (emerging markets 2x)"
    family = "regime"
    timeframe = "1D"
    description = ("Daily: holds EET while the dollar is weak (DXY below its 200-day average or below its level 126 days ago), "
                   "credit is healthy (LQD ÷ IEF above its 150-day average) and emerging markets are calm (EEM's 20-day volatility "
                   "at or below its 95th percentile of a year). Sells at the next open when the calm check fails, otherwise after "
                   "3 closes in a row with a check off; cash otherwise.")
    PARAMS = [
        {"key": "trade", "label": "Trade with", "kind": "symbol", "default": "EET", "group": "Symbols"},
        {"key": "dollar_ma", "label": "Dollar: DXY below its average of (days)", "kind": "int", "default": 200, "min": 20, "max": 400, "group": "Dollar"},
        {"key": "dollar_back", "label": "… or below its close of (days ago)", "kind": "int", "default": 126, "min": 5, "max": 400, "group": "Dollar"},
        {"key": "credit_ma", "label": "Credit: LQD ÷ IEF above its average of (days)", "kind": "int", "default": 150, "min": 20, "max": 400,
         "group": "Credit"},
        {"key": "vol_days", "label": "Calm: EEM volatility over (days)", "kind": "int", "default": 20, "min": 5, "max": 120, "group": "Calm"},
        {"key": "calm_pct", "label": "Calm: at or below its percentile", "kind": "float", "default": 95.0, "min": 50, "max": 100, "group": "Calm"},
        {"key": "calm_lookback", "label": "Calm: percentile of the last (days)", "kind": "int", "default": 252, "min": 60, "max": 1000, "group": "Calm"},
        {"key": "slow_days", "label": "Sell after this many closes in a row with a check off", "kind": "int", "default": 3, "min": 1, "max": 20,
         "group": "Selling", "help": "A failed calm check sells at the next open without waiting"},
        {"key": "real_from", "label": "Backtest: EET's own prices from (date)", "kind": "text", "default": "2009-06-04", "group": "Backtest"},
        {"key": "model_cost_pct", "label": "Backtest: before that 2 × EEM, minus (% a year)", "kind": "float", "default": 4.0, "min": 0, "max": 20,
         "group": "Backtest"},
        {"key": "cash_buffer_pct", "label": "Cash buffer %", "kind": "float", "default": 1.0, "min": 0, "max": 20, "group": "Money"},
        {"key": "rebalance_band_pct", "label": "Rebalance band %", "kind": "float", "default": 20.0, "min": 1, "max": 50, "group": "Money"},
    ]
    SIG = ["EEM", DXY, "LQD", "IEF"]
    ADJ = ("EEM", "LQD", "IEF")           # dividends added back (EEM pays twice a year; LQD and IEF every month)

    # ---------------------------------------------------------------- symbols
    def read_symbols(self):
        return list(dict.fromkeys([self.params["trade"]] + self.SIG))

    def data_needs(self):
        return [(s, "1d") for s in self.read_symbols()]

    def history_symbols(self):
        return self.read_symbols()

    def bench_extra(self):
        return ["EEM"]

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
            if s in self.ADJ:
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
        if idx is None:
            idx = d["EEM"].index
            if live:
                nxt = self.next_session(idx[-1], now)
                if nxt is not None:
                    idx = idx.append(pd.DatetimeIndex([pd.Timestamp(nxt).tz_localize("UTC")]))
        fr = signals(idx, d, p)
        tr = d[p["trade"]].reindex(idx)
        for k in ("o", "h", "l", "c"):
            fr[k] = tr[k].astype(float).values
        if len(fr) < 5 or not fr["ok"].any():
            need = max(int(p["dollar_ma"]), int(p["dollar_back"]), int(p["credit_ma"]), int(p["vol_days"]) + int(p["calm_lookback"])) + 2
            raise md.DataError(f"Need about {need} daily closes of EEM, DXY, LQD and IEF")
        return fr

    # ---------------------------------------------------------------- live
    def target_w(self, w):
        w = float(w)
        return {self.params["trade"]: round(min(w, 1.0) * (1 - self.buffer()), 4)} if w > 1e-9 else {}

    def target_for(self, state, size=None):
        return self.target_w(size if size is not None else (1.0 if state in ("in", "grace") else 0.0))

    def is_buy_signal(self, sig: dict) -> bool:
        return sig.get("kind") == "BUY"

    def signal_message(self, h):
        return f"{h['kind']} · {self.name}\n{h['text']}"

    def fails(self, r) -> list:
        p = self.params
        out = []
        if not r["dollar"]:
            out.append(f"dollar strong (DXY above its {p['dollar_ma']}-day average and its level {p['dollar_back']} days ago)")
        if not r["credit"]:
            out.append(f"credit weak (LQD ÷ IEF below its {p['credit_ma']}-day average)")
        if not r["calm"]:
            out.append(f"EM volatility {r['vol']:.0f}% above its {p['calm_pct']:g}th percentile {r['vol_lim']:.0f}%")
        return out

    def why(self, fr, i):
        p = self.params
        r = fr.iloc[i]
        a = fr.iloc[i - 1] if i > 0 else r
        if r["held"] and not a["held"]:
            return (f"Weak dollar, healthy credit and calm EM (volatility {r['vol']:.0f}% ≤ {r['vol_lim']:.0f}%) · buy "
                    f"{p['trade']} at the open")
        if a["held"] and not r["held"]:
            if not r["calm"]:
                return (f"Volatility spike: EEM's {p['vol_days']}-day volatility {r['vol']:.0f}% above its {p['calm_pct']:g}th "
                        f"percentile {r['vol_lim']:.0f}% · fast sell at the open")
            return f"{p['slow_days']} closes in a row with a check off ({'; '.join(self.fails(r)) or 'a check off'}) · sell at the open"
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
        dpct = (rl["dxy"] / rl["dxy_ma"] - 1) * 100
        bpct = (rl["dxy"] / rl["dxy_back"] - 1) * 100
        cpct = (rl["cr"] / rl["cr_ma"] - 1) * 100
        held = bool(rl["held"])
        checks = [
            {"k": f"Dollar · DXY below its {p['dollar_ma']}-day average, or below {p['dollar_back']} days ago",
             "v": f"{rl['dxy']:.2f} vs average {rl['dxy_ma']:.2f} ({dpct:+.1f}%) · vs {rl['dxy_back']:.2f} ({bpct:+.1f}%)",
             "cls": "up" if rl["dollar"] else "dn", "h": "Weak dollar: pass" if rl["dollar"] else "Strong dollar: both above"},
            {"k": f"Credit · LQD ÷ IEF above its {p['credit_ma']}-day average", "v": f"{rl['cr']:.4f} vs {rl['cr_ma']:.4f} · {cpct:+.2f}%",
             "cls": "up" if rl["credit"] else "dn", "h": "Dividends added back"},
            {"k": f"Calm · EEM {p['vol_days']}-day volatility ≤ its {p['calm_pct']:g}th percentile of {p['calm_lookback']} days",
             "v": f"{rl['vol']:.1f}% vs limit {rl['vol_lim']:.1f}%", "cls": "up" if rl["calm"] else "dn",
             "h": "A fail sells at the next open" if held else "Needed to buy"},
            {"k": "Bad closes in a row (while held)", "v": f"{int(rl['bad'])} of {p['slow_days']}" if held else "—",
             "cls": "warn" if held and rl["bad"] > 0 else "", "h": f"Sells after {p['slow_days']} closes in a row with a check off"}]
        tiles = [{"k": "in", "title": "In", "text": "Weak dollar, healthy credit, calm EM: all three checks pass",
                  "hold": f"100% {p['trade']}", "color": STATE_COLOR["in"]},
                 {"k": "grace", "title": "In · counting", "text": f"Held, but the dollar or credit check is off: sells after {p['slow_days']} "
                  "bad closes in a row", "hold": f"100% {p['trade']}", "color": STATE_COLOR["grace"]},
                 {"k": "out", "title": "Out", "text": "Waiting for all three checks; a volatility spike sells at once",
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
            log_rows.append({"date": str(fr.index[i].date()), "close": num(q["c"]), "dxy": num(q["dxy"]),
                             "dollar": "weak" if q["dollar"] else "strong", "credit": "ok" if q["credit"] else "weak",
                             "vol": num(q["vol"]), "lim": num(q["vol_lim"]), "held": num(q["w"] * 100), "state": q["state"],
                             "changed": bool(i > 0 and abs(w[i] - w[i - 1]) > 1e-9), "from": sts[i - 1] if i > 0 else None})
        log_cols = [{"k": "close", "label": p["trade"], "fmt": "n2"}, {"k": "dxy", "label": "DXY", "fmt": "n2"},
                    {"k": "dollar", "label": "Dollar"}, {"k": "credit", "label": "Credit"}, {"k": "vol", "label": "EM vol %", "fmt": "n1"},
                    {"k": "lim", "label": "Limit %", "fmt": "n1"}, {"k": "held", "label": "Held %", "fmt": "n0"}]
        label = {"in": f"IN · 100% {p['trade']} · weak dollar, credit, calm",
                 "grace": f"IN · 100% {p['trade']} · {int(rl['bad'])} of {p['slow_days']} bad closes",
                 "out": "OUT · cash · " + ("; ".join(x.split(" (")[0] for x in self.fails(rl)) or "waiting")}[state]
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
                fast = not fr["calm"].iloc[i]
                markers.append({"time": t[i], "position": "aboveBar", "color": "#E040FB", "shape": "arrowDown",
                                "text": "Fast sell" if fast else "Sell"})
        fr = fr.assign(dgap=(fr["dxy"] / fr["dxy_ma"] - 1) * 100, cgap=(fr["cr"] / fr["cr_ma"] - 1) * 100)
        panes = [{"id": "dollar", "title": f"Dollar · DXY vs its {p['dollar_ma']}-day average (%)", "height": 70,
                  "lines": [{"name": "DXY vs average", "color": "#5B8DEF", "width": 2, "data": ln("dgap", 2)}], "hlines": [{"value": 0, "label": "0"}]},
                 {"id": "credit", "title": f"Credit · LQD ÷ IEF vs its {p['credit_ma']}-day average (%)", "height": 60,
                  "lines": [{"name": "Credit vs average", "color": "#20C997", "width": 2, "data": ln("cgap", 2)}], "hlines": [{"value": 0, "label": "0"}]},
                 {"id": "calm", "title": f"Calm · EEM {p['vol_days']}-day volatility and its {p['calm_pct']:g}th percentile (%)", "height": 70,
                  "lines": [{"name": "EEM volatility", "color": "#B084F5", "width": 2, "data": ln("vol", 2)},
                            {"name": "Limit", "color": "#F5C76B", "width": 1, "data": ln("vol_lim", 2)}], "hlines": []},
                 {"id": "size", "title": f"Money in {p['trade']} (%)", "height": 50, "step": True,
                  "lines": [{"name": "Held", "color": self.color, "width": 2, "area": True, "data": ln("w", 1, 100)}], "hlines": []}]
        main = {"id": "trade", "title": f"{p['trade']} · 1D", "subtitle": "Traded",
                "candles": [{"time": t[i], "open": round(float(fr["o"].iloc[i]), 4), "high": round(float(fr["h"].iloc[i]), 4),
                             "low": round(float(fr["l"].iloc[i]), 4), "close": round(float(fr["c"].iloc[i]), 4)} for i in range(len(fr))],
                "lines": [], "ribbon": [{"time": t[i], "color": STATE_COLOR.get(s, "#2A2E39"), "state": s} for i, s in enumerate(fr["state"].values)],
                "panes": panes, "markers": markers, "tv": tv_url(p["trade"]), "tv_symbol": TV.get(p["trade"], p["trade"])}
        d = self.inputs(now)
        dx = d[DXY]
        dx = dx[dx.index >= fr.index[0]]
        dt = [int(pd.Timestamp(x).timestamp()) for x in dx.index]
        full = d[DXY]["c"].astype(float)
        ma = full.rolling(int(p["dollar_ma"])).mean().reindex(dx.index).values
        dollar = {"id": "dxy", "title": "Dollar index (DXY) · 1D", "subtitle": f"Signal — weak when below its {p['dollar_ma']}-day average "
                  f"or below its close {p['dollar_back']} days ago",
                  "candles": [{"time": dt[i], "open": round(float(dx["o"].iloc[i]), 4), "high": round(float(dx["h"].iloc[i]), 4),
                               "low": round(float(dx["l"].iloc[i]), 4), "close": round(float(dx["c"].iloc[i]), 4)} for i in range(len(dt))],
                  "lines": [{"name": f"SMA {p['dollar_ma']}", "color": "#FF9800", "width": 2,
                             "data": [{"time": dt[i], "value": round(float(ma[i]), 4)} if ma[i] == ma[i] else {"time": dt[i]} for i in range(len(dt))]}],
                  "markers": [], "panes": [], "tv": tv_url(DXY), "tv_symbol": TV[DXY]}
        return {"charts": [main, dollar], "states": STATE_COLOR}

    def describe(self):
        p = self.params
        return {"rules": [
            f"Dollar (after each US close): DXY below its {p['dollar_ma']}-day average, or below its close {p['dollar_back']} trading days earlier.",
            f"Credit: LQD ÷ IEF (dividends added back) above its {p['credit_ma']}-day average.",
            f"Calm: EEM's {p['vol_days']}-day volatility at or below its {p['calm_pct']:g}th percentile of the last {p['calm_lookback']} days.",
            f"Buy: all three pass → 100% {p['trade']} from the next open.",
            f"Fast sell: the calm check fails → sell at the next open. Otherwise sell after {p['slow_days']} closes in a row with any check off.",
            "Cash otherwise. About 6 order days a year."],
            "flow": f"DXY + LQD/IEF + EEM volatility → {p['trade']} · cash",
            "tv": f"TVC:DXY daily SMA{p['dollar_ma']} and {p['dollar_back']}-bar change; LQD/IEF ratio SMA{p['credit_ma']}; "
                  f"EEM Historical Volatility {p['vol_days']} (simple returns) vs its {p['calm_pct']:g}th percentile of {p['calm_lookback']}",
            "rule": f"{p['trade']}: buy when DXY < SMA{p['dollar_ma']} or < {p['dollar_back']}d ago, LQD/IEF > SMA{p['credit_ma']} and EEM vol ≤ "
                    f"p{p['calm_pct']:g}; sell next open on a vol spike, else after {p['slow_days']} bad closes"}

    # ---------------------------------------------------------------- backtest (backtest.py calls this)
    def backtest_run(self, now, cost, delay=0):
        from .. import backtest as BT
        from .momentum_calm import model_2x
        p = self.params
        for s in self.history_symbols():
            BT.ensure_signal_history(s)
        sym = p["trade"]
        real = BT.daily_tr(sym)
        cut = pd.Timestamp(p.get("real_from") or "2009-06-04").tz_localize("UTC")
        if real is not None and not real.empty:
            real = real[real.index >= cut]
        eem = BT.daily_tr("EEM")
        if eem is not None and not eem.empty:
            tr = model_2x(real, {"EEM": eem}, {"EEM": 1.0}, eem.index, float(p["model_cost_pct"]) / 100)
        else:
            tr = real
        if tr is None or tr.empty:
            raise BT.BacktestError(f"No daily prices of {sym}")
        cal = md.daily_closed("EEM", now)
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
                "bench": {sym: tr.dropna(subset=["c"]), "EEM": eem}, "rf": BT.daily_tr(BT.RF_SYMBOL), "main": sym,
                "index": "EEM", "data_from": str(days[0]),
                "data_note": f"DXY (Yahoo DX-Y.NYB), EEM, LQD and IEF daily bars (dividends added back on the funds) · {sym} daily "
                             f"total-return prices from {built.get(sym) or days[0]}; before that 2 × EEM daily minus "
                             f"{p['model_cost_pct']:g}% a year"}

    # ---------------------------------------------------------------- health check: independent recompute
    def check_table(self, now, rows=12):
        """The three checks recomputed in plain Python from the same prices, for the last closes."""
        p = self.params
        d = self.inputs(now)
        cl = closes(d, p)
        eem = d["EEM"]["c"].astype(float)
        days = list(eem.index)
        dx = asof(d[DXY]["c"].astype(float), days)
        cr = asof(d["LQD"]["c"].astype(float), days) / asof(d["IEF"]["c"].astype(float), days)
        e = [float(x) for x in eem.values]
        nm, nb, nc, nv, nl = int(p["dollar_ma"]), int(p["dollar_back"]), int(p["credit_ma"]), int(p["vol_days"]), int(p["calm_lookback"])
        vols = [float("nan")] * len(e)
        for i in range(nv, len(e)):
            r = [e[k] / e[k - 1] - 1 for k in range(i - nv + 1, i + 1)]
            m = sum(r) / nv
            vols[i] = (sum((x - m) ** 2 for x in r) / (nv - 1)) ** 0.5 * 252 ** 0.5 * 100
        cols = ["DXY", "Dollar · bot / check", "Credit · bot / check", "EM vol %", "Calm · bot / check"]
        out, worst = [], 0.0
        for i in range(len(days) - rows, len(days)):
            if i < max(nm, nb, nc, nv + nl):
                continue
            dma = sum(dx[i - nm + 1:i + 1]) / nm
            dol = dx[i] < dma or dx[i] < dx[i - nb]
            cma = sum(cr[i - nc + 1:i + 1]) / nc
            cre = cr[i] > cma
            win = sorted(vols[i - nl + 1:i + 1])
            pos = (len(win) - 1) * float(p["calm_pct"]) / 100
            lo = int(pos)
            lim = win[lo] + (win[min(lo + 1, len(win) - 1)] - win[lo]) * (pos - lo)
            calm = vols[i] <= lim
            r = cl.iloc[i]
            bad = bool(r["dollar"]) != dol or bool(r["credit"]) != cre or bool(r["calm"]) != calm
            worst = max(worst, 1.0 if bad else 0.0)
            yn = lambda b: "on" if b else "off"
            out.append({"t": int(pd.Timestamp(days[i]).timestamp()),
                        "vals": [float(dx[i]), f"{yn(r['dollar'])} / {yn(dol)}", f"{yn(r['credit'])} / {yn(cre)}", vols[i],
                                 f"{yn(r['calm'])} / {yn(calm)}"], "ok": not bad})
        return cols, out, worst
