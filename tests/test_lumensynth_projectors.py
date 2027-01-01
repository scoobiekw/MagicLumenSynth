"""The Mapping's projector window (#64, #67): which screen a stored `mapping.screen` finds again,
and the windows the Host opens, draws, swaps and closes, through a stand-in for GLFW (no window
opens here). Where the host has no projector windows (headless, tests, CI) it opens none and
says why.

The screens are a stand-in monitor list; the Mapping's picture comes from the test-only Markers
module. The GL tests skip without an OpenGL 3.3 context."""
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edit_lock  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import projectors  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.projectors import Monitor  # noqa: E402
from lumensynth.projectors import match  # noqa: E402
from test_lumensynth_mapping import TEST_MODULES  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402

LAPTOP = Monitor("Built-in Display", 0, 0, 1920, 1080)
PJ = Monitor("EPSON PJ", 1920, 0, 1920, 1200)
PJ2 = Monitor("BenQ", 3840, 0, 1920, 1200)


# ---------------------------------------------------------------- finding the screen again
def test_a_screen_is_found_by_position_and_size_first():
    stored = {"name": "Old name", "x": 3840, "y": 0, "width": 1920, "height": 1200}
    assert match([LAPTOP, PJ, PJ2], stored) == PJ2


def test_then_by_size_when_the_screen_moved():
    stored = {"name": "Somewhere else", "x": -1920, "y": 0, "width": 1920, "height": 1200}
    assert match([LAPTOP, PJ, PJ2], stored) == PJ        # the first of that size


