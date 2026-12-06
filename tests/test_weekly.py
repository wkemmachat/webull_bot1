"""Weekly report: real vs backtest per strategy, fees and fills vs the day's open."""
from datetime import date, datetime, timezone

import pytest

from app import brokers, db, execution as X, ledger, weekly
from app import strategies as S
from conftest import NOW
from test_api import client, sign_in  # noqa: F401  (fixture)
from test_execution import run_until_done


def test_week_window():
    wed = datetime(2026, 10, 21, 15, 0, tzinfo=timezone.utc)
    assert weekly.week_window(wed) == (date(2026, 10, 19), date(2026, 10, 21))
    sat = datetime(2026, 10, 24, 3, 0, tzinfo=timezone.utc)                  # Saturday morning Bangkok
    assert weekly.week_window(sat) == (date(2026, 10, 19), date(2026, 10, 23))


def test_span_uses_the_value_before_the_week():
    days = [date(2026, 10, 16), date(2026, 10, 19), date(2026, 10, 20)]
    assert weekly._span(days, [100, 102, 105], date(2026, 10, 19), date(2026, 10, 23)) == (100, 105)
    assert weekly._span(days[1:], [102, 105], date(2026, 10, 19), date(2026, 10, 23)) == (102, 105)


def test_cost_vs_open_sign():
    fl = [{"value": 1000.0, "fee": 1.07, "cost": 5.0, "open": 100.0, "qty": 10},
          {"value": 990.0, "fee": 1.06, "cost": -1.0, "open": 100.0, "qty": 10}]
    c = weekly.cost_summary(fl)
    assert c["fills"] == 2 and c["cost"] == 4.0 and c["cost_pct"] == pytest.approx(4.0 / 2000) and c["fees"] == 2.13


def test_cost_vs_our_price_and_verdict():
    f = lambda arr, ref=50.0, q=10: {"value": ref * q, "fee": 0.5, "cost": None, "open": None, "qty": q, "ref": ref, "arr": arr,
                                     "symbol": "INDL"}
    c = weekly.cost_summary([f(1.0), f(-0.5), {"value": 500.0, "fee": 0.5, "cost": None, "open": None, "qty": 10}])
    assert c["arr_fills"] == 2 and c["arr"] == 0.5 and c["arr_pct"] == pytest.approx(0.5 / 1000)
    assert weekly.verdict(c) is None                                          # fewer than 20 fills: no verdict yet
    many = lambda arr: {**weekly.cost_summary([f(arr)] * 20)}
    assert weekly.verdict(many(0.2)) == "cheap"                               # 0.04% a fill
    assert weekly.verdict(many(1.0)) == "watch"                               # 0.20%
    assert weekly.verdict(many(2.0)) == "costly"                              # 0.40%
    e = weekly.by_etf([f(2.0)] * 20 + [{**f(0.0), "symbol": "USD", "value": 9999.0}])
    assert [x["symbol"] for x in e] == ["INDL", "USD"] and e[0]["verdict"] == "costly" and e[1]["verdict"] is None


def test_ref_price_is_saved_at_send_and_retries_keep_the_first(clean, clock):
    s = S.get("qld_regime")
    pid = X.reconcile("paper", s, s.evaluate(NOW), NOW, brokers.get("paper"), db.get_settings())
    run_until_done(clock, pid)
    db.run("UPDATE orders SET ref_time=COALESCE(submitted_at, updated_at)")    # test quotes carry the test clock's time
    rows = db.rows("SELECT * FROM orders WHERE plan_id=? AND applied_qty>0", (pid,))
    assert rows and all(r["ref_price"] and r["ref_price"] > 0 and r["ref_time"] for r in rows)
    r0 = rows[0]
    fl = weekly.fills("paper", 0)
    f0 = next(f for f in fl if f["id"] == r0["id"])
    assert f0["ref"] == pytest.approx(r0["ref_price"])
    want = (f0["avg"] - f0["ref"]) * f0["qty"] if f0["side"] == "BUY" else (f0["ref"] - f0["avg"]) * f0["qty"]
    assert f0["arr"] == pytest.approx(want)
    db.run("UPDATE orders SET ref_price=? WHERE id=?", (f0["ref"] * 0.99, r0["id"]))          # the first try's price
    db.run("INSERT INTO orders(plan_id, mode, strategy, lot, symbol, side, retry, ref_price, ref_time, submitted_at, applied_qty) "
           "VALUES(?,?,?,?,?,?,?,?,?,?,0)", (r0["plan_id"], "paper", r0["strategy"], r0["lot"], r0["symbol"], r0["side"], 1,
                                               f0["ref"] * 1.05, r0["ref_time"], r0["submitted_at"]))
    assert weekly._arrivals("paper", 0)[(r0["plan_id"], r0["lot"], r0["symbol"], r0["side"])] == pytest.approx(f0["ref"] * 0.99)
    db.run("UPDATE orders SET ref_time=? WHERE id=?", ((r0["submitted_at"] or r0["updated_at"]) - 4000, r0["id"]))
    assert weekly._arrivals("paper", 0)[(r0["plan_id"], r0["lot"], r0["symbol"], r0["side"])] is None   # too old a price


