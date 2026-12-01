"""India-leads gate + Nifty-in-dollars trend + SPY dips, capped by volatility (INDL, 2x MSCI India). Research "INDL (2x MSCI
India)" round 3 (1 Dec 2026), S1++.

Each US session D is decided before its open (India closes at 17:00 Bangkok, before the US open the same day):
  gate   INDA/EEM close ratio (dividends added back) above its gate_ma-day average, at the US close before D
  vote   that ratio above its level vote_days (15, 21, 30) trading days earlier in at least vote_need of them, same close
  trend  Supertrend(st_atr, st_mult) of the Nifty 50 in dollars (each Nifty bar ÷ USD/INR's previous close; Nifty's own
         calendar) up at India's close on D; a day India is shut: its last close
  dip    SPY closed dip_pct or more down on the US day before D → for session D only
  in     gate AND ((vote AND trend) OR dip)
  size   min(100%, cap_vol ÷ INDL's 20-day volatility a year), resized only when that moves more than size_band points
  else   cash
Before INDA listed (gate_split) the gate reads EPI/EEM. Backtest prices: INDL was 3x until 30 Oct 2020; those days are converted
to 2x (each overnight and each intraday move × 2/3, plus a third of a T-bill); before INDL listed (11 Mar 2010), 2 × EPI's daily
move minus model_cost_pct a year.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .. import marketdata as md
from .. import markethours as mh
from ..indicators import supertrend
from .base import register
from .regime import NY, RANGE_DAYS, TV, RegimeStrategy, tv_url  # noqa: F401

IST = ZoneInfo("Asia/Kolkata")
IN_FINAL = dtime(15, 50)            # the Nifty's close is final after the closing session (15:30–15:40 India)
X3_UNTIL = date(2020, 11, 2)        # INDL was 3x until 30 Oct 2020 (daily beta to INDA 2.9 before, 1.96 after)
TBILL_Y = 0.015                     # the third of a T-bill a 3x→2x conversion adds back (about 1.5% a year over 2010–20)
STATE_COLOR = {"trend": "#26A69A", "dip": "#F5C76B", "wait": "#8E6BBF", "out": "#4A5263"}
STATE_TEXT = {"trend": "India leads, month vote and Nifty trend up", "dip": "SPY sell-off: one-day buy",
              "wait": "out · gate on, trend or vote off", "out": "out · India behind EM"}
TV.update({"INDL": "AMEX:INDL", "INDA": "BATS:INDA", "EEM": "AMEX:EEM", "EPI": "AMEX:EPI", "^NSEI": "NSE:NIFTY", "INR=X": "FX_IDC:USDINR"})


def nifty_closed(nf: pd.DataFrame, now) -> pd.DataFrame:
    """Nifty daily bars whose close is final at `now` (India 15:50)."""
    if nf is None or nf.empty:
        return nf
    loc = now.astimezone(IST)
    today = pd.Timestamp(loc.date()).tz_localize("UTC")
    nf = nf[nf.index <= today]
    if len(nf) and nf.index[-1] == today and loc.time() < IN_FINAL:
        nf = nf.iloc[:-1]
    return nf


def in_close_ts(d) -> int:
    return int(datetime.combine(pd.Timestamp(d).date(), IN_FINAL, IST).timestamp())


def asof(series: pd.Series, idx, strict=False) -> np.ndarray:
    """series' last value at or before (strictly before) each date of idx."""
    s = series.dropna().sort_index()
    if s.empty:
        return np.full(len(idx), np.nan)
    pos = np.searchsorted(s.index.values, pd.DatetimeIndex(idx).values, side="left" if strict else "right") - 1
    return np.where(pos >= 0, s.values[np.clip(pos, 0, None)], np.nan)


def nifty_usd(nf: pd.DataFrame, fx: pd.Series) -> pd.DataFrame:
    """The Nifty's bars in dollars: each divided by USD/INR's close of the session before."""
    f = asof(fx, nf.index, strict=True)
    out = pd.DataFrame(index=nf.index)
    for k in ("o", "h", "l", "c"):
        out[k] = nf[k].astype(float).values / f
    return out.dropna()


