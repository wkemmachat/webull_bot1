"""Goal: the top-up for an 80% chance, the monthly log and the LINE line (9 Dec 2026)."""
import time
from datetime import date, datetime

import numpy as np
import pytest

from app import db, goal, pool

MODE = "paper"
R = np.random.default_rng(1).normal(0.009, 0.035, 800)            # about 15 years of weekly returns


def _bt(r=R, frm=None):
    v = np.concatenate([[100.0], 100 * np.cumprod(1 + r)])
    t0 = datetime(2011, 1, 7).timestamp()
    return {"ready": True, "weekly": [[int(t0 + i * 7 * 86400), float(x), 0.0, None] for i, x in enumerate(v)],
            "work": {"from": frm} if frm else None}


def test_schedule_tops_up_now_and_on_each_first_to_the_target_month():
    weeks, tops, keys = goal.schedule(date(2026, 12, 9), "2031-12")
    assert keys[0] == "2026-12" and keys[-1] == "2031-12" and len(keys) == 61
    assert tops[0] == 0 and tops[1] == round((date(2027, 1, 1) - date(2026, 12, 9)).days / 7)
    assert weeks == round((date(2032, 1, 1) - date(2026, 12, 9)).days / 7)


def test_top_up_gives_exactly_80_percent_of_paths():
    res = goal.compute(R, 41_519.0, 1e6, "2031-12", date(2026, 12, 9))
    c = res["suggest"]
    assert c > 0 and c % 10 == 0 and res["chance"] >= 0.80 and res["months_left"] == 61
    weeks, tops, _ = goal.schedule(date(2026, 12, 9), "2031-12")
    G = goal.paths(R, weeks + 112)

    def brute(cc):                       # walk every path week by week
        x = np.full(len(G), 41_519.0)
        for k in range(weeks + 1):
            if k in tops:
                x = x + cc
            if k < weeks:
                x = x * G[:, k]
        return (x >= 1e6).mean()
    assert brute(c) >= 0.80 > brute(c - 10)
    end = res["fan"]["rows"][-1]
    assert end[1] >= 1e6 * 0.995 and end[0] < end[1] < end[2] < end[3] < end[4]     # 20th percentile ≈ the target
    m = res["moves"]
    assert m["up"] < m["flat"] < m["down"] < m["down2"]          # a bad month raises next month's top-up, a good one lowers it
    a = {(x["target"], x["by"]): x["suggest"] for x in res["alts"]}
    assert a[(1e6, "2032-12")] < c and a[(1e6, "2033-12")] < a[(1e6, "2032-12")] and a[(750_000, "2031-12")] < c and a[(500_000, "2031-12")] < a[(750_000, "2031-12")]
    assert res["put_in"] == c * 61


def test_no_top_up_when_already_likely_and_never_negative():
    res = goal.compute(R, 900_000.0, 1e6, "2031-12", date(2026, 12, 9))
    assert res["suggest"] == 0 and res["chance_none"] >= 0.8


def test_returns_start_where_most_members_existed():
    r, frm = goal.returns(_bt(frm="2016-01-01"))
    assert frm == "2016-01-01" and len(r) < len(R) and abs(len(r) - (800 - 260)) <= 2
    r2, frm2 = goal.returns(_bt(frm="2026-01-01"))     # too little after it: the whole history
    assert frm2 is None and len(r2) == 800


def test_save_checks_the_input(clean):
    with pytest.raises(ValueError):
        goal.save(MODE, 10, "2031-12")
    with pytest.raises(ValueError):
        goal.save(MODE, 1e6, "2020-01", today=date(2026, 12, 9))
    g = goal.save(MODE, 1e6, "2031-12", today=date(2026, 12, 9))
    assert g["start"] == "2026-12" and g["conf"] == 0.8


def _money(t, kind, amount):
    db.run("INSERT INTO money(mode,t,kind,strategy,amount,status,done_at,done_amount) VALUES(?,?,?,?,?,?,?,?)",
           (MODE, int(t.timestamp()), kind, None, amount, "done", int(t.timestamp()), amount))


def test_added_is_money_given_to_the_bot_less_money_given_back(clean):
    tz = goal.TZ
    _money(datetime(2026, 11, 3, 10, tzinfo=tz), "to_bot", 6000)
    _money(datetime(2026, 11, 27, 10, tzinfo=tz), "to_webull", 500)
    _money(datetime(2026, 11, 27, 11, tzinfo=tz), "add", 9999)         # inside the bot: not counted
    _money(datetime(2026, 12, 1, 0, 30, tzinfo=tz), "to_bot", 1545)    # Bangkok months
    assert goal.added(MODE, "2026-11") == 5500 and goal.added(MODE, "2026-12") == 1545


