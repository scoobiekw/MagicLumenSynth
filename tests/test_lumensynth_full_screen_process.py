"""A Full Screen's window in a process of its own (lumensynth/full_screen_process.py, full_screen_window.py): the memory
the two share, what each side does with it, and a real process that opens a window, closes it and ends."""
import os
import subprocess
import sys
import threading
import time
import uuid

import pytest

if sys.platform != "win32":
    pytest.skip("Full Screen is Windows only", allow_module_level=True)

from lumensynth import full_screen_process as fsp  # noqa: E402
from lumensynth import full_screen_window as fsw  # noqa: E402
from lumensynth import screens  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DELL = screens.Display("Dell", r"\\.\DISPLAY3", 1920, 0, 1920, 1080, 60)


@pytest.fixture
def block():
    b = fsp.Block(f"Local\\lumensynth-test-{uuid.uuid4().hex}")
    yield b
    b.close()


class FakeProcess:
    """A window's process that carries out each order at once, or answers as `does` says."""

    def __init__(self, block, does=None):
        self.block, self.does, self.orders, self.answered, self.ended, self.code = block, does, [], True, False, None
        for at in (fsp.NEW, fsp.BEFORE):
            block.put(at, fsp.ABSENT)

    def check(self):
        if self.code is not None:
            raise fsp.NoProcess("its process ended")
        if self.block.get(fsp.ORDER) != self.block.get(fsp.DONE):
            self.orders.append(self.block.read(fsp.ORDER))
            if self.does:
                self.does(self)
            self.block.put(fsp.DONE, self.block.get(fsp.ORDER))

    heard = fsp.Process.heard

    def end(self):
        self.ended = True


def remote(process, **more):
    more = {"on_key": lambda *k: None, "present": lambda line: None, **more}
    return fsp.Remote(process, DELL, "fs", "fs before", **more)


def test_the_two_sides_share_numbers_and_texts(block):
    other = fsp.Block(block.name)
    block.put(fsp.NEW, 2 ** 40)
    block.write(fsp.ORDER, {"sender": "fs", "scaling": "fill"})
    assert other.get(fsp.NEW) == 2 ** 40 and other.get(fsp.ORDER) == 1
    assert other.read(fsp.ORDER) == {"sender": "fs", "scaling": "fill"}
    with pytest.raises(ValueError):
        block.write(fsp.ORDER, "x" * 5000)
    assert other.get(fsp.ORDER) == 1
    other.close()


def test_a_window_is_ordered_open_changed_only_when_something_changes_and_closed(block):
    process, back = FakeProcess(block), []
    w = remote(process, give_back=back.append)
    for scaling in ("fit", "fit", "fill", "fill"):
        w.scaling = scaling
        w.place(DELL)
        w.draw(vsync=False)
    w.draw(vsync=False)
    assert [(o["display"][0], o["sender"], o["scaling"]) for o in process.orders] == [("Dell", "fs", "fit"), ("Dell", "fs", "fill")]
    w.close()
    assert process.orders[-1] is None and back == [process] and not process.ended


def test_the_window_hears_of_each_frame_as_it_is_shared(block):
    w, hand = remote(FakeProcess(block)), screens.Handover()
    hand.writing("o", "fs")
    hand.wrote("o", "fs", 6)
    w.held = hand.held["o"]
    there = fsw.Holding(block, "fs", "fs before")
    assert there.get("fs") == 6 and "fs before" not in there and there.items() == [("fs", 6)]
    hand.writing("o", "fs before")
    assert "fs before" in there and there.get("fs before") is None
    hand.wrote("o", "fs before", 6)
    hand.writing("o", "fs")
    assert there.get("fs") is None and there.get("fs before") == 6
    hand.held["o"].pop("fs before")
    assert "fs before" not in there


def test_keys_pressed_on_the_window_reach_the_app_each_once(block):
    pressed = []
    w = remote(FakeProcess(block), on_key=lambda *k: pressed.append(k))
    loop = fsw.Loop.__new__(fsw.Loop)
    loop.block, loop.lib = block, type("Lib", (), {"glfw": type("G", (), {"PRESS": 1})})
    for n, action in enumerate((1, 0, 1)):
        loop.key(None, 60 + n, n, action, 3)
    w.draw(vsync=False)
    w.draw(vsync=False)
    assert pressed == [(60, 0, 3), (62, 2, 3)]


def test_what_the_window_says_arrives_in_turn_and_its_counts_as_the_app_reads_them(block):
    lines = []
    w, saying = remote(FakeProcess(block), present=lines.append), fsw.Saying(block)
    for n in range(3):
        saying.say("present", f"line {n}")
    for _ in range(3):
        w.draw(vsync=False)
        saying.flush()
    assert lines == ["line 0", "line 1", "line 2"]
    block.write(fsp.COUNTS, {"frames": 9, "uneven": 1, "up": {2: 8, 3: 1}, "never": 0, "swaps": 19, "late": 0, "stopped": 0.0})
    w.draw(vsync=False)
    assert w.shown.counts()["up"] == {2: 8, 3: 1}


def test_a_window_that_cant_open_says_why_and_a_process_that_ended_is_no_process(block):
    def refuses(process):
        fsw.Saying(block).say("error", "no such display")
    with pytest.raises(RuntimeError, match="no such display") as e:
        remote(FakeProcess(block, refuses))
    assert not isinstance(e.value, fsp.NoProcess)
    process = FakeProcess(block)
    w = remote(process)
    process.code = 1
    with pytest.raises(fsp.NoProcess):
        w.draw(vsync=False)
    w.close()
    assert process.ended