def test_then_by_name_when_its_size_changed():
    stored = {"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1280, "height": 800}
    assert match([LAPTOP, PJ], stored) == PJ


def test_the_fallbacks_never_pick_the_apps_own_screen():
    stored = {"name": "Built-in Display", "x": 1920, "y": 0, "width": 1920, "height": 1080}
    assert match([LAPTOP], stored, avoid={"Built-in Display"}) is None
    assert match([LAPTOP], {**stored, "x": 0}, avoid={"Built-in Display"}) == LAPTOP   # chosen exactly


def test_a_splitters_4k_screen_matches_by_the_same_rules():
    fx4 = Monitor("Datapath FX4", 1920, 0, 3840, 2160)
    assert match([LAPTOP, fx4], {"name": "Datapath FX4", "x": 1920, "y": 0, "width": 3840, "height": 2160}) == fx4
    assert match([LAPTOP, fx4], {"name": "FX4", "x": 0, "y": 1080, "width": 3840, "height": 2160}) == fx4


def test_no_match_is_a_window():
    stored = {"name": "Gone", "x": 1920, "y": 0, "width": 1280, "height": 800}
    assert match([LAPTOP, PJ], stored) is None
    assert match([], stored) is None
    assert match([LAPTOP, PJ], {}) is None                # "In a window": no screen at all


def test_a_partial_or_odd_stored_screen_never_fails():
    assert match([LAPTOP, PJ], {"name": "EPSON PJ"}) == PJ
    assert match([LAPTOP, PJ], {"width": "wide", "x": None, "name": 3}) is None


def test_name_and_size_come_before_size_alone():
    stored = {"name": "BenQ", "x": -1920, "y": 0, "width": 1920, "height": 1200}
    assert match([LAPTOP, PJ, PJ2], stored) == PJ2
    assert projectors.place([LAPTOP, PJ, PJ2], {"m": stored})["m"] == (PJ2, "name and size")
    assert projectors.place([LAPTOP, PJ, PJ2], {"m": {**stored, "name": "Gone"}})["m"] == (PJ, "size")


def test_the_fallbacks_never_pick_a_screen_another_mapping_found():
    gone = {"name": "Gone", "x": -1920, "y": 0, "width": 1920, "height": 1200}
    placed = projectors.place([LAPTOP, PJ, PJ2], {"m1": gone, "m2": {**gone, "x": 1920}})
    assert placed == {"m1": (PJ2, "size"), "m2": (PJ, "exact")}         # m2 holds PJ exactly
    placed = projectors.place([LAPTOP, PJ], {"m1": gone, "m2": {**gone, "x": 1920}})
    assert placed == {"m1": (None, None), "m2": (PJ, "exact")}


def test_each_way_is_tried_for_every_mapping_before_the_next():
    # m1's screen is gone and the others moved: m1's size fallback mustn't take BenQ from m2,
    # which finds it by name and size, whatever their order
    gone = {"name": "Gone", "x": -1920, "y": 0, "width": 1920, "height": 1200}
    benq = {"name": "BenQ", "x": 9000, "y": 0, "width": 1920, "height": 1200}
    placed = projectors.place([LAPTOP, PJ2, PJ], {"m1": gone, "m2": benq})
    assert placed == {"m1": (PJ, "size"), "m2": (PJ2, "name and size")}


# ---------------------------------------------------------------- a stand-in for GLFW
class Backend:
    """Stands in for GLFW on the frame thread: its monitors, and windows that record what they
    are asked to do, in one shared log."""

    def __init__(self, monitors=(LAPTOP, PJ)):
        self.monitors_ = list(monitors)
        self.log, self.windows, self.polls = [], [], 0
        self.swap_fails = None          # set: every swap raises it

    def monitors(self):
        return list(self.monitors_)

    def app_windows(self):
        """The app's own window, on the laptop, and every window opened here."""
        out = {"app": m.name for m in self.monitors_ if m == LAPTOP}
        return {**out, **{w.handle: w.monitor.name for w in self.open_windows() if w.monitor is not None}}

    def poll(self):
        self.polls += 1

    def window(self, monitor, size, title, on_close, on_toggle=None, on_blackout=None):
        w = Window(self, monitor, size, title, on_close)
        w.on_toggle = on_toggle             # what Ctrl+Shift+D on the window calls
        w.on_blackout = on_blackout         # and Ctrl+Shift+B
        self.windows.append(w)
        self.log.append(("open", title, monitor.name if monitor else None))
        return w

    def number(self, monitor, n, names=()):
        w = Window(self, monitor, (monitor.width, monitor.height), f"Screen {n}", None)
        w.number, w.names = n, list(names)
        self.windows.append(w)
        self.log.append(("number", n, monitor.name))
        return w

    def open_windows(self):
        return [w for w in self.windows if not w.closed]


class Window:
    def __init__(self, backend, monitor, size, title, on_close):
        self.backend, self.monitor, self.size, self.title, self.on_close = backend, monitor, size, title, on_close
        self.fullscreen = monitor is not None
        self.drawn, self.swaps, self.closed, self.number = [], 0, False, None
        self.handle = object()

    def draw(self, texture, vsync=False):
        self.drawn.append(texture)
        self.vsync = vsync
        self.backend.log.append(("draw", self.title))

    def swap(self):
        if self.backend.swap_fails:
            raise RuntimeError(self.backend.swap_fails)
        self.swaps += 1
        self.backend.log.append(("swap", self.title))

    def close(self):
        self.closed = True
        self.backend.log.append(("close", self.title))


class Texture:
    def __init__(self, glo, size):
        self.glo, self.size = glo, size


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def shown(p, frames, size=(1920, 1200)):
    """Run frames on a Projectors: each a {owner: screen} of what the Mappings ask for, each
    Mapping's frame `size`; each frame is drawn (end_frame), then presented."""
    for wants in frames:
        drawn(p, wants, size)
        p.present()


def drawn(p, wants, size=(1920, 1200)):
    """A frame's part under Host.lock: what the Mappings ask for, then end_frame."""
    for owner, screen in wants.items():
        p.show(owner, screen, Texture(7, size))
    p.end_frame(set(wants) | {"other"})


def on(screen):
    return {**screen, "window": True}


def test_a_stored_screen_opens_full_screen_on_it_and_shows_the_mapping():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{"map1": on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})}] * 3)
    [w] = b.open_windows()
    assert w.monitor == PJ and w.fullscreen
    assert len(w.drawn) == 3 and w.swaps == 3
    assert w.drawn[-1].glo == 7                         # the Mapping's own (encoded) texture
    s = p.statuses()["map1"]
    assert s["showing"] and s["screen"] == "EPSON PJ" and s["error"] is None