def test_view_fixes_the_month_logs_a_lineup_change_and_the_chance_after(clean):
    tz = goal.TZ
    goal.save(MODE, 1e6, "2031-12", today=date(2026, 12, 9))
    bt = _bt()
    v1 = goal.view(MODE, now=datetime(2026, 12, 9, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a", "b"])
    s1 = v1["this_month"]
    assert v1["set"] and s1 == v1["suggest"] and v1["log"][0]["month"] == "2026-12" and v1["log"][0]["now"]
    v2 = goal.view(MODE, now=datetime(2026, 12, 20, 10, tzinfo=tz), value=37_000.0, bt=bt, members=["a", "b"])
    assert v2["this_month"] == s1 and v2["suggest"] > s1                 # fixed for the month; today's figure moves
    v3 = goal.view(MODE, now=datetime(2026, 12, 21, 10, tzinfo=tz), value=37_000.0, bt=bt, members=["a", "c"])
    assert v3["this_month"] == v3["suggest"] and any(e["kind"] == "lineup" for e in v3["events"])
    assert v3["log"][0]["events"]
    _money(datetime(2026, 12, 22, 10, tzinfo=tz), "to_bot", 500.0)     # added less than suggested
    v4 = goal.view(MODE, now=datetime(2027, 1, 2, 10, tzinfo=tz), value=30_000.0, bt=bt, members=["a", "c"])   # a bad month
    dec = next(r for r in v4["log"] if r["month"] == "2026-12")
    assert v4["log"][0]["month"] == "2027-01" and dec["added"] == 500.0 and dec["diff"] == 500.0 - dec["suggest"]
    assert dec["after"] is not None and dec["after"] < 0.8


def test_month_line_and_no_goal(clean, monkeypatch):
    assert goal.month_line(MODE) == ""
    goal.save(MODE, 1e6, "2031-12")
    monkeypatch.setattr(goal, "view", lambda mode, bt=None: {"set": True, "target": 1e6, "by": "2031-12", "this_month": 3330.0,
                                                             "log": [{"now": True}, {"now": False, "suggest": 3170.0}]})
    t = goal.month_line(MODE)
    assert "Goal $1.00M by Dec 2031" in t and "$3,330" in t and "$160 more than last month" in t


def test_goal_api(clean):
    from fastapi.testclient import TestClient
    from app import main
    main.app.dependency_overrides[main.user] = lambda: {"id": 1}
    try:
        c = TestClient(main.app)
        r = c.get("/api/goal?mode=paper").json()
        assert r["set"] is False and r["default_by"]
        bad = c.post("/api/goal?mode=paper", json={"target": 5, "by": "2031-12"})
        assert bad.status_code == 400
        ok = c.post("/api/goal?mode=paper", json={"target": 1000000, "by": "2031-12"}).json()
        assert ok["set"] and ok["target"] == 1e6
        assert c.post("/api/goal?mode=paper", json={"clear": True}).json()["set"] is False
    finally:
        main.app.dependency_overrides.clear()


def test_preview_matches_the_card_and_saves_nothing(clean, monkeypatch):
    bt = _bt()
    monkeypatch.setattr(goal.pool, "cfg", lambda mode: {"members": ["a", "b"], "cap_pct": 25, "min_pct": 2})
    monkeypatch.setattr(goal.pool, "slot_pct", lambda c: 15)
    monkeypatch.setattr(goal.pool, "backtest", lambda *a, **k: bt)
    monkeypatch.setattr(goal.pool, "view", lambda mode: {"total": 41_519.0})
    p = goal.preview(MODE, 1e6, "2031-12")
    assert goal.get(MODE) is None and p["suggest"] > 0 and p["months_left"] >= 60
    goal.save(MODE, 1e6, "2031-12")
    v = goal.view(MODE)
    assert v["suggest"] == p["suggest"] == v["this_month"]
    alt = next(a for a in v["alts"] if a["by"] != "2031-12")         # an "other way" shows what that goal would show
    assert goal.preview(MODE, alt["target"], alt["by"])["suggest"] == alt["suggest"]
    with pytest.raises(ValueError):
        goal.preview(MODE, 5, "2031-12")


def _reports(n, real, bt, ids=("a", "b"), value=4000.0, other=None):
    """n weekly reports, newest first, every member with the same weekly real and backtest return."""
    out = []
    for i in range(n):
        ss = [{"id": s, "name": s.upper(), "value": value, "real": real, "backtest": bt} for s in ids]
        if other:
            ss.append({"id": other, "name": other, "value": value, "real": -0.2, "backtest": 0.0})   # not a member now
        out.append({"from": f"w{i}", "to": f"w{i}", "strategies": ss})
    return out[::-1]


def test_strategy_check_states_and_how_much_is_believed():
    m = ["a", "b"]
    early = goal.strategy_check(MODE, m, {}, reports=_reports(8, -0.01, 0.0))
    assert early["state"] == "early" and early["weeks"] == 8 and early["believed"] == 0
    ok = goal.strategy_check(MODE, m, {}, reports=_reports(20, 0.004, 0.003, other="gone"))   # a removed member's losses don't count
    assert ok["state"] == "ok" and ok["believed"] == 0 and ok["weeks"] == 20
    beh = goal.strategy_check(MODE, m, {}, reports=_reports(30, 0.0, 0.005))
    short = (1.005 ** 30) ** (52 / 30) - 1
    assert beh["state"] == "behind" and beh["streak"] >= 13 and beh["short"] == pytest.approx(short)
    assert beh["trust"] == pytest.approx(30 / 56) and beh["believed"] == pytest.approx(short * 30 / 56)
    mix = _reports(20, 0.004, 0.003)              # on track ...
    for r in mix[:2]:                             # ... but the last two weeks fall well short: watch, not yet behind
        for x in r["strategies"]:
            x["real"] = -0.08
    w = goal.strategy_check(MODE, m, {}, reports=mix)
    assert w["state"] == "watch" and 0 < w["streak"] < 13


def test_watch_flags_a_faded_member_holding_money():
    bt = {"health": {"a": {"state": "faded"}, "b": {"state": "ok"}}}
    pvm = [{"id": "a", "value": 4100.0}, {"id": "b", "value": 0.0}]
    c = goal.strategy_check(MODE, ["a", "b"], bt, pvm, reports=_reports(20, 0.004, 0.003))
    assert c["state"] == "watch" and [f["id"] for f in c["flagged"]] == ["a"] and c["flagged"][0]["flag"] == "Faded"
    c2 = goal.strategy_check(MODE, ["a", "b"], bt, [{"id": "a", "value": 0.0}], reports=_reports(20, 0.004, 0.003))
    assert c2["state"] == "ok" and not c2["flagged"]       # no money in it: not flagged


def test_cautious_numbers_watch_shows_both_behind_switches():
    today = date(2026, 12, 9)
    base = goal.numbers(R, 41_519.0, 1e6, "2031-12", today, {"state": "ok", "believed": 0})
    w = goal.numbers(R, 41_519.0, 1e6, "2031-12", today, {"state": "watch", "believed": 0.08})
    b = goal.numbers(R, 41_519.0, 1e6, "2031-12", today, {"state": "behind", "believed": 0.16})
    assert w["basis"] == "backtest" and w["suggest"] == base["suggest"] and w["cautious"]["suggest"] > base["suggest"] and w["cautious"]["stay"] < 0.8
    assert b["basis"] == "cautious" and b["before"] == base["suggest"] and b["suggest"] > w["cautious"]["suggest"] and b["stay"] < w["cautious"]["stay"]
    assert b["cagr"]["cautious"] < b["cagr"]["backtest"]
    assert b["fan"]["rows"][-1][2] < base["fan"]["rows"][-1][2] * 2      # the paths are the cautious ones
    weeks, tops, _ = goal.schedule(today, "2031-12")
    assert goal.chance(goal.paths(goal.lowered(R, 0.16), weeks + goal.EXTRA), 41_519.0, 1e6, weeks, tops, b["suggest"]) >= 0.8


def test_view_switches_to_cautious_and_back_with_a_log(clean, monkeypatch):
    tz = goal.TZ
    goal.save(MODE, 1e6, "2031-12", today=date(2026, 12, 9))
    goal.set_plan(MODE, "backtest")                      # the cautious switch belongs to the backtest plan
    bt = _bt()
    state = {"s": {"state": "ok", "believed": 0.0, "flagged": [], "streak": 0}}
    monkeypatch.setattr(goal, "strategy_check", lambda *a, **k: state["s"])
    v1 = goal.view(MODE, now=datetime(2026, 12, 9, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a"])
    state["s"] = {"state": "behind", "believed": 0.16, "flagged": [{"name": "QLD", "flag": "Faded"}], "streak": 14}
    v2 = goal.view(MODE, now=datetime(2026, 12, 10, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a"])
    assert v2["basis"] == "cautious" and v2["this_month"] == v2["suggest"] > v1["this_month"] and v2["before"] == v1["this_month"]
    assert any(e["kind"] == "switch" and "Switched to cautious" in e["note"] for e in v2["events"])
    assert v2["log"][0]["basis"] == "cautious"
    state["s"] = {"state": "ok", "believed": 0.0, "flagged": [], "streak": 0}
    v3 = goal.view(MODE, now=datetime(2026, 12, 11, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a"])
    assert v3["basis"] == "backtest" and v3["this_month"] == pytest.approx(v1["this_month"], rel=0.01)   # worked out again two days later
    assert any("Back to the backtest number" in e["note"] for e in v3["events"])


def test_month_line_says_before_and_after(clean, monkeypatch):
    goal.save(MODE, 1e6, "2031-12")
    monkeypatch.setattr(goal, "view", lambda mode, bt=None: {"set": True, "target": 1e6, "by": "2031-12", "this_month": 6430.0,
        "basis": "cautious", "before": 3070.0, "check": {"streak": 14, "flagged": [{"name": "QLD · split", "flag": "Faded"}]}, "log": [{"now": True}]})
    t = goal.month_line(MODE)
    assert "$6,430 this month (was $3,070)" in t and "14 weeks" in t and "QLD Faded" in t


# ------------------------------------------------------------------------------------------------ realistic plan (12 Dec 2026)
def test_evidence_uses_the_research_factors_the_default_and_the_lower_average():
    ev = goal.evidence(["rom_split_2c", "uwm_a3_r3", "nosuch"], {"rom_split_2c": 0.05, "uwm_a3_r3": 0.30, "nosuch": 0.05})
    f = {x["id"]: x["factor"] for x in ev["rows"]}
    assert f == {"rom_split_2c": 0.84, "uwm_a3_r3": 0.10, "nosuch": 0.5}
    assert ev["equal"] == pytest.approx((0.84 + 0.10 + 0.5) / 3)
    assert ev["money"] == pytest.approx((0.05 * 0.84 + 0.30 * 0.10 + 0.05 * 0.5) / 0.40)
    assert ev["which"] == "money" and ev["factor"] == pytest.approx(max(ev["money"], goal.FACTOR_MIN))
    assert ev["rows"][0]["id"] == "rom_split_2c" and ev["rows"][-1]["kind"] == "walk-forward"
    eq = goal.evidence(["rom_split_2c", "uwm_a3_r3"], {"rom_split_2c": 0.5, "uwm_a3_r3": 0.0})
    assert eq["which"] == "equal" and eq["factor"] == pytest.approx(0.47)          # the plain average is the lower one


def test_every_live_member_has_its_evidence():
    live18 = ["usd_trend_split", "qld_split_2c", "rom_split_2c", "rxl_ichi_calm", "cweb_trend_crash", "qpux_safe", "ram_mom_calm",
              "uwm_a3_r3", "tsxu_2plus", "chau_s4", "magx_s1p_s2pp", "bib_blend_v", "aibu_s2pp", "uraa_s1pp", "indl_s1pp",
              "brzu_s1p", "usd_s1s", "usd_s1plus"]
    ev = goal.evidence(live18)
    assert all(x["note"] and x["kind"] in ("walk-forward", "planning figure", "default") for x in ev["rows"])
    assert ev["equal"] == pytest.approx(0.607, abs=0.001)


def test_plan_rate_caps_the_first_year_brakes_when_behind_then_blends_live():
    r = R
    bt = goal.cagr(r)
    ev = {"factor": 1.0}                                              # backtest about 37% a year
    p = goal.plan_rate(r, ev, {"pool_weeks": 3})
    assert p["stage"] == "cap" and p["capped"] and p["rate"] == pytest.approx(goal.PLAN_CAP)
    low = goal.plan_rate(r, {"factor": 0.5}, {"pool_weeks": 3})
    assert low["rate"] == pytest.approx(bt * 0.5) and not low["capped"]
    br = goal.plan_rate(r, ev, {"pool_weeks": 40, "state": "behind", "believed": 0.10})
    assert br["rate"] == pytest.approx(1.30 / 1.10 - 1) and br["braked"] == 0.10
    lv = goal.plan_rate(r, ev, {"pool_weeks": 60, "weeks": 52, "short": 0.20})
    t = 52 / 78
    assert lv["stage"] == "live" and lv["t"] == pytest.approx(t)
    assert lv["rate"] == pytest.approx(min(bt * (1 - t) + ((1 + bt) / 1.20 - 1) * t, bt))
    hot = goal.plan_rate(r, {"factor": 1.0}, {"pool_weeks": 60, "weeks": 52, "short": -0.5})   # live far ahead: never above backtest
    assert hot["rate"] == pytest.approx(bt)
    assert goal.cagr(goal.plan_returns(r, p)) == pytest.approx(0.30, abs=1e-6)     # the paths' long-run return is the plan


def test_view_plans_on_realistic_and_logs_a_plan_change(clean):
    tz = goal.TZ
    goal.save(MODE, 1e6, "2031-12", today=date(2026, 12, 9))
    bt = _bt() | {"use": {"a": 0.2, "b": 0.3}}
    v1 = goal.view(MODE, now=datetime(2026, 12, 9, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a", "b"])
    assert v1["basis"] == "realistic" and v1["plan_name"] == "realistic" and v1["this_month"] > v1["before"]
    assert v1["plan"]["rate"] == pytest.approx(min(goal.cagr(R) * 0.5, 0.30)) and v1["evidence"]["factor"] == 0.5
    assert v1["on_track"]["state"] == "first"
    t = v1["track"]
    assert len(t["mid"]) == len(t["months"]) == len(t["lo"]) == len(t["none"]) and t["months"][0] == "2026-12"
    assert t["months"][-1] == "2032-01" and t["lo"][-1] < t["mid"][-1] < t["hi"][-1] and t["none"][-1] < t["mid"][-1]
    goal.set_plan(MODE, "backtest")
    v2 = goal.view(MODE, now=datetime(2026, 12, 10, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a", "b"])
    assert v2["basis"] == "backtest" and v2["this_month"] == v1["before"]
    assert any("Plan changed to the backtest" in e["note"] for e in v2["events"])
    goal.set_plan(MODE, "realistic")
    v3 = goal.view(MODE, now=datetime(2026, 12, 11, 10, tzinfo=tz), value=41_519.0, bt=bt, members=["a", "b"])
    assert v3["this_month"] == v1["this_month"] and any("Plan changed to realistic" in e["note"] for e in v3["events"])
    exp = goal.get(MODE)["months"]["2026-12"]["expect"]
    assert exp[0] < exp[1] < exp[2]
    v4 = goal.view(MODE, now=datetime(2027, 1, 2, 10, tzinfo=tz), value=exp[0] - 1, bt=bt, members=["a", "b"])
    assert v4["on_track"]["state"] == "behind"
    v5 = goal.view(MODE, now=datetime(2027, 1, 3, 10, tzinfo=tz), value=exp[1], bt=bt, members=["a", "b"])
    assert v5["on_track"]["state"] == "on"
    with pytest.raises(ValueError):
        goal.set_plan(MODE, "hopeful")


def test_plan_api_and_line_text(clean, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    main.app.dependency_overrides[main.user] = lambda: {"id": 1}
    try:
        c = TestClient(main.app)
        assert c.post("/api/goal/plan?mode=paper", json={"plan": "backtest"}).status_code == 400      # no goal yet
        c.post("/api/goal?mode=paper", json={"target": 1000000, "by": "2031-12"})
        assert c.post("/api/goal/plan?mode=paper", json={"plan": "nope"}).status_code == 400
        assert c.post("/api/goal/plan?mode=paper", json={"plan": "backtest"}).status_code == 200
        assert goal.plan_of(MODE) == "backtest"
    finally:
        main.app.dependency_overrides.clear()
    monkeypatch.setattr(goal, "view", lambda mode, bt=None: {"set": True, "target": 1e6, "by": "2031-12", "this_month": 9000.0,
        "basis": "realistic", "plan": {"rate": 0.30, "backtest": 0.66}, "log": [{"now": True}]})
    assert "Realistic plan: 30% a year (backtest 66%)" in goal.month_line(MODE)


def test_pool_backtest_money_use_per_member():
    import pandas as pd
    days = pd.bdate_range("2020-01-01", periods=300)
    R2 = pd.DataFrame({"a": 0.001, "b": 0.0}, index=days)
    X = pd.DataFrame({"a": 1.0, "b": 0.0}, index=days)
    X.iloc[100:200, 1] = 1.0
    det = {}
    pool.simulate(R2, X, X.notna(), {"a": "g1", "b": "g2"}, 0.25, 0.5, 0.02, detail=det)
    u = det["use"]
    assert list(u.columns) == ["a", "b"] and (u["a"].iloc[5:] > 0.2).all() and u["b"].iloc[:99].max() == 0 and u["b"].iloc[150] > 0.2
    assert (u.sum(axis=1) - det["work"]).abs().max() < 1e-9