def gate_parts(ratio: pd.Series, p):
    r = ratio.dropna()
    g = r > r.rolling(int(p["gate_ma"])).mean()
    ks = [int(x) for x in str(p["vote_days"]).split(",") if x.strip()]
    votes = sum((r > r.shift(k)).astype(int) for k in ks)
    ok = r.rolling(int(p["gate_ma"])).mean().notna() & r.shift(max(ks)).notna()
    return g, votes, ok


def signals(idx, d: dict, p) -> pd.DataFrame:
    """One row per US session: what holds from its open. idx: the sessions (the last may be the next, not yet traded)."""
    fr = pd.DataFrame(index=idx)
    prev = lambda s: pd.Series(asof(s, idx, strict=True), index=idx)          # the US close before each session
    ri = d["INDA"]["c"].astype(float) / d["EEM"]["c"].astype(float).reindex(d["INDA"].index)
    g1, v1, ok1 = gate_parts(ri, p)
    split = pd.Timestamp(p.get("gate_split") or "2012-09-04").tz_localize("UTC")
    if d.get("EPI") is not None and not d["EPI"].empty:
        re_ = d["EPI"]["c"].astype(float) / d["EEM"]["c"].astype(float).reindex(d["EPI"].index)
        g0, v0, ok0 = gate_parts(re_, p)
    else:
        g0 = v0 = ok0 = None
    gi, vi, oi = prev(g1.astype(float)), prev(v1.astype(float)), prev(ok1.astype(float))
    if g0 is not None:
        ge, ve, oe = prev(g0.astype(float)), prev(v0.astype(float)), prev(ok0.astype(float))
        early = pd.Series(pd.DatetimeIndex(idx) <= split, index=idx)          # before the split date: EPI/EEM
        gi, vi, oi = gi.where(~early, ge), vi.where(~early, ve), oi.where(~early, oe)
    fr["gate"] = gi.fillna(0).astype(bool).values
    fr["votes"] = vi.values
    fr["vote"] = (vi >= int(p["vote_need"])).values
    fr["ratio"] = prev(ri).values
    fr["ratio_ma"] = prev(ri.rolling(int(p["gate_ma"])).mean()).values
    spy = d["SPY"]["c"].astype(float)
    fr["spy_ret"] = prev(spy / spy.shift(1) - 1).values
    fr["dip"] = fr["spy_ret"].values < -float(p["dip_pct"]) / 100
    nu = nifty_usd(d["^NSEI"], d["INR=X"]["c"].astype(float))
    st = supertrend(nu["h"].values, nu["l"].values, nu["c"].values, int(p["st_atr"]), float(p["st_mult"]))
    up = pd.Series(np.where(np.isnan(st["atr"]), np.nan, st["up"].astype(float)), index=nu.index)
    fr["trend"] = np.nan_to_num(asof(up, idx), nan=0.0).astype(bool)
    fr["st_ok"] = ~np.isnan(asof(up, idx))
    fr["nifty_usd"] = asof(nu["c"], idx)
    fr["st_line"] = asof(pd.Series(st["line"], index=nu.index), idx)
    fr["nifty_day"] = asof(pd.Series(nu.index.view("int64") // 10**9, index=nu.index).astype(float), idx)
    t = d.get("_trade", d[p["trade"]])["c"].astype(float)
    vol = t.pct_change(fill_method=None).rolling(int(p["vol_days"])).std() * np.sqrt(252)
    fr["vol"] = prev(vol).values
    ok = (oi.fillna(0) > 0).values & fr["st_ok"].values & ~np.isnan(fr["vol"].values) & ~np.isnan(fr["spy_ret"].values)
    fr["ok"] = ok
    cap_t, band = float(p["cap_vol_pct"]) / 100, float(p["size_band_pct"]) / 100
    n, cur = len(fr), 0.0
    cap = np.zeros(n)
    vv = fr["vol"].values
    for i in range(n):
        if not ok[i]:
            continue
        want = min(1.0, cap_t / vv[i]) if vv[i] > 0 else 1.0
        if cur == 0.0 or abs(want - cur) > band:
            cur = want
        cap[i] = cur
    fr["cap"] = cap
    leg_t = fr["gate"].values & fr["vote"].values & fr["trend"].values
    leg_d = fr["gate"].values & fr["dip"].values
    on = ok & (leg_t | leg_d)
    fr["w"] = np.where(on, cap, 0.0)
    fr["state"] = np.where(~ok, "", np.where(on & leg_t, "trend", np.where(on, "dip", np.where(fr["gate"].values, "wait", "out"))))
    return fr


def x3_to_2x(df: pd.DataFrame, until=X3_UNTIL, tbill=TBILL_Y) -> pd.DataFrame:
    """INDL's bars with the 3x days (before `until`) converted to 2x: each overnight and intraday move × 2/3 plus a third of a
    T-bill, joined to the real close of the day before `until`."""
    if df is None or df.empty:
        return df
    u = pd.Timestamp(until).tz_localize("UTC")
    early = df[df.index < u]
    if len(early) < 2:
        return df
    o, c = early["o"].astype(float).values, early["c"].astype(float).values
    n = len(early)
    no, nc = np.empty(n), np.empty(n)
    no[0] = nc[0] = 100.0
    for i in range(1, n):
        no[i] = nc[i - 1] * (1 + (o[i] / c[i - 1] - 1) * 2 / 3)
        nc[i] = no[i] * (1 + (c[i] / o[i] - 1) * 2 / 3) * (1 + tbill / 3 / 252)
    f = c[-1] / nc[-1]
    conv = pd.DataFrame({"o": no * f, "c": nc * f}, index=early.index)
    conv["h"], conv["l"], conv["v"] = np.maximum(conv["o"], conv["c"]), np.minimum(conv["o"], conv["c"]), 0.0
    return pd.concat([conv[["o", "h", "l", "c", "v"]], df[df.index >= u]])


@register
class IndiaGateStrategy(RegimeStrategy):
    type = "india_gate"
    label = "India-leads gate + Nifty-in-dollars trend + SPY dips (India 2x)"
    family = "regime"
    timeframe = "1D"
    description = ("Daily: holds INDL while India beats emerging markets (INDA/EEM above its average and up over the last month) and "
                   "the Nifty 50 in dollars is in an uptrend (Supertrend, read at India's close before the US open), or for one day "
                   "after SPY falls 1.5%; size capped by INDL's volatility; cash otherwise.")
    PARAMS = [
        {"key": "trade", "label": "Trade with", "kind": "symbol", "default": "INDL", "group": "Symbols"},
        {"key": "gate_ma", "label": "Gate: INDA/EEM above its average of (days)", "kind": "int", "default": 100, "min": 20, "max": 300, "group": "Gate"},
        {"key": "vote_days", "label": "Month vote: above its level of (days ago)", "kind": "text", "default": "15,21,30", "group": "Gate"},
        {"key": "vote_need", "label": "Month vote: at least", "kind": "int", "default": 2, "min": 1, "max": 5, "group": "Gate"},
        {"key": "gate_split", "label": "Gate: EPI/EEM before (date)", "kind": "text", "default": "2012-09-04", "group": "Gate"},
        {"key": "st_atr", "label": "Nifty-in-dollars Supertrend: ATR (days)", "kind": "int", "default": 20, "min": 5, "max": 60, "group": "Trend"},
        {"key": "st_mult", "label": "Supertrend: multiplier", "kind": "float", "default": 2.0, "min": 0.5, "max": 6, "group": "Trend"},
        {"key": "dip_pct", "label": "Dip: SPY down at least (%)", "kind": "float", "default": 1.5, "min": 0.25, "max": 10, "group": "Dip"},
        {"key": "cap_vol_pct", "label": "Size cap: volatility target (%)", "kind": "float", "default": 55.0, "min": 5, "max": 300, "group": "Size",
         "help": "min(100%, this ÷ INDL's 20-day volatility)"},
        {"key": "vol_days", "label": "Volatility over (days)", "kind": "int", "default": 20, "min": 5, "max": 100, "group": "Size"},
        {"key": "size_band_pct", "label": "Resize when the cap moves more than (points)", "kind": "float", "default": 10.0, "min": 0, "max": 50,
         "group": "Size"},
        {"key": "model_cost_pct", "label": "Backtest: 2 × EPI before INDL listed, minus (% a year)", "kind": "float", "default": 1.6, "min": 0,
         "max": 20, "group": "Backtest"},
        {"key": "cash_buffer_pct", "label": "Cash buffer %", "kind": "float", "default": 1.0, "min": 0, "max": 20, "group": "Money"},
        {"key": "rebalance_band_pct", "label": "Rebalance band %", "kind": "float", "default": 20.0, "min": 1, "max": 50, "group": "Money"},
    ]
    SIG = ["INDA", "EEM", "EPI", "SPY", "^NSEI", "INR=X"]
    ADJ = ("INDA", "EEM", "EPI")          # dividends added back (EEM pays twice a year: on plain prices the gate moves)

    # ---------------------------------------------------------------- symbols
    def read_symbols(self):
        return list(dict.fromkeys([self.params["trade"]] + self.SIG))

    def data_needs(self):
        return [(s, "1d") for s in self.read_symbols()]

    def history_symbols(self):
        return self.read_symbols()

    def bench_extra(self):
        return ["INDA"]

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
        p = self.params
        d = {}
        for s in self.read_symbols():
            df = md.load(s, "1d") if s == "^NSEI" else md.daily_closed(s, now)
            if df is None or df.empty:
                if s == "EPI":
                    d[s] = None
                    continue
                raise md.DataError(f"No daily bars of {s}")
            df = df[~df.index.duplicated(keep="last")]
            if s == "^NSEI":
                df = nifty_closed(df, now)
            elif s in self.ADJ:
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

    def frame(self, now, live=True, idx=None, tser=None) -> pd.DataFrame:
        p = self.params
        d = self.inputs(now)
        if tser is not None:
            d["_trade"] = tser                     # backtest: volatility from the 2x-converted prices
        if idx is None:
            idx = d["SPY"].index
            if live:
                nxt = self.next_session(idx[-1], now)
                if nxt is not None:
                    idx = idx.append(pd.DatetimeIndex([pd.Timestamp(nxt).tz_localize("UTC")]))
        fr = signals(idx, d, p)
        tr = d[p["trade"]].reindex(idx)
        for k in ("o", "h", "l", "c"):
            fr[k] = tr[k].astype(float).values
        if len(fr) < 5 or not fr["ok"].any():
            raise md.DataError(f"Need {int(p['gate_ma']) + 32} daily bars of INDA and EEM, and {int(p['st_atr']) + 2} of the Nifty 50")
        return fr

    # ---------------------------------------------------------------- live
    def target_w(self, w):
        w = float(w)
        return {self.params["trade"]: round(min(w, 1.0) * (1 - self.buffer()), 4)} if w > 1e-9 else {}

    def target_for(self, state, size=None):
        return self.target_w(size if size is not None else (1.0 if state in ("trend", "dip") else 0.0))

    def is_buy_signal(self, sig: dict) -> bool:
        return sig.get("kind") == "BUY"

    def signal_message(self, h):
        return f"{h['kind']} · {self.name}\n{h['text']}"

    def why(self, fr, i):
        p = self.params
        r = fr.iloc[i]
        a = fr.iloc[i - 1] if i > 0 else r
        z, w0, w1 = r["state"], float(a["w"]), float(r["w"])
        if z == "trend" and a["state"] != "trend":
            return (f"India leads (INDA/EEM above its {p['gate_ma']}-day average, month vote {int(r['votes'])} of 3) and the Nifty in "
                    f"dollars is in an uptrend · {w1 * 100:.0f}% {p['trade']} (INDL volatility {r['vol'] * 100:.0f}%)")
        if z == "dip" and a["state"] != "dip":
            return f"SPY fell {r['spy_ret'] * 100:.1f}% (≤ −{p['dip_pct']:g}%) with India leading: one-day buy at the open"
        if w1 == 0 and w0 > 0:
            if a["state"] == "dip" and z != "trend":
                return "One-day dip over: sold at the open"
            if not r["gate"]:
                return f"India behind EM: INDA/EEM below its {p['gate_ma']}-day average · sell at the open"
            if not r["trend"]:
                return "Nifty in dollars turned down (Supertrend) · sell at the open"
            return f"Month vote {int(r['votes'])} of 3 (needs {p['vote_need']}) · sell at the open"
        if w1 > 0 and w0 > 0 and abs(w1 - w0) > 1e-9:
            return f"Size {w0 * 100:.0f}% → {w1 * 100:.0f}% (INDL volatility {r['vol'] * 100:.0f}%)"
        return STATE_TEXT.get(z, z)

    def _t(self, d):
        """When session d's weight is known: India's close of that date (17:20 Bangkok)."""
        return in_close_ts(d)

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
                hist.append({"t": min(self._t(fr.index[i]), int(now.timestamp())), "kind": "BUY" if w[i] > w[i - 1] else "SELL",
                             "from": sts[i - 1], "to": sts[i], "price": None, "text": self.why(fr, i)})
        nxt = fr.index[live].date()
        state = rl["state"]
        want = float(rl["w"])
        target = self.target_w(want)
        when = f"{nxt:%a %d %b}"
        nd = pd.Timestamp(int(rl["nifty_day"]), unit="s").date() if rl["nifty_day"] == rl["nifty_day"] else None
        nifty_today = bool(nd and nd >= nxt)
        checks = [
            {"k": f"Gate · INDA/EEM vs its {p['gate_ma']}-day average", "v": f"{rl['ratio']:.4f} vs {rl['ratio_ma']:.4f} · "
             f"{(rl['ratio'] / rl['ratio_ma'] - 1) * 100:+.1f}%", "cls": "up" if rl["gate"] else "dn",
             "h": "Dividends added back; read at the last US close"},
            {"k": f"Month vote · above {p['vote_days'].replace(',', ', ')} days ago", "v": f"{int(rl['votes'])} of 3 (needs {p['vote_need']})",
             "cls": "up" if rl["vote"] else "dn"},
            {"k": f"Nifty 50 in dollars · Supertrend ({p['st_atr']}, {p['st_mult']:g})",
             "v": f"{'up' if rl['trend'] else 'down'} · {rl['nifty_usd']:,.2f} vs line {rl['st_line']:,.2f} · India's close of {nd:%a %d %b}" if nd else "—",
             "cls": "up" if rl["trend"] else "dn",
             "h": f"India closes 17:00 Bangkok; {when}'s close decides {when}'s US session" + ("" if nifty_today else " (not closed yet)")},
            {"k": "Dip · SPY last US day", "v": f"{rl['spy_ret'] * 100:+.2f}%" + (" · dip buy" if rl["dip"] and rl["gate"] else ""),
             "cls": "warn" if rl["dip"] else "", "h": f"≤ −{p['dip_pct']:g}% with the gate on → one day"},
            {"k": f"Size cap · {p['cap_vol_pct']:g}% ÷ {p['trade']} {p['vol_days']}-day volatility",
             "v": f"{rl['vol'] * 100:.0f}% a year → {rl['cap'] * 100:.0f}%", "h": f"At most 100%; resized on a move of more than {p['size_band_pct']:g} points"}]
        tiles = [{"k": "trend", "title": "In · India trend", "text": "INDA/EEM above its average, up over the month (2 of 3), Nifty in dollars up",
                  "hold": f"up to 100% {p['trade']} (volatility cap)", "color": STATE_COLOR["trend"]},
                 {"k": "dip", "title": "In · SPY sell-off (1 day)", "text": f"Gate on and SPY fell {p['dip_pct']:g}% or more",
                  "hold": f"up to 100% {p['trade']} for one day", "color": STATE_COLOR["dip"]},
                 {"k": "wait", "title": "Out · waiting", "text": "Gate on, but the month vote or the Nifty trend is off", "hold": "cash (dips allowed)",
                  "color": STATE_COLOR["wait"]},
                 {"k": "out", "title": "Out", "text": "India behind emerging markets", "hold": "cash", "color": STATE_COLOR["out"]}]

        def num(x):
            try:
                x = float(x)
            except (TypeError, ValueError):
                return None
            return None if x != x else x
        log_rows = []
        for i in range(n - 1, max(n - 31, 0), -1):
            q = fr.iloc[i]
            log_rows.append({"date": str(fr.index[i].date()), "close": num(q["c"]), "gate": "on" if q["gate"] else "off",
                             "votes": num(q["votes"]), "trend": "up" if q["trend"] else "down", "spy": num(q["spy_ret"] * 100),
                             "vol": num(q["vol"] * 100), "held": num(q["w"] * 100), "state": q["state"],
                             "changed": bool(i > 0 and abs(w[i] - w[i - 1]) > 1e-9), "from": sts[i - 1] if i > 0 else None})
        log_cols = [{"k": "close", "label": p["trade"], "fmt": "n2"}, {"k": "gate", "label": "Gate"}, {"k": "votes", "label": "Vote", "fmt": "n0"},
                    {"k": "trend", "label": "Nifty $"}, {"k": "spy", "label": "SPY %", "fmt": "n2"}, {"k": "vol", "label": "Vol %", "fmt": "n0"},
                    {"k": "held", "label": "Held %", "fmt": "n0"}]
        pct = round(want * 100)
        label = {"trend": f"IN · {pct}% {p['trade']} · India trend", "dip": f"IN · {pct}% {p['trade']} · one-day SPY dip",
                 "wait": "OUT · cash · waiting for the trend", "out": "OUT · cash · India behind EM"}[state]
        k = n - 1
        while k > 0 and abs(w[k - 1] - w[k]) < 1e-9:
            k -= 1
        bar_time = self.close_ts(fr.index[last])
        if nifty_today:
            bar_time = max(bar_time, in_close_ts(nxt))
        return {"ok": True, "state": state, "label": label, "target": target,
                "bar_time": bar_time, "signal_time": min(self._t(fr.index[k]), bar_time) if k > 0 else bar_time, "price": num(r["c"]),
                "checks": checks, "history": hist[-400:], "next_check": self.next_check(now),
                "detail": {"date": str(fr.index[last].date()), "next_session": str(nxt), "tiles": tiles, "log": log_rows, "log_cols": log_cols,
                           "checks": checks, "close": num(r["c"]), "state_text": STATE_TEXT[state],
                           "title": "Position · gate and dips decided after each US close, the Nifty trend after India's close"}}

    def next_check(self, now):
        ts = []
        d = now.astimezone(IST).date()
        for k in range(0, 5):
            t = in_close_ts(d + timedelta(days=k))
            if t > now.timestamp():
                ts.append(t)
                break
        u = super().next_check(now)
        if u:
            ts.append(u)
        return min(ts) if ts else None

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
                markers.append({"time": t[i], "position": "belowBar", "color": "#2962FF", "shape": "arrowUp",
                                "text": "Buy · " + ("dip" if fr["state"].iloc[i] == "dip" else "trend")})
            elif w[i] < w[i - 1] - 1e-9:
                markers.append({"time": t[i], "position": "aboveBar", "color": "#E040FB", "shape": "arrowDown", "text": "Sell" if w[i] == 0 else "Trim"})
        fr = fr.assign(gap=(fr["ratio"] / fr["ratio_ma"] - 1) * 100)
        panes = [{"id": "gate", "title": f"Gate · INDA/EEM vs its {p['gate_ma']}-day average (%)", "height": 70,
                  "lines": [{"name": "INDA/EEM vs average", "color": "#5B8DEF", "width": 2, "data": ln("gap", 2)}], "hlines": [{"value": 0, "label": "0"}]},
                 {"id": "vote", "title": "Month vote (of 3)", "height": 50, "step": True,
                  "lines": [{"name": "Vote", "color": "#20C997", "width": 2, "data": ln("votes", 0)}], "hlines": [{"value": float(p["vote_need"]), "label": "needs"}]},
                 {"id": "spy", "title": "SPY last day (%)", "height": 50, "lines": [{"name": "SPY", "color": "#F5C76B", "width": 1, "data": ln("spy_ret", 2, 100)}],
                  "hlines": [{"value": -float(p["dip_pct"]), "label": f"−{p['dip_pct']:g}%"}]},
                 {"id": "size", "title": f"Money in {p['trade']} (%)", "height": 60, "step": True,
                  "lines": [{"name": "Held", "color": self.color, "width": 2, "area": True, "data": ln("w", 1, 100)},
                            {"name": "Cap", "color": "#8E6BBF", "width": 1, "data": ln("cap", 1, 100)}], "hlines": []}]
        main = {"id": "trade", "title": f"{p['trade']} · 1D", "subtitle": "Traded",
                "candles": [{"time": t[i], "open": round(float(fr["o"].iloc[i]), 4), "high": round(float(fr["h"].iloc[i]), 4),
                             "low": round(float(fr["l"].iloc[i]), 4), "close": round(float(fr["c"].iloc[i]), 4)} for i in range(len(fr))],
                "lines": [], "ribbon": [{"time": t[i], "color": STATE_COLOR.get(s, "#2A2E39"), "state": s} for i, s in enumerate(fr["state"].values)],
                "panes": panes, "markers": markers, "tv": tv_url(p["trade"]), "tv_symbol": TV.get(p["trade"], p["trade"])}
        d = self.inputs(now)
        nu = nifty_usd(d["^NSEI"], d["INR=X"]["c"].astype(float))
        st = supertrend(nu["h"].values, nu["l"].values, nu["c"].values, int(p["st_atr"]), float(p["st_mult"]))
        k0 = max(0, len(nu) - RANGE_DAYS.get(rng, 168))
        nt = [int(pd.Timestamp(x).timestamp()) for x in nu.index[k0:]]
        nifty = {"id": "nifty", "title": "Nifty 50 in dollars · 1D", "subtitle": "Signal — Nifty ÷ USD/INR, Supertrend (read at India's close)",
                 "candles": [{"time": nt[i], "open": round(float(nu["o"].iloc[k0 + i]), 4), "high": round(float(nu["h"].iloc[k0 + i]), 4),
                              "low": round(float(nu["l"].iloc[k0 + i]), 4), "close": round(float(nu["c"].iloc[k0 + i]), 4)} for i in range(len(nt))],
                 "lines": [{"name": f"Supertrend {p['st_atr']}/{p['st_mult']:g}", "color": "#26A69A", "width": 2,
                            "data": [{"time": nt[i], "value": round(float(st["line"][k0 + i]), 4)} if st["line"][k0 + i] == st["line"][k0 + i]
                                     else {"time": nt[i]} for i in range(len(nt))]}],
                 "markers": [], "panes": [], "tv": tv_url("^NSEI"), "tv_symbol": TV["^NSEI"]}
        return {"charts": [main, nifty], "states": STATE_COLOR}

    def describe(self):
        p = self.params
        return {"rules": [
            f"Gate (after each US close): INDA/EEM, dividends added back, above its {p['gate_ma']}-day average — India is beating emerging markets.",
            f"Trend: the gate on, the ratio above its level {p['vote_days'].replace(',', ', ')} trading days earlier in at least {p['vote_need']} "
            f"of them, and the Nifty 50 in dollars (÷ USD/INR) in an uptrend on a Supertrend ({p['st_atr']}, {p['st_mult']:g}) at India's close "
            "(17:00 Bangkok) before the US open.",
            f"Dip: the gate on and SPY closed {p['dip_pct']:g}% or more down → hold for that one US session.",
            f"Size: at most 100%, capped at {p['cap_vol_pct']:g}% ÷ {p['trade']}'s {p['vol_days']}-day volatility; resized only when the cap "
            f"moves more than {p['size_band_pct']:g} points.",
            "Otherwise cash. Orders at the US open."],
            "flow": f"INDA/EEM gate + Nifty-in-dollars Supertrend + SPY → {p['trade']} · cash",
            "tv": f"INDA/EEM: ratio vs SMA{p['gate_ma']}; NIFTY/USDINR daily: Supertrend ATR {p['st_atr']}, factor {p['st_mult']:g}; SPY daily change",
            "rule": f"{p['trade']}: INDA/EEM > SMA{p['gate_ma']} and [(month vote ≥ {p['vote_need']}/3 and Nifty-$ Supertrend up) or SPY ≤ "
                    f"−{p['dip_pct']:g}%]; size ≤ {p['cap_vol_pct']:g}% ÷ vol; else cash"}

    # ---------------------------------------------------------------- backtest (backtest.py calls this)
    def backtest_run(self, now, cost, delay=0):
        from .. import backtest as BT
        from .momentum_calm import model_2x
        p = self.params
        for s in self.history_symbols():
            BT.ensure_signal_history(s)
        sym = p["trade"]
        real = x3_to_2x(BT.daily_tr(sym))
        epi = BT.daily_tr("EPI")
        tr = model_2x(real, {"EPI": epi}, {"EPI": 1.0}, epi.index, float(p["model_cost_pct"]) / 100) if epi is not None and not epi.empty else real
        spy = md.daily_closed("SPY", now)
        idx = spy.index[~spy.index.duplicated(keep="last")]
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
        r0 = BT.daily_tr(sym)
        listed = str(r0.index[0].date()) if r0 is not None and not r0.empty else None
        built = {}
        if listed and listed > str(days[0]):
            built[sym] = listed
        return {"days": days, "eq": eq, "expo": expo, "trades": B.trades, "fees": B.fees, "state": states, "built": built,
                "bench": {sym: tr.dropna(subset=["c"]), "INDA": BT.daily_tr("INDA")}, "rf": BT.daily_tr(BT.RF_SYMBOL), "main": sym,
                "index": "INDA", "data_from": str(days[0]),
                "data_note": f"INDA, EEM, EPI (dividends added back), SPY, Nifty 50 and USD/INR daily bars · {sym} daily total-return prices; "
                             f"{sym} was 3x until 30 Oct 2020: converted to 2x (each overnight and intraday move × 2/3); before {listed}: "
                             f"2 × EPI daily minus {p['model_cost_pct']:g}% a year; gate on EPI/EEM before {p['gate_split']}"}

    # ---------------------------------------------------------------- health check: independent recompute
    def check_table(self, now, rows=12):
        """The gate (INDA/EEM vs its average) and the month vote, recomputed in plain Python from the same prices."""
        p = self.params
        fr = self.frame(now, live=False)
        d = self.inputs(now)
        inda, eem = d["INDA"]["c"].astype(float), d["EEM"]["c"].astype(float)
        days = [x for x in inda.index if x in eem.index]
        ratio = [float(inda[x]) / float(eem[x]) for x in days]
        pos = {x: i for i, x in enumerate(days)}
        n_ma = int(p["gate_ma"])
        ks = [int(x) for x in str(p["vote_days"]).split(",") if x.strip()]
        cols = ["INDA/EEM", "Gate · bot / check", "Vote · bot / check", "Held %"]
        out, worst = [], 0.0
        fr = fr[fr["ok"]]
        for dd in fr.index[-rows:]:
            r = fr.loc[dd]
            prior = [x for x in days if x < dd]
            if not prior:
                continue
            i = pos[prior[-1]]                       # the US close before the session
            ma = sum(ratio[i - n_ma + 1:i + 1]) / n_ma
            g = ratio[i] > ma
            v = sum(1 for k in ks if i - k >= 0 and ratio[i] > ratio[i - k])
            bad = bool(r["gate"]) != g or int(r["votes"]) != v
            worst = max(worst, 1.0 if bad else 0.0)
            out.append({"t": int(pd.Timestamp(dd).timestamp()),
                        "vals": [ratio[i], f"{'on' if r['gate'] else 'off'} / {'on' if g else 'off'}", f"{int(r['votes'])} / {v}",
                                 float(r["w"]) * 100], "ok": not bad})
        return cols, out, worst
