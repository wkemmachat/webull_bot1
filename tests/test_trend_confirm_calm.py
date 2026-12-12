"""LTL · Confirmed XLC trend + calm (LTL research rounds 1–4, 12 Dec 2026, Strategy 2): the 3-close confirmation, the calm check
that acts at once, decided at the close and held from the next session."""
import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import trend_confirm_calm as T
from conftest import NOW

P = T.TrendConfirmCalmStrategy.default_params()


def test_confirm_needs_three_in_a_row_both_ways():
    x = np.array([1, 1, 0, 1, 1, 1, 0, 0, 1, 0, 0, 0, 1], dtype=bool)
    assert T.confirm(x, 3).tolist() == [False, False, False, False, False, True, True, True, True, True, True, False, False]


def _data(n=520, trend=0.001, seed=4):
    idx = pd.bdate_range("2024-01-01", periods=n, tz="UTC")
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + trend + rng.normal(0, 0.01, n))
    return idx, {"XLC": pd.DataFrame({"o": c, "h": c * 1.005, "l": c * 0.995, "c": c}, index=idx)}


def test_in_on_a_calm_uptrend_out_in_a_downtrend():
    _, d = _data()
    cl = T.closes(d, P)
    assert cl["trend"].iloc[-1] and cl["held"].iloc[-60:].any()
    _, d = _data(trend=-0.002)
    cl = T.closes(d, P)
    assert not cl["trend"].iloc[-1] and not cl["held"].iloc[-60:].any()


def test_calm_acts_at_once():
    _, d = _data()
    cl = T.closes(d, P)
    k = int(np.flatnonzero(cl["held"].values)[-10])
    c = d["XLC"]["c"].values.copy()
    for j in range(k - 4, k + 1):
        c[j] = c[j - 1] * (0.95 if j % 2 else 1.06)
    d["XLC"] = pd.DataFrame({"o": c, "h": c * 1.005, "l": c * 0.995, "c": c}, index=d["XLC"].index)
    cl2 = T.closes(d, P)
    assert not cl2["calm"].iloc[k] and not cl2["held"].iloc[k]


def test_live_evaluation_backtest_and_recompute(clean):
    s = S.get("ltl_s2")
    assert s.type == "trend_confirm_calm" and ("XLC", "1d") in s.data_needs() and ("LTL", "1d") in s.data_needs()
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert [c["k"].split(" ·")[0] for c in ev["checks"]] == ["Trend", "Calm"]
    assert set(ev["target"]) <= {"LTL"}
    r = BT.run("ltl_s2", now=NOW)
    assert r["ok"], r.get("error")
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst == 0
    assert {c["id"] for c in s.chart(NOW, "8M")["charts"]} == {"trade", "signal"}
    from app import exposure
    assert exposure.KNOWN["LTL"] == ("comm", 2)
