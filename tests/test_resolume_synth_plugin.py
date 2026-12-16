"""Moire Synth plugin seam: the built MoireSynth plugin, driven through its FFGL entry
point the way Resolume does: its parameter names (which Resolume turns into OSC
addresses), its groups, and rates that follow Resolume's beat clock.

Needs the built plugin (python tools/build_ffgl.py, which CI runs on Windows first, or set
MOIRE_FFGL_SYNTH) and an OpenGL 4.1 context, so it skips without them."""
import ctypes
import os
import struct

import numpy as np
import pytest

from test_resolume_plugin import FF_GET_INFO
from test_resolume_plugin import FF_GET_NUM_PARAMETERS
from test_resolume_plugin import ROOT
from test_resolume_plugin import Host
from test_resolume_plugin import moderngl
from test_resolume_plugin import moire_studio

PLUGIN = os.environ.get("MOIRE_FFGL_SYNTH") or os.path.join(ROOT, "build", "ffgl", "moire", "Release", "MoireSynth.dll")
CARRIER = ["pattern", "spacing", "weight", "count", "spin", "angle", "drift", "x", "y"]
NAMES = ([f"a_{n}" for n in CARRIER] + [f"b_{n}" for n in CARRIER]
         + ["mix_mode", "mix_depth", "motion_slew", "motion_sync", "motion_morph", "motion_smooth",
            "look_style", "look_soft", "look_palette", "look_cycles", "look_drift",
            "look_color", "look_color_green", "look_color_blue", "look_bg",
            "a_zoom", "a_curl", "b_zoom", "b_curl"])     # added later go last: saved decks keep their indices
PARAM = {n: i for i, n in enumerate(NAMES)}
A_ONLY, PER_BEAT = 6, 1


@pytest.fixture
def host():
    if not os.path.exists(PLUGIN):
        pytest.skip(f"plugin not built: {PLUGIN}")
    try:
        h = Host(PLUGIN, 256, 256, PARAM)
    except moderngl.Error as e:
        pytest.skip(f"no OpenGL 4.1 context: {e}")
    yield h
    h.close()


def lines_on_black(host, **extra):
    """A alone: white lines 24 px apart on black, standing still."""
    for name, value in {"a_pattern": 0, "a_spacing": 24, "a_weight": 0.5, "a_spin": 0, "a_angle": 0,
                        "a_drift": 0, "a_x": 0, "a_y": 0, "mix_mode": A_ONLY, "look_style": 0, "look_soft": 0,
                        "look_palette": 0, "look_bg": 1, "motion_morph": 0, "motion_smooth": 0, **extra}.items():
        host.set(name, value)


def coverage(frame):
    return frame[..., 0] / 255.0


def start_beat_clock(host):
    """Two frames at the start of a bar, so the plugin knows the host sends a beat clock."""
    for bar in (0.0, 0.001):
        host.beat(120.0, bar)
        host.draw()


def play_beats(host, beats, start=0.001):
    """Frames a quarter of a beat apart, from bar phase `start`; returns the last frame."""
    for step in range(1, int(beats * 4) + 1):
        host.beat(120.0, (start + step / 16) % 1.0)
        frame = host.draw()
    return frame


def play_one_beat(host):
    return play_beats(host, 1)


def app(kind, count=1):
    return moire_studio.render_pattern(kind, 256, 24.0, 0.5, count, 256)


def off(frame, kind):
    """Mean difference from the app's pattern."""
    return np.abs(coverage(frame) - app(kind)).mean()


def test_plugin_describes_itself_as_the_moire_synth_source(host):
    info = ctypes.string_at(host.call(FF_GET_INFO), 32)
    assert info[8:12] == b"MMSS"
    assert info[12:28].rstrip(b"\0") == b"Moire Synth"
    assert struct.unpack_from("<I", info, 28)[0] == 1           # FF_SOURCE


def test_parameter_names_read_as_osc_paths(host):
    # These names are what compositions save and OSC addresses are built from: renaming one breaks shows.
    assert host.result(FF_GET_NUM_PARAMETERS) == len(NAMES)
    assert [host.name(i) for i in range(len(NAMES))] == NAMES


def test_look_colour_says_which_palettes_use_it(host):
    assert [host.display(PARAM[n]) for n in ("look_color", "look_color_green", "look_color_blue")] == [
        "Look Color red (Solid, Tinted)", "Look Color green (Solid, Tinted)", "Look Color blue (Solid, Tinted)"]


