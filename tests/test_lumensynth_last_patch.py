"""The running patch is kept as last_patch.json (settings.Session): once close() returns, the
patch as it stands is on disk, even when close() meets a timed save that is still writing (#100)."""
import json
import threading

from lumensynth import settings


class FakeHost:
    """Only what Session's saving reads: its listeners and its patch."""

    def __init__(self):
        self.listeners = []
        self.version = 0

    def patch(self):
        return {"format": 1, "wires": [], "instances": [], "version": self.version}

    def change(self):
        self.version += 1
        for listener in list(self.listeners):
            listener()


def slow_first_write(monkeypatch):
    """Make the first write block until released; returns (started, release)."""
    started, release = threading.Event(), threading.Event()
    real_write = settings.patch_file.write
    calls = []

    def write(path, patch):
        calls.append(patch)
        if len(calls) == 1:
            started.set()
            assert release.wait(10), "the test never released the first write"
        real_write(path, patch)

    monkeypatch.setattr(settings.patch_file, "write", write)
    return started, release


def saved(tmp_path):
    return json.loads((tmp_path / settings.LAST_PATCH).read_text(encoding="utf-8"))


def test_close_waits_for_a_timed_save_that_is_still_writing(tmp_path, monkeypatch):
    started, release = slow_first_write(monkeypatch)
    host = FakeHost()
    session = settings.Session(host, str(tmp_path), delay=0.01)
    host.listeners.append(session._changed)
    host.change()
    assert started.wait(10)                    # the timed save is mid-write

    closed = threading.Event()
    closer = threading.Thread(target=lambda: (session.close(), closed.set()), daemon=True)
    closer.start()
    assert not closed.wait(0.2), "close() returned while a save was still writing"
    release.set()
    closer.join(10)
    assert closed.is_set()
    assert saved(tmp_path)["version"] == 1


def test_a_change_made_while_a_save_is_writing_is_written_by_close(tmp_path, monkeypatch):
    started, release = slow_first_write(monkeypatch)
    host = FakeHost()
    session = settings.Session(host, str(tmp_path), delay=60)   # only close() writes the second
    host.listeners.append(session._changed)
    host.change()
    flusher = threading.Thread(target=session.flush, daemon=True)
    flusher.start()                            # a save under way, as its timer would run it
    assert started.wait(10)
    host.change()                              # changed again mid-write

    closer = threading.Thread(target=session.close, daemon=True)
    closer.start()
    release.set()
    closer.join(10)
    flusher.join(10)
    assert saved(tmp_path)["version"] == 2


def test_close_with_nothing_pending_writes_nothing(tmp_path):
    session = settings.Session(FakeHost(), str(tmp_path), delay=0.01)
    session.close()
    assert not (tmp_path / settings.LAST_PATCH).exists()
