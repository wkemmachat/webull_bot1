"""BRZU · Brazil vs US strength + dips, election-safe (S1+, BRZU research round 2, 1 Dec 2026)."""
from datetime import date

import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import rs_dip as R
from conftest import NOW

P = R.RsDipStrategy.default_params()


def _bars(c, idx):
    c = np.asarray(c, dtype=float)
    return pd.DataFrame({"o": c, "h": c * 1.01, "l": c * 0.99, "c": c}, index=idx)


def test_election_sundays_and_the_deciding_close():
    s = R.election_sundays(2022, 2030)
    assert date(2026, 10, 4) in s and date(2026, 10, 25) in s and date(2022, 10, 2) in s and date(2022, 10, 30) in s
    assert date(2030, 10, 6) in s and date(2030, 10, 27) in s
    assert R.deciding_close(date(2026, 10, 4)) == date(2026, 10, 1)          # Thursday: sold at the Friday open


def test_trend_cap_size_and_dip():
    idx = pd.bdate_range("2024-01-01", periods=400, tz="UTC")
    rng = np.random.default_rng(2)
    spy = 450 * np.cumprod(1 + 0.0005 + rng.normal(0, 0.006, 400))
    ewz = 30 * np.cumprod(1 + 0.0015 + rng.normal(0, 0.006, 400))
    tr = _bars(30 * np.cumprod(1 + 0.003 + rng.normal(0, 0.012, 400)), idx)
    fr = R.signals(tr, _bars(ewz, idx), _bars(spy, idx), P)
    fr = fr[fr["ok"]]
    t = fr[fr["trend"]]
    assert len(t) and ((t["ext"] > 0) & (t["ext"] < 0.14) & (t["macd"] > 0)).all()
    assert set(np.round(fr["tsize"].unique(), 6)) <= {0.0, 0.25, 0.5, 0.75}                    # 25% steps, at most 75%
    over = fr[(fr["ext"] >= 0.14) & (fr["macd"] > 0)]
    assert not over["trend"].any()
    # a crash in EWZ with SPY in an uptrend: the dip leg at 75%
    ewz2 = ewz.copy()
    ewz2[-3:] = ewz2[-4] * np.array([0.97, 0.94, 0.90])
    fr2 = R.signals(tr, _bars(ewz2, idx), _bars(spy, idx), P)
    assert fr2["dip"].iloc[-1] and fr2["w"].iloc[-1] >= 0.75


def test_live_evaluation_backtest_and_recompute(clean):
    s = S.get("brzu_s1p")
    assert s.type == "rs_dip" and ("EWZ", "1d") in s.data_needs()
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert ev["checks"][0]["k"].startswith("Relative strength")
    r = BT.run("brzu_s1p", now=NOW)
    assert r["ok"], r.get("error")
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst < 1e-9
    from app import exposure
    assert exposure.KNOWN["BRZU"][0] == "brazil"
