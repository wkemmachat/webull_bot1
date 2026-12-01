"""ROM · Split 2C (split_mix 67% / 33%): the new trend_gate options of its second leg (ROC trend, credit check, dip trades
after 3 lower closes), weighted legs that park differently, the day's target in the backtest, the health recompute and the
default ("Strategy research and stress tests", round 2 ROM split C, 15 Nov 2026)."""
import json

import numpy as np
import pytest

from app import health, marketdata as md
from app import strategies as S
from conftest import NOW


def default(sid):
    return dict(S.DEFAULTS[[d[0] for d in S.DEFAULTS].index(sid)][4])


P = {"signal": "IYW", "trade": "ROM", "rebalance_legs": "yearly", "legs": json.dumps(S.ROM_2C_LEGS)}   # Split 2C before Strategy 3
LEGS = json.loads(P["legs"])
NEW = LEGS[1]["params"]


def leg(params=None):
    return S.TYPES["trend_gate"]({"id": "t_new", "name": "new leg", "params": {**NEW, **(params or {})}})


def mix(params=None):
    return S.TYPES["split_mix"]({"id": "t_rom", "name": "rom mix", "params": {**P, **(params or {})}})


# ---------------------------------------------------------------- the second leg's rules, rebuilt with pandas
def test_roc_credit_and_three_down_dips():
    s = leg()
    fr = s.frame(NOW)
    fr = fr[fr["state"] != ""]
    sg = md.daily_closed("IYW", NOW)
    c = sg["c"].astype(float)
    ref = c.shift(252).reindex(fr.index)
    assert np.allclose(fr["ma"].values, ref.values)
    up = fr["c"] > fr["ma"]
    trend = up & fr["credit"].astype(bool)
    assert ((fr["state"] == "trend") == (trend & (fr["state"] != "dip"))).all()
    assert ((fr["state"] == "volatile") == (up & ~fr["credit"].astype(bool) & (fr["state"] != "dip"))).all()
    # dip trades open only on the third lower close in a row below the trend, and close on a close above SMA5
    cl = c.values
    pos = {d: i for i, d in enumerate(sg.index)}
    on = fr["rsi_on"].astype(bool).values
    for j in range(1, len(fr)):
        if on[j] and not on[j - 1]:
            i = pos[fr.index[j]]
            assert cl[i] < cl[i - 1] < cl[i - 2] < cl[i - 3] and not bool(up.iloc[j])
        if on[j - 1] and not on[j]:
            assert fr["c"].iloc[j] > fr["sma_exit"].iloc[j]
    ibs = fr["ibs_dip"]
    assert (fr["ibs_hit"].astype(bool) == (~up & (ibs < 0.2))).all()
    cols, rows, worst = s.check_table(NOW, 12)
    assert worst == 0 and all(r["ok"] for r in rows)


def test_new_options_are_checked():
    with pytest.raises(ValueError):
        leg({"ma_type": "WMA"})
    with pytest.raises(ValueError):
        leg({"dip_entry": "4DOWN"})
    off = leg({"credit_ma": 0}).frame(NOW)
    assert off["credit"].all() and "LQD" not in leg({"credit_ma": 0}).read_symbols()
    d = leg().describe()
    assert "ROC252 > 0" in d["rule"] and "credit OK" in d["rule"] and "3-lower-closes" in d["rule"]


# ---------------------------------------------------------------- the weighted mix
def test_weights_and_parking_per_leg():
    s = mix()
    assert list(np.round(s.weights(), 2)) == [0.67, 0.33] and not s.equal() and s.share_word() == "67% / 33%"
    fr = s.frame(NOW)
    years = [d.year for d in fr.index.tz_convert("America/New_York")]
    starts = [i for i in range(1, len(fr)) if years[i] != years[i - 1]]
    assert starts
    for i in starts:                                      # on a year's first day the legs are back to 67% / 33%
        w1, w2 = fr["l1_w"].iloc[i], fr["l2_w"].iloc[i]
        assert fr["size"].iloc[i] == pytest.approx(0.67 * w1 + 0.33 * w2, abs=1e-4)
        g2 = 0.0 if w2 > 0 else 0.5 * 0.99                   # leg 2 parks half in GLD; leg 1 parks in cash
        assert fr["gold_w"].iloc[i] == pytest.approx(0.33 * g2, abs=1e-4)
    # the backtest takes the day's target from the frame (the gold share depends on which leg is out)
    for i in starts:
        t = s.target_at(fr.index[i].date())
        assert t.get("ROM", 0) == pytest.approx(fr["size"].iloc[i], abs=1e-4)
        assert t.get("GLD", 0) == pytest.approx(fr["gold_w"].iloc[i], abs=1e-4)


def test_evaluate_and_health():
    s = mix()
    ev = s.evaluate(NOW)
    assert ev["ok"] and ev["target"] == s.target_at(s.frame(NOW).index[-1].date())
    tiles = ev["detail"]["tiles"]
    assert tiles[0]["hold"].startswith("67% of the money") and tiles[1]["hold"].startswith("33% of the money")
    keys = [c["k"] for c in ev["checks"]]
    assert any(k.startswith("Leg 2 · ROC252") for k in keys) and any("Credit · LQD ÷ IEF" in k for k in keys)
    assert "67% / 33%" in s.describe()["rule"]
    t = health.indicator_table(s, NOW)
    assert t["max_diff"] == 0 and len(t["rows"]) == 12


