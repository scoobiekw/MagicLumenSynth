"""NDI In's PTZ control (scoobiekw/MagicLumenSynth#338; ndi_ptz.py): the calls it makes on a
stand-in for a receiver's PTZ (ndi_receive.Ptz), from its moving without I/O (ndi_ptz.Control), through its
Worker (coalesced, rate-limited, Stop first), and through the headless Host with a stand-in NDI
receiver.

Expected calls and their arguments come from cyndilib 0.1.4's PTZ methods (receiver.pyx): pan
and tilt -1..1 (left, down), zoom 0..1 (wide), set_focus 0 at infinity, pan_and_tilt's pan speed
+1 to the left, focus speed +1 in (near), presets 0..99, a Recall's speed 0..1. The real camera
is checked by hand (its NDI|HX source), never with Store."""
import json
import os
import sys
import threading
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ndi_ptz  # noqa: E402
from lumensynth.ndi_ptz import REPEAT  # noqa: E402
from lumensynth.ndi_ptz import TOP  # noqa: E402
from lumensynth.ndi_ptz import Control  # noqa: E402
from lumensynth.ndi_ptz import Worker  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.receives import NdiReceiver  # noqa: E402
from lumensynth.receives import Receives  # noqa: E402

FULL = {"pan": (-1.0, 1.0), "tilt": (-1.0, 1.0), "zoom": (0.0, 1.0)}


def params(**changes):
    p = {"pan": 0.0, "tilt": 0.0, "zoom": 0.0, "pan_mode": "position", "tilt_mode": "position",
         "zoom_mode": "position", "pan_speed": 0.0, "tilt_speed": 0.0, "zoom_speed": 0.0,
         "focus_mode": "auto", "focus": 0.5, "focus_speed": 0.0, "exposure": "auto", "gain": 0.0,
         "shutter": 0.5, "iris": 0.5, "white_balance": "auto", "white_balance_one_push": 0,
         "red_gain": 0.5, "blue_gain": 0.5, "preset": 0.0, "recall": 0, "store": 0,
         "max_speed": 0.25, "stop": 0, "command_rate": 20.0}
    p.update(changes)
    return p


def started(**at):
    """A Control that has connected with the parameters `at`."""
    c = Control()
    assert c.step(params(**at), FULL, 0.0, 0.0).commands == {}
    return c


# ---------------------------------------------------------------- moving, without I/O

def test_a_new_ndi_in_moves_the_camera_by_speed_by_default():
    """The Tongveo's NDI|HX source answers set_pan_and_tilt_values true and doesn't move, but for
    (0, 0), home (scoobiekw/MagicLumenSynth#668): NDI In's pan, tilt and zoom start in speed mode,
    so its pan and tilt speeds move the camera with NDI's speed command, the one cameras take."""
    folder = os.path.join(os.path.dirname(ndi_ptz.__file__), "modules", "ndi_in", "manifest.json")
    with open(folder, encoding="utf-8") as f:
        defaults = {p["id"]: p.get("default", 0) for p in json.load(f)["parameters"]}
    assert [defaults[f"{a}_mode"] for a in ("pan", "tilt", "zoom")] == ["speed"] * 3
    at = {k: v for k, v in defaults.items() if k in params()}
    c = started(**at)
    m = c.step(params(**{**at, "pan": 0.5, "tilt": 0.3}), FULL, 0.02, 0.02)       # a position: no absolute move
    assert "set_pan_and_tilt_values" not in [method for method, _ in m.commands.values()]
    m = c.step(params(**{**at, "pan_speed": 1.0}), FULL, 0.02, 0.04)
    assert m.commands["pan_tilt"] == ("pan_and_tilt", (-defaults["max_speed"], 0.0))    # NDI: +pan is left
    assert c.step(params(**at), FULL, 0.02, 0.06).commands["pan_tilt"] == ("pan_and_tilt", (0.0, 0.0))   # let go: stop

def test_connecting_sends_nothing():
    c = started(pan=0.4, zoom=0.7, focus_mode="manual", exposure="manual", white_balance="indoor")
    assert c.step(params(pan=0.4, zoom=0.7, focus_mode="manual", exposure="manual", white_balance="indoor"),
                  FULL, 0.02, 0.02).commands == {}


def test_a_speed_left_on_in_a_patch_is_zeroed_as_it_connects():
    m = Control().step(params(pan_mode="speed", pan_speed=-0.09, focus_mode="manual", focus_speed=-1.0), FULL, 0.0, 0.0)
    assert m.commands == {} and m.adopt == {"pan_speed": 0.0, "focus_speed": 0.0}