def test_a_missing_screen_opens_a_window_instead_and_says_so():
    b = Backend(monitors=[LAPTOP])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{"map1": on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})}])
    [w] = b.open_windows()
    assert w.monitor is None and not w.fullscreen
    s = p.statuses()["map1"]
    assert s["showing"] and s["screen"] is None and "EPSON PJ" in s["warning"]
    shown(p, [{"map1": on({})}])                        # "In a window" asked for: nothing to warn of
    assert p.statuses()["map1"]["warning"] is None


def test_a_mapping_not_its_screens_size_is_scaled_to_fit_and_says_so():
    b = Backend(monitors=[LAPTOP, Monitor("EPSON PJ", 1920, 0, 1280, 800)])
    p = projectors.Projectors(backend=b, enabled=True)
    want = {"map1": on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1280, "height": 800})}
    shown(p, [want], size=(1920, 1080))
    [w] = b.open_windows()
    assert w.size == (1280, 800)                        # the window still fills its screen
    s = p.statuses()["map1"]
    assert s["showing"] and s["error"] is None
    assert s["warning"] == "1920 × 1080 shown on a 1280 × 800 screen: scaled to fit, with black bars"
    assert s["fit"] == (1280, 800)                      # "Use the screen's size" sets Width and Height to it
    shown(p, [want], size=(2560, 1600))                 # the screen's shape at twice its size: no bars
    assert p.statuses()["map1"]["warning"] == "2560 × 1600 shown on a 1280 × 800 screen: scaled to fit"
    shown(p, [want], size=(1280, 800))                  # Width and Height set to the screen's: nothing to warn of
    s = p.statuses()["map1"]
    assert s["warning"] is None and s["fit"] is None


def test_a_mapping_in_an_ordinary_window_is_never_scaled():
    b = Backend(monitors=[LAPTOP])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{"map1": on({})}], size=(3840, 2160))
    s = p.statuses()["map1"]
    assert s["showing"] and s["warning"] is None and s["fit"] is None


# Three identical projectors (#350): the three-projector show.
PJ_A = Monitor("PJ A", 1920, 0, 1920, 1080)
PJ_B = Monitor("PJ B", 3840, 0, 1920, 1080)
PJ_C = Monitor("PJ C", 5760, 0, 1920, 1080)
THREE = {f"map{i}": on(dict(m._asdict())) for i, m in enumerate((PJ_A, PJ_B, PJ_C), 1)}


def test_with_identical_projectors_a_missing_screens_window_never_covers_another_projectors():
    b = Backend(monitors=[LAPTOP, PJ_A, PJ_C])          # PJ B's cable is out
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [THREE], size=(1920, 1080))
    on_screen = {w.title: w.monitor for w in b.open_windows()}
    assert on_screen == {"MagicLumenSynth projector (map1)": PJ_A, "MagicLumenSynth projector (map2)": None,
                         "MagicLumenSynth projector (map3)": PJ_C}
    s = p.statuses()["map2"]
    assert s["screen"] is None and "PJ B" in s["warning"] and "showing in a window" in s["warning"]
    assert p.statuses()["map1"]["warning"] is None and p.statuses()["map3"]["warning"] is None


def test_a_free_screen_of_its_size_stands_in_and_the_status_says_so():
    spare = Monitor("PJ D", 7680, 0, 1920, 1080)
    b = Backend(monitors=[LAPTOP, PJ_A, PJ_C, spare])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [THREE], size=(1920, 1080))
    assert {w.title[-5:-1]: w.monitor for w in b.open_windows()} == {"map1": PJ_A, "map2": spare, "map3": PJ_C}
    s = p.statuses()["map2"]
    assert s["screen"] == "PJ D" and s["warning"] == "PJ B isn't connected: on PJ D by size"


def test_a_stand_in_screen_and_a_scaled_mapping_both_say_so():
    b = Backend(monitors=[LAPTOP, PJ_A, PJ_C, Monitor("PJ D", 7680, 0, 1920, 1080)])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [THREE], size=(1280, 720))
    assert p.statuses()["map2"]["warning"] == ("PJ B isn't connected: on PJ D by size; "
                                                "1280 × 720 shown on a 1920 × 1080 screen: scaled to fit")


