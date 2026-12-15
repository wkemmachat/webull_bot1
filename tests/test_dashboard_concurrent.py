"""15 Dec 2026: two Dashboard loads at once (phone + computer) must not break each other (was Error 500 on Live)."""
import threading
import time

from app import views


def test_card_timing_is_per_request(monkeypatch):
    started, release = threading.Event(), threading.Event()
    errors, done = [], []

    def slow():                                          # request A sits inside a card piece ...
        started.set()
        release.wait(5)
        return 1

    def a():
        try:
            views._CARD_TL.ms = ms = {}
            views._ct("x", slow)
            done.append(ms["x"] > 0)
        except Exception as e:
            errors.append(e)
        finally:
            views._CARD_TL.ms = None

    t = threading.Thread(target=a)
    t.start()
    started.wait(5)
    views._CARD_TL.ms = {}                               # ... while request B starts and finishes on another thread
    views._ct("y", lambda: 2)
    views._CARD_TL.ms = None
    release.set()
    t.join(5)
    assert not errors and done == [True]
    assert views._ct("z", lambda: 3) == 3               # outside a Dashboard load: no timing, no error