def test_a_speed_left_on_stops_at_about_the_end_of_its_range_until_it_is_let_go_or_turned():
    at = {"pan_mode": "speed", "tilt_mode": "speed", "zoom_mode": "speed", "focus_mode": "manual"}
    c, on = started(**at), {**at, "pan_speed": -0.1, "focus_speed": -1.0}
    last, sent = {}, 0
    for n in range(1, 10 * 500):
        got = c.step(params(**on), FULL, 0.1, n / 10).commands
        last.update({k: (n / 10, args) for k, (_, args) in got.items()})
        sent += n > 4600 and len(got)
    assert last["pan_tilt"][1] == (0.0, 0.0) and last["pan_tilt"][0] == pytest.approx(120, abs=1)
    assert last["focus_speed"][1] == (0.0,) and last["focus_speed"][0] == pytest.approx(450, abs=1) and not sent
    m = c.step(params(**{**on, "pan_speed": 0.1}), FULL, 0.1, 501.0)
    assert m.commands["pan_tilt"][1][0] < 0                 # the other way is free (NDI: +pan is left)


def test_the_first_move_goes_straight_there_once_pan_and_tilt_are_both_set():
    c = started()
    m = c.step(params(pan=0.5, tilt=-0.25), FULL, 0.02, 0.02)
    assert m.commands == {"pan_tilt": ("set_pan_and_tilt_values", (0.5, -0.25))}


def test_pan_waits_for_tilt_while_tilts_position_isnt_known():
    c = started(tilt=0.3)                                                  # tilt 0.3: stale, not where the camera is
    assert c.step(params(pan=0.5, tilt=0.3), FULL, 0.02, 0.0).commands == {}   # never sends tilt 0.3
    assert c.waiting == {"tilt"}
    m = c.step(params(pan=0.5, tilt=-0.1), FULL, 0.02, 0.1)               # tilt set: both go
    assert m.commands == {"pan_tilt": ("set_pan_and_tilt_values", (0.5, -0.1))}
    assert c.waiting == set()


def test_position_glides_within_max_speed():
    c = started()
    c.step(params(pan=0.1, tilt=0.2), FULL, 0.02, 0.0)          # known now: 0.1, 0.2
    m = c.step(params(pan=0.9, tilt=0.2, max_speed=0.5), FULL, 0.1, 0.1)
    step = 0.5 * TOP["pan"] * 0.1                               # max_speed x the nominal top, a tenth of a second
    assert m.commands["pan_tilt"] == ("set_pan_and_tilt_values", (pytest.approx(0.1 + step), 0.2))
    for k in range(40):
        m = c.step(params(pan=0.9, tilt=0.2, max_speed=0.5), FULL, 0.1, 0.2 + k / 10)
    assert c.cmd["pan"] == 0.9 and m.commands == {}             # there, and nothing more to send


def test_position_keeps_inside_the_range():
    c = started()
    narrow = {**FULL, "pan": (-0.2, 0.3), "zoom": (0.1, 0.6)}
    m = c.step(params(pan=1.0, tilt=0.5, zoom=0.9), narrow, 0.02, 0.02)
    assert m.commands == {"pan_tilt": ("set_pan_and_tilt_values", (0.3, 0.5)), "zoom": ("set_zoom_level", (0.6,))}


def test_speed_mode_drives_with_ndis_signs_repeats_and_stops_on_release():
    c = started(pan_mode="speed", tilt_mode="speed")
    m = c.step(params(pan_mode="speed", tilt_mode="speed", pan_speed=1.0, tilt_speed=-1.0, max_speed=0.5), FULL, 0.02, 1.0)
    assert m.commands == {"pan_tilt": ("pan_and_tilt", (-0.5, -0.5))}     # right is NDI's -1
    held = params(pan_mode="speed", tilt_mode="speed", pan_speed=1.0, tilt_speed=-1.0, max_speed=0.5)
    assert c.step(held, FULL, 0.02, 1.0 + REPEAT / 2).commands == {}
    assert c.step(held, FULL, 0.02, 1.0 + REPEAT).commands == {"pan_tilt": ("pan_and_tilt", (-0.5, -0.5))}
    m = c.step(params(pan_mode="speed", tilt_mode="speed", pan_speed=0.01), FULL, 0.02, 2.0)   # in the deadzone
    assert m.commands == {"pan_tilt": ("pan_and_tilt", (0.0, 0.0))}
    assert c.step(params(pan_mode="speed", tilt_mode="speed"), FULL, 0.02, 3.0).commands == {}


