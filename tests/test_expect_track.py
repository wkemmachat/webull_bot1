"""Expected vs real, money at work and live vs backtest per member (8 Dec 2026)."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app import dashpool, db, pool, pooltrack

MODE = "paper"


def test_simulator_reports_money_at_work_each_day():
    idx = pd.bdate_range("2024-01-01", periods=6)
    R = pd.DataFrame({"a": [0, 0.10, 0.0, 0.0, 0.0, 0.0], "b": [0, 0.0, 0.0, -0.10, 0.0, 0.0]}, index=idx)
    X = pd.DataFrame({"a": [0, 1, 1, 0, 0, 0], "b": [0, 0, 0, 1, 1, 0]}, index=idx, dtype=float)
    avail = X.notna()
    det = {}
    v, idle = pool.simulate(R, X, avail, {"a": "g1", "b": "g2"}, slot=0.5, cap=1.0, minp=0.02, C=100.0, detail=det)
    assert list(det["npos"]) == [0, 1, 1, 2, 1, 1]      # b sells at the last open: in a trade that day
    assert det["work"].iloc[0] == 0 and det["work"].iloc[1] == pytest.approx(0.5)
    assert float(np.mean(1 - det["work"])) == pytest.approx(idle)
    assert list(det["navail"]) == [2] * 6


def test_work_history_counts_from_when_most_members_exist_and_names_periods():
    days = pd.bdate_range("2016-01-01", "2025-12-31")
    work = pd.Series(0.6, index=days)
    work[(days >= "2022-01-03") & (days <= "2022-10-12")] = 0.2
    work[days < "2018-01-01"] = 0.05                          # few members existed: not part of the history
    nav = pd.Series(10, index=days)
    nav[days < "2018-01-01"] = 3
    npos = (work * 10).round()
    h = pool.work_history(work, npos, nav, 10)
    assert h["from"] == "2018-01-01" and h["share"] == 0.8
    labels = {p["label"]: p for p in h["periods"]}
    assert "2017 steady rise" not in labels and "2008 crash" not in labels
    assert labels["2022 bear market"]["work"] == pytest.approx(0.2) and labels["2023–24 rally"]["work"] == pytest.approx(0.6)
    assert labels["2022 bear market"]["kind"] == "bad"
    assert pool.rank_work(h["q"], 0.1) == 0.0 and pool.rank_work(h["q"], 0.9) == 100.0
    assert 0 < pool.rank_work(h["q"], 0.4) < 20


def test_member_health():
    days = pd.bdate_range("2012-01-02", "2025-12-31")
    good = pd.Series(np.cumprod(np.full(len(days), 1.0006)), index=days)
    assert pool.member_health(good)["state"] in ("ok", "weak")     # steady: every 12 months about the same
    r = np.full(len(days), 1.0008)
    r[-252:] = 0.999                                               # the last year falls: worst 12 months it ever had
    bad = pd.Series(np.cumprod(r), index=days)
    h = pool.member_health(bad)
    assert h["state"] == "faded" and h["r12"] < 0 and h["pct"] < 10 and h["normal"] > 0.15
    assert pool.member_health(good.iloc[:300]) is None


def _record(start, rets):
    """A Live record: start (money in) then one point per trading day with the given daily returns."""
    days, idx, x = [start], [1.0], 1.0
    d = start
    for r in rets:
        d += timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
        x *= 1 + r
        days.append(d)
        idx.append(x)
    return days, idx


BANDS = [[k, -4.0, 2.6 * k, 12.0 * k] for k in range(1, 13)]
BT = {"ready": True, "ranges": {"bands": BANDS, "y_p50": 38.2, "y_p10": 0.4}, "periods": {"10Y": {"cagr": 89.5}},
      "all": {"maxdd": -18.5, "from": "2000-01-03"}}
E = {"review": "2027-06-07", "doc": None, "track": None}


def test_expected_comes_from_the_backtest_typical_year_and_10y_average():
    """8 Dec 2026: no hand-set plan; the two yardsticks are the backtest's middle 12 months and its 10-year average."""
    days, idx = _record(date(2026, 10, 26), [-0.012] * 4 + [-0.0055] * 20 + [0.003] * 6)
    months = dashpool._month_rows(days, idx, None)
    p = dashpool.plan(E, days, idx, months, 41_270.0, BT, today=days[-1])
    t, a = p["bases"]["typ"], p["bases"]["avg"]
    assert t["rate"] == pytest.approx(0.382) and a["rate"] == pytest.approx(0.895)
    assert t["month"] == pytest.approx(1.382 ** (1 / 12) - 1) and t["year_usd"] == round(41_270 * 0.382)
    assert t["label"] == "Backtest typical year" and a["label"] == "Backtest 10-year average"
    assert p["year_no"] == 1 and p["year_start"] == "2026-10-26" and p["year_end"] == "2027-10-26"
    assert p["real"] == pytest.approx(idx[-1] - 1)
    assert t["verdict"] == "early" and t["where"] == "below"
    assert t["need"] == pytest.approx(1.382 / idx[-1] - 1) and a["need"] == pytest.approx(1.895 / idx[-1] - 1)
    oct_, nov, dec = p["months"]
    assert oct_["first"] and t["rows"][0]["result"] == "short"
    assert nov["full"] and nov["range"] == [-0.04, 0.12] and t["rows"][1]["result"] == "below_range"
    assert dec["partial"] and t["rows"][2]["result"] == "ahead"
    assert p["range_year"] == [-0.04, 1.44] and p["worst"] == -18.5 and p["worst_usd"] == round(41_270 * 0.185)
    assert p["bad_year"] == 0.4 and p["since"] == "2000"
    assert t["path"][12] == [12, 38.2] and p["band"][1] == [1, -4.0, 12.0] and p["curve"][0] == [0, 0.0]


