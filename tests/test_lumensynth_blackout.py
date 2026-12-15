"""The master Blackout (scoobiekw/MagicLumenSynth#433): every Output fades to black over N beats of
the master clock and back on a second press; the patch, its previews and the Viewers keep
running. Toggled by Ctrl+Shift+B (the page, a Full Screen window), /lumensynth/blackout and the
TouchOSC layout's button; never kept in the patch.

The fade's level is tested on blackout.Blackout alone; what the Outputs send through the headless
Host seam (the GL tests skip without an OpenGL 3.3 context; CI runs them on Linux's Mesa llvmpipe)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import osc  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.blackout import Blackout  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.screens import _toggle_key  # noqa: E402
from test_lumensynth_outputs import FakeScreens  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_touchosc import controls  # noqa: E402
from test_lumensynth_touchosc import prop_of  # noqa: E402

PAGE = os.path.join(ROOT, "lumensynth", "page.html")


# --- The fade's level over beats

def test_it_fades_to_black_over_its_beats_and_back_the_same_way():
    b = Blackout(beats=4)
    assert (b.level, b.on, b.fading) == (1.0, False, False)
    b.set(True, beat=10.0)
    assert b.fading and b.step(10.0) == 1.0
    assert b.step(11.0) == pytest.approx(0.75)
    assert b.step(12.0) == pytest.approx(0.5)
    assert b.step(14.0) == 0.0 and not b.fading
    assert b.step(20.0) == 0.0                              # stays black
    b.toggle(beat=20.0)                                     # the second press
    assert not b.on and b.step(22.0) == pytest.approx(0.5)
    assert b.step(30.0) == 1.0 and not b.fading


def test_turned_round_half_way_it_goes_back_from_where_it_is():
    b = Blackout(beats=8)
    b.set(True, 0.0)
    assert b.step(2.0) == pytest.approx(0.75)
    b.set(False, 2.0)
    assert b.fading and b.step(3.0) == pytest.approx(0.875)
    assert b.step(4.0) == 1.0


def test_zero_beats_cuts():
    b = Blackout(beats=0)
    b.set(True, 5.0)
    assert b.level == 0.0 and not b.fading
    b.toggle(5.0)
    assert b.level == 1.0


def test_its_fade_follows_the_beat_not_a_beat_jumping_back():
    b = Blackout(beats=4)
    b.set(True, 8.0)
    assert b.step(6.0) == 1.0                               # a clock moved back: no step
    assert b.step(7.0) == pytest.approx(0.75)


def test_the_fade_is_a_setting_kept_in_the_settings_folder(tmp_path):
    folder = str(tmp_path)
    assert settings.read_blackout(folder) == settings.DEFAULT_BLACKOUT == {"beats": 4.0}
    assert settings.write_blackout(folder, {"beats": "8"}) == {"beats": 8.0}
    assert settings.read_blackout(folder) == {"beats": 8.0}
    assert settings.check_blackout({"beats": 0}) == {"beats": 0.0}
    for bad in ({"beats": -1}, {"beats": 65}, {"beats": "four"}, {"beats": True}, {"fade": 4}, None):
        with pytest.raises(ValueError):
            settings.check_blackout(bad)


# --- Help lists it

def test_help_lists_the_key_and_the_osc_address():
    assert keys.keys_of("blackout") == ["Ctrl+Shift+B"] and keys.BY_ID["blackout"].scope == keys.GLOBAL
    assert any(r[0] == "Ctrl+Shift+B" and "Blackout" in r[1] for r in menu.shortcuts() if len(r) == 2)
    assert any(line.startswith("/lumensynth/blackout") for line in osc.ADDRESS_HELP)


def test_the_page_toggles_it_by_the_key_tables_blackout_action():
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    # the Global scope's dispatcher (keyBindings: capture phase, before any pane's own) runs it
    assert 'keyBindings.on("blackout", () => send(CFG.control.blackout));' in page
    assert 'id="blackoutBadge"' in page


def test_a_full_screen_windows_key_callback_takes_ctrl_shift_b_and_d():
    class Glfw:
        MOD_SHIFT, MOD_CONTROL, MOD_ALT, MOD_SUPER, KEY_D, KEY_B, PRESS = 1, 2, 4, 8, 68, 66, 1
    calls = []
    on_key = _toggle_key(Glfw, lambda: calls.append("d"), lambda: calls.append("b"))
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, 3)
    on_key(None, Glfw.KEY_D, 0, Glfw.PRESS, 3)
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, 2)              # Ctrl+B alone: nothing
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, 7)              # Ctrl+Alt+Shift+B: not it either
    assert calls == ["b", "d"]


# --- Through the Host: what the Outputs send

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 24
OUTPUTS = ("out1", "out2", "out3", "map1")      # Video Out, NDI Out, Full Screen, a Mapping


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(), platform="win32",
              folder=str(tmp_path)) as h:
        h.sends.screens = FakeScreens()
        h.load_patch(every_output())
        h.set_time(0.0)
        h.run_frame()
        yield h


def every_output():
    flat = {"id": "flat1", "module": "flat", "params": {"level": 0.2, "coverage": 1.0}}
    outs = [{"id": "out1", "module": "video_out", "params": {"sender": "A"}},
            {"id": "out2", "module": "ndi_out", "params": {"sender": "B"}},
            {"id": "out3", "module": "fullscreen_out", "params": {"display": "Projector"}},
            {"id": "map1", "module": "mapping", "params": {"sender": "Map 1"}}]
    wires = [{"from": ["flat1", "picture"], "to": [o, "picture"]} for o in ("out1", "out2", "out3")]
    wires.append({"from": ["flat1", "picture"], "to": ["map1", "picture1"]})
    return {"format": 1, "instances": [flat, *outs], "wires": wires}


def at_beat(host, beat):
    """Run a frame with the master clock at `beat` (its default 120 BPM: two beats a second)."""
    host.set_time(beat / 2.0)
    host.run_frame()


def colours(host):
    return {o: host.sent_frame(o)[..., :3].max() for o in OUTPUTS}


def test_every_output_reaches_black_after_its_beats_and_comes_back_on_the_second_press(host):
    assert set(colours(host).values()) == {124}             # 0.2 linear is 124 in sRGB
    assert host.apply_control_message("/lumensynth/blackout", [])
    at_beat(host, 2.0)                                      # half of the 4 beats
    assert all(60 <= v <= 63 for v in colours(host).values()), colours(host)
    at_beat(host, 4.0)
    for o in OUTPUTS:
        frame = host.sent_frame(o)
        assert (frame[..., :3] == 0).all() and (frame[..., 3] == 255).all(), o      # opaque black
    assert host.apply_control_message("/lumensynth/blackout", [])
    at_beat(host, 6.0)
    assert all(60 <= v <= 63 for v in colours(host).values())
    at_beat(host, 8.0)
    assert set(colours(host).values()) == {124}


def test_the_patch_its_previews_and_viewers_keep_running(host):
    host.apply_control_message("/lumensynth/blackout", [1])
    at_beat(host, 4.0)
    assert host.sent_frame("out1")[..., :3].max() == 0
    for iid in ("flat1", "out1"):                           # what a Viewer or a preview of them shows
        assert host.read_output(iid)[..., 0].max() == pytest.approx(0.2, abs=1e-3), iid


def test_a_transparent_picture_fades_to_opaque_black(ctx, tmp_path):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(), platform="win32",
              folder=str(tmp_path)) as h:
        patch = every_output()
        patch["instances"][0]["params"]["coverage"] = 0.0
        h.load_patch(patch)
        h.set_time(0.0)
        h.apply_control_message("/lumensynth/blackout", [1])
        at_beat(h, 2.0)
        assert 126 <= h.sent_frame("out1")[0, 0, 3] <= 129     # half way: half covered, black
        at_beat(h, 4.0)
        assert (h.sent_frame("out1") == [0, 0, 0, 255]).all()


def test_the_setting_sets_its_beats_and_zero_cuts(host, tmp_path):
    assert host.set_blackout({"beats": 0}) == {"beats": 0.0}
    assert (tmp_path / "blackout.json").exists()
    host.apply_control_message("/lumensynth/blackout", [1])
    at_beat(host, 0.0)
    assert set(colours(host).values()) == {0}
    with pytest.raises(ValueError):
        host.set_blackout({"beats": 100})


# --- Each way of toggling it

def test_the_osc_address_toggles_sets_and_refuses_what_isnt_on_or_off(host):
    assert host.apply_control_message("/lumensynth/blackout", []) and host.blackout.on
    assert host.apply_control_message("/lumensynth/blackout", []) and not host.blackout.on
    assert host.apply_control_message("/lumensynth/blackout", [1]) and host.blackout.on
    assert host.apply_control_message("/lumensynth/blackout", [1.0]) and host.blackout.on   # TouchOSC's
    assert host.apply_control_message("/lumensynth/blackout", [0.0]) and not host.blackout.on
    assert host.apply_control_message("/lumensynth/blackout", [True]) and host.blackout.on   # OSCQuery's T
    assert host.apply_control_message("/lumensynth/blackout", [False]) and not host.blackout.on
    for bad in ([2], [0.5], ["on"], [1, 0]):
        assert not host.apply_control_message("/lumensynth/blackout", bad), bad
    assert host.apply_control_messages([("/lumensynth/blackout", [])]) == [True]    # OSC's path
    assert host.blackout.on


def test_feedback_and_the_status_say_where_it_is_and_the_patch_never_keeps_it(host):
    assert dict(host.controls())["/lumensynth/blackout"] == [0]
    host.apply_control_message("/lumensynth/blackout", [1])
    assert dict(host.controls())["/lumensynth/blackout"] == [1]
    at_beat(host, 1.0)
    assert host.status()["blackout"] == {"on": True, "level": pytest.approx(0.75), "fading": True, "beats": 4.0}
    assert "blackout" not in host.patch()
    host.load_patch(host.patch())                           # it is the host's, not the patch's
    assert host.blackout.on


def test_a_full_screen_windows_ctrl_shift_b_reaches_the_host(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(), platform="win32") as h:
        h.load_patch({"format": 1, "instances": [{"id": "out1", "module": "video_out"}], "wires": []})
        h.sends.screens.on_blackout()                       # Ctrl+Shift+B on a Full Screen window
        assert h.blackout.on
        h.sends.screens.on_blackout()
        assert not h.blackout.on


def test_the_touchosc_layout_has_a_blackout_button():
    found = [(type_, msgs) for type_, name, msgs, _, _ in controls() if name == "blackout"]
    assert found, "no blackout control in the layout"
    type_, msgs = found[0]
    assert type_ == "BUTTON"
    # a press toggles it; the host's feedback (1 on) lights it red
    assert [(m["path"], m["send"], m["receive"]) for m in msgs] == [("/lumensynth/blackout", True, False),
                                                                      ("/lumensynth/blackout", False, True)]
    script = prop_of("blackout", "script")
    assert "onReceiveOSC" in script and 'path ~= "/lumensynth/blackout"' in script   # not another's feedback
