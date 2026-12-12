"""Half in each of two staples rules (UGE, ProShares Ultra Consumer Staples, 2x XLP). Research "UGE 2x ETF trading strategies"
rounds 1–3 (12 Dec 2026): Strategy 1+ and Strategy 2+, half the money in each, the halves set back to equal each January.

At each US close (XLP's calendar), for each half:
  hold   SPY SMA(fast) > SMA(slow) and XLP's vol_days-day volatility (daily changes, a year) < vol_cap
         Strategy 1+: slow = slow1 (250); Strategy 2+: slow = slow2 (200) and the credit band on
  credit (Strategy 2+) LQD ÷ IEF against its credit_ma-day average: turns on above +band %, off below −band %, otherwise keeps
         its state (on before LQD and IEF have enough history, as in the research)
  dip    on a day the half is not holding: XLP RSI(rsi_len) < rsi_buy while XLP is below its dip_ma-day average → in; out after
         the first XLP close above the day before's high, or after dip_days closes (a new dip can start the day one ends)
  else   cash
The two halves are one position in UGE: its size is the money-weighted average of the halves (each grows with what it holds),
set back to share1 / the rest on the first trading day of each year. Signals on dividend-adjusted closes (the dip's exit on
plain highs and closes). Backtest prices: UGE followed a different index until 17 Mar 2023 (Dow Jones US Consumer Goods);
before real_from it is modelled as 2 × XLP's daily move minus model_cost_pct a year, as in the research.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta

import numpy as np
import pandas as pd

from .. import marketdata as md
from .. import markethours as mh
from ..indicators import rsi as ta_rsi
from .base import register
from .dollar_credit_calm import asof, gt
from .regime import NY, RANGE_DAYS, TV, RegimeStrategy, tv_url  # noqa: F401

STATE_COLOR = {"both": "#0CA678", "one": "#8CE99A", "dip": "#F5C76B", "out": "#4A5263"}
STATE_TEXT = {"both": "both halves in", "one": "one half in", "dip": "dip trade only", "out": "out · cash"}
TV.update({"UGE": "AMEX:UGE", "XLP": "AMEX:XLP", "SPY": "AMEX:SPY"})


def hyst(on, off) -> np.ndarray:
    """On after an `on` day, off after an `off` day, otherwise the day before's state (off at the start)."""
    return pd.Series(np.where(on, 1.0, np.where(off, 0.0, np.nan))).ffill().fillna(0).values.astype(bool)


def positions(hold, E, X, N) -> tuple:
    """The research's engine (lib.positions): in while `hold`; otherwise a dip opens on E and ends on X or after N closes.
    Returns (in at the close, reason: 'hold' | 'dip' | '')."""
    n = len(hold)
    tg = np.zeros(n, dtype=bool)
    why = np.array([""] * n, dtype=object)
    indip, dd = False, 0
    for t in range(n):
        if hold[t]:
            tg[t], why[t], indip, dd = True, "hold", False, 0
            continue
        if indip:
            dd += 1
            if X[t] or dd >= N:
                indip = False
        if not indip and E[t]:
            indip, dd = True, 0
        if indip:
            tg[t], why[t] = True, "dip"
    return tg, why