def test_a_screen_connected_at_another_size_says_so_when_one_of_its_old_size_stands_in():
    spare = Monitor("PJ D", 7680, 0, 1920, 1080)
    smaller = Monitor("PJ B", 3840, 0, 1280, 720)
    b = Backend(monitors=[LAPTOP, PJ_A, smaller, PJ_C, spare])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [THREE], size=(1920, 1080))
    assert p.statuses()["map2"]["warning"] == "PJ B is connected at another size: on PJ D by size"


def test_a_screen_stored_by_its_size_alone_finds_one_without_a_warning():
    b = Backend(monitors=[LAPTOP, PJ_A])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{"map1": on({"width": 1920, "height": 1080})}], size=(1920, 1080))
    s = p.statuses()["map1"]
    assert s["screen"] == "PJ A" and s["warning"] is None


def test_when_windows_moves_identical_projectors_each_finds_its_own_by_name():
    moved = [Monitor(m.name, m.x + 10000, m.y, m.width, m.height) for m in (PJ_C, PJ_A, PJ_B)]
    b = Backend(monitors=[LAPTOP, *moved])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [THREE], size=(1920, 1080))
    assert {w.title[-5:-1]: w.monitor.name for w in b.open_windows()} == {"map1": "PJ A", "map2": "PJ B",
                                                                          "map3": "PJ C"}
    assert all(s["warning"] is None for s in p.statuses().values())


def test_the_window_moves_when_its_screen_comes_back():
    b = Backend(monitors=[LAPTOP])
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    want = {"map1": on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})}
    shown(p, [want])
    b.monitors_.append(PJ)
    clock.t += projectors.LIST_EVERY
    shown(p, [want, want])
    old, new = b.windows
    assert old.closed and new.monitor == PJ and not new.closed


# ---------------------------------------------------------------- listing the screens off the frame thread
class Listed(Backend):
    """A Backend that notes the thread each listing is made on, and whose app_windows can be held
    (`hold`, an Event) after it has looked, as a listing running on while the frame goes on."""

    def __init__(self, monitors=(LAPTOP, PJ)):
        super().__init__(monitors)
        self.threads, self.hold, self.looked = [], None, threading.Event()

    def monitors(self):
        self.threads.append(threading.get_ident())
        return super().monitors()

    def app_windows(self):
        out = super().app_windows()
        self.looked.set()
        if self.hold is not None:
            self.hold.wait(5)
        return out


def until(check, frame, timeout=3.0):
    """Run `frame` until `check()` holds (a listing made on its thread has been taken)."""
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        frame()
        time.sleep(0.01)


BY_SIZE = {"map1": on({"width": 1920, "height": 1080})}     # found by size: the fallbacks avoid the app's screen


def test_a_projector_window_is_never_taken_for_one_of_the_apps_own_windows():
    b = Backend(monitors=[LAPTOP, PJ_A])                    # the listing has the projector's window on PJ A
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    shown(p, [BY_SIZE], size=(1920, 1080))
    clock.t += projectors.LIST_EVERY
    shown(p, [BY_SIZE, BY_SIZE], size=(1920, 1080))
    [w] = b.windows
    assert w.monitor == PJ_A and not w.closed and p.app_screens == {LAPTOP.name}


def test_after_the_first_frame_the_screens_are_listed_on_a_thread_of_their_own():
    b = Listed(monitors=[LAPTOP])
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()), background=True)
    want = {"map1": on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})}
    try:
        shown(p, [want])
        assert b.threads == [threading.get_ident()]         # the first: the first frame knows the screens
        b.monitors_.append(PJ)                              # plugged in
        clock.t += projectors.LIST_EVERY
        until(lambda: any(w.monitor == PJ for w in b.open_windows()), lambda: shown(p, [want]))
        assert len(b.threads) == 2 and b.threads[1] != threading.get_ident()
    finally:
        p.release()
    assert p._lister is None
    assert not any(t.name == "projector screens" for t in threading.enumerate())