def test_default_added_quietly(clean):
    r = S.row("rom_split_2c")
    assert r and r["type"] == "split_mix" and "rom_split_2c" in S.QUIET_DEFAULTS
    st = S.get("rom_split_2c")
    assert set(st.trade_symbols()) == {"ROM", "GLD", "QID"} and set(st.read_symbols()) == {"IYW", "ROM", "LQD", "IEF", "QID"}
    assert st.params["hedge_trade"] is False and len(st.legs()) == 3 and st.legs()[2].params["ma_type"] == "ST"
    assert st.legs()[0].params == S.get("rom_vol_ibs").params | {"cash_buffer_pct": st.legs()[0].params["cash_buffer_pct"]}
    from app import backtest
    out = backtest.run("rom_split_2c")
    assert out.get("ok") is not False and "MAX" in out["stats"]


# ---------------------------------------------------------------- Strategy 3 (ROM round 5, 1 Dec 2026): Supertrend leg + bear hedge
S3 = default("rom_split_2c")


def test_supertrend_leg_matches_the_indicator_and_the_long_way():
    from app import indicators as I
    lg = S.TYPES["trend_gate"]({"id": "t_st", "name": "C", "params": json.loads(S3["legs"])[2]["params"]})
    assert lg.ma_name() == "Supertrend 30×5"
    fr = lg.frame(NOW)
    fr = fr[fr["state"] != ""]
    sg = md.daily_closed("IYW", NOW)
    sg = sg[~sg.index.duplicated(keep="last")]
    st = I.supertrend(sg["h"].values, sg["l"].values, sg["c"].values, 30, 5.0)
    pos = sg.index.get_indexer(fr.index)
    assert np.allclose(fr["ma"].values, st["line"][pos]) and (fr["up"].values == st["up"][pos]).all()
    cols, rows, worst = lg.check_table(NOW, 12)
    assert rows and worst < 1e-6
    with pytest.raises(ValueError):
        S.TYPES["trend_gate"].merge_params({**json.loads(S3["legs"])[2]["params"], "ma_type": "XX"})


def test_bear_hedge_on_only_when_every_leg_is_out_and_credit_weak():
    on = mix({**S3, "hedge_trade": True})
    off = mix(S3)
    fa, fb = on.frame(NOW), off.frame(NOW)
    legs_w = fa[[f"l{k}_w" for k in (1, 2, 3)]].values
    sig = fa["hedge_sig"].values
    assert not (sig & (legs_w > 0.0005).any(axis=1)).any()                     # never while a leg holds ROM
    assert (fa.loc[sig, "credit_pct"] < 0).all()
    assert (fa["hedge_w"][sig] > 0.32).all() and (fa["hedge_w"][~sig] == 0).all()
    assert (fb["hedge_sig"].values == sig).all() and (fb["hedge_w"] == 0).all()  # switched off: shown, not held
    d = fa.index[sig][-1].date() if sig.any() else None
    if d:
        assert "QID" in on.target_at(d) and "QID" not in off.target_at(d)
        assert fa.loc[fa.index[sig][-1], "state"] == "hedge"
    ev = off.evaluate(NOW)
    assert any(c["k"].startswith("Bear hedge · QID") for c in ev["checks"]) and "QID" not in ev["target"]
    cols, rows, worst = on.check_table(NOW, 12)
    assert "Hedge signal" in cols and worst < 1e-6
    assert any("Bear hedge" in r for r in on.describe()["rules"])


def test_split_2c_is_upgraded_in_place_to_strategy_3(clean):
    from app import db
    db.run("UPDATE strategies SET params=?, name=? WHERE id='rom_split_2c'",
           (json.dumps(P), "ROM · Split 2C (today's best 67% + ROC252 & credit 33%)"))
    db.set_state("upgrades_done", [x for x in (db.get_state("upgrades_done") or []) if not x.startswith("rom_s3_2026_12")])
    assert "rom_split_2c" in S.upgrade_defaults()
    r = S.row("rom_split_2c")
    assert r["name"] == "ROM · Three-way split + bear hedge (Strategy 3)" and r["params"]["hedge_symbol"] == "QID" and r["params"]["hedge_pct"] == 50.0
    assert len(json.loads(r["params"]["legs"])) == 3


def test_tecs_hedge_moves_to_qid(clean):
    """1 Dec 2026: Webull TH refused TECS (−3x); a strategy already on Strategy 3 with TECS moves to QID at 50%, still off."""
    from app import db
    from app.strategies import ROM_S3_LEGS
    old = {"signal": "IYW", "trade": "ROM", "rebalance_legs": "yearly", "legs": json.dumps(ROM_S3_LEGS), "hedge_symbol": "TECS",
           "hedge_pct": 33.33, "hedge_credit_ma": 100, "hedge_trade": False}
    db.run("UPDATE strategies SET params=? WHERE id='rom_split_2c'", (json.dumps(old),))
    db.set_state("upgrades_done", [x for x in (db.get_state("upgrades_done") or []) if not x.startswith("rom_qid_2026_12")])
    assert "rom_split_2c" in S.upgrade_defaults()
    p = S.row("rom_split_2c")["params"]
    assert p["hedge_symbol"] == "QID" and p["hedge_pct"] == 50.0 and p["hedge_trade"] is False