def test_the_smallest_push_moves_pan_and_tilt_at_the_cameras_slowest():
    """Below NDI 0.02 the Tongveo's head doesn't move (0.01 still, 0.02 its slowest, #676), so a
    pan or tilt speed just past the deadzone sends 0.02, a full one max_speed, and between them
    the speed grows with the push: the stick's low end moves the camera slowly, never not at all."""
    def sent(pan_speed, tilt_speed=0.0, max_speed=0.25):
        c = started(pan_mode="speed", tilt_mode="speed")
        m = c.step(params(pan_mode="speed", tilt_mode="speed", pan_speed=pan_speed, tilt_speed=tilt_speed,
                          max_speed=max_speed), FULL, 0.02, 1.0)
        return m.commands["pan_tilt"][1]
    assert sent(-0.021) == pytest.approx((0.02, 0.0), abs=1e-3)     # right, at the slowest it moves
    assert sent(0.0, 0.021) == pytest.approx((0.0, 0.02), abs=1e-3)  # up
    assert sent(0.05) == pytest.approx((-0.0272, 0.0), abs=1e-3)     # 0.02 + (0.03/0.98) x 0.23
    assert sent(1.0) == (-0.25, 0.0) and sent(0.0, -1.0, max_speed=0.5) == (0.0, -0.5)
    pushes = [0.03, 0.1, 0.3, 0.6, 0.9]
    assert [-sent(p)[0] for p in pushes] == sorted(-sent(p)[0] for p in pushes)
    assert sent(0.5, max_speed=0.01) == (-0.01, 0.0)                 # a max_speed under the slowest still caps it


def test_after_a_pan_drive_a_tilt_change_never_sends_pan_back():
    c = started()
    c.step(params(pan=0.2, tilt=0.1), FULL, 0.02, 0.0)                     # both known
    m = c.step(params(pan=0.2, tilt=0.1, pan_mode="speed", pan_speed=1.0), FULL, 0.02, 0.1)   # the stick
    assert m.commands == {"pan_tilt": ("pan_and_tilt", (-0.25, 0.0))}
    m = c.step(params(pan=0.2, tilt=0.4, pan_mode="speed", pan_speed=1.0), FULL, 0.02, 0.15)
    assert m.commands == {}                                                # tilt waits while pan drives
    m = c.step(params(pan=0.2, tilt=0.4, pan_mode="speed"), FULL, 0.02, 0.2)   # released: only the stop
    assert m.commands == {"pan_tilt": ("pan_and_tilt", (0.0, 0.0))}
    for t in (0.3, 0.4):                                                   # back to position: pan 0.2 is stale
        assert c.step(params(pan=0.2, tilt=0.4), FULL, 0.02, t).commands == {}
    assert c.waiting == {"pan"}
    m = c.step(params(pan=0.6, tilt=0.4), FULL, 0.02, 0.5)                # pan set: both go, straight there
    assert m.commands == {"pan_tilt": ("set_pan_and_tilt_values", (0.6, 0.4))}


def test_zoom_in_both_modes():
    c = started()
    assert c.step(params(zoom=0.4), FULL, 0.02, 0.0).commands == {"zoom": ("set_zoom_level", (0.4,))}
    m = c.step(params(zoom_mode="speed", zoom_speed=-1.0, max_speed=0.5), FULL, 0.02, 0.1)
    assert m.commands == {"zoom": ("zoom", (-0.5,))}                       # out, at max speed
    assert c.step(params(zoom_mode="speed"), FULL, 0.02, 0.2).commands == {"zoom": ("zoom", (0.0,))}


def test_each_setting_makes_its_call():
    c = started()
    steps = [(dict(focus_mode="manual", focus=0.25), {"focus": ("set_focus", (0.75,))}),     # NDI: 0 is far
             (dict(focus_mode="manual", focus=1.0), {"focus": ("set_focus", (0.0,))}),
             (dict(focus_mode="manual", focus=1.0, focus_speed=-1.0), {"focus_speed": ("focus", (1.0,))}),  # near
             (dict(focus_mode="auto", focus=1.0), {"focus": ("autofocus", ())}),
             (dict(exposure="manual", iris=0.2, gain=0.3, shutter=0.4), {"exposure": ("set_exposure_fine", (0.2, 0.3, 0.4))}),
             (dict(exposure="manual", iris=0.2, gain=0.6, shutter=0.4), {"exposure": ("set_exposure_fine", (0.2, 0.6, 0.4))}),
             (dict(exposure="auto"), {"exposure": ("exposure_auto", ())}),
             (dict(white_balance="outdoor"), {"white_balance": ("white_balance_outdoor", ())}),
             (dict(white_balance="manual", red_gain=0.7), {"white_balance": ("set_white_balance", (0.7, 0.5))}),
             (dict(white_balance="one_push"), {}),                                          # waits for its button
             (dict(white_balance="one_push", white_balance_one_push=1), {"white_balance_one_push": ("white_balance_oneshot", ())})]
    for k, (changes, want) in enumerate(steps):
        m = c.step(params(**changes), FULL, 0.02, k)
        assert {kind: call for kind, call in m.commands.items() if kind != "focus_speed" or "focus_speed" in want} == want, changes


