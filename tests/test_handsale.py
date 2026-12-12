"""Sold by hand (12 Dec 2026): a sale made in the Webull app is found in Webull's history (or typed) and booked."""
import json
import time

import pytest

from app import brokers, db, execution, handsale, ledger
from app import strategies as S

MODE = "live"
T0 = int(time.time()) - 3600


def _hold(sid, sym, qty, px, cash=100.0):
    ledger.ensure(MODE, sid)
    db.run("UPDATE ledger SET cash=?, cap_in=? WHERE mode=? AND strategy=?", (cash, qty * px + cash, MODE, sid))
    db.run("INSERT OR REPLACE INTO holdings(mode,strategy,symbol,qty,cost) VALUES(?,?,?,?,?)", (MODE, sid, sym, qty, qty * px))


def _target(sid, tgt):
    db.run("INSERT INTO strategy_state(strategy,computed_at,ok,target,state,label) VALUES(?,?,1,?,'x','x') "
           "ON CONFLICT(strategy) DO UPDATE SET target=excluded.target", (sid, int(time.time()), json.dumps(tgt)))


class FakeBroker:
    def __init__(self, rows):
        self.rows, self.calls = rows, 0

    def order_history(self, days=7):
        self.calls += 1
        return self.rows


@pytest.fixture
def setup(clean, monkeypatch):
    handsale._CACHE.clear()
    acct = {"positions": {"USD": {"qty": 30.0}, "TSXU": {"qty": 40.0}}, "cash": 50_000.0}
    monkeypatch.setattr(handsale, "_account", lambda mode, max_age=20: (acct, None))
    fb = FakeBroker([
        {"cid": "app-123", "order_id": "W1", "symbol": "USD", "side": "SELL", "status": "FILLED", "qty": 80.0, "avg": 41.2, "fee": 0.6, "t": T0},
        {"cid": "tsbl9x1r0ab", "order_id": "W2", "symbol": "USD", "side": "SELL", "status": "FILLED", "qty": 10.0, "avg": 40.0, "fee": 0.1, "t": T0},
        {"cid": "app-124", "order_id": "W3", "symbol": "USD", "side": "BUY", "status": "FILLED", "qty": 5.0, "avg": 40.0, "fee": 0.1, "t": T0},
    ])
    monkeypatch.setattr(handsale.brokers, "get", lambda mode: fb)
    _hold("usd_trend_split", "USD", 60.0, 40.0)
    _hold("usd_s1s", "USD", 50.0, 40.0)                   # bot 110, Webull 30: 80 missing
    _hold("tsxu_2plus", "TSXU", 105.0, 36.0)              # bot 105, Webull 40: 65 missing
    _target("usd_trend_split", {})
    _target("usd_s1s", {"USD": 0.99})
    return {"acct": acct, "broker": fb}


def test_view_finds_the_hand_sale_and_splits_in_proportion(setup):
    v = handsale.view(MODE)
    rows = {r["symbol"]: r for r in v["rows"]}
    usd = rows["USD"]
    assert usd["missing"] == pytest.approx(80.0) and usd["bot"] == pytest.approx(110.0)
    assert [c["cid"] for c in usd["found"]] == ["app-123"]            # the bot's own sale and the buy are left out
    assert usd["best"]["avg"] == 41.2
    sp = {o["id"]: o["split"] for o in usd["owners"]}
    assert sp["usd_trend_split"] + sp["usd_s1s"] == pytest.approx(80.0) and sp["usd_trend_split"] == pytest.approx(80 * 60 / 110, abs=1e-3)
    assert {o["id"]: o["signal_in"] for o in usd["owners"]} == {"usd_trend_split": False, "usd_s1s": True}
    assert rows["TSXU"]["found"] == [] and rows["TSXU"]["missing"] == pytest.approx(65.0)
    assert handsale.split([{"qty": 60.0}, {"qty": 50.0}], 110.0) == [60.0, 50.0]     # the whole position: all of each
    handsale.view(MODE)
    assert setup["broker"].calls == 1                                 # Webull's history is read once per 2 minutes


def test_book_found_sale_moves_shares_to_cash_cancels_plans_and_pauses(setup):
    plan = db.run("INSERT INTO plans(mode,strategy,reason,status,created_at,target) VALUES(?,?,?,?,?,?)",
                  (MODE, "usd_s1s", "signal", "active", T0, "{}"))
    pid = db.one("SELECT MAX(id) id FROM plans")["id"]
    db.run("INSERT INTO orders(plan_id,mode,strategy,step,symbol,side,plan_qty,status,scheduled_at) VALUES(?,?,?,?,?,?,?,?,?)",
           (pid, MODE, "usd_s1s", 0, "USD", "SELL", 50, "scheduled", T0))
    before = {s: ledger.get(MODE, s)["cash"] for s in ("usd_trend_split", "usd_s1s")}
    r = handsale.book(MODE, "USD", [{"id": "usd_trend_split", "qty": 60}, {"id": "usd_s1s", "qty": 20}], 41.2, 0.6, T0,
                      {"cid": "app-123", "order_id": "W1"}, pause=["usd_s1s"])
    assert r["ok"] and r["paused"] == ["usd_s1s"]
    a, b = ledger.get(MODE, "usd_trend_split"), ledger.get(MODE, "usd_s1s")
    assert a["holdings"].get("USD", 0) == 0 and b["holdings"]["USD"] == pytest.approx(30.0)
    assert a["cash"] == pytest.approx(before["usd_trend_split"] + 60 * 41.2 - 0.45)
    assert b["cash"] == pytest.approx(before["usd_s1s"] + 20 * 41.2 - 0.15)
    assert db.one("SELECT status FROM plans WHERE id=?", (pid,))["status"] == "cancelled"
    assert db.one("SELECT status FROM orders WHERE plan_id=?", (pid,))["status"] == "cancelled"
    rows = db.rows("SELECT o.*, p.reason, p.status ps FROM orders o JOIN plans p ON p.id=o.plan_id WHERE p.reason='by hand' ORDER BY o.id")
    assert [(x["strategy"], x["filled_qty"], x["client_order_id"], x["broker_order_id"], x["ps"]) for x in rows] == \
        [("usd_trend_split", 60.0, "app-123", "W1", "done"), ("usd_s1s", 20.0, "app-123~1", "W1", "done")]
    assert S.row("usd_s1s")["control"] == "paused" and S.row("usd_trend_split")["control"] == "active"
    fills = execution.fills_view(MODE)["rows"]
    assert any(f["reason"] == "by hand" and f["symbol"] == "USD" for f in fills)
    with pytest.raises(ValueError, match="already booked"):
        handsale.book(MODE, "USD", [{"id": "usd_s1s", "qty": 1}], 41.2, 0, T0, {"cid": "app-123"})
    setup["acct"]["positions"]["USD"]["qty"] = 30.0                    # books now 30 = Webull 30
    assert "USD" not in {x["symbol"] for x in handsale.view(MODE)["rows"]}


