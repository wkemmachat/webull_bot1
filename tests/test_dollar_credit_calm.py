"""EET · Dollar + credit + calm, fast sell (EET research rounds 1–4, 12 Dec 2026, Strategy 1 + fast sell): the three checks,
the buy, the fast sell on a volatility spike, the 3-close slow sell, decided at the close and held from the next session."""
import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import dollar_credit_calm as D
from conftest import NOW

P = D.DollarCreditCalmStrategy.default_params()


def _bars(c, idx):
    c = np.asarray(c, dtype=float)
    return pd.DataFrame({"o": c, "h": c * 1.005, "l": c * 0.995, "c": c}, index=idx)


def _data(n=520, dxy_trend=-0.0005, cr_trend=0.0003, seed=3):
    idx = pd.bdate_range("2024-01-01", periods=n, tz="UTC")
    rng = np.random.default_rng(seed)
    eem = 40 * np.cumprod(1 + rng.normal(0.0003, 0.01, n))
    dxy = 100 * np.cumprod(1 + dxy_trend + rng.normal(0, 0.002, n))
    lqd = 110 * np.cumprod(1 + cr_trend + rng.normal(0, 0.001, n))
    ief = 95 * np.cumprod(1 + rng.normal(0, 0.001, n))
    return idx, {"EEM": _bars(eem, idx), D.DXY: _bars(dxy, idx), "LQD": _bars(lqd, idx), "IEF": _bars(ief, idx)}


def test_machine_fast_and_slow_sells():
    entry = np.array([0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 1], dtype=bool)
    fast = np.array([0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0], dtype=bool)
    held, bad = D.machine(entry, fast, ~entry, 3)
    # in from close 1; three bad closes (3, 4, 5) → out at close 5; back in at 6; one bad close (7) is not enough;
    # a failed calm check at close 9 → out at once
    assert held.tolist() == [False, True, True, True, True, False, True, True, True, False, True]
    assert bad.tolist()[3:5] == [1, 2]


def test_in_with_weak_dollar_credit_and_calm():
    idx, d = _data()
    cl = D.closes(d, P)
    r = cl.iloc[-1]
    assert r["ok"] and r["dollar"] and r["credit"]
    fr = D.signals(idx, d, P)
    # each session holds what the close before it decided
    assert (fr["held"].values[1:] == cl["held"].values[:-1]).all()


def test_strong_dollar_and_weak_credit_keep_it_out():
    idx, d = _data(dxy_trend=0.0008, cr_trend=-0.0004)
    cl = D.closes(d, P)
    assert not cl["dollar"].iloc[-1] and not cl["credit"].iloc[-1]
    assert not cl["held"].iloc[-60:].any()


def test_a_volatility_spike_sells_at_the_next_open():
    idx, d = _data()
    cl = D.closes(d, P)
    ks = np.flatnonzero(cl["held"].values & cl["dollar"].values & cl["credit"].values)
    k = int(ks[ks < len(cl) - 5][-1])
    c = d["EEM"]["c"].values.copy()
    for j in range(k - 4, k + 1):                                     # a storm in EM just before close k
        c[j] = c[j - 1] * (0.93 if j % 2 else 1.07)
    d["EEM"] = _bars(c, idx)
    cl2 = D.closes(d, P)
    assert not cl2["calm"].iloc[k] and not cl2["held"].iloc[k]
    fr = D.signals(idx, d, P)
    assert fr["w"].iloc[k + 1] == 0


def test_live_evaluation_backtest_and_recompute(clean):
    s = S.get("eet_s1f")
    assert s.type == "dollar_credit_calm" and (D.DXY, "1d") in s.data_needs() and ("EET", "1d") in s.data_needs()
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert [c["k"].split(" ·")[0] for c in ev["checks"]][:3] == ["Dollar", "Credit", "Calm"]
    assert set(ev["target"]) <= {"EET"}
    r = BT.run("eet_s1f", now=NOW)
    assert r["ok"], r.get("error")
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst == 0
    assert {c["id"] for c in s.chart(NOW, "8M")["charts"]} == {"trade", "dxy"}
    from app import exposure
    assert exposure.KNOWN["EET"] == ("em", 2)
