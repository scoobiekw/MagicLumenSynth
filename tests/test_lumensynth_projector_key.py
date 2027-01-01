"""Ctrl+Shift+D turns every projector off and the same ones back on (#967): the Mappings' and
Combines' projector windows and the Full Screens, from the page or a controller and from a projector
window's own key. Ctrl+Shift+B, the master Blackout, works on a projector window too. The app through
its HTTP API, with stand-ins for GLFW: no window opens on any screen."""
import sys
from types import SimpleNamespace

from lumensynth.projectors import _GlWindow
from test_lumensynth_keys import Glfw
from test_lumensynth_projector_list import LEFT
from test_lumensynth_projector_list import RIGHT
from test_lumensynth_projector_list import app  # noqa: F401
from test_lumensynth_projector_list import at
from test_lumensynth_projector_list import box
from test_lumensynth_projector_list import lines
from test_lumensynth_projector_list import load
from test_lumensynth_projector_list import mapping
from test_lumensynth_projector_list import open_on
from test_lumensynth_projector_list import params
from test_lumensynth_projector_list import patch
from test_lumensynth_projector_list import screen_of
from test_lumensynth_projector_list import until
from test_lumensynth_projector_list import wire
from test_lumensynth_save import folder  # noqa: F401

TOGGLE = "/lumensynth/fullscreen/toggle"    # what the page's Ctrl+Shift+D sends, and a controller's button

EVERY_KIND = patch(
    mapping("map1", "Left", {**at(LEFT), "window": True}),
    mapping("map2", "Right", {**at(RIGHT), "window": False}),           # off already: it stays off
    box("combine1", "Splitter", "combine", combine={"screen": {"window": True}}),        # "In a window"
    box("out1", "Wall", "fullscreen_out", params={"display": "EPSON"}),
    box("out2", "Spare", "fullscreen_out", params={"display": "EPSON 2", "on": False}),
    mapping("map3", "Wired"), mapping("map4", "Held"),
    wires=[wire("map3", "picture", "out1", "picture"), wire("map4", "picture", "out2", "picture")])
ON_AT_FIRST = {"map1", "combine1", "out1"}


def on(app):  # noqa: F811
    """The ids of the projectors that are on: the list's lines' windows (a Viewport Out's feed goes on,
    #976), and the Full Screens."""
    screens = [i.id for i in list(app.host.graph.instances.values()) if "fullscreen" in i.manifest.services]
    return ({iid for iid, line in lines(app).items() if line["window"]}
            | {iid for iid in screens if params(app, iid)["on"]})


def comes(app, ids, what):  # noqa: F811
    until(app, lambda _: on(app) == set(ids), what)


def test_the_key_turns_every_projector_off_and_the_same_ones_back_on(app):  # noqa: F811
    load(app, EVERY_KIND)
    until(app, lambda _: on(app) == ON_AT_FIRST and app.host.edit_lock()["locked"]
          and open_on(app) == {"map1": "EPSON", "combine1": None}, "the projectors on air, editing locked")

    assert app.control(TOGGLE, [])["ok"]
    until(app, lambda _: not on(app) and not open_on(app), "every projector off")
    assert screen_of(app, "map1") == {**at(LEFT), "window": False}             # its screen is kept
    assert screen_of(app, "map2") == {**at(RIGHT), "window": False}

    assert app.control(TOGGLE, [])["ok"]
    until(app, lambda _: on(app) == ON_AT_FIRST and open_on(app) == {"map1": "EPSON", "combine1": None},
          "the same ones back")
    assert screen_of(app, "map1") == {**at(LEFT), "window": True}
    assert params(app, "out1")["display"] == "EPSON"


def test_the_key_with_one_turned_back_on_switches_that_off_again(app):  # noqa: F811
    load(app, EVERY_KIND)
    comes(app, ON_AT_FIRST, "the projectors on")
    assert app.control(TOGGLE, [])["ok"]
    comes(app, [], "every projector off")
    assert app.edit([{"op": "map_screen", "id": "map2", "screen": at(RIGHT)}])["ok"]
    comes(app, ["map2"], "Right on by hand")
    assert app.control(TOGGLE, [])["ok"]                        # something is on: off it goes, and it alone is remembered
    comes(app, [], "Right off")
    assert app.control(TOGGLE, [])["ok"]
    comes(app, ["map2"], "Right alone back")


def test_loading_a_patch_forgets_what_the_key_switched_off(app):  # noqa: F811
    load(app, patch(mapping("map1", "Left", {**at(LEFT), "window": True})))
    comes(app, ["map1"], "Left on")
    assert app.control(TOGGLE, [])["ok"]
    comes(app, [], "Left off")
    load(app, patch(mapping("map1", "Another patch's", {**at(LEFT), "window": False})))
    app.control(TOGGLE, [])
    app.on_frame_thread(lambda: None)
    assert not on(app)


def front_window(app):  # noqa: F811
    """The open projector window, and `press(its callback)`: a window's key arrives as GLFW's does,
    in the frame's poll."""
    backend = app.host.sends.projectors.backend
    pressed = []

    def poll():
        backend.polls += 1
        while pressed:
            pressed.pop()()
    backend.poll = poll
    return backend.open_windows()[0], pressed.append


def test_the_key_works_with_a_projector_window_in_front(app):  # noqa: F811
    load(app, patch(mapping("map1", "Left", {**at(LEFT), "window": True}),
                    box("out1", "Wall", "fullscreen_out", params={"display": "EPSON"}),
                    wires=[wire("map1", "picture", "out1", "picture")]))
    until(app, lambda _: on(app) == {"map1", "out1"} and open_on(app) == {"map1": "EPSON"}, "the window open")
    window, press = front_window(app)
    press(window.on_toggle)
    until(app, lambda _: not on(app) and not open_on(app), "both off")
    assert app.control(TOGGLE, [])["ok"]
    until(app, lambda _: on(app) == {"map1", "out1"} and open_on(app) == {"map1": "EPSON"}, "both back")


def test_blackout_works_with_a_projector_window_in_front(app):  # noqa: F811
    load(app, patch(mapping("map1", "Left", {**at(LEFT), "window": True})))
    until(app, lambda _: open_on(app) == {"map1": "EPSON"}, "the window open")
    window, press = front_window(app)
    press(window.on_blackout)
    until(app, lambda _: app.host.blackout.on, "black")
    assert open_on(app) == {"map1": "EPSON"}        # black, the projector still showing
    press(window.on_blackout)
    until(app, lambda _: not app.host.blackout.on, "back")


def test_a_projector_windows_keys_are_esc_and_the_tables_two(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    calls, window = [], SimpleNamespace(glfw=type("G", (Glfw,), {"KEY_ESCAPE": 256}))
    on_key = _GlWindow._key(window, lambda: calls.append("esc"), lambda: calls.append("toggle"),
                            lambda: calls.append("blackout"))
    ctrl_shift = Glfw.MOD_CONTROL | Glfw.MOD_SHIFT
    on_key(None, Glfw.KEY_D, 0, Glfw.PRESS, ctrl_shift)
    on_key(None, Glfw.KEY_D, 0, Glfw.RELEASE, ctrl_shift)
    on_key(None, Glfw.KEY_D, 0, Glfw.PRESS, Glfw.MOD_CONTROL)          # Ctrl+D alone: not it
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, ctrl_shift)
    on_key(None, 256, 0, Glfw.PRESS, 0)
    assert calls == ["toggle", "blackout", "esc"]