def test_parameters_sit_in_groups_named_like_their_prefix(host):
    groups = {"a": "Carrier A", "b": "Carrier B", "mix": "Mix", "motion": "Motion", "look": "Look"}
    assert [host.group(i) for i in range(len(NAMES))] == [groups[n.split("_")[0]] for n in NAMES]


def test_plugin_draws_carrier_a_like_the_app(host):
    lines_on_black(host, a_pattern=2)                # concentric circles
    frame = host.draw()
    assert (frame[..., 3] == 255).all()
    assert np.abs(coverage(frame) - moire_studio.render_pattern("circles", 256, 24.0, 0.5, 1, 256)).mean() < 0.01


def test_spin_per_beat_turns_a_quarter_in_one_beat_of_the_hosts_clock(host):
    lines_on_black(host, motion_sync=PER_BEAT, motion_slew=0)
    start_beat_clock(host)
    host.set("a_spin", 90)                          # degrees per beat
    frame = play_one_beat(host)
    upright = moire_studio.render_pattern("lines", 256, 24.0, 0.5, 1, 256)
    assert np.abs(coverage(frame) - upright.T).mean() < 0.02   # vertical lines now lie flat


def test_drift_per_beat_moves_the_lines_on(host):
    lines_on_black(host, motion_sync=PER_BEAT, motion_slew=0)
    start_beat_clock(host)
    host.set("a_drift", 0.5)                        # half a line per beat
    frame = play_one_beat(host)
    upright = moire_studio.render_pattern("lines", 256, 24.0, 0.5, 1, 256)
    assert np.abs(coverage(frame) - (1 - upright)).mean() < 0.02   # lines where the gaps were


@pytest.mark.timing      # the glide runs in real time: a loaded machine's frames are further apart
def test_glide_eases_into_a_new_speed_instead_of_snapping(host):
    lines_on_black(host, motion_sync=PER_BEAT, motion_slew=5)
    start_beat_clock(host)
    host.set("a_spin", 90)
    frame = play_one_beat(host)                     # milliseconds of real time: barely under way
    upright = moire_studio.render_pattern("lines", 256, 24.0, 0.5, 1, 256)
    assert np.abs(coverage(frame) - upright).mean() < 0.05


def test_a_pattern_change_morphs_over_the_morph_time(host):
    lines_on_black(host, motion_sync=PER_BEAT, motion_morph=1)     # morph over one beat
    start_beat_clock(host)
    host.set("a_pattern", 2)                                         # lines -> circles
    halfway = play_beats(host, 0.5)
    assert off(halfway, "lines") > 0.1 and off(halfway, "circles") > 0.1   # neither yet: on its way
    done = play_beats(host, 0.75, start=0.001 + 0.5 / 4)
    assert off(done, "circles") < 0.01


def test_a_change_during_a_morph_waits_then_goes_to_the_newest(host):
    lines_on_black(host, motion_sync=PER_BEAT, motion_morph=1)
    start_beat_clock(host)
    host.set("a_pattern", 2)                                         # circles...
    play_beats(host, 0.25)
    host.set("a_pattern", 13)                                        # ...squares, then hexagons, mid-morph
    play_beats(host, 0.25, start=0.001 + 1 / 16)
    host.set("a_pattern", 15)
    first = play_beats(host, 0.5, start=0.001 + 2 / 16)
    assert off(first, "circles") < 0.01                              # the first morph finished undisturbed
    last = play_beats(host, 1.25, start=0.001 + 4 / 16)
    assert off(last, "concentric_hexagons") < 0.01                   # straight on to the newest


@pytest.mark.timing      # the smoothing runs in real time: a loaded machine's frames are further apart
def test_an_offset_jump_is_smoothed(host):
    lines_on_black(host, motion_smooth=0.5)
    host.draw()
    host.set("a_x", 12 / 128)                                        # half a cycle to the right, all at once
    frame = host.draw()                                              # a few ms later: barely moved
    assert off(frame, "lines") < 0.1


def test_no_smoothing_follows_at_once(host):
    lines_on_black(host)                                             # smoothing 0, e.g. for tight LFOs
    host.draw()
    host.set("a_x", 12 / 128)                                        # half a cycle: lines where the gaps were
    frame = host.draw()
    assert np.abs(coverage(frame) - (1 - app("lines"))).mean() < 0.02


def test_carrier_zoom_and_clockwise_curl_draw_like_the_app(host):
    lines_on_black(host, a_pattern=5, a_count=3, a_zoom=1.8, a_curl=1)     # spiral, clockwise
    frame = host.draw()
    want = moire_studio.render_pattern("spiral", 256, 24.0, 0.5, 3, 256, zoom=1.8, bend=-1.0)
    assert np.abs(coverage(frame) - want).mean() < 0.01
