"""TSXU · Trend + calm + credit + dips (2+) (27 Nov 2026): the hold, dip and storm sizes, the live evaluation and the backtest."""
import numpy as np
import pandas as pd
import pytest

from app import backtest as BT
from app import strategies as S
from app.strategies import trend_credit_dip as T
from conftest import NOW

P = T.TrendCreditDipStrategy.default_params()


def _bars(c, h=None, l=None):
    idx = pd.bdate_range("2020-01-01", periods=len(c))
    c = np.asarray(c, float)
    h = c * 1.01 if h is None else np.asarray(h, float)
    l = c * 0.99 if l is None else np.asarray(l, float)
    return pd.DataFrame({"o": c, "h": h, "l": l, "c": c}, index=idx)


def test_hold_dip_and_storm_sizes():
    n = 400
    p = dict(P, vol_lookback=60, ema_days=50, credit_ma=20)
    rng = np.random.default_rng(1)
    c = 100 * np.exp(np.cumsum(0.003 + rng.normal(0, 0.01, n)))      # steady rise: trend on
    lq = 100 + np.arange(n) * 0.01                                    # LQD rising vs IEF flat: credit healthy
    data = {"SMH": _bars(c), "LQD": _bars(lq), "IEF": _bars(np.full(n, 100.0))}
    fr = T.signals(data["SMH"], data, p)
    ok = fr[fr["ok"]]
    assert (ok["w"][ok["trend"] & ok["calm"] & ok["credit"]] == 1.0).all()
    assert set(ok["state"]) <= set(T.STATE_COLOR)
    # credit weak everywhere: no holds; a close at the low is a one-day dip
    data["LQD"] = _bars(100 - np.arange(n) * 0.01)
    h, l = c * 1.01, c * 0.99
    l[-1] = c[-1]                                                     # close at the low → IBS 0
    smh = _bars(c, h, l)
    fr2 = T.signals(smh, {**data, "SMH": smh}, p)
    assert fr2["state"].iloc[-1] in ("dip", "storm_dip") and not (fr2["state"] == "hold").any()
    assert fr2["w"].iloc[-1] == (0.75 if fr2["storm"].iloc[-1] else 1.0)
    assert (fr2.loc[fr2["ok"] & (fr2["ibs"] >= 0.25), "w"] == 0).all()


def test_live_evaluation_and_backtest_run(clean):
    s = S.get("tsxu_2plus")
    assert s is not None and "tsxu_2plus" in S.QUIET_DEFAULTS
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert ev["state"] in T.STATE_COLOR and set(ev["target"]) <= {"TSXU"}
    r = BT.run("tsxu_2plus")
    assert r["ok"], r.get("error")
    assert r["main"] == "TSXU" and r["stats"]
    ch = s.chart(NOW, "8M")
    assert [c["id"] for c in ch["charts"]] == ["signal", "trade"]
    cols, rows, worst = s.check_table(NOW, 8)
    assert rows and worst < 1e-6


# ---- USD Strategy 1S / 1+ (1 Dec 2026): SMA trend, split dips, half when credit weak, short leg ----

def _usd_p(**kw):
    p = dict(P, trade="USD", ma_type="SMA", ema_days=50, vol_lookback=60, storm_lookback=60, credit_ma=20, dip_scope="split",
             jumpy_ibs_max=0.15, short_ma=80)
    p.update(kw)
    return p


def test_tsxu_defaults_unchanged():
    d = dict(next(x for x in S.DEFAULTS if x[0] == "tsxu_2plus")[4])
    assert d.get("ma_type", "EMA") == "EMA" and d.get("dip_scope", "any") == "any"
    assert not d.get("short_symbol") and not d.get("credit_weak_pct")
    assert P["ma_type"] == "EMA" and P["dip_scope"] == "any" and P["short_symbol"] == "" and P["credit_weak_pct"] == 0


def test_sma_trend_and_half_hold_when_credit_weak():
    n = 400
    rng = np.random.default_rng(2)
    c = 100 * np.exp(np.cumsum(0.003 + rng.normal(0, 0.01, n)))
    weak = {"SMH": _bars(c), "LQD": _bars(100 - np.arange(n) * 0.01), "IEF": _bars(np.full(n, 100.0))}
    fr = T.signals(weak["SMH"], weak, _usd_p(credit_weak_pct=50))
    ok = fr[fr["ok"]]
    sma = weak["SMH"]["c"].rolling(50).mean()
    assert np.allclose(fr["ema"].dropna(), sma.reindex(fr.index).dropna())
    half = ok[ok["trend"] & ok["calm"] & ~ok["credit"]]
    assert len(half) and (half["w"] == 0.5).all() and (half["state"] == "half").all()
    # without the half setting the same days are cash (split dips skip trend-up, calm days)
    fr0 = T.signals(weak["SMH"], weak, _usd_p())
    assert (fr0.loc[half.index, "w"] == 0).all()


def test_split_dips_and_short_leg():
    n = 400
    up = 100 * np.exp(np.cumsum(np.full(n - 150, 0.002)))
    down = up[-1] * np.exp(np.cumsum(np.full(150, -0.004)))
    c = np.r_[up, down]                                              # long rise then a slide: trend off, below SMA80
    h, l = c * 1.01, c * 0.99
    l[-1] = c[-1]                                                     # last close at the low: SMH IBS 0
    smh = _bars(c, h, l)
    data = {"SMH": smh, "LQD": _bars(100 - np.arange(n) * 0.01), "IEF": _bars(np.full(n, 100.0))}
    p = _usd_p(short_symbol="SSG", short_pct=50)
    fr = T.signals(_bars(c), data, p)
    assert fr["state"].iloc[-1] in ("dip", "storm_dip") and fr["short"].iloc[-1] == 0  # a dip wins over the short
    prev = fr.iloc[-2]
    assert not prev["trend"] and prev["state"] == "short" and prev["short"] == 0.5 and prev["w"] == 0
    s = S.get("usd_s1s")
    assert s.target_w(0.0, 0.5) == {"SSG": round(0.5 * (1 - s.buffer()), 4)}
    assert s.target_w(1.0, 0.0) == {"USD": round(1 - s.buffer(), 4)} and s.target_w(0, 0) == {}
    # credit OK: no short leg
    ok_credit = {**data, "LQD": _bars(100 + np.arange(n) * 0.01)}
    assert (T.signals(_bars(c), ok_credit, p)["short"] == 0).all()
    # trend up but jumpy: a USD close at its low is a one-day buy, SMH's IBS alone is not
    assert set(T.STATE_COLOR) >= {"jumpy_dip", "half", "short"}


@pytest.mark.parametrize("sid,syms", [("usd_s1s", {"USD", "SSG"}), ("usd_s1plus", {"USD"})])
def test_usd_round2_live_backtest_and_check(clean, sid, syms):
    s = S.get(sid)
    assert s is not None and sid in S.QUIET_DEFAULTS and s.params["ma_type"] == "SMA"
    assert set(s.trade_symbols()) == syms
    ev = s.evaluate(NOW)
    assert ev["ok"], ev.get("error")
    assert ev["state"] in T.STATE_COLOR and set(ev["target"]) <= syms
    assert any("SMA125" in c["k"] for c in ev["checks"])
    r = BT.run(sid)
    assert r["ok"], r.get("error")
    assert r["main"] == "USD" and r["stats"]
    cols, rows, worst = s.check_table(NOW, 8)
    assert "SMA125" in cols[1] and rows and worst < 1e-6
    assert any("Short leg" in x for x in s.describe()["rules"]) == (sid == "usd_s1s")