def run_until_still(c, at, now, frames=6000):
    """Step `c` at 60 frames a second with parameters `at` until its zoom and focus rest: ({kind: signed
    seconds it was driven}, the calls, the time then)."""
    went, calls, going = {"zoom": 0.0, "focus_speed": 0.0}, [], {}
    for _ in range(frames):
        now += 1 / 60
        for kind, (method, args) in c.step(at, FULL, 1 / 60, now).commands.items():
            calls.append((method, args))
            going[kind] = args[0] if kind in went else 0.0
        for kind in went:
            went[kind] += (going.get(kind, 0.0) > 0) / 60 - (going.get(kind, 0.0) < 0) / 60
        if not c.driving and abs(c.runs["zoom"]) < 0.01 and abs(c.runs["focus"]) < 0.0003 and c.refocus is None:
            break
    return went, calls, now


SPEEDS = {"pan_mode": "speed", "tilt_mode": "speed", "zoom_mode": "speed"}


def test_a_zoom_set_in_speed_mode_is_run_for_the_time_the_turn_takes():
    """scoobiekw/MagicLumenSynth#865: the Tongveo ignores set_zoom_level, so a wheel's zoom is run by
    speed: at NDI 0.25 its zoom goes 0.093 of the range a second, both ways, and no absolute call goes."""
    c, at = started(**SPEEDS, zoom=0.2), params(**SPEEDS, zoom=0.5)
    went, calls, now = run_until_still(c, at, 0.0)
    assert went["zoom"] == pytest.approx(0.3 / 0.093, abs=0.05)
    assert set(calls) == {("zoom", (0.25,)), ("zoom", (0.0,))} and calls[-1] == ("zoom", (0.0,))
    went, calls, now = run_until_still(c, params(**SPEEDS, zoom=0.4), now)
    assert went["zoom"] == pytest.approx(-0.1 / 0.093, abs=0.05) and calls[0] == ("zoom", (-0.25,))


def test_a_run_turned_back_stops_before_it_goes_the_other_way_and_small_turns_add_up():
    c, now = started(**SPEEDS, zoom=0.5), 0.0
    for k in range(30):                                                     # half a second towards 0.9
        now += 1 / 60
        c.step(params(**SPEEDS, zoom=0.9), FULL, 1 / 60, now)
    went, calls, now = run_until_still(c, params(**SPEEDS, zoom=0.45), now)
    assert calls[0] == ("zoom", (0.0,)) and calls[1] == ("zoom", (-0.25,))
    assert went["zoom"] == pytest.approx(-(0.05 / 0.093 + 0.5), abs=0.08)       # back over what it went, and on
    moved = 0
    for k in range(1, 11):                                                  # ten turns, each too short to run alone
        went, calls, now = run_until_still(c, params(**SPEEDS, zoom=0.45 + 0.005 * k), now, frames=20)
        moved += went["zoom"]
    went, _, _ = run_until_still(c, params(**SPEEDS, zoom=0.5), now)
    assert moved + went["zoom"] == pytest.approx(0.05 / 0.093, abs=0.17)


def test_a_focus_set_in_speed_mode_is_run_at_the_one_speed_the_camera_takes():
    """The Tongveo's focus moves at NDI 0.5 alone, 0.00226 of its range a second; far is NDI's + on it.
    In auto a turn does nothing, then or later."""
    c = started(**SPEEDS, focus=0.5)
    assert run_until_still(c, params(**SPEEDS, focus=0.8), 0.0, 30)[1] == []
    at = params(**SPEEDS, focus=0.8, focus_mode="manual")
    went, calls, now = run_until_still(c, at, 1.0)                         # manual: a touch of it holds the focus
    assert set(calls) == {("focus", (0.5,)), ("focus", (0.0,))} and abs(went["focus_speed"]) < 0.25
    went, calls, now = run_until_still(c, {**at, "focus": 0.79}, now)
    assert went["focus_speed"] == pytest.approx(-0.01 / 0.00226, abs=0.3) and calls[-1] == ("focus", (0.0,))   # near
    went, calls, now = run_until_still(c, {**at, "focus": 0.8, "zoom": 0.1}, now)
    assert not {"set_focus", "set_zoom_level"} & {method for method, _ in calls}
    assert went["focus_speed"] == pytest.approx(0.01 / 0.00226, abs=0.5)
    went, calls, now = run_until_still(c, {**at, "focus": 0.8, "zoom": 0.2}, now)
    last_zoom = max(k for k, (method, _) in enumerate(calls) if method == "zoom")
    assert ("focus", (0.5,)) in calls[last_zoom:]                          # a zoom turns autofocus on: held again after


