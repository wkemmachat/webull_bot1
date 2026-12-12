"""Blow-out guard (12 Dec 2026): a lot that meets a quote gap above the setting waits a minute (at most 5 times); a lot priced
from a last trade (no bid and ask) is left out of Trading cost by ETF."""
from datetime import datetime, timezone

from app import db, execution as X, weekly

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)            # 10:00 New York
BLOWN = {"price": 23.12, "bid": 22.41, "ask": 23.87}               # LTL, 2 Dec 10:00:00
NORMAL = {"price": 23.12, "bid": 23.10, "ask": 23.15}              # three seconds later


def _order():
    db.run("INSERT INTO orders(plan_id,mode,strategy,step,lot,lots,symbol,side,qty,limit_price,status,retry,scheduled_at,updated_at) "
           "VALUES(997,'live','ltl_s2',1,3,10,'LTL','BUY',0,0,'sending',0,?,0)", (int(NOW.timestamp()),))
    return db.one("SELECT * FROM orders WHERE plan_id=997 ORDER BY id DESC LIMIT 1")


def test_quote_gap():
    g, b, a = X.quote_gap(BLOWN)
    assert abs(g - (23.87 - 22.41) / ((23.87 + 22.41) / 2)) < 1e-12 and (b, a) == (22.41, 23.87)
    assert X.quote_gap({"price": 23.1, "bid": None, "ask": None}) == (None, None, None)
    assert X.quote_gap({"price": 23.1, "bid": 23.2, "ask": 23.1})[0] is None          # crossed: not a real quote


def test_a_blown_out_quote_waits_a_minute_then_goes(clean):
    o = _order()
    cfg = {"gap_wait": 0.03}
    assert X.gap_wait("live", o, BLOWN, cfg, NOW)
    r = db.one("SELECT scheduled_at FROM orders WHERE id=?", (o["id"],))
    assert r["scheduled_at"] == int(NOW.timestamp()) + 60
    assert db.get_state(f"gapwait:{o['id']}") == 1
    assert not X.gap_wait("live", o, NORMAL, cfg, NOW)                                  # normal again: sent
    assert db.get_state(f"gapwait:{o['id']}") is None
    ev = db.rows("SELECT title FROM events WHERE mode='live' ORDER BY id")
    assert any("waited 1 min: quote gap 6.3%" in e["title"] for e in ev) and any("sent: quote gap 0.2%" in e["title"] for e in ev)


def test_it_gives_up_after_five_waits_and_off_means_off(clean):
    o = _order()
    cfg = {"gap_wait": 0.03}
    for _ in range(X.GAP_WAIT_MAX):
        assert X.gap_wait("live", o, BLOWN, cfg, NOW)
    assert not X.gap_wait("live", o, BLOWN, cfg, NOW)                                   # after 5 minutes: goes out as usual
    assert not X.gap_wait("live", _order(), BLOWN, {"gap_wait": 0.0}, NOW)              # 0 = off
    assert not X.gap_wait("live", _order(), {"price": 23.1}, cfg, NOW)                  # no bid and ask: nothing to judge


def test_normal_bell_gaps_do_not_wait(clean):
    for bid, ask in ((22.81, 23.01), (60.93, 61.58), (45.00, 45.74)):                   # LTL, BIB, MAGX at the bell (0.9–1.6%)
        assert not X.gap_wait("live", _order(), {"price": ask, "bid": bid, "ask": ask}, {"gap_wait": 0.03}, NOW)


def test_last_trade_prices_are_left_out_of_the_cost(clean):
    t = int(NOW.timestamp())
    for lot, kind, age in ((1, "mid", 600), (2, "last", 600), (3, None, 600), (4, "last", 30)):
        db.run("INSERT INTO orders(plan_id,mode,strategy,step,lot,lots,symbol,side,qty,limit_price,status,retry,scheduled_at,updated_at,"
               "submitted_at,ref_price,ref_time,ref_kind) VALUES(996,'live','bib_blend_v',1,?,4,'BIB','BUY',10,61.6,'filled',0,0,?,?,61.0,?,?)",
               (lot, t, t, t - age, kind))
    arr = weekly._arrivals("live", t - 60)
    assert arr[(996, 1, "BIB", "BUY")] == 61.0                  # the middle of a bid and ask, 10 minutes old: counts
    assert arr[(996, 2, "BIB", "BUY")] is None                  # a last trade 10 minutes old: left out
    assert arr[(996, 3, "BIB", "BUY")] == 61.0                  # before 13 Dec (no kind recorded): as before
    assert arr[(996, 4, "BIB", "BUY")] == 61.0                  # a last trade 30 seconds old: counts