def closes(d: dict, p) -> pd.DataFrame:
    """One row per US close (XLP's calendar): both halves' checks and positions."""
    x = d["XLP"]
    cal = x.index
    c = x["c"].astype(float)
    fr = pd.DataFrame(index=cal)
    s = pd.Series(asof(d["SPY"]["c"].astype(float), cal), index=cal)
    fr["spy"] = s
    fr["spy_fast"] = s.rolling(int(p["fast"])).mean()
    fr["spy_s1"] = s.rolling(int(p["slow1"])).mean()
    fr["spy_s2"] = s.rolling(int(p["slow2"])).mean()
    fr["gc1"], fr["gc2"] = gt(fr["spy_fast"], fr["spy_s1"]), gt(fr["spy_fast"], fr["spy_s2"])
    v = c.pct_change(fill_method=None).rolling(int(p["vol_days"])).std() * np.sqrt(252) * 100
    fr["vol"] = v
    fr["calm"] = ((v < float(p["vol_cap"])) & v.notna()).values
    cr = pd.Series(asof(d["LQD"]["c"].astype(float), cal) / asof(d["IEF"]["c"].astype(float), cal), index=cal)
    m = cr.rolling(int(p["credit_ma"])).mean()
    b = float(p["credit_band"]) / 100
    st = hyst(gt(cr, m * (1 + b)), gt(m * (1 - b), cr))
    fr["cr"], fr["cr_ma"] = cr, m
    fr["credit"] = np.where(m.notna().values, st, True)
    fr["xlp"] = c
    fr["xlp_ma"] = c.rolling(int(p["dip_ma"])).mean()
    fr["rsi"] = ta_rsi(c.values, int(p["rsi_len"]))
    raw = d.get("XLP_raw", x)
    rc, rh = raw["c"].astype(float).reindex(cal), raw["h"].astype(float).reindex(cal)
    E = gt(pd.Series(float(p["rsi_buy"]), index=cal), pd.Series(fr["rsi"].values, index=cal)) & gt(fr["xlp_ma"], c)
    X = gt(rc, rh.shift(1))
    fr["dip_in"], fr["dip_out"] = E, X
    fr["h1"] = fr["gc1"].values & fr["calm"].values
    fr["h2"] = fr["gc2"].values & fr["calm"].values & fr["credit"].values
    N = int(p["dip_days"])
    fr["t1"], fr["r1"] = positions(fr["h1"].values, E, X, N)
    fr["t2"], fr["r2"] = positions(fr["h2"].values, E, X, N)
    fr["ok"] = (fr["spy_s1"].notna() & fr["vol"].notna() & fr["xlp_ma"].notna()).values
    return fr


def mix(fr: pd.DataFrame, ret: np.ndarray, share1: float) -> np.ndarray:
    """The UGE size at each close: two pots (share1 / the rest on each year's first close) growing with what they held over the
    day; the size changes only when a half's position changes or a year starts (between, the holding drifts as the pots do)."""
    t1, t2 = fr["t1"].values.astype(float), fr["t2"].values.astype(float)
    years = np.array([pd.Timestamp(d).year for d in fr.index])
    n = len(fr)
    w0 = np.array([share1, 1 - share1])
    v = w0.copy()
    out = np.zeros(n)
    for i in range(n):
        if i > 0:
            r = ret[i] if np.isfinite(ret[i]) else 0.0
            v = v * (1 + np.array([t1[i - 1], t2[i - 1]]) * r)
            if years[i] != years[i - 1]:
                v = w0 * v.sum()
        full = float((v[0] * t1[i] + v[1] * t2[i]) / v.sum())
        if i > 0 and years[i] == years[i - 1] and t1[i] == t1[i - 1] and t2[i] == t2[i - 1]:
            out[i] = out[i - 1]
        else:
            out[i] = full
    return out