def test_a_build_starts_itself_and_a_checkout_the_module(monkeypatch):
    line, env = fsp.command("name")
    assert line[1:] == ["-m", "lumensynth.full_screen_window", "name", str(os.getpid())] and env[fsp.ALONE]
    assert env["PYTHONPATH"].split(os.pathsep)[0] == ROOT
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    line, env = fsp.command("name")
    assert line == [sys.executable, fsp.FLAG, "name", str(os.getpid())] and "PYINSTALLER_RESET_ENVIRONMENT" not in env
    with open(os.path.join(ROOT, "lumensynth_app.py"), encoding="utf-8") as f:
        assert f'sys.argv[1:2] == ["{fsp.FLAG}"]' in f.read()


def test_without_a_process_the_app_draws_the_window_itself(monkeypatch):
    def none():
        raise fsp.NoProcess("it can't start here")
    lib = screens._Glfw.__new__(screens._Glfw)
    lib.glfw, lib.alone, lib._waiting = type("G", (), {"PRESS": 1}), True, []
    monkeypatch.setattr(fsp, "Process", none)
    monkeypatch.setattr(screens, "_Window", lambda glfw, display, sender, on_key: ("the app's", display, sender))
    monkeypatch.setattr(screens.log, "warning", lambda *a: None)
    assert lib.window(DELL, "fs") == ("the app's", DELL, "fs")


def test_a_waiting_process_that_has_ended_is_left_for_a_new_one(monkeypatch, block):
    lib, gone, new = screens._Glfw.__new__(screens._Glfw), FakeProcess(block), FakeProcess(block)
    gone.code = 1
    lib.glfw, lib.alone, lib._waiting = type("G", (), {"PRESS": 1}), True, [gone]
    monkeypatch.setattr(fsp, "Process", lambda: new)
    w = lib.window(DELL, "fs")
    assert isinstance(w, fsp.Remote) and w.process is new and gone.ended and lib._waiting == []


def test_a_frame_shared_as_the_window_goes_harms_nothing():
    memory = fsp.Block(f"Local\\lumensynth-test-{uuid.uuid4().hex}")
    w, hand = remote(FakeProcess(memory)), screens.Handover()
    hand.writing("o", "fs")
    w.held = hand.held["o"]
    memory.close()                                      # between the frame thread's look at `tell` and its call
    hand.wrote("o", "fs", 2)
    assert hand.held["o"]["fs"] == 2


class Turned:
    """A window of _turn's, which notes whether it was asked to wait for the refresh."""
    def __init__(self, sender, elsewhere):
        self.sender, self.elsewhere, self.display, self.waits = sender, elsewhere, "Dell", []
        self.shown = fsp.Counted() if elsewhere else None

    def place(self, display):
        pass

    def draw(self, vsync):
        self.waits.append(vsync)


@pytest.mark.parametrize("kinds, waits", [((True, False, False), (False, True, False)), ((True, True), (True, False)), ((False, True), (True, False))])
def test_the_first_window_the_app_draws_itself_waits_for_the_refresh(kinds, waits):
    s = screens.Screens(backend=type("Lib", (), {"poll": lambda self: None})())
    s.displays, s._listed, s._ours, s._again = [DELL], time.monotonic() + 60, set(), {}
    windows = {f"o{n}": Turned(f"s{n}", elsewhere) for n, elsewhere in enumerate(kinds)}
    s._wants = {o: screens.Want("Dell", "fit", w.sender) for o, w in windows.items()}
    s._turn(s.backend, windows, set())
    assert [w.waits for w in windows.values()] == [[v] for v in waits]


def test_a_window_the_app_draws_after_one_in_a_process_is_counted():
    s, w = screens.Screens(backend=object()), Turned("s", False)
    s.shown["o"], w.frame = fsp.Counted(), 1
    s._count("o", w, True)
    assert s._counting and s.shown["o"].counts()["swaps"] == 0 and hasattr(s.shown["o"], "swap")


def _displays():
    try:
        lib = screens._Glfw()
    except Exception as e:
        pytest.skip(f"no GLFW: {e}")
    found = screens.named(lib.displays())
    return lib, found or pytest.skip("no display")


def test_a_real_process_opens_a_window_closes_it_opens_another_and_ends():
    lib, found = _displays()
    process, back = fsp.Process(), []
    try:
        for sender in ("nobody 1", "nobody 2"):
            w = fsp.Remote(process, found[0], sender, f"{sender} before", lambda *k: None, lambda line: None, back.append, show=False)
            for _ in range(3):
                w.draw(vsync=True)
            w.close()
        assert back == [process, process] and process.popen.poll() is None
    finally:
        process.end()
        lib.terminate()
    assert process.popen.returncode == 0


def test_the_windows_process_ends_with_the_app_however_it_ends():
    lib, _ = _displays()
    lib.terminate()
    app = subprocess.run([sys.executable, "-c", "import os\nfrom lumensynth import full_screen_process as fsp\n"
                          "p = fsp.Process()\nprint(p.popen.pid, flush=True)\nos._exit(3)"],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    alive, until = fsw.running(int(app.stdout.split()[-1])), time.monotonic() + 15
    while alive() and time.monotonic() < until:
        threading.Event().wait(0.05)
    assert not alive()
