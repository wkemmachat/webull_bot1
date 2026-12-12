"""UGE · Half in each (UGE research rounds 1–3, 12 Dec 2026): the research's position engine (hold, then dips that end on a close
above the day before's high or after N closes), the credit band that keeps its state, the two halves and their yearly reset."""
import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import staples_half as U
from conftest import NOW


def test_positions_hold_then_dips():
    hold = np.array([1, 1, 0, 0, 0, 0, 0, 0, 0, 0], dtype=bool)
    E = np.array([0, 1, 0, 1, 0, 0, 0, 0, 0, 1], dtype=bool)     # a dip signal on a hold day does nothing
    X = np.array([0, 0, 0, 0, 0, 1, 0, 0, 0, 0], dtype=bool)
    tg, why = U.positions(hold, E, X, 5)
    assert tg.tolist() == [True, True, False, True, True, False, False, False, False, True]
    assert why.tolist()[:4] == ["hold", "hold", "", "dip"]
    tg, _ = U.positions(np.zeros(8, bool), np.array([1, 0, 0, 0, 0, 0, 0, 0], bool), np.zeros(8, bool), 3)
    assert tg.tolist() == [True, True, True, False, False, False, False, False]          # out after 3 closes


def test_a_dip_can_restart_on_the_day_one_ends():
    E = np.array([1, 0, 1, 0], dtype=bool)
    X = np.array([0, 0, 1, 0], dtype=bool)
    tg, _ = U.positions(np.zeros(4, bool), E, X, 5)
    assert tg.tolist() == [True, True, True, True]


def test_credit_band_keeps_its_state():
    on = np.array([0, 1, 0, 0, 0, 0], dtype=bool)
    off = np.array([0, 0, 0, 1, 0, 0], dtype=bool)
    assert U.hyst(on, off).tolist() == [False, True, True, False, False, False]


def test_two_halves_and_the_january_reset():
    idx = pd.to_datetime(["2025-12-29", "2025-12-30", "2025-12-31", "2026-01-02", "2026-01-05"]).tz_localize("UTC")
    fr = pd.DataFrame({"t1": [True, True, True, True, True], "t2": [False, False, False, False, False]}, index=idx)
    ret = np.array([np.nan, 0.10, 0.10, 0.0, 0.0])
    m = U.mix(fr, ret, 0.5)
    assert m[0] == 0.5 and m[1] == 0.5 and m[2] == 0.5                           # held while nothing changes
    assert m[3] == 0.5                                                            # new year: set back to half each
    fr.loc[idx[4], "t2"] = True
    assert U.mix(fr, ret, 0.5)[4] == 1.0


def test_live_evaluation_backtest_and_recompute(clean):
    s = S.get("uge_half")
    assert s.type == "staples_half" and ("XLP", "1d") in s.data_needs() and ("UGE", "1d") in s.data_needs()
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert [c["k"].split(" ·")[0] for c in ev["checks"]][:3] == ["Market", "Calm", "Credit band (2+)"]
    assert set(ev["target"]) <= {"UGE"}
    r = BT.run("uge_half", now=NOW)
    assert r["ok"], r.get("error")
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst == 0
    assert {c["id"] for c in s.chart(NOW, "8M")["charts"]} == {"trade", "signal"}
    from app import exposure
    assert exposure.KNOWN["UGE"] == ("staples", 2)
