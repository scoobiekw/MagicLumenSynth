"""The present log (present_log.py): how many refreshes of its display each frame of a Full Screen
stays up, counted from the frame number each swap showed, and the line it writes."""
import logging
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lumensynth import present_log  # noqa: E402
from lumensynth import screens  # noqa: E402
from lumensynth.present_log import Shown  # noqa: E402
from lumensynth.screens import Screens  # noqa: E402

REFRESH = 1 / 60


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def shown(every=1000.0):
    clock, said = Clock(), []
    return Shown("projector", every=every, clock=clock, say=said.append), clock, said


def swaps(s, clock, frames, gap=REFRESH, **how):
    """One swap a refresh, each showing the frame number given."""
    for frame in frames:
        clock.now += gap
        s.swap(frame, **how)


def test_frames_each_up_two_refreshes_are_even():
    s, clock, _ = shown()
    swaps(s, clock, [n // 2 for n in range(2, 62)])         # 1 1 2 2 ... 30 30
    n = s.counts()
    assert n["up"] == {2: 28} and n["uneven"] == 0 and n["never"] == 0     # the first and the last aren't whole
    assert n["swaps"] == 59 and n["late"] == 0


def test_a_frame_ready_just_after_a_refresh_is_up_once_and_the_one_before_three_times():
    s, clock, _ = shown()
    swaps(s, clock, [1, 1, 2, 2, 3, 3, 3, 4, 5, 5, 6, 6, 7])
    n = s.counts()
    assert n["up"] == {1: 1, 2: 3, 3: 1} and n["frames"] == 5 and n["uneven"] == 2


def test_the_frame_up_when_the_count_begins_is_left_out():
    s, clock, _ = shown()
    swaps(s, clock, [7, 8, 8, 9])           # how long 7 had been up isn't known
    assert s.counts()["up"] == {2: 1}


def test_a_frame_number_passed_over_was_never_shown():
    s, clock, _ = shown()
    swaps(s, clock, [1, 1, 2, 2, 5, 5, 6])
    n = s.counts()
    assert n["never"] == 2 and n["up"] == {2: 2}


def test_a_sender_that_begins_again_counts_no_frames_as_never_shown():
    s, clock, _ = shown()
    swaps(s, clock, [900, 900, 901, 901, 1, 1, 2])
    n = s.counts()
    assert n["never"] == 0 and n["up"] == {2: 2}


def test_with_no_picture_nothing_is_counted_and_the_frame_it_comes_back_on_is_left_out():
    s, clock, _ = shown()
    swaps(s, clock, [None, None, 4, 4, 5, 5, None, None, 9, 10, 10, 11])
    assert s.counts()["up"] == {2: 1}       # 10's: 4 and 9 came after no picture, and 5 went to none


def test_a_swap_that_misses_a_refresh_is_late():
    s, clock, _ = shown()
    swaps(s, clock, [1, 1, 2, 2, 3])
    clock.now += 2 * REFRESH                # the window's thread missed one
    s.swap(3)
    swaps(s, clock, [4, 4, 5, 5, 6])
    n = s.counts()
    assert n["late"] == 1 and n["stopped"] == 0


def test_a_gap_of_seconds_is_time_stopped_and_what_was_up_then_is_no_frames_count():
    s, clock, _ = shown()
    swaps(s, clock, [1, 1, 2, 2, 3])
    clock.now += 3.0                        # its window was closed and opened again
    s.swap(3)
    swaps(s, clock, [4, 4, 5])
    n = s.counts()
    assert n["stopped"] >= 3.0 and n["late"] == 0
    assert n["up"] == {2: 2}                # 2 and 4, not a 3 that was "up" for three seconds


def test_a_line_every_so_often_says_the_count_and_starts_it_again():
    s, clock, said = shown(every=1.0)
    swaps(s, clock, [n // 2 for n in range(2, 130)], on="Dell (HDMI)")      # over two seconds
    assert len(said) == 2
    assert said[0].startswith("projector on Dell (HDMI): 29 frames in 1.0 s, usually up 2 refreshes; 0 uneven (0.0%); 0 never shown; ")
    assert "swaps 16.7 ms apart, 0 late, the longest 16.7 ms" in said[0]
    assert s.counts()["up"] == {2: 62}      # the lines' counts and what has come since (not the first, nor the one still up)


def test_the_line_names_the_uneven_frames_by_how_long_they_were_up(monkeypatch):
    monkeypatch.setattr(present_log, "MOST", 5)
    up = {1: 12, 2: 276, 3: 11, 5: 1}
    text = present_log.line("projector on Dell", 10.0, up, 3, [REFRESH] * 599)
    assert text == ("projector on Dell: 300 frames in 10.0 s, usually up 2 refreshes; 24 uneven (8.0%): "
                    "12 up 1, 11 up 3, 1 up 5+; 3 never shown; 600 swaps 16.7 ms apart, 0 late, the longest 16.7 ms")


def test_a_frame_up_for_many_refreshes_is_counted_with_the_most():
    s, clock, _ = shown()
    swaps(s, clock, [1, 2] + [2] * (present_log.MOST + 20) + [3])
    assert s.counts()["up"] == {present_log.MOST: 1}


def test_a_second_full_screens_line_says_whose_refreshes_it_counts():
    text = present_log.line("fs2", 10.0, {1: 5}, 0, [REFRESH] * 5, waits=False)
    assert text.endswith("; paced by another Full Screen's display") and "usually up 1 refresh;" in text


def test_a_full_screen_with_no_picture_says_so_once_and_one_never_shown_says_nothing():
    s, clock, said = shown(every=0.5)
    swaps(s, clock, [None] * 90)
    assert said == []                       # nothing was ever shown: nothing to say
    swaps(s, clock, [n // 2 for n in range(2, 62)])
    swaps(s, clock, [None] * 90)
    frames = [int(t.split(": ")[1].split(" frames in")[0]) for t in said]
    assert len(frames) >= 2 and all(frames[:-1]) and frames[-1] == 0    # its lines, then once that there is none
    swaps(s, clock, [None] * 90)
    assert len(said) == len(frames)


def test_closing_writes_what_the_last_line_has_not():
    s, clock, said = shown()
    swaps(s, clock, [1, 1, 2, 2, 3])
    s.close()
    assert len(said) == 1 and "1 frames in" in said[0]
    t, clock, said = shown()
    t.close()
    assert said == []


def test_setup_sends_the_lines_to_their_own_file_and_not_to_the_apps_log(tmp_path, caplog):
    try:
        path = present_log.setup(str(tmp_path))
        assert path == os.path.join(str(tmp_path), "logs", "present.log")
        with caplog.at_level(logging.INFO):
            present_log.log.info("projector: 300 frames")
        assert caplog.records == []         # kept out of the root logger's handlers
        for h in present_log.log.handlers:
            h.flush()
        with open(path, encoding="utf-8") as f:
            assert f.read().rstrip().endswith("projector: 300 frames")
        assert present_log.setup(str(tmp_path)) == path and len(present_log.log.handlers) == 1     # again: one file still
    finally:
        _unset()


def test_setup_where_the_file_cannot_be_made_leaves_the_lines_in_the_apps_log(tmp_path, caplog):
    blocked = tmp_path / "settings"
    blocked.write_text("a file where the folder should be")
    try:
        with caplog.at_level(logging.INFO):
            assert present_log.setup(str(blocked)) is None
            present_log.log.info("projector: 300 frames")
        assert [r.getMessage() for r in caplog.records if r.name == present_log.log.name] == ["projector: 300 frames"]
    finally:
        _unset()


def _unset():
    for h in list(present_log.log.handlers):
        present_log.log.removeHandler(h)
        h.close()
    present_log.log.propagate = True


# ---------------------------------------------------------------- the windows' thread counts as it draws
class CountingWindow:
    """A stand-in for a Full Screen's window whose every second draw shows a new frame."""

    def __init__(self, display):
        self.display, self.handle, self.scaling, self.sender = display.name, id(self), None, None
        self.frame, self.draws = None, 0

    def place(self, display):
        self.display = display.name

    def draw(self, vsync):
        self.draws += 1
        self.frame = self.draws // 2
        time.sleep(0.001)

    def close(self):
        pass


class CountingGlfw:
    def __init__(self):
        self.listed = [screens.Display("Dell", "Dell", r"\\.\DISPLAY2", 1920, 0, 1920, 1080)]

    def poll(self):
        pass

    def displays(self):
        return self.listed

    def app_display_devices(self, exclude=()):
        return set()

    def window(self, display, sender, on_toggle=None, on_blackout=None):
        w = CountingWindow(display)
        w.sender = sender
        return w

    def terminate(self):
        pass


def test_the_windows_thread_counts_each_full_screens_frames_and_writes_the_last_line_as_it_ends(monkeypatch):
    said = []
    monkeypatch.setattr(present_log.log, "info", lambda text: said.append(text))
    s = Screens(backend=CountingGlfw())
    try:
        end = time.monotonic() + 5.0
        while time.monotonic() < end and s.shown.get("fs1") is None or s.shown["fs1"].counts()["frames"] < 20:
            s.show("fs1", "Dell", "fit", screens.sender_name("fs1"))
            s.end_frame({"fs1"})
            time.sleep(0.005)
            assert time.monotonic() < end, "no frames counted"
        n = s.shown["fs1"].counts()
        assert n["up"].get(2, 0) >= 20 and n["uneven"] == 0 and n["never"] == 0
    finally:
        s.release()
    assert said and said[-1].startswith("fs1 on Dell: ")


def test_a_count_that_fails_stops_counting_and_the_windows_go_on_being_drawn(monkeypatch):
    def broken(self, frame, waits=True, on=None):
        raise RuntimeError("the count broke")
    monkeypatch.setattr(present_log.Shown, "swap", broken)
    monkeypatch.setattr(screens.log, "warning", lambda *a, **k: None)
    g = CountingGlfw()
    made = []
    window = g.window
    g.window = lambda *a, **k: made.append(window(*a, **k)) or made[-1]
    s = Screens(backend=g)
    try:
        end = time.monotonic() + 5.0
        while not made or made[0].draws < 50:
            s.show("fs1", "Dell", "fit", screens.sender_name("fs1"))
            s.end_frame({"fs1"})
            time.sleep(0.005)
            assert time.monotonic() < end, "the window stopped being drawn"
        assert len(made) == 1 and s._counting is False      # the one window, never closed and opened again
    finally:
        s.release()


def test_a_picture_whose_number_never_changes_says_once_that_nothing_can_be_counted():
    s, clock, said = shown(every=0.5)
    swaps(s, clock, [7] * 200, on="Dell")           # a sender that doesn't number its frames
    assert len(said) == 1 and said[0].startswith("projector on Dell: the picture's frame number (7) hasn't changed in 0.5 s")
    swaps(s, clock, [n // 2 for n in range(16, 80)])
    assert len(said) == 3 and "frames in 0.5 s" in said[-1]     # counting again


def test_the_counts_can_be_read_while_another_thread_counts():
    s, stop, errors = Shown("projector", every=0.001), threading.Event(), []

    def count():
        n = 0
        while not stop.is_set():
            n += 1
            s.swap(n // (1 + n % 7))                # runs of many lengths: new keys as it goes

    t = threading.Thread(target=count)
    t.start()
    try:
        for _ in range(3000):
            try:
                s.counts()
            except RuntimeError as e:
                errors.append(e)
    finally:
        stop.set()
        t.join()
    assert errors == []


def test_a_late_swap_says_what_took_it():
    now, said = [0.0], []
    shown = present_log.Shown("fs", clock=lambda: now[0], say=said.append)
    usual = {"listing the displays": 0.0, "receiving": 0.001, "drawing": 0.001, "swap": 0.014}
    for n in range(602):
        spent, gap = usual, 1 / 60
        if n in (100, 200):
            spent, gap = {**usual, "listing the displays": 0.030}, 0.046
        elif n == 300:
            spent, gap = {**usual, "swap": 0.040}, 0.042
        elif n == 400:
            gap = 0.060                             # nothing of its own took it: the thread didn't get to run
        now[0] += gap
        shown.swap(n // 2, spent=spent)
    assert "4 late (listing the displays 2, swap 1, elsewhere 1) from 1.7 to 6.8 s, the longest 60.0 ms" in said[0]
