"""CHAU · Half trend + half dip, yuan filter (S4) (27 Nov 2026): the dip trade, the yuan timing, the halves, the live evaluation
and the backtest."""
import numpy as np
import pandas as pd

from app import backtest as BT
from app import strategies as S
from app.strategies import half_trend_dip as H
from conftest import NOW


def test_dip_trade_ends_above_exit_ibs_or_after_the_closes():
    ibs = np.array([0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5])
    start = ibs < 0.2
    assert list(H.dip_weights(start, ibs, 0.8, 5).astype(int)) == [0, 1, 1, 1, 1, 1, 0, 0]   # opened at close 1, ended at close 6 (5 closes later)
    ibs2 = ibs.copy()
    ibs2[3] = 0.9
    assert list(H.dip_weights(ibs2 < 0.2, ibs2, 0.8, 5).astype(int))[:5] == [0, 1, 1, 0, 0]  # IBS > 0.8 ends it
    ibs3 = np.array([0.5, 0.1, 0.5, 0.5, 0.5, 0.5, 0.1, 0.5])
    w3 = H.dip_weights(ibs3 < 0.2, ibs3, 0.8, 5)
    assert w3[6] and w3[7]                                            # a new dip may open at the close that ends one


def test_yuan_uses_that_days_close_or_the_day_before():
    s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-01-05", "2026-01-06", "2026-01-07"]))
    idx = pd.to_datetime(["2026-01-06", "2026-01-08"])
    assert list(H.as_of(s, idx, 0)) == [2.0, 3.0]
    assert list(H.as_of(s, idx, 1)) == [1.0, 3.0]


def test_halves_add_up_and_need_the_yuan(clean):
    s = S.get("chau_s4")
    fr = s.frame(NOW)
    fr = fr[fr["ok"]]
    assert np.allclose(fr["w"], np.minimum(1.0, fr["w_trend"] + fr["w_dip"]))
    assert (fr.loc[~fr["yuan"], "w"] == 0).all()
    assert set(fr["w_dip"].round(6)) <= {0.0, 0.5}
    t = fr["w_trend"].values
    assert ((t == 0) | ((t >= 0.25 - 1e-9) & (t <= 1.0 + 1e-9))).all()            # S5: 25–100% by volatility
    assert set(fr["state"]) <= set(H.STATE_COLOR)
    s4 = dict(s.params, trend_vt_pct=0.0)                                        # S4: a fixed half
    fr4 = H.signals(s.frame(NOW)[["t_o", "t_h", "t_l", "t_c"]].rename(columns=lambda c: c[2:]), _data(s), s4)
    assert set(fr4.loc[fr4["ok"], "w"].round(6)) <= {0.0, 0.5, 1.0}


def _data(s):
    from app import marketdata as md
    from app.strategies.hk_crash import HkCrashStrategy
    out = {}
    for sym in s.read_symbols():
        df = md.daily_closed(sym, NOW)
        df = df[~df.index.duplicated(keep="last")]
        out[sym] = df if sym == s.params["yuan"] else HkCrashStrategy.dividend_adjusted(sym, df)
    return out


def test_s5_trend_size_follows_volatility_with_a_band(clean):
    """S5 (30 Nov 2026): 50% × 40% ÷ 20-day volatility, 25–100%, set at entry, resized only on a move of more than 10 points."""
    s = S.get("chau_s4")
    assert s.params["trend_vt_pct"] == 40.0 and "(S5)" in s.name
    fr = s.frame(NOW)
    fr = fr[fr["ok"]]
    t, vol = fr["w_trend"].values, fr["vol"].values
    want = np.clip(0.5 * 0.40 / vol, 0.25, 1.0)
    for i in range(1, len(fr)):
        if t[i] > 0 and t[i - 1] == 0:
            assert abs(t[i] - want[i]) < 1e-9                                    # a new trend trade starts at the target
        elif t[i] > 0 and abs(t[i] - t[i - 1]) > 1e-9:
            assert abs(want[i] - t[i - 1]) > 0.10 and abs(t[i] - want[i]) < 1e-9  # resized only past the band
        elif t[i] > 0:
            assert abs(want[i] - t[i]) <= 0.10 + 1e-9
    assert "volatility" in s.describe()["rules"][1]


def test_s4_copies_move_to_s5_once(clean):
    import json
    from app import db
    key, sid, old = next(u for u in S.UPGRADES if u[1] == "chau_s4")
    db.run("UPDATE strategies SET params=?, name=? WHERE id=?", (json.dumps(old), S.UPGRADE_NAMES[key], sid))
    db.set_state("upgrades_done", [x for x in (db.get_state("upgrades_done") or []) if x != f"{key}:{sid}"])
    assert S.upgrade_defaults() == ["chau_s4"]
    assert S.get(sid).params["trend_vt_pct"] == 40.0 and S.get(sid).name.endswith("(S5)")
    db.run("UPDATE strategies SET params=? WHERE id=?", (json.dumps(old), sid))
    assert S.upgrade_defaults() == []


def test_live_evaluation_and_backtest_run(clean):
    s = S.get("chau_s4")
    assert s is not None and "chau_s4" in S.QUIET_DEFAULTS
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert ev["state"] in H.STATE_COLOR and set(ev["target"]) <= {"CHAU"}
    r = BT.run("chau_s4")
    assert r["ok"], r.get("error")
    assert r["main"] == "CHAU" and r["stats"]
    ch = s.chart(NOW, "8M")
    assert [c["id"] for c in ch["charts"]] == ["signal", "trade"]
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst == 0
