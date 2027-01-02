"""Threads started from the frame thread (lumensynth/thread_start.py): nothing waits until they run."""
import threading
import time

import pytest

from lumensynth import media
from lumensynth import receives
from lumensynth import thread_start


@pytest.fixture
def busy(monkeypatch):
    """A busy computer, where a thread takes 50 ms to begin; the threads that waited for one: [(ident, the new one's name)]."""
    thread_start.ready()
    begin, waited = threading.Thread.start, []

    def start(self):
        waited.append((threading.get_ident(), self.name))
        time.sleep(0.05)
        begin(self)
    monkeypatch.setattr(threading.Thread, "start", start)
    return waited


def test_a_thread_is_started_without_waiting_for_it_to_run(busy):
    ran = [threading.Event() for _ in range(3)]
    began = time.perf_counter()
    for n, event in enumerate(ran):
        thread_start.start_soon(threading.Thread(target=event.set, name=f"t{n}", daemon=True))
    assert time.perf_counter() - began < 0.04
    assert all(event.wait(5) for event in ran)
    assert [name for _, name in busy] == ["t0", "t1", "t2"] and threading.get_ident() not in {who for who, _ in busy}


def test_a_thread_that_cant_start_doesnt_keep_the_next_from_starting(monkeypatch):
    said, ran = [], threading.Event()
    monkeypatch.setattr(thread_start.log, "error", lambda text, *args: said.append(text % args))
    once = threading.Thread(target=lambda: None, name="twice", daemon=True)
    once.start()
    thread_start.start_soon(once)                   # a RuntimeError, as when the system has no more
    thread_start.start_soon(threading.Thread(target=ran.set, daemon=True))
    assert ran.wait(5) and "'twice' didn't start" in said[0]


def test_a_clip_opens_plays_and_stops_without_a_wait_for_its_threads(busy, tmp_path):
    (tmp_path / "not a clip.mp4").write_bytes(b"x")
    began = time.perf_counter()
    player = media.Player(media.open_media(str(tmp_path / "not a clip.mp4")))
    player.stop()                                   # before its thread has begun
    assert time.perf_counter() - began < 0.04
    player.stop(wait=5)
    assert player.ended.is_set() and threading.get_ident() not in {who for who, _ in busy}


def test_a_source_that_went_away_is_let_go_without_a_wait_for_the_thread(busy):
    closed = threading.Event()

    class Gone:
        lost, closes_slowly = "unplugged", True

        def close(self):
            closed.set()

        def release(self):
            return True
    r = receives.Receives(open_receiver=lambda *a: Gone(), list_sources=lambda *a: [])
    key = ("camera", "HDMI", ())
    r.receivers[key] = Gone()
    r._lose(key)
    assert closed.wait(5) and threading.get_ident() not in {who for who, _ in busy}
    r.release()