@register
class StaplesHalfStrategy(RegimeStrategy):
    type = "staples_half"
    label = "Half in each: S&P cross + calm staples (+ credit band), with RSI dips (staples 2x)"
    family = "regime"
    timeframe = "1D"
    description = ("Daily: two halves on UGE, set back to equal each January. Strategy 1+ holds while SPY's 50-day average is above "
                   "its 250-day and XLP's 60-day volatility is under 20%; Strategy 2+ uses the 200-day and also needs the credit "
                   "band on (LQD ÷ IEF vs its 150-day average, ±0.5%). On other days each half buys XLP RSI(2) < 15 dips below "
                   "XLP's 200-day average; cash otherwise.")
    PARAMS = [
        {"key": "trade", "label": "Trade with", "kind": "symbol", "default": "UGE", "group": "Symbols"},
        {"key": "fast", "label": "SPY fast average (days)", "kind": "int", "default": 50, "min": 5, "max": 200, "group": "Market"},
        {"key": "slow1", "label": "Strategy 1+: SPY slow average (days)", "kind": "int", "default": 250, "min": 50, "max": 400, "group": "Market"},
        {"key": "slow2", "label": "Strategy 2+: SPY slow average (days)", "kind": "int", "default": 200, "min": 50, "max": 400, "group": "Market"},
        {"key": "vol_days", "label": "Calm: XLP volatility over (days)", "kind": "int", "default": 60, "min": 10, "max": 250, "group": "Calm"},
        {"key": "vol_cap", "label": "Calm: below (% a year)", "kind": "float", "default": 20.0, "min": 5, "max": 60, "group": "Calm"},
        {"key": "credit_ma", "label": "Strategy 2+: LQD ÷ IEF average (days)", "kind": "int", "default": 150, "min": 20, "max": 400, "group": "Credit"},
        {"key": "credit_band", "label": "Strategy 2+: band around it (%)", "kind": "float", "default": 0.5, "min": 0, "max": 5, "group": "Credit",
         "help": "On above +band, off below −band, otherwise unchanged. The research found this setting fragile: keep 0.5"},
        {"key": "rsi_len", "label": "Dip: XLP RSI length", "kind": "int", "default": 2, "min": 2, "max": 14, "group": "Dips"},
        {"key": "rsi_buy", "label": "Dip: RSI below", "kind": "float", "default": 15.0, "min": 1, "max": 50, "group": "Dips"},
        {"key": "dip_ma", "label": "Dip: only while XLP is below its average of (days)", "kind": "int", "default": 200, "min": 20, "max": 400,
         "group": "Dips"},
        {"key": "dip_days", "label": "Dip: sell after this many closes at most", "kind": "int", "default": 5, "min": 1, "max": 20, "group": "Dips",
         "help": "Or sooner, at the first XLP close above the day before's high"},
        {"key": "share1", "label": "Strategy 1+'s share each January (%)", "kind": "float", "default": 50.0, "min": 0, "max": 100, "group": "Money"},
        {"key": "real_from", "label": "Backtest: UGE's own prices from (date)", "kind": "text", "default": "2023-03-20", "group": "Backtest",
         "help": "UGE followed another index until 17 Mar 2023"},
        {"key": "model_cost_pct", "label": "Backtest: before that 2 × XLP, minus (% a year)", "kind": "float", "default": 3.9, "min": 0, "max": 20,
         "group": "Backtest"},
        {"key": "cash_buffer_pct", "label": "Cash buffer %", "kind": "float", "default": 1.0, "min": 0, "max": 20, "group": "Money"},
        {"key": "rebalance_band_pct", "label": "Rebalance band %", "kind": "float", "default": 20.0, "min": 1, "max": 50, "group": "Money"},
    ]
    SIG = ["XLP", "SPY", "LQD", "IEF"]
    ADJ = ("XLP", "SPY", "LQD", "IEF")
    MODEL = "XLP"
    INDEX = "XLP"

    # ---------------------------------------------------------------- symbols
    def read_symbols(self):
        return list(dict.fromkeys([self.params["trade"]] + self.SIG))

    def data_needs(self):
        return [(s, "1d") for s in self.read_symbols()]

    def history_symbols(self):
        return self.read_symbols()

    def bench_extra(self):
        return [self.INDEX]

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
                if s == self.INDEX:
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

    def closes(self, d):
        return closes(d, self.params)

    def frame(self, now, live=True, idx=None, tser=None) -> pd.DataFrame:
        """One row per US session: what holds from its open (decided at the close before)."""
        p = self.params
        d = self.inputs(now)
        cl = self.closes(d)
        tr = tser if tser is not None else d[p["trade"]]
        r = tr["c"].astype(float).reindex(cl.index)
        cl["size"] = mix(cl, (r / r.shift(1) - 1).values, float(p["share1"]) / 100)
        cl.loc[~cl["ok"].values, "size"] = 0.0
        if idx is None:
            idx = cl.index
            if live:
                nxt = self.next_session(idx[-1], now)
                if nxt is not None:
                    idx = idx.append(pd.DatetimeIndex([pd.Timestamp(nxt).tz_localize("UTC")]))
        fr = pd.DataFrame(index=idx)
        num = [k for k in cl.columns if k not in ("r1", "r2") and cl[k].dtype != bool]
        for k in num:
            fr[k] = asof(cl[k].astype(float), idx, strict=True)
        for k in [k for k in cl.columns if cl[k].dtype == bool]:
            fr[k] = np.nan_to_num(asof(cl[k].astype(float), idx, strict=True), nan=0.0).astype(bool)
        pos = np.searchsorted(cl.index.values, pd.DatetimeIndex(idx).values, side="left") - 1
        for k in ("r1", "r2"):
            fr[k] = np.where(pos >= 0, cl[k].values[np.clip(pos, 0, None)], "")
        fr["close_t"] = asof(pd.Series(cl.index.view("int64") // 10**9, index=cl.index).astype(float), idx, strict=True)
        fr["w"] = np.round(np.nan_to_num(fr["size"].values), 4)
        both, one = fr["t1"].values & fr["t2"].values, fr["t1"].values | fr["t2"].values
        hold_any = (fr["r1"].values == "hold") | (fr["r2"].values == "hold")
        fr["state"] = np.where(~fr["ok"].values, "", np.where(both & hold_any, "both", np.where(one & hold_any, "one",
                               np.where(one, "dip", "out"))))
        trd = d[p["trade"]].reindex(idx)
        for k in ("o", "h", "l", "c"):
            fr[k] = trd[k].astype(float).values
        if len(fr) < 5 or not fr["ok"].any():
            raise md.DataError(f"Need about {int(p['slow1']) + 2} daily closes of SPY and XLP")
        return fr

    # ---------------------------------------------------------------- live
    def target_w(self, w):
        w = float(w)
        return {self.params["trade"]: round(min(w, 1.0) * (1 - self.buffer()), 4)} if w > 1e-9 else {}

    def target_for(self, state, size=None):
        return self.target_w(size if size is not None else (1.0 if state in ("both",) else 0.5 if state in ("one", "dip") else 0.0))

    def is_buy_signal(self, sig: dict) -> bool:
        return sig.get("kind") == "BUY"

    def signal_message(self, h):
        return f"{h['kind']} · {self.name}\n{h['text']}"

    def half_word(self, k, r):
        return {"hold": "in", "dip": "dip", "": "out"}[r]

    def half_why(self, k, r, a=None):
        p = self.params
        slow = p["slow1"] if k == 1 else p["slow2"]
        gc = r[f"gc{k}"]
        parts = []
        if not gc:
            parts.append(f"SPY SMA{p['fast']} below SMA{slow}")
        if not r["calm"]:
            parts.append(f"XLP {p['vol_days']}-day volatility {r['vol']:.1f}% ≥ {p['vol_cap']:g}%")
        if k == 2 and not r["credit"]:
            parts.append("credit band off")
        return "; ".join(parts) or "all checks pass"

    def why(self, fr, i):
        p = self.params
        r, a = fr.iloc[i], fr.iloc[i - 1] if i > 0 else fr.iloc[i]
        names = {1: "Strategy 1+", 2: "Strategy 2+"}
        parts = []
        for k in (1, 2):
            ra, rz = a[f"r{k}"], r[f"r{k}"]
            if ra != rz:
                if rz == "hold":
                    why = "SPY cross up, XLP calm" + (", credit band on" if k == 2 else "")
                elif rz == "dip":
                    why = f"XLP RSI({p['rsi_len']}) {r['rsi']:.1f} < {p['rsi_buy']:g} below its SMA{p['dip_ma']}"
                elif ra == "dip":
                    why = "dip over (XLP closed above the day before's high, or day limit)"
                else:
                    why = self.half_why(k, r)
                parts.append(f"{names[k]}: {self.half_word(k, ra)} → {self.half_word(k, rz)} ({why})")
        if not parts and pd.Timestamp(fr.index[i]).year != pd.Timestamp(fr.index[i - 1]).year:
            parts.append("new year: the halves set back to equal")
        return "; ".join(parts) + f" · {r['w'] * 100:.0f}% {p['trade']}"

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
        g1 = (rl["spy_fast"] / rl["spy_s1"] - 1) * 100
        g2 = (rl["spy_fast"] / rl["spy_s2"] - 1) * 100
        cg = (rl["cr"] / rl["cr_ma"] - 1) * 100 if rl["cr_ma"] == rl["cr_ma"] else float("nan")
        band = float(p["credit_band"])
        xg = (rl["xlp"] / rl["xlp_ma"] - 1) * 100
        word = {"hold": "IN (trend)", "dip": "IN (dip)", "": "out"}
        checks = [
            {"k": f"Market · SPY SMA{p['fast']} vs SMA{p['slow1']} (1+) and SMA{p['slow2']} (2+)",
             "v": f"{g1:+.1f}% · {g2:+.1f}%", "cls": "up" if rl["gc1"] and rl["gc2"] else ("warn" if rl["gc1"] or rl["gc2"] else "dn")},
            {"k": f"Calm · XLP {p['vol_days']}-day volatility below {p['vol_cap']:g}%", "v": f"{rl['vol']:.1f}%",
             "cls": "up" if rl["calm"] else "dn"},
            {"k": f"Credit band (2+) · LQD ÷ IEF vs its {p['credit_ma']}-day average", "v": f"{cg:+.2f}% · band " + ("on" if rl["credit"] else "off"),
             "cls": "up" if rl["credit"] else "dn", "h": f"Turns on above +{band:g}%, off below −{band:g}%"},
            {"k": f"Dip · XLP RSI({p['rsi_len']}) below {p['rsi_buy']:g}, XLP below its SMA{p['dip_ma']}",
             "v": f"RSI {rl['rsi']:.1f} · XLP {xg:+.1f}% vs average", "cls": "warn" if rl["dip_in"] else ""},
            {"k": "Halves · Strategy 1+ / Strategy 2+", "v": f"{word[rl['r1']]} / {word[rl['r2']]} · {rl['w'] * 100:.0f}% {p['trade']}",
             "cls": "up" if rl["w"] > 0 else ""}]
        tiles = [{"k": "both", "title": "Both halves in", "text": "S&P cross up, XLP calm, credit band on", "hold": f"100% {p['trade']}",
                  "color": STATE_COLOR["both"]},
                 {"k": "one", "title": "One half in", "text": "Strategy 1+ holds (slower cross) or credit band off",
                  "hold": f"about 50% {p['trade']}", "color": STATE_COLOR["one"]},
                 {"k": "dip", "title": "Dip trade", "text": f"A half out: XLP RSI({p['rsi_len']}) < {p['rsi_buy']:g} below its SMA{p['dip_ma']}",
                  "hold": f"that half in {p['trade']} up to {p['dip_days']} days", "color": STATE_COLOR["dip"]},
                 {"k": "out", "title": "Out", "text": "Both halves out", "hold": "cash", "color": STATE_COLOR["out"]}]

        def num(x):
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return None if x != x else x
        log_rows = []
        for i in range(n - 1, max(n - 31, 0), -1):
            q = fr.iloc[i]
            log_rows.append({"date": str(fr.index[i].date()), "close": num(q["c"]), "g1": num((q["spy_fast"] / q["spy_s1"] - 1) * 100),
                             "vol": num(q["vol"]), "credit": "on" if q["credit"] else "off", "rsi": num(q["rsi"]),
                             "h1": word[q["r1"]], "h2": word[q["r2"]], "held": num(q["w"] * 100), "state": q["state"],
                             "changed": bool(i > 0 and abs(w[i] - w[i - 1]) > 1e-9), "from": sts[i - 1] if i > 0 else None})
        log_cols = [{"k": "close", "label": p["trade"], "fmt": "n2"}, {"k": "g1", "label": f"SPY {p['fast']}/{p['slow1']} %", "fmt": "n1"},
                    {"k": "vol", "label": "XLP vol %", "fmt": "n1"}, {"k": "credit", "label": "Credit"}, {"k": "rsi", "label": "RSI", "fmt": "n0"},
                    {"k": "h1", "label": "1+"}, {"k": "h2", "label": "2+"}, {"k": "held", "label": "Held %", "fmt": "n0"}]
        pct = round(float(rl["w"]) * 100)
        label = {"both": f"IN · {pct}% {p['trade']} · both halves", "one": f"IN · {pct}% {p['trade']} · one half",
                 "dip": f"IN · {pct}% {p['trade']} · dip trade", "out": "OUT · cash · both halves out"}[state]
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
                           "title": "Position · two halves decided after each US close, traded at the next open"}}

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
                markers.append({"time": t[i], "position": "belowBar", "color": "#2962FF", "shape": "arrowUp", "text": f"→ {w[i] * 100:.0f}%"})
            elif w[i] < w[i - 1] - 1e-9:
                markers.append({"time": t[i], "position": "aboveBar", "color": "#E040FB", "shape": "arrowDown", "text": f"→ {w[i] * 100:.0f}%"})
        fr = fr.assign(g1=(fr["spy_fast"] / fr["spy_s1"] - 1) * 100, g2=(fr["spy_fast"] / fr["spy_s2"] - 1) * 100,
                       cgap=(fr["cr"] / fr["cr_ma"] - 1) * 100)
        band = float(p["credit_band"])
        panes = [{"id": "market", "title": f"Market · SPY SMA{p['fast']} vs SMA{p['slow1']} and SMA{p['slow2']} (%)", "height": 70,
                  "lines": [{"name": f"vs SMA{p['slow1']} (1+)", "color": "#5B8DEF", "width": 2, "data": ln("g1", 2)},
                            {"name": f"vs SMA{p['slow2']} (2+)", "color": "#B084F5", "width": 1, "data": ln("g2", 2)}],
                  "hlines": [{"value": 0, "label": "0"}]},
                 {"id": "calm", "title": f"Calm · XLP {p['vol_days']}-day volatility (%)", "height": 60,
                  "lines": [{"name": "XLP volatility", "color": "#20C997", "width": 2, "data": ln("vol", 2)}],
                  "hlines": [{"value": float(p["vol_cap"]), "label": f"{p['vol_cap']:g}%"}]},
                 {"id": "credit", "title": f"Credit (2+) · LQD ÷ IEF vs its {p['credit_ma']}-day average (%)", "height": 60,
                  "lines": [{"name": "Credit vs average", "color": "#F5C76B", "width": 2, "data": ln("cgap", 2)}],
                  "hlines": [{"value": band, "label": f"+{band:g}"}, {"value": -band, "label": f"−{band:g}"}]},
                 {"id": "size", "title": f"Money in {p['trade']} (%)", "height": 50, "step": True,
                  "lines": [{"name": "Held", "color": self.color, "width": 2, "area": True, "data": ln("w", 1, 100)}], "hlines": []}]
        main = {"id": "trade", "title": f"{p['trade']} · 1D", "subtitle": "Traded",
                "candles": [{"time": t[i], "open": round(float(fr["o"].iloc[i]), 4), "high": round(float(fr["h"].iloc[i]), 4),
                             "low": round(float(fr["l"].iloc[i]), 4), "close": round(float(fr["c"].iloc[i]), 4)} for i in range(len(fr))],
                "lines": [], "ribbon": [{"time": t[i], "color": STATE_COLOR.get(s, "#2A2E39"), "state": s} for i, s in enumerate(fr["state"].values)],
                "panes": panes, "markers": markers, "tv": tv_url(p["trade"]), "tv_symbol": TV.get(p["trade"], p["trade"])}
        d = self.inputs(now)
        x = d[self.INDEX + "_raw"]
        x = x[x.index >= fr.index[0]]
        xt = [int(pd.Timestamp(v).timestamp()) for v in x.index]
        ma = d[self.INDEX]["c"].astype(float).rolling(int(p["dip_ma"])).mean().reindex(x.index)
        ma = ma * (x["c"].astype(float) / d[self.INDEX]["c"].astype(float).reindex(x.index))     # on plain prices
        sig = {"id": "signal", "title": f"{self.INDEX} · 1D", "subtitle": f"Dips — RSI({p['rsi_len']}) below {p['rsi_buy']:g} under its SMA{p['dip_ma']}",
               "candles": [{"time": xt[i], "open": round(float(x["o"].iloc[i]), 4), "high": round(float(x["h"].iloc[i]), 4),
                            "low": round(float(x["l"].iloc[i]), 4), "close": round(float(x["c"].iloc[i]), 4)} for i in range(len(xt))],
               "lines": [{"name": f"SMA {p['dip_ma']}", "color": "#FF9800", "width": 2,
                          "data": [{"time": xt[i], "value": round(float(ma.iloc[i]), 4)} if ma.iloc[i] == ma.iloc[i] else {"time": xt[i]}
                                   for i in range(len(xt))]}],
               "markers": [], "panes": [], "tv": tv_url(self.INDEX), "tv_symbol": TV.get(self.INDEX, self.INDEX)}
        return {"charts": [main, sig], "states": STATE_COLOR}

    def describe(self):
        p = self.params
        return {"rules": [
            f"Two halves, set back to {p['share1']:g}% / {100 - float(p['share1']):g}% on the first trading day of each year; one position in {p['trade']}.",
            f"Strategy 1+ holds while SPY's {p['fast']}-day average is above its {p['slow1']}-day average and XLP's {p['vol_days']}-day "
            f"volatility is under {p['vol_cap']:g}%.",
            f"Strategy 2+ holds while SPY's {p['fast']}-day average is above its {p['slow2']}-day, XLP is calm, and the credit band is on: "
            f"LQD ÷ IEF turns it on above +{p['credit_band']:g}% of its {p['credit_ma']}-day average and off below −{p['credit_band']:g}%.",
            f"On days a half is not holding: XLP RSI({p['rsi_len']}) below {p['rsi_buy']:g} while XLP is under its {p['dip_ma']}-day average buys "
            f"that half; it sells after the first XLP close above the day before's high, or after {p['dip_days']} closes.",
            "Otherwise cash. Decided at the US close, traded at the next open."],
            "flow": f"SPY cross + XLP calm + LQD/IEF band + XLP RSI dips → {p['trade']} · cash",
            "tv": f"SPY SMA{p['fast']}/SMA{p['slow1']}/SMA{p['slow2']}; XLP Historical Volatility {p['vol_days']} (simple returns); "
                  f"LQD/IEF ratio SMA{p['credit_ma']}; XLP RSI {p['rsi_len']} and SMA{p['dip_ma']}",
            "rule": f"{p['trade']}: half SPY {p['fast']}>{p['slow1']} & XLP vol<{p['vol_cap']:g}%, half SPY {p['fast']}>{p['slow2']} & calm & "
                    f"credit band ±{p['credit_band']:g}%; RSI{p['rsi_len']}<{p['rsi_buy']:g} dips below SMA{p['dip_ma']}"}

    # ---------------------------------------------------------------- backtest (backtest.py calls this)
    def model_series(self, BT):
        from .momentum_calm import model_2x
        p = self.params
        real = BT.daily_tr(p["trade"])
        cut = pd.Timestamp(p.get("real_from") or "2023-03-20").tz_localize("UTC")
        if real is not None and not real.empty:
            real = real[real.index >= cut]
        base = BT.daily_tr(self.MODEL)
        if base is None or base.empty:
            return real, None
        return model_2x(real, {self.MODEL: base}, {self.MODEL: 1.0}, base.index, float(p["model_cost_pct"]) / 100), real

    def backtest_run(self, now, cost, delay=0):
        from .. import backtest as BT
        p = self.params
        for s in self.history_symbols():
            BT.ensure_signal_history(s)
        sym = p["trade"]
        tr, real = self.model_series(BT)
        if tr is None or tr.empty:
            raise BT.BacktestError(f"No daily prices of {sym}")
        cal = md.daily_closed(self.INDEX, now)
        idx = cal.index[~cal.index.duplicated(keep="last")]
        idx = idx[idx >= tr.index[0]]
        fr = self.frame(now, live=False, idx=idx, tser=tr)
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
                "bench": {sym: tr.dropna(subset=["c"]), self.INDEX: BT.daily_tr(self.INDEX)}, "rf": BT.daily_tr(BT.RF_SYMBOL), "main": sym,
                "index": self.INDEX, "data_from": str(days[0]),
                "data_note": f"{', '.join(self.SIG)} daily bars (dividends added back) · {sym} daily total-return prices from "
                             f"{built.get(sym) or days[0]}; before that 2 × {self.MODEL} daily minus {p['model_cost_pct']:g}% a year "
                             f"(the fund followed another index then)"}

    # ---------------------------------------------------------------- health check: independent recompute
    def check_table(self, now, rows=12):
        """The market cross, XLP's volatility and the credit ratio recomputed in plain Python for the last closes."""
        p = self.params
        d = self.inputs(now)
        cl = self.closes(d)
        days = list(cl.index)
        spy = list(asof(d["SPY"]["c"].astype(float), days))
        x = [float(v) for v in d["XLP"]["c"].astype(float).values]
        fa, s1, vd = int(p["fast"]), int(p["slow1"]), int(p["vol_days"])
        cols = ["SPY", f"SMA{fa} > SMA{s1} · bot / check", "XLP vol % · bot", "XLP vol % · check", "Calm · bot / check"]
        out, worst = [], 0.0
        for i in range(len(days) - rows, len(days)):
            if i < max(s1, vd + 1):
                continue
            g = sum(spy[i - fa + 1:i + 1]) / fa > sum(spy[i - s1 + 1:i + 1]) / s1
            r = [x[k] / x[k - 1] - 1 for k in range(i - vd + 1, i + 1)]
            m = sum(r) / vd
            vol = (sum((q - m) ** 2 for q in r) / (vd - 1)) ** 0.5 * 252 ** 0.5 * 100
            calm = vol < float(p["vol_cap"])
            row = cl.iloc[i]
            bad = bool(row["gc1"]) != g or bool(row["calm"]) != calm or abs(float(row["vol"]) - vol) > 1e-6
            worst = max(worst, 1.0 if bad else 0.0)
            yn = lambda b: "on" if b else "off"
            out.append({"t": int(pd.Timestamp(days[i]).timestamp()),
                        "vals": [spy[i], f"{yn(row['gc1'])} / {yn(g)}", float(row["vol"]), vol, f"{yn(row['calm'])} / {yn(calm)}"],
                        "ok": not bad})
        return cols, out, worst