def test_book_typed_sale_and_the_checks(setup):
    with pytest.raises(ValueError, match="more than the 65"):
        handsale.book(MODE, "TSXU", [{"id": "tsxu_2plus", "qty": 70}], 36.85)
    with pytest.raises(ValueError, match="average price"):
        handsale.book(MODE, "TSXU", [{"id": "tsxu_2plus", "qty": 65}], 0)
    with pytest.raises(ValueError, match="holds no TSXU"):
        handsale.book(MODE, "TSXU", [{"id": "usd_s1s", "qty": 5}], 36.85)
    with pytest.raises(ValueError, match="holds only 50"):
        handsale.book(MODE, "USD", [{"id": "usd_s1s", "qty": 55}], 41.0)
    with pytest.raises(ValueError, match="future"):
        handsale.book(MODE, "TSXU", [{"id": "tsxu_2plus", "qty": 65}], 36.85, 0, int(time.time()) + 86400)
    db.run("INSERT INTO orders(plan_id,mode,strategy,step,symbol,side,plan_qty,status,scheduled_at) VALUES(0,?,?,0,'TSXU','SELL',10,'submitted',?)",
           (MODE, "tsxu_2plus", T0))
    with pytest.raises(ValueError, match="working at Webull"):
        handsale.book(MODE, "TSXU", [{"id": "tsxu_2plus", "qty": 65}], 36.85)
    db.run("UPDATE orders SET status='filled' WHERE symbol='TSXU' AND status='submitted'")
    r = handsale.book(MODE, "TSXU", [{"id": "tsxu_2plus", "qty": 65}], 36.85, 0.40, time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 86400)))
    assert r["ok"] and ledger.get(MODE, "tsxu_2plus")["holdings"]["TSXU"] == pytest.approx(40.0)
    o = db.one("SELECT * FROM orders WHERE broker_order_id='by hand'")
    assert o["client_order_id"].startswith("handl") and o["fee"] == pytest.approx(0.40) and o["avg_price"] == 36.85
    ev = db.one("SELECT * FROM events WHERE title LIKE '%sale made by hand booked%'")
    assert ev and "typed in" in ev["message"]


def test_parse_history_reads_groups_and_flat_items():
    js = {"data": [{"client_order_id": "abc", "combo_type": "NORMAL", "orders": [
        {"symbol": "usd", "side": "SELL", "status": "FILLED", "filled_quantity": "12.5", "filled_price": "41.20",
         "commission": {"actual_commission": "0.50"}, "fees": [{"actual_value": "0.02"}], "filled_time_at": 1797000000000,
         "order_id": 991}]},
        {"client_order_id": "def", "symbol": "ROM", "side": "BUY", "status": "CANCELED", "filled_quantity": "0",
         "place_time": "2026-12-15T14:31:00Z"}]}
    rows = brokers.parse_history(js)
    assert rows[0] == {"cid": "abc", "order_id": "991", "symbol": "USD", "side": "SELL", "status": "FILLED", "qty": 12.5,
                       "avg": 41.2, "fee": 0.52, "t": 1797000000}
    from datetime import datetime, timezone
    assert rows[1]["status"] == "CANCELLED" and rows[1]["cid"] == "def"
    assert rows[1]["t"] == int(datetime(2026, 12, 15, 14, 31, tzinfo=timezone.utc).timestamp())


def test_api(setup):
    from fastapi.testclient import TestClient
    from app import main
    main.app.dependency_overrides[main.user] = lambda: {"id": 1}
    try:
        c = TestClient(main.app)
        v = c.get("/api/positions/hand?mode=live").json()
        assert {r["symbol"] for r in v["rows"]} == {"USD", "TSXU"}
        bad = c.post("/api/positions/hand?mode=live", json={"symbol": "TSXU", "splits": [{"id": "tsxu_2plus", "qty": 99}], "price": 36})
        assert bad.status_code == 400
        ok = c.post("/api/positions/hand?mode=live", json={"symbol": "TSXU", "splits": [{"id": "tsxu_2plus", "qty": 65}],
                                                            "price": 36.85, "fee": 0.4})
        assert ok.status_code == 200 and ok.json()["booked"][0]["qty"] == 65
    finally:
        main.app.dependency_overrides.clear()