def test_a_window_closed_while_a_listing_runs_is_still_not_taken_for_the_apps_own():
    b = Listed(monitors=[LAPTOP, PJ_A])
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()), background=True)
    b.hold, b.looked = None, threading.Event()
    try:
        shown(p, [BY_SIZE], size=(1920, 1080))
        [old] = b.windows
        b.hold, b.looked = threading.Event(), threading.Event()
        clock.t += projectors.LIST_EVERY
        shown(p, [BY_SIZE], size=(1920, 1080))              # asks for a listing: it sees the window on PJ A...
        assert b.looked.wait(3)
        shown(p, [{}])                                      # ...which closes before the listing is done
        assert old.closed
        b.hold.set()
        until(lambda: old.handle in p._app_windows, lambda: shown(p, [{}]))
        shown(p, [BY_SIZE], size=(1920, 1080))              # PJ A is free: not the app's own screen
        assert b.windows[-1].monitor == PJ_A
    finally:
        if b.hold is not None:
            b.hold.set()
        p.release()


def test_identifys_numbers_are_never_taken_for_the_apps_own_windows():
    b = Backend(monitors=[LAPTOP, PJ_A])
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    shown(p, [BY_SIZE], size=(1920, 1080))
    p.identify()
    shown(p, [BY_SIZE], size=(1920, 1080))                  # a number on each screen
    clock.t += projectors.LIST_EVERY
    shown(p, [BY_SIZE, BY_SIZE], size=(1920, 1080))
    assert [w.number for w in b.open_windows()] == [None, 1, 2] and b.windows[0].monitor == PJ_A


def test_a_listing_that_fails_says_so():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    b.app_windows = lambda: 1 / 0
    shown(p, [{"map1": on(dict(PJ._asdict()))}])
    assert "Outputs' windows can't start" in p.statuses()["map1"]["error"]


def test_glfw_events_wait_for_the_next_frame_while_another_thread_holds_glfw():
    polls = []
    g = projectors._Glfw.__new__(projectors._Glfw)
    g.glfw, g.lock = type("G", (), {"poll_events": staticmethod(lambda: polls.append(1))}), threading.RLock()
    held, done = threading.Event(), threading.Event()

    def hold():
        with g.lock:
            held.set()
            done.wait(5)
    t = threading.Thread(target=hold)
    t.start()
    held.wait(5)
    g.poll()                                                # doesn't wait for the lock
    done.set()
    t.join()
    g.poll()
    assert polls == [1]


TWO = {"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200}),
       "map2": on({"x": 3840, "y": 0, "width": 1920, "height": 1200})}


def test_every_window_draws_at_the_end_of_the_frame_and_swaps_when_it_is_presented():
    """The swaps wait for a screen's refresh, so they aren't the frame's work (#506): end_frame
    (under Host.lock, in the frame meter's time) only draws, and present() swaps them together."""
    b = Backend(monitors=[LAPTOP, PJ, PJ2])
    p = projectors.Projectors(backend=b, enabled=True)
    drawn(p, TWO)
    assert [e[0] for e in b.log if e[0] in ("draw", "swap")] == ["draw", "draw"]
    assert all(s["showing"] for s in p.statuses().values())     # the page never sees them gone between the two
    p.present()
    assert [e[0] for e in b.log if e[0] in ("draw", "swap")] == ["draw", "draw", "swap", "swap"]
    p.present()                                                 # nothing drawn since: nothing to swap
    assert [w.swaps for w in b.windows] == [1, 1]


def test_one_swap_waits_for_each_screen_and_no_more():
    """A window full screen on a screen of its own waits for that screen's refresh (it would
    tear otherwise); ordinary windows are composed by the desktop, so one wait does for them
    all, and none is needed beside a full-screen window's."""
    b = Backend(monitors=[LAPTOP, PJ, PJ2])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [TWO, TWO])
    assert [w.vsync for w in b.windows] == [True, True]         # two projectors: each waits for its own

    b = Backend(monitors=[LAPTOP])                              # neither screen is here: two ordinary windows
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [TWO, TWO])
    assert [w.vsync for w in b.windows] == [True, False]
    shown(p, [{"map2": TWO["map2"]}])                           # the first one closed: the other waits now
    assert b.windows[1].vsync

    b = Backend(monitors=[LAPTOP, PJ2])                         # map1 in a window, map2 on its projector
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [TWO, TWO])
    assert [(w.fullscreen, w.vsync) for w in b.windows] == [(False, False), (True, True)]