def test_a_switch_to_position_mode_after_a_turn_moves_nothing_by_itself():
    c, at = started(**SPEEDS, focus_mode="manual"), params(**SPEEDS, focus_mode="manual", zoom=0.3, focus=0.51)
    _, _, now = run_until_still(c, at, 0.0)
    there = {**at, "zoom_mode": "position"}
    assert c.step(there, FULL, 0.02, now + 0.02).commands == {}
    assert c.step({**there, "zoom": 0.4, "focus": 0.6}, FULL, 0.02, now + 0.04).commands == {
        "zoom": ("set_zoom_level", (0.4,)), "focus": ("set_focus", (0.4,))}


def test_a_hang_in_a_run_counts_only_until_the_worker_stops_the_lens():
    c, at = started(**SPEEDS), params(**SPEEDS, zoom=0.5)
    c.step(at, FULL, 1 / 60, 1 / 60)
    left = c.runs["zoom"]
    c.step(at, FULL, 0.05, 5.0)
    assert left - c.runs["zoom"] == pytest.approx(0.093 * ndi_ptz.LEFT)


def test_a_hand_over_before_the_source_connects_leaves_nothing_behind():
    c, at = Control(), params(**SPEEDS, focus_mode="manual")
    c.sync({"focus_mode": "manual"})
    c.step(at, FULL, 1 / 60, 0.0)
    c.step({**at, "focus_mode": "auto"}, FULL, 1 / 60, 0.1)
    assert run_until_still(c, at, 0.2)[1][0] == ("focus", (0.5,))           # Manual holds the focus


def test_in_speed_mode_the_shutter_goes_the_tongveos_way_round():
    """NDI says 0 is slow; the Tongveo takes 0 for its fastest (raw 27) and 1 for its slowest (7)."""
    c = started(**SPEEDS)
    m = c.step(params(**SPEEDS, exposure="manual", iris=0.2, gain=0.3, shutter=0.9), FULL, 0.02, 0.02)
    method, args = m.commands["exposure"]
    assert method == "set_exposure_fine" and args == pytest.approx((0.2, 0.3, 0.1))


def test_a_hand_over_takes_the_exposure_without_sending_it():
    c, at = started(**SPEEDS), params(**SPEEDS, exposure="manual", iris=0.2, gain=0.3, shutter=0.4)
    c.sync({n: at[n] for n in ("exposure", "iris", "gain", "shutter")})
    assert c.step(at, FULL, 0.02, 0.02).commands == {}
    m = c.step({**at, "gain": 0.6}, FULL, 0.02, 0.04)
    assert m.commands["exposure"][1] == pytest.approx((0.2, 0.6, 0.6))
    assert "exposure" in c.step({**at, "gain": 0.3}, FULL, 0.02, 0.06).commands         # back: a change too
    c.sync({"gain": 0.8})
    assert "exposure" in c.step({**at, "gain": 0.5}, FULL, 0.02, 0.08).commands         # set again before it was seen
    assert "exposure" in c.step({**at, "gain": 0.8}, FULL, 0.02, 0.10).commands


def test_a_hand_over_takes_the_white_balance_without_sending_it():
    c, at = started(**SPEEDS), params(**SPEEDS, white_balance="manual", red_gain=0.2, blue_gain=0.8)
    c.sync({n: at[n] for n in ("white_balance", "red_gain", "blue_gain")})
    assert c.step(at, FULL, 0.02, 0.02).commands == {}
    assert c.step({**at, "red_gain": 0.3}, FULL, 0.02, 0.04).commands == {
        "white_balance": ("set_white_balance", (0.3, 0.8))}


def test_stop_auto_a_recall_and_a_sync_end_a_run():
    for end in ("stop", "auto", "recall", "sync"):
        c = started(**SPEEDS, focus_mode="manual")
        at = params(**SPEEDS, focus_mode="manual", zoom=1.0, focus=1.0)
        for k in range(1, 20):
            c.step(at, FULL, 1 / 60, k / 60)
        assert set(c.driving) == {"zoom", "focus_speed"}
        if end == "stop":
            c.stop(FULL)
        elif end == "auto":
            at = {**at, "focus_mode": "auto"}
        elif end == "recall":
            at = {**at, "recall": 1}
        else:
            c.sync({"zoom": 0.4})
            at = {**at, "zoom": 0.4}
        for k in range(20, 24):
            c.step(at, FULL, 1 / 60, k / 60)
        assert "focus_speed" not in c.driving and (end == "auto" or "zoom" not in c.driving), end


