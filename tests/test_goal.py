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