def test_ref_price_mid_when_bid_and_ask():
    now = NOW
    assert X.ref_price({"price": 10.0, "bid": 9.9, "ask": 10.1, "time": 5}, now) == (10.0, 5)
    assert X.ref_price({"price": 10.2, "bid": None, "ask": None}, now)[0] == 10.2
    assert X.ref_price({"price": 0}, now) == (None, None)


def test_build_and_send(clean, clock):
    s = S.get("qld_regime")
    pid = X.reconcile("paper", s, s.evaluate(NOW), NOW, brokers.get("paper"), db.get_settings())
    run_until_done(clock, pid)
    db.run("UPDATE orders SET submitted_at=?", (int(NOW.timestamp()) - 86400,))   # wall-clock times → a test day with a daily bar
    db.run("UPDATE orders SET ref_time=submitted_at")
    X.record_equity("paper", clock.dt, force=True)
    r = weekly.send("paper", clock.dt, line=True)
    names = {x["id"] for x in r["strategies"]}
    assert "qld_regime" in names
    q = next(x for x in r["strategies"] if x["id"] == "qld_regime")
    assert q["backtest"] is not None
    assert r["fills"] and all(f["open"] for f in r["fills"])
    assert r["week_costs"]["fills"] == len(r["fills"]) and r["week_costs"]["fees"] > 0
    assert "Weekly report · Paper" in r["text"] and "QLD regime" in r["text"]
    assert r["week_costs"]["arr_fills"] == len(r["fills"]) and "cost vs our price" in r["text"] and r["etf"]
    assert weekly.stored("paper")[0]["week"] == r["week"]
    assert db.one("SELECT COUNT(*) n FROM line_queue WHERE event='weekly'")["n"] == 1
    weekly.send("paper", clock.dt, line=False)
    assert len(weekly.stored("paper")) == 1                               # same week replaces


def test_api(client):
    sign_in(client)
    w = client.get("/api/weekly?mode=paper").json()
    assert "reports" in w and "costs" in w and "etf" in w and w["verdict_min"] == 20
    r = client.post("/api/weekly/send", json={"mode": "paper", "line": False})
    assert r.status_code == 200 and "Weekly report" in r.json()["text"]


def test_closed_trades_lines():
    assert weekly._closed_lines(None) == []
    assert weekly._closed_lines([]) == ["", "Closed trades this week: none"]
    bib = {"name": "BIB · Blend v", "pnl": 63.07, "pct": 0.0157, "held_days": 1, "closed": True}
    assert weekly._closed_lines([bib]) == ["", "Closed trades this week: 1 · 1 win · +$63.07 after fees",
                                           "• BIB · Blend v +$63.07 (+1.6%) · held 1 day"]
    usd = {"name": "USD · Trend split", "pnl": -104.27, "pct": -0.025, "held_days": 6, "closed": False}
    out = weekly._closed_lines([bib, usd])
    assert out[1] == "Closed trades this week: 2 (1 part sold) · 1 win · 1 loss · −$41.20 after fees"
    assert out[2] == "• Best: BIB · Blend v +$63.07 (+1.6%) · held 1 day"
    assert out[3] == "• Worst: USD · Trend split −$104.27 (−2.5%) · held 6 days · part sold"


def test_week_line_says_how_many_fills_have_our_price():
    c = lambda n, arr: {"fills": 30, "traded": 16096.0, "fees": 17.33, "fee_pct": 0.00108, "cost": -10.85, "cost_pct": -0.0007,
                        "unknown": 0, "arr_fills": n, "arr": arr, "arr_pct": 0.0112 if n else None}
    r = {"mode": "live", "from": "2026-11-30", "to": "2026-12-04", "value": 16743.0, "ret": 0.012, "usd": 483.0,
         "strategies": [], "week_costs": c(4, 36.54), "since_costs": c(4, 36.54), "etf": [], "since_from": "2026-10-27",
         "worst": None, "closed": []}
    t = weekly.text(r)
    assert "cost vs our price −$36.54 (-1.12%, 4 of 30 fills, too few to judge)" in t
    r["week_costs"] = c(25, 10.0)
    week = next(x for x in weekly.text(r).splitlines() if x.startswith("Trading this week"))
    assert "25 of 30 fills)" in week and "too few" not in week


def test_weekly_job_marks_a_mode_done_only_after_its_report_is_stored(clean, clock, monkeypatch):
    """The 23-27 Nov 2026 report was lost: the week was marked done before the report was built."""
    monkeypatch.setattr(weekly, "modes_to_report", lambda settings=None: ["paper"])
    monkeypatch.setattr(weekly.ledger, "value", lambda m, sid, prices=None: {"value": 100.0})
    calls = []

    def boom(m, now=None, line=True):
        calls.append(m)
        raise RuntimeError("Yahoo down")
    monkeypatch.setattr(weekly, "send", boom)
    assert weekly.job(NOW, "2026-48") is False and db.get_state("job:weekly:paper") is None
    monkeypatch.setattr(weekly, "send", lambda m, now=None, line=True: calls.append(m) or {})
    assert weekly.job(NOW, "2026-48") is True and db.get_state("job:weekly:paper") == "2026-48"
    assert weekly.job(NOW, "2026-48") is True and calls == ["paper", "paper"]        # not sent twice