def test_recall_and_store_take_the_preset_and_a_recall_loses_the_position():
    c = started()
    c.step(params(pan=0.5, tilt=0.1), FULL, 0.02, 0.0)
    m = c.step(params(pan=0.5, tilt=0.1, preset=7.0, recall=1, max_speed=0.4), FULL, 0.02, 0.1)
    assert m.commands == {"recall": ("recall_preset", (7, 0.4))}           # at max speed
    assert c.step(params(pan=0.5, tilt=0.1, preset=7.0, recall=1), FULL, 0.02, 0.2).commands == {}   # not pulled back
    m = c.step(params(pan=0.5, tilt=0.3, preset=7.0, recall=1), FULL, 0.02, 0.25)
    assert m.commands == {} and c.waiting == {"pan"}                       # tilt alone would undo the preset's pan
    m = c.step(params(pan=0.5, preset=120.0, recall=1, store=1), FULL, 0.02, 0.3)
    assert m.commands == {"store": ("store_preset", (99,))}                # NDI's presets end at 99


def test_stop_halts_at_once_and_positions_keep_what_was_last_sent():
    c = started(zoom_mode="speed")
    c.step(params(zoom_mode="speed", pan=0.1, tilt=0.2), FULL, 0.02, 0.0)
    c.step(params(zoom_mode="speed", pan=0.9, tilt=0.2, zoom_speed=1.0), FULL, 0.1, 0.1)   # gliding, and zooming
    m = c.stop(FULL)
    assert m.urgent == [("pan_tilt", "pan_and_tilt", (0.0, 0.0)), ("zoom", "zoom", (0.0,)), ("focus_speed", "focus", (0.0,))]
    assert m.adopt["pan"] == pytest.approx(0.1 + 0.25 * TOP["pan"] * 0.1) and m.adopt["zoom_speed"] == 0.0
    assert "zoom" not in m.adopt                                           # driven: not known
    after = params(zoom_mode="speed", **m.adopt)
    assert c.step(after, FULL, 0.02, 0.2).commands == {}                   # stays stopped


# ---------------------------------------------------------------- the worker, on a stand-in

class FakePtz:
    """Stands in for a receiver's PTZ (ndi_receive.Ptz): records each call; those in `refuse` answer False
    (the SDK's "not supported"), the rest True."""

    def __init__(self, refuse=()):
        self.calls, self.refuse, self.lock = [], set(refuse), threading.Lock()

    def __getattr__(self, method):
        if method.startswith("_"):
            raise AttributeError(method)

        def call(*args):
            with self.lock:
                self.calls.append((time.monotonic(), method, args))
            return method not in self.refuse
        return call

    def methods(self):
        with self.lock:
            return [(m, a) for _, m, a in self.calls]