def test_a_swap_that_fails_says_so_on_the_next_frame_and_is_tried_again():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    want = {"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})}
    b.swap_fails = "the screen went away"
    shown(p, [want, want])
    s = p.statuses()["map1"]
    assert not s["showing"] and s["error"] == "showing failed: the screen went away"
    b.swap_fails = None
    shown(p, [want, want])
    assert p.statuses()["map1"]["showing"] and b.windows[0].swaps == 2


def test_a_window_closed_before_it_is_presented_is_not_swapped():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    drawn(p, {"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})})
    p.release()
    p.present()
    assert b.windows[0].closed and b.windows[0].swaps == 0


def test_each_window_reports_its_presented_rate():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    for _ in range(30):
        shown(p, [{"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})}])
        clock.t += 1 / 50
    assert p.statuses()["map1"]["rate"] == pytest.approx(50, abs=0.5)


def test_esc_closes_that_window_only_and_asks_the_host_to_forget_it():
    b = Backend(monitors=[LAPTOP, PJ, PJ2])
    p = projectors.Projectors(backend=b, enabled=True)
    closed = []
    p.on_closed = closed.append
    wants = {"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200}),
             "map2": on({"x": 3840, "y": 0, "width": 1920, "height": 1200})}
    shown(p, [wants])
    first, second = b.windows
    first.on_close()                                    # Esc on map1's window
    shown(p, [wants])                                   # the host hasn't caught up yet
    assert first.closed and not second.closed and closed == ["map1"]
    assert len(b.windows) == 2                          # not reopened while the host forgets it


def test_a_mapping_that_stops_asking_closes_its_window():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    want = on({"x": 1920, "y": 0, "width": 1920, "height": 1200})
    shown(p, [{"map1": want}, {"map1": {**want, "window": False}}])
    assert b.windows[0].closed and "map1" not in p.statuses()
    shown(p, [{"map1": want}, {}])                      # gone from the patch
    assert all(w.closed for w in b.windows)


def test_where_there_are_no_projector_windows_nothing_opens_and_it_says_why():
    b = Backend()
    p = projectors.Projectors(backend=b)                # not enabled: headless
    shown(p, [{"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})}])
    assert b.windows == [] and b.polls == 0
    s = p.statuses()["map1"]
    assert not s["showing"] and "headless" in s["error"]
    assert p.screen_list() == []
    off = projectors.Projectors(platform="linux", enabled=True)
    assert "only on Windows" in off.why_not()


def test_identify_shows_each_screens_number_on_it_for_a_few_seconds():
    b = Backend(monitors=[LAPTOP, PJ, PJ2])
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    p.identify()
    shown(p, [{}])
    numbers = [w for w in b.windows if w.number]
    assert [(w.number, w.monitor) for w in numbers] == [(1, LAPTOP), (2, PJ), (3, PJ2)]
    assert all(w.swaps == 1 for w in numbers)
    clock.t += projectors.IDENTIFY_SECONDS + 0.1
    shown(p, [{}])
    assert all(w.closed for w in numbers)


def test_the_screen_list_numbers_screens_as_identify_does():
    b = Backend(monitors=[LAPTOP, PJ])
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{}])
    assert p.screen_list() == [
        {"n": 1, "name": "Built-in Display", "x": 0, "y": 0, "width": 1920, "height": 1080},
        {"n": 2, "name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200}]


def test_a_window_that_wont_open_says_why_and_is_tried_again_later_not_every_frame():
    b = Backend()
    opens = []

    def broken(*args):
        opens.append(args)
        raise RuntimeError("no GL 3.3")
    b.window = broken
    p = projectors.Projectors(backend=b, enabled=True, clock=(clock := Clock()))
    want = {"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})}
    shown(p, [want] * 5)
    assert len(opens) == 1 and "no GL 3.3" in p.statuses()["map1"]["error"]
    clock.t += projectors.LIST_EVERY
    shown(p, [want])
    assert len(opens) == 2


def test_release_closes_every_window():
    b = Backend()
    p = projectors.Projectors(backend=b, enabled=True)
    shown(p, [{"map1": on({"x": 1920, "y": 0, "width": 1920, "height": 1200})}])
    p.release()
    assert all(w.closed for w in b.windows)


# ---------------------------------------------------------------- the View menu
def test_the_view_menu_offers_each_mapping_its_screens_a_window_identify_and_close():
    ctx = {"projector_outputs": [{"id": "map1", "name": "Left PJ", "screen": {"name": "EPSON PJ", "window": True}}],
           "projector_screens": [{"n": 1, "name": "Built-in Display", "x": 0, "y": 0, "width": 1920, "height": 1080},
                                 {"n": 2, "name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200}]}
    view = menu.build("main", ctx)["menus"][2]["items"]
    pw = next(i for i in view if i.get("label") == "Output on a screen")
    left = next(i for i in pw["items"] if i.get("label") == "Left PJ")
    labels = [i.get("label") for i in left["items"]]
    assert labels[:3] == ["1: Built-in Display (1920 × 1080)", "2: EPSON PJ (1920 × 1200)", "In a window"]
    assert left["items"][1]["checked"] and not left["items"][0]["checked"]
    assert left["items"][1]["action"] == "projector"
    assert left["items"][1]["args"] == {"id": "map1", "screen": {"name": "EPSON PJ", "x": 1920, "y": 0,
                                                                  "width": 1920, "height": 1200}}
    close = next(i for i in left["items"] if i.get("label") == "Close")
    assert close["args"] == {"id": "map1", "screen": None} and close["enabled"]
    assert any(i.get("label") == "Identify screens" and i["action"] == "projector_identify" for i in pw["items"])
    assert "projector" in menu.ACTIONS and "projector_identify" in menu.ACTIONS


def test_the_menu_ticks_no_other_projectors_screen_for_a_missing_one():
    outputs = [{"id": o, "name": o, "screen": sc} for o, sc in THREE.items()]
    ctx = {"projector_outputs": outputs,
           "projector_screens": [{"n": n, **m._asdict()} for n, m in enumerate((PJ_A, PJ_C), 1)]}
    pw = next(i for i in menu.build("main", ctx)["menus"][2]["items"] if i.get("label") == "Output on a screen")
    ticked = {m["label"]: [i["label"] for i in m["items"] if i.get("checked")] for m in pw["items"] if "items" in m}
    assert ticked == {"map1": ["1: PJ A (1920 × 1080)"], "map2": ["In a window"], "map3": ["2: PJ C (1920 × 1080)"]}


def test_without_mappings_the_projector_menu_says_why():
    view = menu.build("main", {})["menus"][2]["items"]
    pw = next(i for i in view if i.get("label") == "Output on a screen")
    assert not pw["enabled"] and "Viewport Out" in pw["title"]
    headless = {"projector_outputs": [{"id": "map1", "name": "Map", "screen": None}], "projector_error": "Windows only"}
    pw = next(i for i in menu.build("main", headless)["menus"][2]["items"] if i.get("label") == "Output on a screen")
    assert not pw["enabled"] and pw["title"] == "Windows only"


# ---------------------------------------------------------------- through the Host
@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, backend):
    return Host((64, 48), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
                projectors=projectors.Projectors(backend=backend, enabled=True))


def mapping_patch(screen=None, width=96, height=60):
    patch = mapped(width=width, height=height)
    if screen is not None:
        patch["instances"][-1]["mapping"] = {"surfaces": [{"id": "surface1"}], "screen": screen}
    return patch


def test_a_patch_with_a_screen_opens_its_window_with_the_mapping_at_its_own_size(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch(on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})))
        host.run_frame()
        [w] = b.open_windows()
        assert w.monitor == PJ and w.drawn[-1].size == (96, 60)
        assert host.status()["outputs"]["map1"]["projector"]["showing"]
        assert w.swaps == 0                             # run_frame draws it; the swap waits for a screen
        host.present()
        assert w.swaps == 1


def test_a_projector_showing_locks_editing_and_an_edit_let_in_leaves_it_unlocked(ctx, monkeypatch):
    # edit_lock.py: the edit swaps every service, the projector's window included, and that isn't the end of the show
    now = [100.0]
    monkeypatch.setattr("lumensynth.host.time.monotonic", lambda: now[0])
    screen = {"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200}
    add = [{"op": "add_instance", "instance": {"id": "extra", "module": "color"}}]
    with make_host(ctx, Backend()) as host:
        host.load_patch(mapping_patch(on(screen)))
        assert not host.edit_lock()["locked"]           # nothing shown yet
        host.run_frame()
        assert host.edit_lock()["locked"]
        with pytest.raises(ValueError, match="Editing is locked"):
            host.apply_edits(add)
        host.lock_edits(False)
        host.apply_edits(add)
        for _ in range(5):
            now[0] += edit_lock.RELOCK_AFTER / 2        # a slow edit's frames
            host.run_frame()
            assert not host.edit_lock()["locked"] and host.edit_lock()["on_air"]
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": None}])      # its window closed
        for _ in range(3):
            host.run_frame()
            now[0] += edit_lock.RELOCK_AFTER
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": screen}])
        host.run_frame()
        assert host.edit_lock()["locked"]


def test_the_host_says_when_a_mappings_size_isnt_its_screens(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch(on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})))
        host.run_frame()
        pj = host.status()["outputs"]["map1"]["projector"]
        assert pj["warning"] == "96 × 60 shown on a 1920 × 1200 screen: scaled to fit"
        assert list(pj["fit"]) == [1920, 1200]


def test_choosing_a_screen_is_an_edit_kept_in_the_patch_outside_the_undo(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch())
        host.run_frame()
        assert b.windows == []
        compiles = host.status()["compiles"]
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": {"name": "EPSON PJ", "x": 1920, "y": 0,
                                                                        "width": 1920, "height": 1200}}])
        host.run_frame()
        assert host.status()["compiles"] == compiles     # in place
        assert b.open_windows()[0].monitor == PJ
        saved = host.patch()["instances"][-1]["mapping"]["screen"]
        assert saved == {"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200, "window": True}
        host.apply_edits([{"op": "map_undo", "id": "map1"}])     # nothing to undo: the screen stays
        assert host.patch()["instances"][-1]["mapping"]["screen"]["window"]
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": None}])     # Close
        host.run_frame()
        assert b.open_windows() == []
        assert host.patch()["instances"][-1]["mapping"]["screen"]["name"] == "EPSON PJ"   # kept for next time


def test_reopening_the_patch_reopens_the_window_on_the_same_screen(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch(on({"name": "EPSON PJ", "x": 1920, "y": 0, "width": 1920, "height": 1200})))
        host.run_frame()
        patch = host.patch()
    b2 = Backend(monitors=[PJ, LAPTOP])                  # the screens listed in another order
    with make_host(ctx, b2) as host:
        host.load_patch(patch)
        host.run_frame()
        assert b2.open_windows()[0].monitor == PJ


def test_esc_on_the_window_closes_it_and_the_patch_remembers(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch(on({"x": 1920, "y": 0, "width": 1920, "height": 1200})))
        host.run_frame()
        b.windows[0].on_close()
        host.run_frame()
        host.run_frame()
        assert b.open_windows() == []
        assert host.patch()["instances"][-1]["mapping"]["screen"]["window"] is False


def test_a_bad_screen_edit_changes_nothing(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch())
        with pytest.raises(ValueError):
            host.apply_edits([{"op": "map_screen", "id": "map1", "screen": "EPSON"}])
        assert "screen" not in host.patch()["instances"][-1].get("mapping", {})


def test_identify_through_the_host(ctx):
    b = Backend()
    with make_host(ctx, b) as host:
        host.load_patch(mapping_patch())
        host.identify_screens()
        host.run_frame()
        assert sorted(w.number for w in b.windows) == [1, 2]


def test_undoing_a_surface_edit_or_loading_a_mapping_file_keeps_the_screen(ctx, tmp_path):
    b = Backend()
    with Host((64, 48), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(), folder=str(tmp_path),
              projectors=projectors.Projectors(backend=b, enabled=True)) as host:
        host.load_patch(mapping_patch())
        host.save_mapping("map1", "bare")
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
                           "points": [[1, 0.1, 0.1]]}])
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": {"x": 1920, "y": 0, "width": 1920,
                                                                        "height": 1200}}])
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        m = host.patch()["instances"][-1]["mapping"]
        assert m["surfaces"][0]["to"][0] == [0, 0] and m["screen"]["window"]
        host.load_mapping("map1", "bare")
        assert host.patch()["instances"][-1]["mapping"]["screen"]["window"]