def test_plan_waits_for_the_backtest_and_counts_years():
    days, idx = _record(date(2025, 1, 6), [0.0006] * 300)        # past one year: year 2 counts from 6 Jan 2026
    p = dashpool.plan(E, days, idx, dashpool._month_rows(days, idx, None), 10_000.0, {"ready": False}, today=days[-1])
    assert p["year_no"] == 2 and p["year_start"] == "2026-01-06" and p["pending"] and p["bases"] == {} and p["band"] is None
    days, idx = _record(date(2026, 1, 5), [0.0022] * 80)     # +19% in 3.7 months: above the typical year, below the 10-year average
    p = dashpool.plan(E, days, idx, dashpool._month_rows(days, idx, None), 10_000.0, BT, today=days[-1])
    assert p["months_in"] >= 3 and p["bases"]["typ"]["verdict"] == "ahead" and p["bases"]["avg"]["verdict"] == "below"
    assert dashpool.plan(E, [date(2026, 1, 5)], [1.0], [], 1.0, None) is None


def test_live_vs_backtest_per_member(clean):
    rep = lambda frm, rows: {"from": frm, "to": frm, "strategies": rows}
    a = lambda real, bt, v=3000.0: {"id": "a", "name": "A (x)", "value": v, "real": real, "backtest": bt}
    b = lambda real, bt, v=3000.0: {"id": "b", "name": "B", "value": v, "real": real, "backtest": bt}
    reports = [rep(f"2026-{w:02d}", [a(-0.03, 0.0), b(0.01, 0.01)]) for w in range(1, 7)]
    reports.append(rep("2026-00", [a(0.5, 0.5, v=10.0)]))           # under $50: not counted
    per, gaps, tot = pooltrack.compound(list(reversed(reports)))
    assert per["a"]["weeks"] == 6 and per["a"]["live"] == pytest.approx(0.97 ** 6 - 1) and per["a"]["bt"] == pytest.approx(0)
    assert per["b"]["live"] == pytest.approx(per["b"]["bt"]) and len(gaps) == 12 and tot["weeks"] == 6
    s = pooltrack.sigma(gaps)
    assert pooltrack.verdict(per["a"]["live"] - per["a"]["bt"], 6, pooltrack.band(0.01, 6)) == "watch"
    assert pooltrack.verdict(-0.3, 13, pooltrack.band(0.01, 13)) == "behind"
    assert pooltrack.verdict(-0.3, 3, 0.02) == "early" and pooltrack.verdict(0.0, 6, 0.05) == "inline"
    assert s > 0


def test_track_api_lists_members(clean):
    from fastapi.testclient import TestClient
    from app import main
    pool.set_members(MODE, ["qld_split_2c", "usd_trend_split"])
    pool.set_settings(MODE, on_=True, slot=15.0, cap=25.0, minp=2.0)
    db.set_state(f"weekly:{MODE}", [{"from": "2026-11-30", "to": "2026-12-04", "strategies": [
        {"id": "qld_split_2c", "name": "QLD", "value": 4000.0, "real": -0.02, "backtest": -0.01}]}])
    main.app.dependency_overrides[main.user] = lambda: {"id": 1}
    try:
        r = TestClient(main.app).get("/api/pool/track?mode=paper").json()
        d = TestClient(main.app).get("/api/dashboard?mode=paper").json()
    finally:
        main.app.dependency_overrides.clear()
    ids = {x["id"]: x for x in r["rows"]}
    assert set(ids) == {"qld_split_2c", "usd_trend_split"}
    assert ids["qld_split_2c"]["verdict"] == "early" and ids["usd_trend_split"]["verdict"] == "none"
    assert r["to"] == "2026-12-04" and r["pool"]["weeks"] == 1
    assert "work" in d["dash"] and "plan" in d["dash"]