def wait_for(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_the_worker_coalesces_and_keeps_to_the_rate():
    fake, w = FakePtz(), Worker(rate=10)
    try:
        w.target(fake)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 1.0:
            w.send("pan_tilt", "set_pan_and_tilt_values", (time.monotonic() - t0, 0.0))
            time.sleep(0.005)
        assert wait_for(lambda: not w.slots, 1.0)
        times = [t for t, _, _ in fake.calls]
        assert 5 <= len(times) <= 13                                       # 10 a second, not 200
        assert fake.calls[-1][2][0] > 0.9                                  # the newest value won
    finally:
        w.close()


def test_stop_goes_ahead_of_what_waits_and_closing_stops_the_camera():
    fake, w = FakePtz(), Worker(rate=1)
    try:
        w.target(fake)
        w.send("zoom", "set_zoom_level", (0.1,))
        assert wait_for(lambda: len(fake.calls) == 1, 1.0)                 # the beat is spent
        w.send("pan_tilt", "pan_and_tilt", (0.5, 0.0))
        w.urgent(ndi_ptz.STOPS, clear=("pan_tilt",))
        assert wait_for(lambda: len(fake.calls) == 4, 0.6)                 # at once, not a second later
        assert fake.methods()[1:] == [("pan_and_tilt", (0.0, 0.0)), ("zoom", (0.0,)), ("focus", (0.0,))]
    finally:
        w.close(last=ndi_ptz.STOPS)
    assert fake.methods()[-3:] == [("pan_and_tilt", (0.0, 0.0)), ("zoom", (0.0,)), ("focus", (0.0,))]
    assert ("pan_and_tilt", (0.5, 0.0)) not in fake.methods()              # dropped by the Stop


def test_a_drive_no_frame_asks_for_any_more_is_stopped():
    """scoobiekw/MagicLumenSynth#865: a speed drive goes on until a stop, and the frames send it: should
    they hang, or no longer reach NDI In, the Worker stops it itself. A position is left alone."""
    fake, w = FakePtz(), Worker(rate=50)
    try:
        w.target(fake)
        w.send("pan_tilt", "set_pan_and_tilt_values", (0.5, 0.5))
        for _ in range(6):                                                 # kept up: it goes on
            w.send("focus_speed", "focus", (0.5,))
            time.sleep(REPEAT)
        assert ("focus", (0.0,)) not in fake.methods()
        assert wait_for(lambda: fake.methods()[-1] == ("focus", (0.0,)), ndi_ptz.LEFT + 0.5)
        sent = len(fake.calls)
        time.sleep(0.3)
        assert len(fake.calls) == sent                                     # once
    finally:
        w.close()


def test_a_refused_call_marks_its_kind():
    fake, w = FakePtz(refuse={"set_exposure_fine"}), Worker(rate=50)
    try:
        w.target(fake)
        w.send("exposure", "set_exposure_fine", (0.5, 0.5, 0.5))
        w.send("zoom", "set_zoom_level", (0.5,))
        assert wait_for(lambda: len(fake.calls) == 2, 1.0)
        assert w.status()["refused"] == ["exposure"]
    finally:
        w.close()


# ---------------------------------------------------------------- NDI In through the Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class PtzFeed(CpuReceiver):
    """A stand-in NDI receiver: a grey picture, and a FakePtz while `ptz` is set (its source takes PTZ)."""

    def __init__(self, ptz):
        super().__init__()
        self.ptz, self.source, self.closed = ptz, "CAMERA (NDI|HX)", False

    def ptz_target(self):
        return self.ptz

    def latest(self):
        return np.full((2, 2, 4), 128, np.uint8)

    def close(self):
        self.closed = True
        self.release()


class Running:
    def __init__(self, ctx, ptz, **values):
        self.feed = PtzFeed(ptz)
        self.host = Host((8, 4), ctx=ctx, receivers=lambda system, name, options, receives: self.feed)
        self.t0 = time.monotonic()
        self.host.load_patch({"format": 3, "instances": [{"id": "in1", "module": "ndi_in", "params": values}], "wires": []})
        self.host.watch(["in1"])

    def run(self, seconds, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.host.set_time(time.monotonic() - self.t0)
            self.host.run_frame()
            if until is not None and until():
                return True
            time.sleep(1 / 120)
        return until is None

    def send(self, param, *args):
        self.host.apply_control_message(f"/lumensynth/in1/{param}", list(args))

    def value(self, pid):
        return self.host.graph.values(self.host.graph.instances["in1"])[pid]

    def report(self):
        return self.host.service("in1", "ndi").ptz.report()


@pytest.fixture
def running(ctx):
    made = []

    def make(ptz, **values):
        r = Running(ctx, ptz, **values)
        made.append(r)
        return r
    yield make
    for r in made:
        r.host.release()


def test_a_source_without_ptz_hides_the_controls_and_gets_no_calls(running):
    r = running(None)
    r.run(0.3)
    rep = r.report()
    assert rep["supported"] is False and "pan" in rep["params"] and "source" not in rep["params"]
    r.send("pan", 0.5)
    r.run(0.2)
    assert r.host.service("in1", "ndi").ptz.worker is None


def test_a_ptz_source_is_moved_by_the_modules_parameters(running):
    fake = FakePtz()
    r = running(fake, pan_mode="position", tilt_mode="position", zoom_mode="position", max_speed=1.0)
    r.run(0.3)
    assert r.report()["supported"] is True and fake.calls == []           # connecting sends nothing
    r.send("zoom", 0.5)
    r.send("white_balance", "indoor")
    assert r.run(1.0, until=lambda: ("white_balance_indoor", ()) in fake.methods())
    assert ("set_zoom_level", (0.5,)) in fake.methods()


def test_the_page_is_told_which_axis_to_set_and_nothing_stale_is_sent(running):
    fake = FakePtz()
    r = running(fake, pan_mode="position", tilt_mode="position", zoom_mode="position", tilt=0.4)
    r.run(0.3)
    r.send("pan", 0.2)
    assert r.run(1.0, until=lambda: r.report()["waiting"] == ["tilt"])
    assert not any(m == "set_pan_and_tilt_values" for m, _ in fake.methods())
    r.send("tilt", 0.1)
    assert r.run(1.0, until=lambda: ("set_pan_and_tilt_values", (0.2, 0.1)) in fake.methods())
    assert r.report()["waiting"] == []


def test_recall_with_an_argument_sets_the_preset(running):
    fake = FakePtz()
    r = running(fake, max_speed=0.5)
    r.run(0.3)
    r.send("recall", 3)
    assert r.value("preset") == 3
    assert r.run(1.0, until=lambda: ("recall_preset", (3, 0.5)) in fake.methods())


def test_stop_halts_the_source_and_zeroes_the_speeds(running):
    fake = FakePtz()
    r = running(fake, pan_mode="speed")
    r.run(0.3)
    r.send("pan_speed", -1.0)
    assert r.run(1.0, until=lambda: ("pan_and_tilt", (0.25, 0.0)) in fake.methods())   # left: NDI's +
    r.send("stop")
    assert r.run(0.5, until=lambda: fake.methods()[-1] == ("focus", (0.0,)))
    assert r.value("pan_speed") == 0.0
    assert ("pan_and_tilt", (0.0, 0.0)) in fake.methods()


def test_removing_the_module_mid_drive_stops_the_source(running):
    fake = FakePtz()
    r = running(fake, zoom_mode="speed")
    r.run(0.3)
    r.send("zoom_speed", 1.0)
    assert r.run(1.0, until=lambda: ("zoom", (0.25,)) in fake.methods())
    r.host.apply_control_message("/lumensynth/instance/remove", ["in1"])
    r.run(0.3)
    assert fake.methods()[-2] == ("zoom", (0.0,))


@pytest.mark.parametrize("end", ["source lost", "patch", "close", "frames"])
def test_a_wheels_run_ends_with_whatever_it_ran_for(running, end):
    fake = FakePtz()
    r = running(fake, focus_mode="manual")
    r.run(0.3)
    r.send("zoom", 1.0)                                                     # some 11 s of zoom, 220 of focus
    r.send("focus", 1.0)
    assert r.run(2.0, until=lambda: {("zoom", (0.25,)), ("focus", (0.5,))} <= set(fake.methods()))
    if end == "source lost":
        r.feed.ptz = r.feed.source = None
        r.run(1.0)
    elif end == "patch":
        r.host.load_patch({"format": 3, "instances": [], "wires": []})
        r.run(0.2)
    elif end == "close":
        r.host.release()
    else:
        time.sleep(ndi_ptz.LEFT + 0.5)
    last = dict(fake.methods())
    assert (last["zoom"], last["focus"]) == ((0.0,), (0.0,))


def test_the_stop_that_ends_a_run_goes_at_once_and_before_autofocus(running):
    fake = FakePtz()
    r = running(fake, focus_mode="manual", command_rate=1)
    r.run(0.3)
    r.send("focus", 1.0)
    assert r.run(2.0, until=lambda: ("focus", (0.5,)) in fake.methods())
    r.send("focus_mode", "auto")
    assert r.run(0.4, until=lambda: ("focus", (0.0,)) in fake.methods())    # not the up to 1 s the rate asks
    r.run(2.5)
    assert fake.methods()[-1] == ("autofocus", ())


def test_what_the_source_refuses_shows_as_not_supported(running):
    fake = FakePtz(refuse={"set_exposure_fine"})
    r = running(fake)
    r.run(0.3)
    r.send("exposure", "manual")
    assert r.run(1.0, until=lambda: "gain" in r.report()["unsupported"])
    assert "pan" not in r.report()["unsupported"]


def test_a_live_edit_keeps_the_worker_and_the_warm_up_sends_nothing(running):
    fake = FakePtz()
    r = running(fake, zoom_mode="position")
    r.run(0.3)
    r.send("zoom", 0.3)
    r.run(0.3)
    worker = r.host.service("in1", "ndi").ptz.worker
    sent = len(fake.calls)
    r.host.apply_control_message("/lumensynth/instance/add", ["ndi_in", "in2"])
    r.run(0.3)
    assert r.host.service("in1", "ndi").ptz.worker is worker
    assert len(fake.calls) == sent


@pytest.mark.skipif(not os.environ.get("LUMENSYNTH_NDI_PTZ_SOURCE"),
                    reason="set LUMENSYNTH_NDI_PTZ_SOURCE to an NDI source that takes PTZ to run it")
def test_the_real_source_says_it_takes_ptz():
    """Only asks: moving the real camera is checked by hand, with small slow moves."""
    receives = Receives()
    receiver = NdiReceiver(os.environ["LUMENSYNTH_NDI_PTZ_SOURCE"], receives.ndi_finder())
    try:
        assert wait_for(lambda: (receiver.poll(), receiver.ptz_target())[1] is not None, 10.0)
    finally:
        receiver.close()
        receives.release()
