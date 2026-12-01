"""INDL · India leads + Nifty-in-dollars trend + SPY dips, vol cap (S1++, INDL research round 3, 1 Dec 2026): the rule, the Nifty
read at India's close before the US open, the dollar conversion, the volatility cap, INDL's 3x years converted to 2x."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import india_gate as G
from conftest import NOW

P = G.IndiaGateStrategy.default_params()


def _bars(c, idx):
    c = np.asarray(c, dtype=float)
    return pd.DataFrame({"o": c, "h": c * 1.005, "l": c * 0.995, "c": c}, index=idx)


def _data(n=400, inda_trend=0.002, nifty_trend=0.002, spy_last=0.0):
    idx = pd.bdate_range("2024-01-01", periods=n, tz="UTC")
    rng = np.random.default_rng(5)
    noise = lambda s: rng.normal(0, s, n)
    inda = 50 * np.cumprod(1 + inda_trend + noise(0.003))
    eem = 45 * np.cumprod(1 + noise(0.003))
    spy = 450 * np.cumprod(1 + 0.0003 + noise(0.002))
    spy[-1] = spy[-2] * (1 + spy_last)
    nifty = 22000 * np.cumprod(1 + nifty_trend + noise(0.003))
    return idx, {"INDA": _bars(inda, idx), "EEM": _bars(eem, idx), "EPI": None, "SPY": _bars(spy, idx), "^NSEI": _bars(nifty, idx),
                 "INR=X": _bars(np.full(n, 83.0), idx), "INDL": _bars(100 * np.cumprod(1 + 2 * inda_trend + noise(0.006)), idx)}


def test_in_when_india_leads_and_the_nifty_trends():
    idx, d = _data()
    fr = G.signals(idx, d, P)
    r = fr.iloc[-1]
    assert r["gate"] and r["vote"] and r["trend"] and r["state"] == "trend" and 0 < r["w"] <= 1
    assert r["w"] == r["cap"] and r["cap"] == min(1.0, 0.55 / r["vol"]) or abs(r["cap"] - min(1.0, 0.55 / r["vol"])) <= 0.10


def test_out_when_india_lags_and_dip_needs_the_gate():
    idx, d = _data(inda_trend=-0.002, spy_last=-0.02)
    fr = G.signals(idx, d, P)
    assert not fr["gate"].iloc[-1] and fr["w"].iloc[-1] == 0 and fr["state"].iloc[-1] == "out"
    idx, d = _data(nifty_trend=-0.003)
    d["SPY"]["c"].iloc[-2] = d["SPY"]["c"].iloc[-3] * 0.98             # SPY −2% the close before the last session
    fr = G.signals(idx, d, P)
    assert fr["gate"].iloc[-1] and not fr["trend"].iloc[-1] and fr["dip"].iloc[-1] and fr["state"].iloc[-1] == "dip"
    assert fr["state"].iloc[-2] != "dip"


def test_the_nifty_counts_for_the_same_days_us_session():
    """India closes before the US opens: the Nifty bar of date D decides session D; the gate and the dip use the close before."""
    idx, d = _data(nifty_trend=0.0)
    nf = d["^NSEI"].copy()
    nf.iloc[-1] = nf.iloc[-1] * 0.8                                     # India crashes on the last day
    d["^NSEI"] = nf
    fr = G.signals(idx, d, P)
    assert not fr["trend"].iloc[-1]                                     # same date, before the US open
    nu = G.nifty_usd(nf, d["INR=X"]["c"])
    assert abs(nu["c"].iloc[-1] - nf["c"].iloc[-1] / 83.0) < 1e-9


def test_nifty_close_is_final_after_15_50_india():
    idx = pd.bdate_range("2026-11-27", periods=3, tz="UTC")             # Fri 27, Mon 30 Nov, Tue 1 Dec
    nf = _bars([100, 101, 102], idx)
    before = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)          # 14:30 India
    after = datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc)         # 16:00 India
    assert G.nifty_closed(nf, before).index[-1].day == 30 and G.nifty_closed(nf, after).index[-1].day == 1


def test_3x_days_are_converted_to_2x():
    idx = pd.bdate_range("2020-10-26", periods=10, tz="UTC")            # 3x until Fri 30 Oct 2020, 2x from Mon 2 Nov
    c = np.array([100, 103, 97, 100, 106, 50, 51, 52, 53, 54], dtype=float)
    df = pd.DataFrame({"o": c, "h": c, "l": c, "c": c, "v": 0.0}, index=idx)
    out = G.x3_to_2x(df, tbill=0.0)
    assert abs(out["c"].iloc[4] - df["c"].iloc[4]) < 1e-9                       # joined to the real close of 30 Oct
    r = out["c"].iloc[1:5].values / out["c"].iloc[0:4].values - 1
    assert np.allclose(r, (c[1:5] / c[0:4] - 1) * 2 / 3)
    assert (out["c"].iloc[5:] == df["c"].iloc[5:]).all()


def test_live_evaluation_backtest_and_recompute(clean):
    s = S.get("indl_s1pp")
    assert s.type == "india_gate" and ("^NSEI", "1d") in s.data_needs() and ("INR=X", "1d") in s.data_needs()
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert [c["k"].split(" ·")[0] for c in ev["checks"]][:3] == ["Gate", "Month vote", "Nifty 50 in dollars"]
    r = BT.run("indl_s1pp", now=NOW)
    assert r["ok"], r.get("error")
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst == 0
    assert {c["id"] for c in s.chart(NOW, "8M")["charts"]} == {"trade", "nifty"}
    from app import exposure
    assert exposure.KNOWN["INDL"][0] == "india"
