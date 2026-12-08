"""Webull login reminders: LINE at 5, 3, 1 days left and when ended; Home banner data."""
from app import brokers, db, tokenwatch, views

DAY = 86400


class FakeWebull(brokers.PaperBroker):
    lapses = None

    def status(self):
        return {"connected": True, "lapses_at": self.lapses}


def _setup(monkeypatch, ends):
    fb = FakeWebull()
    fb.lapses = ends
    brokers.set_override("live", fb)
    db.set_settings({"mode_live": "1"})
    return fb


def test_reminders_once_per_step_and_reset_on_renew(clean, monkeypatch):
    t0 = 1_800_000_000
    fb = _setup(monkeypatch, t0 + 10 * DAY)
    q = lambda: db.rows("SELECT text, critical FROM line_queue WHERE event='broker' ORDER BY id")
    assert tokenwatch.check(t0) == []                                     # 10 days left: nothing
    assert tokenwatch.check(t0 + 5.5 * DAY) == [("live", 5)]              # 4.5 days left
    assert "ends in 5 days" in q()[-1]["text"]
    assert tokenwatch.check(t0 + 6 * DAY) == []                           # still the same step
    assert tokenwatch.check(t0 + 7.5 * DAY) == [("live", 3)]
    assert tokenwatch.check(t0 + 9.5 * DAY) == [("live", 1)] and q()[-1]["critical"] == 1
    assert tokenwatch.check(t0 + 10.1 * DAY) == [("live", 0)] and "ENDED" in q()[-1]["text"]
    assert tokenwatch.check(t0 + 11 * DAY) == []
    fb.lapses = t0 + 26 * DAY                                             # renewed: steps start again
    assert tokenwatch.check(t0 + 11 * DAY) == []
    assert tokenwatch.check(t0 + 21.5 * DAY) == [("live", 5)]
    brokers.set_override("live", None)


def test_bot_off_past_steps_sends_only_the_nearest(clean, monkeypatch):
    t0 = 1_800_000_000
    _setup(monkeypatch, t0 + 0.5 * DAY)
    assert tokenwatch.check(t0) == [("live", 1)]
    assert db.one("SELECT COUNT(*) n FROM line_queue WHERE event='broker'")["n"] == 1
    brokers.set_override("live", None)


def test_home_gets_the_login_end(clean, monkeypatch):
    import time
    _setup(monkeypatch, time.time() + 2 * DAY)
    x = [l for l in views.dashboard("paper")["logins"] if l["mode"] == "live"][0]
    assert x["status"] == "soon" and 1.9 < x["days_left"] < 2.1 and x["ends_text"]
    brokers.set_override("live", None)


# ---- the real end date from Webull (8 Dec 2026: the shown date only changed at a restart) ----
import types
from pathlib import Path


class _Resp:
    def __init__(self, js, code=200):
        self._js, self.status_code = js, code

    def json(self):
        return self._js


def _webull(tmp_path, monkeypatch, answer, code=200):
    """A WebullBroker with a saved token file and a fake Check Token answer (no network, no SDK login)."""
    b = brokers.WebullBroker.__new__(brokers.WebullBroker)
    b.env, b.tok_dir = "live", Path(tmp_path)
    (b.tok_dir / "token.txt").write_text("TOKEN-ABC\n1797777106000\nNORMAL\n")
    fake_trade = types.SimpleNamespace(account=types.SimpleNamespace(client=object()))
    monkeypatch.setattr(b, "_clients", lambda interactive=False: (fake_trade, None), raising=False)
    import webull.core.http.initializer.token.token_operation as to
    seen = []

    class FakeOp:
        def __init__(self, client):
            pass

        def check_token(self, token):
            seen.append(token)
            return _Resp(answer, code)

        def create_token(self, token):                    # must never be used: it can start a new login
            raise AssertionError("create_token called")
    monkeypatch.setattr(to, "TokenOperation", FakeOp)
    return b, seen


def test_refresh_token_end_updates_only_the_date(tmp_path, monkeypatch):
    b, seen = _webull(tmp_path, monkeypatch, {"token": "TOKEN-ABC", "expires": 1797950000000, "status": "NORMAL"})
    r = b.refresh_token_end()
    assert r == {"status": "NORMAL", "expires": 1797950000, "changed": True} and seen == ["TOKEN-ABC"]
    assert (b.tok_dir / "token.txt").read_text().splitlines() == ["TOKEN-ABC", "1797950000000", "NORMAL"]
    assert b.token_info() == (1797950000, "NORMAL") and not (b.tok_dir / "token.txt.tmp").exists()
    assert b.refresh_token_end()["changed"] is False                     # same date again: file left alone


def test_refresh_token_end_never_overwrites_a_bad_answer(tmp_path, monkeypatch):
    before = "TOKEN-ABC\n1797777106000\nNORMAL\n"
    b, _ = _webull(tmp_path, monkeypatch, {"token": "TOKEN-ABC", "expires": 0, "status": "INVALID"})
    assert b.refresh_token_end() == {"status": "INVALID", "expires": None, "changed": False}
    assert (b.tok_dir / "token.txt").read_text() == before
    b, _ = _webull(tmp_path, monkeypatch, {"token": "OTHER", "expires": 1797950000000, "status": "NORMAL"})
    try:
        b.refresh_token_end()
        assert False, "a different token must be refused"
    except brokers.BrokerError:
        pass
    assert (b.tok_dir / "token.txt").read_text() == before
    b, _ = _webull(tmp_path, monkeypatch, {}, code=500)
    try:
        b.refresh_token_end()
        assert False
    except brokers.BrokerError:
        pass
    assert (b.tok_dir / "token.txt").read_text() == before


class FakeLive(brokers.PaperBroker):
    answer = {"status": "NORMAL", "expires": 1_800_000_000 + 15 * DAY, "changed": True}
    calls = 0

    def status(self):
        return {"connected": True, "token_saved": True, "lapses_at": None}

    def refresh_token_end(self):
        FakeLive.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(self.answer)


def test_refresh_once_a_day_outside_market_hours_and_alert_once(clean, monkeypatch):
    fb = FakeLive()
    FakeLive.calls = 0
    brokers.set_override("live", fb)
    db.set_settings({"mode_live": "1"})
    from datetime import datetime, timezone
    sat = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc).timestamp()          # Saturday: market closed
    assert [m for m, _ in tokenwatch.refresh(sat)] == ["live"] and FakeLive.calls == 1
    assert tokenwatch.refresh(sat + 3600) == [] and FakeLive.calls == 1            # once a day
    mon_open = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc).timestamp()     # Monday 10:00 New York: open
    assert tokenwatch.refresh(mon_open) == [] and FakeLive.calls == 1
    fb.answer = {"status": "INVALID", "expires": None, "changed": False}
    assert tokenwatch.refresh(sat + DAY)[0][1]["status"] == "INVALID"
    alerts = db.rows("SELECT text, critical FROM line_queue WHERE event='broker'")
    assert len(alerts) == 1 and "no longer accepted" in alerts[0]["text"] and alerts[0]["critical"] == 1
    tokenwatch.refresh(sat + 2 * DAY + 1)                                         # still invalid: no second alert
    assert db.one("SELECT COUNT(*) n FROM line_queue WHERE event='broker'")["n"] == 1
    fb.answer = RuntimeError("timeout")
    calls = FakeLive.calls
    tokenwatch.refresh(sat + 3 * DAY + 2)
    assert FakeLive.calls == calls + 1 and tokenwatch.refresh(sat + 3 * DAY + 3) == []       # retried after 2 hours, not now
    brokers.set_override("live", None)
