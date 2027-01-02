"""The PTZ module (scoobiekw/MagicLumenSynth#274): VISCA over IP's bytes (visca.py), the
module's moving without I/O (ptz.Drive), the client against a VISCA-over-IP fake camera
(visca_fake.py, which behaves as the Tongveo measured on #274: early completion, absolute moves
that ignore their speed, 2-count steps, end stops), and the module through the headless Host.

Expected bytes are Sony's VISCA command list; expected positions come from the profiles' ranges
(the Tongveo's measured on #274). The camera on the bench is checked by hand, and by
test_the_real_camera_moves_and_comes_back where LUMENSYNTH_PTZ_CAMERA names it."""
import collections
import dataclasses
import json
import math
import os
import sys
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ndi_runtime  # noqa: E402
from lumensynth import ptz  # noqa: E402
from lumensynth import ptz_learn  # noqa: E402
from lumensynth import visca  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.ptz import ADOPT_AFTER  # noqa: E402
from lumensynth.ptz import SONY  # noqa: E402
from lumensynth.ptz import TONGVEO  # noqa: E402
from lumensynth.ptz import Drive  # noqa: E402
from test_lumensynth_ndi_ptz import FakePtz  # noqa: E402
from visca_fake import FakeCamera  # noqa: E402

PAN_TOP = TONGVEO.drive_table("pan")[-1][1]     # counts/s of the Tongveo's fastest pan drive

# ---------------------------------------------------------------- the bytes


def test_commands_are_sonys_bytes():
    assert visca.pan_tilt_drive(visca.LEFT, visca.UP, 5, 7) == bytes.fromhex("8101060105070101FF")
    assert visca.pan_tilt_drive(visca.RIGHT, visca.DOWN, 0x30, 0) == bytes.fromhex("8101060118010202FF")  # clamped
    assert visca.pan_tilt_stop() == bytes.fromhex("8101060101010303FF")
    assert visca.pan_tilt_absolute(15060, 6240) == bytes.fromhex("81010602181703 0A 0D 04 01 08 06 00 FF".replace(" ", ""))
    assert visca.pan_tilt_absolute(-400, 0x04B0, 1, 1) == bytes.fromhex("810106020101 0F0E07 00 00 04 0B 00 FF".replace(" ", ""))
    assert visca.zoom_absolute(1437) == bytes.fromhex("810104470005090DFF")
    assert visca.zoom_drive(1, 7) == bytes.fromhex("8101040727FF")
    assert visca.zoom_drive(-1, 2) == bytes.fromhex("8101040732FF")
    assert visca.zoom_stop() == bytes.fromhex("8101040700FF")


def test_readback_replies_decode():
    assert visca.read_pan_tilt(bytes.fromhex("9050030A0D010108040DFF")) == {"pan": 0x3AD1, "tilt": 0x184D}
    assert visca.read_four("zoom")(bytes.fromhex("90500005090DFF")) == {"zoom": 1437}
    assert visca.read_four("zoom")(bytes.fromhex("906002FF")) is None


def test_an_address_is_host_and_port():
    assert visca.parse_address("172.16.104.69") == ("172.16.104.69", 52381)
    assert visca.parse_address(" cam.local:1259 ") == ("cam.local", 1259)
    assert visca.parse_address("none") is None
    assert visca.parse_address("") is None
    assert visca.parse_address("host:notaport") is None
    assert visca.parse_address("host:0") is None


def test_profiles_map_module_units_onto_the_cameras_range():
    assert TONGVEO.to_raw("pan", -1) == 0 and TONGVEO.to_raw("pan", 1) == 25100
    assert TONGVEO.to_raw("tilt", 0) == 6240
    assert TONGVEO.to_raw("zoom", 1) == 1437
    assert TONGVEO.to_raw("pan", 3) == 25100                    # never past the end
    assert TONGVEO.from_raw("pan", 12550) == pytest.approx(0.0)
    assert SONY.from_raw("pan", 0xF725) == pytest.approx(-1.0)  # Sony's are signed
    assert SONY.to_raw("tilt", -1) == -400
    assert TONGVEO.from_raw("focus", 724) == pytest.approx(0.0)                # the Tongveo's focus is signed:
    assert TONGVEO.from_raw("focus", -4152 & 0xFFFF) == pytest.approx(1.0)     # near 724 .. far -4152


# ---------------------------------------------------------------- the moving, without I/O

DEFAULTS = {"pan": 0.0, "tilt": 0.0, "zoom": 0.0, "pan_mode": "position", "tilt_mode": "position",
            "zoom_mode": "position", "pan_speed": 0.0, "tilt_speed": 0.0, "zoom_speed": 0.0, "max_speed": 0.25}
FULL = {"pan": (-1.0, 1.0), "tilt": (-1.0, 1.0), "zoom": (0.0, 1.0)}
HERE = {"pan": 0.0, "tilt": 0.0, "zoom": 0.0}


def contact(profile=TONGVEO, at=HERE):
    """A Drive that has had its first readback, at `at`."""
    d = Drive(profile)
    first = d.step(DEFAULTS, FULL, 0.0, 0.0, at)
    assert first.adopt == at and not first.urgent
    return d


def absolute(payload):
    """An absolute move's raw (pan, tilt)."""
    assert payload[:4] == b"\x81\x01\x06\x02"
    return visca.from_nibbles(payload[6:10]), visca.from_nibbles(payload[10:14])


def test_first_contact_takes_where_the_camera_is_and_moves_nothing():
    d = Drive(TONGVEO)
    assert d.step(DEFAULTS, FULL, 1 / 60, 0.0, {}).commands == {}       # no readback yet: nothing
    m = d.step({**DEFAULTS, "pan": 0.5}, FULL, 1 / 60, 0.1, {"pan": -0.2, "tilt": 0.1, "zoom": 0.3})
    assert m.adopt == {"pan": -0.2, "tilt": 0.1, "zoom": 0.3}
    assert m.commands == {}                                 # it stays where it is: no move to 0.5


def test_position_glides_within_the_speed_limit():
    d = contact()
    dt, limit = 1 / 60, 0.25
    reach = limit * TONGVEO.drive_table("pan")[-1][1] * dt      # counts a frame at max_speed
    last, pans = TONGVEO.to_raw("pan", 0.0), []
    for n in range(1, 700):
        m = d.step({**DEFAULTS, "pan": 0.5}, FULL, dt, n * dt, dict(d.cmd))     # a camera that keeps up
        if "pan_tilt" in m.commands:
            pan, _ = absolute(m.commands["pan_tilt"])
            assert abs(pan - last) <= reach + 1
            last = pan
            pans.append(pan)
    assert pans[-1] == TONGVEO.to_raw("pan", 0.5)               # and gets there
    seconds = (TONGVEO.to_raw("pan", 0.5) - TONGVEO.to_raw("pan", 0.0)) / (limit * PAN_TOP)
    assert len(pans) == pytest.approx(seconds * 60, abs=2)       # no faster


def test_position_stays_inside_the_range():
    d = contact()
    tight = {**FULL, "pan": (-0.1, 0.2), "zoom": (0.0, 0.5)}
    for n in range(1, 800):
        m = d.step({**DEFAULTS, "pan": 1.0, "zoom": 1.0, "max_speed": 1.0}, tight, 1 / 60, n / 60, dict(d.cmd))
        if "pan_tilt" in m.commands:
            assert absolute(m.commands["pan_tilt"])[0] <= TONGVEO.to_raw("pan", 0.2)
        if "zoom" in m.commands:
            assert visca.from_nibbles(m.commands["zoom"][4:8]) <= TONGVEO.to_raw("zoom", 0.5)
    assert d.cmd["pan"] == pytest.approx(0.2) and d.cmd["zoom"] == pytest.approx(0.5)


def test_speed_mode_drives_while_held_and_stops_on_release():
    d = contact()
    held = {**DEFAULTS, "pan_mode": "speed", "tilt_mode": "speed", "pan_speed": 1.0, "tilt_speed": -0.5}
    m = d.step(held, FULL, 1 / 60, 0.1, HERE)
    cmd = m.commands["pan_tilt"]
    assert cmd[:4] == b"\x81\x01\x06\x01" and cmd[6:8] == bytes([visca.RIGHT, visca.DOWN])
    top = TONGVEO.drive_byte("pan", 0.25 * PAN_TOP)                # max_speed caps the speed byte
    assert TONGVEO.drive_rate("pan", cmd[4]) <= 0.25 * PAN_TOP and cmd[4] in (top, top - 1)
    assert cmd[5] <= cmd[4]                                     # half the speed
    assert d.step(held, FULL, 1 / 60, 0.2, HERE).commands == {}  # held: nothing new to send
    m = d.step({**held, "pan_speed": 0.0, "tilt_speed": 0.01}, FULL, 1 / 60, 0.3, HERE)  # 0.01: the dead zone
    assert m.commands["pan_tilt"] == visca.pan_tilt_stop()


def test_speed_mode_follows_readback_into_the_position():
    d = contact()
    held = {**DEFAULTS, "pan_mode": "speed", "pan_speed": 0.5}
    m = d.step(held, FULL, 1 / 60, 0.1, {**HERE, "pan": 0.3})
    assert m.adopt["pan"] == pytest.approx(0.3)


def test_a_drive_stops_short_of_the_limit_and_lands_on_it():
    d = contact()
    tight = {**FULL, "pan": (-1.0, 0.2)}
    held = {**DEFAULTS, "pan_mode": "speed", "pan_speed": 1.0}
    assert d.step(held, tight, 1 / 60, 0.1, HERE).commands["pan_tilt"][6] == visca.RIGHT
    rate = TONGVEO.drive_rate("pan", d._drive_byte("pan", 1.0, 0.25)) / 25100 * 2   # module units/s
    near = 0.2 - rate * 0.3                                     # inside LOOKAHEAD's travel of the edge
    m = d.step(held, tight, 1 / 60, 0.2, {**HERE, "pan": near})
    assert absolute(m.commands["pan_tilt"])[0] == TONGVEO.to_raw("pan", 0.2)   # to the edge exactly
    assert d.step(held, tight, 1 / 60, 0.3, {**HERE, "pan": 0.2}).commands == {}  # still pushing: held
    back = d.step({**held, "pan_speed": -1.0}, tight, 1 / 60, 0.4, {**HERE, "pan": 0.2})
    assert back.commands["pan_tilt"][6] == visca.LEFT           # the other way is free


def test_a_drive_goes_both_ways_when_readback_is_outside_the_profile():
    """scoobiekw/MagicLumenSynth#676: a Tongveo on the default Sony profile reads its middle (raw
    12550, 6240) as pan 5.5 and tilt 7.3, far past Max, so only left and down drove. A reading
    outside the profile's own range says nothing about the limits: the stick drives every way
    (the page says the profile looks wrong)."""
    far = {"pan": SONY.from_raw("pan", 12550), "tilt": SONY.from_raw("tilt", 6240), "zoom": 0.0}
    assert far["pan"] > 5 and far["tilt"] > 7
    d = Drive(SONY)
    d.step(DEFAULTS, FULL, 0.0, 0.0, far)                       # first contact: takes it (clamped to Max)
    up_right = {**DEFAULTS, "pan_mode": "speed", "tilt_mode": "speed", "pan_speed": 1.0, "tilt_speed": 1.0}
    m = d.step(up_right, FULL, 1 / 60, 0.1, far)
    assert m.commands["pan_tilt"][6:8] == bytes([visca.RIGHT, visca.UP])
    m = d.step({**up_right, "pan_speed": -1.0, "tilt_speed": -1.0}, FULL, 1 / 60, 0.2, far)
    assert m.commands["pan_tilt"][6:8] == bytes([visca.LEFT, visca.DOWN])
    assert d.step({**up_right, "pan_speed": 0.0, "tilt_speed": 0.0}, FULL, 1 / 60, 0.3, far).commands["pan_tilt"] \
        == visca.pan_tilt_stop()


def test_zoom_speed_mode_drives_and_stops():
    d = contact()
    m = d.step({**DEFAULTS, "zoom_mode": "speed", "zoom_speed": -1.0, "max_speed": 1.0}, FULL, 1 / 60, 0.1,
               {**HERE, "zoom": 0.5})
    assert m.commands["zoom"] == visca.zoom_drive(-1, 7)
    m = d.step({**DEFAULTS, "zoom_mode": "speed"}, FULL, 1 / 60, 0.2, {**HERE, "zoom": 0.5})
    assert m.commands["zoom"] == visca.zoom_stop()


def test_a_zoom_set_in_speed_mode_goes_there_and_a_push_of_the_rocker_takes_over():
    """A controller's zoom buttons and fader set `zoom`; in speed mode the head used to put it back."""
    for profile in (TONGVEO, SONY):             # one zoom is driven there, the other sent there
        d, now = contact(profile), 0.1
        speed = {**DEFAULTS, "zoom_mode": "speed", "max_speed": 1.0}
        assert d.step(speed, FULL, 1 / 60, now, HERE).commands == {}
        m = d.step({**speed, "zoom": 0.5}, FULL, 1 / 60, now + 0.02, HERE)
        assert "zoom" in m.commands and "zoom" not in m.adopt
        m = d.step({**speed, "zoom": 0.5}, FULL, 1 / 60, now + 0.04, {**HERE, "zoom": 0.05})
        assert "zoom" not in m.adopt            # still on its way: not put back to where it is
        m = d.step({**speed, "zoom": 0.5, "zoom_speed": 1.0}, FULL, 1 / 60, now + 0.06, {**HERE, "zoom": 0.1})
        assert d.sent["zoom"] == visca.zoom_drive(1, 7) and m.adopt["zoom"] == pytest.approx(0.1)
        d.step({**speed, "zoom": 0.1}, FULL, 1 / 60, now + 0.08, {**HERE, "zoom": 0.1})
        m = d.step({**speed, "zoom": 0.1}, FULL, 1 / 60, now + 0.1, {**HERE, "zoom": 0.3})      # moved by something else
        assert m.commands == {} and m.adopt["zoom"] == pytest.approx(0.3)


def test_a_zoom_set_in_speed_mode_to_where_the_camera_was_found_goes_there():
    d, there = contact(), {**HERE, "zoom": 0.2}             # found at 0, then sent to 0.2
    speed = {**DEFAULTS, "zoom_mode": "speed", "max_speed": 1.0}
    d.step(speed, FULL, 1 / 60, 0.1, HERE)
    for n in range(120):
        m = d.step({**speed, "zoom": 0.2}, FULL, 1 / 60, 0.2 + n / 60, there)
    assert m.commands == {} and "zoom" not in m.adopt
    m = d.step(speed, FULL, 1 / 60, 2.3, there)             # all the way out again
    assert m.commands["zoom"][:4] == b"\x81\x01\x04\x07" and "zoom" not in m.adopt


def test_a_zoom_set_in_speed_mode_arrives():
    d, lens, now, zoom = Drive(TONGVEO), Lens(at=0.0), 0.0, 0.0
    p = {**DEFAULTS, "zoom_mode": "speed", "max_speed": 1.0}
    for n in range(60 * 12):
        now += 1 / 60
        if n == 30:
            zoom = 0.4
        lens.advance(now, 1 / 60)
        m = d.step({**p, "zoom": zoom}, FULL, 1 / 60, now, {**HERE, "zoom": lens.at / 1437})
        zoom = m.adopt.get("zoom", zoom)
        if "zoom" in m.commands:
            lens.send(m.commands["zoom"], now)
    assert lens.at / 1437 == pytest.approx(0.4, abs=0.02) and zoom == pytest.approx(0.4, abs=0.02)


def test_a_zoom_that_doesnt_move_is_asked_again_then_given_up():
    d, p = contact(), {**DEFAULTS, "zoom": 0.5}
    drives, zoom = 0, 0.5
    for n in range(1, 60 * 6):
        m = d.step({**p, "zoom": zoom}, FULL, 1 / 60, n / 60, HERE)
        zoom = m.adopt.get("zoom", zoom)
        drives += m.commands.get("zoom", b"")[:4] == b"\x81\x01\x04\x07" and m.commands["zoom"] != visca.zoom_stop()
    assert 3 <= drives <= 6 and zoom == 0.0 and d.zoom_stuck == 0.0
    d.step({**p, "zoom": 0.0}, FULL, 1 / 60, 7.0, {**HERE, "zoom": 0.1})
    assert d.zoom_stuck is None


def test_a_speed_left_on_in_a_patch_is_zeroed_when_the_camera_is_found():
    d = Drive(TONGVEO)
    left = {**DEFAULTS, "pan_mode": "speed", "pan_speed": -0.09, "zoom_mode": "speed", "zoom_speed": 1.0}
    m = d.step(left, FULL, 0.0, 0.0, HERE)
    assert m.commands == {} and m.adopt == {**HERE, "pan_speed": 0.0, "zoom_speed": 0.0}


class Lens:
    """A zoom as the Tongveo's behaves: `lag` seconds before a command takes effect, readback in
    steps, and an absolute move that comes to rest before the next one starts."""

    def __init__(self, at=200.0, lag=0.4):
        self.at, self.lag, self.velocity, self.target, self.waiting = at, lag, 0.0, None, []
        self.stops = 0

    def send(self, payload, now):
        self.waiting.append((now + self.lag, payload))

    def advance(self, now, dt):
        while self.waiting and self.waiting[0][0] <= now:
            p = self.waiting.pop(0)[1]
            if p[3] == 0x47:
                self.target, self.velocity = visca.from_nibbles(p[4:8]), 0.0
            else:
                was, self.target = self.velocity, None
                self.velocity = {0x20: 1, 0x30: -1}.get(p[4] & 0xF0, 0) * dict(TONGVEO.zoom_drive)[p[4] & 7]
                self.stops += bool(was and not self.velocity)
        if self.target is not None:
            self.at += max(-350 * dt, min(self.target - self.at, 350 * dt))
        self.at = min(max(self.at + self.velocity * dt, 0), 1437)

    @property
    def zoom(self):
        return (self.at // 12 * 12) / 1437


def follow(fader, seconds, max_speed=1.0, at=200.0):
    """Play `fader` (time -> zoom) into a Drive and a Lens; returns (lens, [(t, raw)], payloads)."""
    lens, trace, sent, dt = Lens(at), [], [], 1 / 60
    d = contact(at={**HERE, "zoom": lens.zoom})
    start = d.held["zoom"]
    for n in range(1, int(seconds * 60)):
        t = n * dt
        lens.advance(t, dt)
        v = fader(t)
        m = d.step({**DEFAULTS, "zoom": start if v is None else v, "max_speed": max_speed}, FULL, dt, t, {**HERE, "zoom": lens.zoom})
        assert "zoom" not in m.adopt or t > seconds - 1
        if "zoom" in m.commands:
            lens.send(m.commands["zoom"], t)
            sent.append(m.commands["zoom"])
        trace.append((t, lens.at))
    return lens, trace, sent


def test_the_zoom_follows_a_moving_fader_without_stopping_and_lands_on_it():
    lens, trace, sent = follow(lambda t: 0.2 + 0.15 * min(t, 4.0), 8.0)     # 216 units/s for 4 s
    moving = [(t, z) for t, z in trace if 1.0 < t < 4.0]
    assert all(b > a for (_, a), (_, b) in zip(moving, moving[1:]))         # it never stands still
    assert lens.at == pytest.approx(0.8 * 1437, abs=2)
    assert sum(p[3] == 0x47 for p in sent) == 1 and sent[-1][3] == 0x47     # one absolute move, at the end


@pytest.mark.parametrize("max_speed", [0.01, 0.25, 1.0])
@pytest.mark.parametrize("to", [0.0, 0.25, 0.5, 1.0])
def test_a_jump_of_the_zoom_is_one_smooth_move_that_does_not_overshoot(to, max_speed):
    lens, trace, _ = follow(lambda t: to, 13.0, max_speed)
    goal = to * 1437
    assert lens.at == pytest.approx(goal, abs=2) and lens.stops <= 1
    past = max((z - goal) * (1 if goal > 200 else -1) for _, z in trace)
    assert past <= 40


def test_a_nudge_of_the_zoom_is_one_absolute_move_and_a_reversal_turns_it_round():
    lens, _, sent = follow(lambda t: 0.16, 2.0)
    assert sent == [visca.zoom_absolute(TONGVEO.to_raw("zoom", 0.16))] and lens.at == pytest.approx(230, abs=1)
    lens, trace, _ = follow(lambda t: 1.0 if t < 1.5 else 0.05, 7.0)
    assert max(z for _, z in trace) < 1100 and lens.at == pytest.approx(72, abs=2)


def test_a_slow_fader_moves_the_zoom_in_long_strokes():
    _, trace, sent = follow(lambda t: 0.2 + 0.03 * t, 10.0)                 # 43 units/s, under its slowest drive
    assert sum(p[3] == 0x47 for p in sent) <= 1 and trace[-1][1] > 550
    assert sum(p == visca.zoom_stop() for p in sent) <= 7


def test_stop_and_a_rocker_end_a_follow():
    d = contact()
    p = {**DEFAULTS, "zoom": 1.0}
    assert d.step(p, FULL, 1 / 60, 0.1, HERE).commands["zoom"][4] & 0xF0 == 0x20
    m = d.step({**p, "zoom_mode": "speed"}, FULL, 1 / 60, 0.2, HERE)
    assert m.commands["zoom"] == visca.zoom_stop()
    d = contact()
    d.step(p, FULL, 1 / 60, 0.1, HERE)
    m = d.stop({**HERE, "zoom": 0.1}, FULL)
    assert visca.zoom_stop() in m.urgent
    after = d.step({**p, "zoom": m.adopt["zoom"]}, FULL, 1 / 60, 0.2, {**HERE, "zoom": 0.1})
    assert after.commands == {}


def test_a_camera_whose_zoom_drive_isnt_measured_glides_as_before():
    d = contact(SONY)
    m = d.step({**DEFAULTS, "zoom": 1.0}, FULL, 1 / 60, 0.1, HERE)
    assert m.commands["zoom"][3] == 0x47


def test_a_patchs_older_copy_of_the_tongveo_gets_its_zoom_drive():
    old = TONGVEO.to_dict()
    del old["zoom_drive"]
    assert ptz.profile_from_dict(old) == TONGVEO                            # so nothing to ask about
    del old["name"]
    assert ptz.profile_from_dict({**old, "name": "Mine"}).zoom_drive == ()


def test_a_camera_moved_by_something_else_is_followed_once_the_host_is_idle():
    d = contact()
    moved = {**HERE, "pan": 0.4}
    assert "pan" not in d.step(DEFAULTS, FULL, 1 / 60, 0.5, moved).adopt          # too soon after contact
    m = d.step(DEFAULTS, FULL, 1 / 60, ADOPT_AFTER + 0.1, moved)
    assert m.adopt == {"pan": pytest.approx(0.4)} and m.commands == {}           # taken, nothing sent
    m = d.step({**DEFAULTS, "pan": 0.4}, FULL, 1 / 60, ADOPT_AFTER + 0.2, moved)
    assert m.commands == {}                                     # and nothing moves it back
    within = {**HERE, "pan": 0.4 + 2 * 2 / 25100}               # backlash: a step or two isn't a move
    assert d.step({**DEFAULTS, "pan": 0.4}, FULL, 1 / 60, ADOPT_AFTER + 5, within).adopt == {}


def test_a_camera_reading_outside_its_profile_isnt_pulled_in():
    """The default (Sony) profile on the Tongveo: its pan reads 12550, far past Sony's +2267."""
    d = Drive(SONY)
    there = {"pan": SONY.from_raw("pan", 12550), "tilt": 0.0, "zoom": 0.0}
    m = d.step(DEFAULTS, FULL, 1 / 60, 0.0, there)
    assert m.adopt["pan"] == 1.0                                # the parameter clamps to its Range...
    for n in range(1, 300):                                     # ...and the camera stays where it is
        m = d.step({**DEFAULTS, "pan": 1.0}, FULL, 1 / 60, n / 60, there)
        assert m.commands == {}
    m = d.step({**DEFAULTS, "pan": 0.9}, FULL, 1 / 60, 6.0, there)  # until someone sets it
    assert "pan_tilt" in m.commands


def test_a_drive_needs_fresh_readback():
    d = contact()
    held = {**DEFAULTS, "pan_mode": "speed", "pan_speed": 1.0}
    assert d.step(held, FULL, 1 / 60, 0.1, HERE).commands["pan_tilt"][6] == visca.RIGHT
    m = d.step(held, FULL, 1 / 60, 0.2, {})                     # readback late: stop, limits unknown
    assert m.commands["pan_tilt"] == visca.pan_tilt_stop()
    assert d.step(held, FULL, 1 / 60, 0.3, {}).commands == {}


def test_an_axis_the_camera_cant_read_back_is_driven_blind():
    d = Drive(TONGVEO)
    blind = {"pan", "tilt"}
    m = d.step({**DEFAULTS, "pan": 0.3}, FULL, 1 / 60, 0.0, {"zoom": 0.0}, blind)
    assert m.commands == {} and "pan" not in m.adopt            # starts at its value, moving nothing
    m = d.step({**DEFAULTS, "pan": 0.31}, FULL, 1 / 60, 0.1, {"zoom": 0.0}, blind)
    assert absolute(m.commands["pan_tilt"])[0] > TONGVEO.to_raw("pan", 0.3)    # then moves when set
    tight = {**FULL, "pan": (-1.0, 0.35)}                       # a drive is reckoned against its limit
    held = {**DEFAULTS, "pan": 0.31, "pan_mode": "speed", "pan_speed": 1.0}
    for n in range(2, 600):
        m = d.step(held, tight, 1 / 60, n / 60, {"zoom": 0.0}, blind)
        if "pan_tilt" in m.commands and m.commands["pan_tilt"][3] == 0x02:
            break
    assert absolute(m.commands["pan_tilt"])[0] == TONGVEO.to_raw("pan", 0.35)


def test_stop_halts_at_once_and_holds_where_the_camera_is():
    d = contact()
    d.step({**DEFAULTS, "pan": 0.5, "pan_mode": "speed", "zoom_mode": "speed", "zoom_speed": 1}, FULL,
           1 / 60, 0.1, HERE)
    m = d.stop({**HERE, "pan": 0.1}, FULL)
    assert m.urgent == [visca.pan_tilt_stop(), visca.zoom_stop()]
    assert m.adopt["pan"] == pytest.approx(0.1)
    assert m.adopt["pan_speed"] == m.adopt["tilt_speed"] == m.adopt["zoom_speed"] == 0.0
    after = d.step({**DEFAULTS, "pan": 0.1}, FULL, 1 / 60, 0.2, {**HERE, "pan": 0.1})
    assert after.commands == {}                                 # stopped where it is: nothing to send


# ---------------------------------------------------------------- the client against the fake

# The fake camera runs in real time, and CI runners are shared, so a test waits on the state it
# needs rather than for a set time: WAIT only stops a test that would otherwise hang (#381). The
# tests that measure time itself (a rate, a top speed, a frame's cost) are marked `timing`, so
# they run in the serial pass, unloaded.
WAIT = 30.0
# A parameter following the camera (moved by Home, a preset or its own remote) takes readback only
# once it is more than this from where the module has it, so it ends within this of the camera.
# Where it ends depends on where the readback samples land while the camera moves (#381).
FOLLOWED = Drive(TONGVEO).tolerance("pan")


def wait_for(test, timeout=WAIT):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return False


def test_the_client_reads_back_and_its_commands_move_the_camera():
    with FakeCamera(pan=1000, tilt=2000, zoom=300, focus=0xF6D0) as cam:
        # pipelined, and answered (as the Tongveo does) each with the latest sequence number
        client = visca.Client(("127.0.0.1", cam.port), inquiries=("pan_tilt", "zoom", "focus"))
        try:
            assert wait_for(lambda: client.status()["readback"] == {"pan": 1000, "tilt": 2000, "zoom": 300,
                                                                    "focus": 0xF6D0})
            assert client.status()["answering"]
            client.send("pan_tilt", visca.pan_tilt_absolute(1400, 2000))
            assert wait_for(lambda: client.status()["readback"]["pan"] == 1400)
            assert cam.controls and cam.controls[0][1] == b"\x01"     # it reset the sequence first
        finally:
            client.close()


def test_a_lost_answer_never_puts_the_focus_in_the_zooms_place():
    """Their answers look alike: one lost used to have each take the other's from then on."""
    with FakeCamera(zoom=850, focus=724) as cam:
        client = visca.Client(("127.0.0.1", cam.port), inquiries=("pan_tilt", "zoom", "focus"))
        try:
            assert wait_for(lambda: {"zoom", "focus"} <= set(client.status()["readback"]))
            seen = set()
            for _ in range(3):
                cam.lose.append(visca.ZOOM_INQUIRY)
                end = time.monotonic() + 0.9
                while time.monotonic() < end:
                    rb = client.status()["readback"]
                    seen.add((rb["zoom"], rb["focus"]))
                    time.sleep(0.01)
            assert not cam.lose and seen == {(850, 724)}
        finally:
            client.close()


class Crosses(FakeCamera):
    """Answers its next `crossed` zoom inquiries with its focus, as the Tongveo did with two programs asking."""
    crossed = 0

    def _inquiry(self, m):
        if m == visca.ZOOM_INQUIRY and self.crossed:
            self.crossed -= 1
            m = visca.FOCUS_INQUIRY
        return super()._inquiry(m)


def test_the_focus_answered_for_the_zoom_isnt_taken_for_it():
    """Taken, it reads as fully in (or far past it), and a step out from there zooms in. A zoom that
    did jump, to a preset, is taken once it has read so a few times."""
    with Crosses(zoom=47, focus=0xFABF) as cam:
        client = visca.Client(("127.0.0.1", cam.port), inquiries=("pan_tilt", "zoom", "focus"))
        try:
            assert wait_for(lambda: {"zoom", "focus"} <= set(client.status()["readback"]))
            seen = set()
            for _ in range(2):
                cam.crossed = 2
                end = time.monotonic() + 0.9
                while time.monotonic() < end:
                    seen.add(client.status()["readback"]["zoom"])
                    time.sleep(0.01)
            assert not cam.crossed and seen == {47}
            cam.zoom.pos = 1437.0
            assert wait_for(lambda: client.status()["readback"]["zoom"] == 1437)
            cam.focus_axis.pos = -4000.0
            assert wait_for(lambda: client.status()["readback"]["focus"] & 0xFFFF == -4000 & 0xFFFF)
        finally:
            client.close()


@pytest.mark.timing
def test_commands_are_coalesced_and_rate_limited():
    with FakeCamera() as cam:
        client = visca.Client(("127.0.0.1", cam.port), rate=10)
        try:
            wait_for(lambda: client.status()["answering"])
            t0 = time.monotonic()
            for n in range(150):                                # a Modulator every frame for 1.5 s
                client.send("zoom", visca.zoom_absolute(n))
                time.sleep(0.01)
            time.sleep(0.2)
            sent = [p for p in cam.commands_since(t0)]
            assert sent[-1] == visca.zoom_absolute(149)         # the newest value always arrives
            times = [at for at, _ in cam.commands if at >= t0]
            for t in times:                                     # never more than 10 in any second
                assert sum(t <= u < t + 1.0 for u in times) <= 10 + 1
            assert len(times) >= 12                             # but it does use the rate
        finally:
            client.close()


@pytest.mark.timing
def test_stop_goes_ahead_of_what_waits():
    with FakeCamera() as cam:
        client = visca.Client(("127.0.0.1", cam.port), rate=1)
        try:
            wait_for(lambda: client.status()["answering"])
            client.send("zoom", visca.zoom_absolute(1))         # takes the one-a-second slot
            assert wait_for(lambda: len(cam.commands) == 1)
            client.send("pan_tilt", visca.pan_tilt_absolute(3000, 3000))
            client.urgent([visca.pan_tilt_stop()], clear=("pan_tilt",))
            assert wait_for(lambda: len(cam.commands) == 2, 0.5)
            time.sleep(1.2)
            assert cam.commands_since() == [visca.zoom_absolute(1), visca.pan_tilt_stop()]  # the move was dropped
        finally:
            client.close()


def test_what_the_camera_doesnt_know_is_marked_unsupported():
    with FakeCamera() as cam:
        client = visca.Client(("127.0.0.1", cam.port), inquiries=("pan_tilt", "zoom"))
        try:
            client.send("mystery", bytes.fromhex("81017E0101FF"))    # a command the fake doesn't know
            assert wait_for(lambda: "mystery" in client.status()["unsupported"])
        finally:
            client.close()


def test_a_camera_that_cant_be_found_yet_is_tried_again(monkeypatch):
    with FakeCamera() as cam:
        real, tries = visca.socket.gethostbyname, []

        def lookup(name):                                       # the network isn't up at first
            tries.append(name)
            if len(tries) == 1:
                raise OSError("no network")
            return real(name)
        monkeypatch.setattr(visca.socket, "gethostbyname", lookup)
        monkeypatch.setattr(visca, "RETRY", 0.1)
        client = visca.Client(("127.0.0.1", cam.port))
        try:
            assert wait_for(lambda: client.status()["answering"])
            assert len(tries) == 2 and client.status()["error"] is None
        finally:
            client.close()


def test_a_camera_that_stops_answering_is_said_to():
    with FakeCamera() as cam:
        client = visca.Client(("127.0.0.1", cam.port))
        try:
            assert wait_for(lambda: client.status()["answering"])
            cam.answering = False
            client.send("zoom", visca.zoom_absolute(5))         # nothing waits on it
            assert wait_for(lambda: not client.status()["answering"])
        finally:
            client.close()


# ---------------------------------------------------------------- the module through the Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Running:
    """A Host running a PTZ for a fake camera, its clock following the wall clock."""

    def __init__(self, ctx, cam, folder=None, extra=None, **params):
        self.host = Host((8, 4), ctx=ctx, module_dirs=[MODULES_DIR], folder=folder)
        self.cam = cam
        self.t0 = time.monotonic()
        self.host.load_patch({"format": 3, "instances": [{"id": "ptz1", "module": "ptz", **(extra or {}), "params": {
            "address": cam.address, "profile": "Tongveo", **params}}]})

    def run(self, seconds, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.host.set_time(time.monotonic() - self.t0)
            self.host.run_frame()
            if until is not None and until():
                return True
            time.sleep(1 / 120)
        return until is None

    def holds(self, seconds, test):
        """Run until `test()` has been true for `seconds` on end; False if it never is in WAIT s."""
        since = None

        def held():
            nonlocal since
            since = (since or time.monotonic()) if test() else None
            return since is not None and time.monotonic() - since >= seconds
        return self.run(WAIT, until=held)

    def ready(self):
        """Run until the camera answers and a frame has taken its pan, tilt and zoom. Read back alone isn't
        enough: they can come between two frames, and the frame that first takes them sets a held speed to 0."""
        assert self.run(WAIT, until=lambda: self.report().get("answering")
                        and {"pan", "tilt", "zoom"} <= set(self.report()["readback"])
                        and None not in self.host.service("ptz1", "ptz").drive.cmd.values())

    def learn(self):
        """Start Learn's sweep; if it doesn't start, the assertion says why."""
        ok, why = self.ptz("learn", "sweep")
        assert ok, why

    def readback(self):
        """The camera's raw readback, as the module's client has it."""
        return self.host.service("ptz1", "ptz").client.status()["readback"]

    def value(self, pid):
        return self.host.graph.values(self.host.graph.instances["ptz1"])[pid]

    def send(self, param, *args):
        self.host.apply_control_message(f"/lumensynth/ptz1/{param}", list(args))

    def ptz(self, action, *args):
        """A profile or Learn action; returns (applied, what the module says: why not, if not)."""
        ok = self.host.apply_control_message(f"/lumensynth/ptz1/ptz/{action}", list(args))
        return ok, self.report()["note"]

    def report(self):
        return self.host.service("ptz1", "ptz").report()

    def copy(self):
        """The patch's copy of the profile, as the patch saves it."""
        return next(i for i in self.host.patch()["instances"] if i["id"] == "ptz1").get("ptz_profile")

    def close(self):
        self.host.release()


@pytest.fixture
def running(ctx):
    made = []

    def make(cam=None, folder=None, extra=None, **params):
        cam = cam or FakeCamera()
        r = Running(ctx, cam, folder=folder, extra=extra, **params)
        made.append(r)
        return r
    yield make
    for r in made:
        r.close()
        r.cam.close()


def _beside_ndi(ctx, address):
    """A Host with a PTZ head and an NDI In in one Group, as the performance instrument's NDI PTZ."""
    host = Host((8, 4), ctx=ctx, module_dirs=[MODULES_DIR])
    host.load_patch({"format": 5, "instances": [
        {"id": "ndi1", "module": "ndi_in", "params": {"source": "none"}},
        {"id": "ptz1", "module": "ptz", "params": {"address": address, "profile": "Tongveo"}}],
        "groups": [{"id": "cam", "name": "Cam", "members": ["ndi1", "ptz1"], "ports": [], "controls": []}]})
    return host


def _frames(host, seconds, t0, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        host.set_time(time.monotonic() - t0)
        host.run_frame()
        if until is not None and until():
            return True
        time.sleep(1 / 120)
    return until is None


def test_a_head_with_no_camera_answering_moves_it_over_ndi(ctx):
    """#676: VISCA has priority, NDI is the fallback. A PTZ head whose camera doesn't answer (no
    address here) hands its moves to the NDI In in its Group: a stick on the head drives NDI In."""
    host, t0 = _beside_ndi(ctx, "none"), time.monotonic()
    try:
        ndi = host.graph.instances["ndi1"]
        host.apply_control_message("/lumensynth/ndi1/pan_mode", ["position"])
        _frames(host, 0.1, t0)
        host.apply_control_message("/lumensynth/ptz1/pan_mode", ["speed"])
        host.apply_control_message("/lumensynth/ptz1/pan_speed", [0.5])
        _frames(host, 0.2, t0)
        values = host.graph.values(ndi)
        assert values["pan_mode"] == "speed" and values["pan_speed"] == pytest.approx(0.5)
        stops = values["stop"]
        host.apply_control_message("/lumensynth/ptz1/stop", [])
        _frames(host, 0.1, t0)
        assert host.graph.values(ndi)["stop"] != stops            # Stop goes over too
    finally:
        host.release()


def test_a_heads_zoom_and_focus_wheels_run_the_camera_over_ndi(ctx):
    """scoobiekw/MagicLumenSynth#865: handing over moves nothing, though the head's zoom and focus differ
    from NDI In's; a turn of a wheel then runs the camera that way, and Stop ends it."""
    fake, (host, t0) = FakePtz(), (_beside_ndi(ctx, "none"), time.monotonic())
    try:
        ndi = host.graph.instances["ndi1"]
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        ndi.values.set_range("zoom", [0.0, 0.5])                # narrower than the head's: still nothing moves
        for pid, v in (("zoom", 0.7), ("focus", 0.2), ("focus_mode", "manual")):
            host.graph.instances["ptz1"].values.set(pid, [v], now=True)
        host.watch(["ndi1"])
        _frames(host, 0.6, t0)
        values = host.graph.values(ndi)
        assert (values["zoom"], values["focus"], values["focus_mode"]) == (0.5, 0.2, "manual") and fake.calls == []
        host.apply_control_message("/lumensynth/ptz1/zoom", [0.4])
        host.apply_control_message("/lumensynth/ptz1/focus", [0.5])
        _frames(host, 0.5, t0)
        assert ("zoom", (-0.25,)) in fake.methods() and ("focus", (0.5,)) in fake.methods()       # wide; far
        host.apply_control_message("/lumensynth/ptz1/stop", [])
        _frames(host, 0.4, t0)
        assert dict(fake.methods()[-3:]) == {"pan_and_tilt": (0.0, 0.0), "zoom": (0.0,), "focus": (0.0,)}
    finally:
        host.release()


def test_a_heads_exposure_reaches_the_camera_over_ndi(ctx):
    """Handing over sends nothing; then the head's iris, gain, shutter and exposure go over, a priority
    mode, which NDI hasn't, as auto."""
    fake, (host, t0) = FakePtz(), (_beside_ndi(ctx, "none"), time.monotonic())
    try:
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        for pid, v in (("exposure", "manual"), ("iris", 0.75), ("gain", 0.25), ("shutter", 0.5)):
            host.graph.instances["ptz1"].values.set(pid, [v], now=True)
        host.watch(["ndi1"])
        _frames(host, 0.6, t0)
        assert fake.calls == []
        for pid, v, call in (("gain", 0.5, ("set_exposure_fine", (0.75, 0.5, 0.5))),
                             ("iris", 0.25, ("set_exposure_fine", (0.25, 0.5, 0.5))),
                             ("shutter", 0.75, ("set_exposure_fine", (0.25, 0.5, 0.25))),
                             ("exposure", "iris_priority", ("exposure_auto", ())),
                             ("exposure", "manual", ("set_exposure_fine", (0.25, 0.5, 0.25))),
                             ("exposure", "auto", ("exposure_auto", ()))):
            host.apply_control_message(f"/lumensynth/ptz1/{pid}", [v])
            sent = len(fake.calls)
            assert _frames(host, 1.0, t0, until=lambda sent=sent: len(fake.calls) > sent), (pid, v)
            assert fake.methods()[-1] == call
    finally:
        host.release()


def test_a_heads_white_balance_reaches_the_camera_over_ndi(ctx):
    """Handing over sends nothing; then the head's mode, red and blue gain go over. Its one push goes
    only in that mode, as over VISCA: NDI's would leave another mode for it."""
    fake, (host, t0) = FakePtz(), (_beside_ndi(ctx, "none"), time.monotonic())
    try:
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        for pid, v in (("white_balance", "manual"), ("red_gain", 0.25), ("blue_gain", 0.75)):
            host.graph.instances["ptz1"].values.set(pid, [v], now=True)
        host.watch(["ndi1"])
        _frames(host, 0.6, t0)
        assert fake.calls == []
        for pid, v, call in (("red_gain", [0.5], ("set_white_balance", (0.5, 0.75))),
                             ("blue_gain", [0.25], ("set_white_balance", (0.5, 0.25))),
                             ("white_balance", ["indoor"], ("white_balance_indoor", ())),
                             ("white_balance_one_push", [], None),
                             ("white_balance", ["outdoor"], ("white_balance_outdoor", ())),
                             ("white_balance", ["one_push"], None),                     # waits for the button
                             ("white_balance_one_push", [], ("white_balance_oneshot", ())),
                             ("white_balance_one_push", [], ("white_balance_oneshot", ())),
                             ("white_balance", ["manual"], ("set_white_balance", (0.5, 0.25))),
                             ("white_balance", ["auto"], ("white_balance_auto", ()))):
            sent = len(fake.calls)
            host.apply_control_message(f"/lumensynth/ptz1/{pid}", v)
            got = _frames(host, 1.0 if call else 0.3, t0, until=lambda sent=sent: len(fake.calls) > sent)
            assert fake.methods()[sent:] == ([call] if call else []), (pid, v, got)
    finally:
        host.release()


class Quiet:
    """A visca.Client that can be made to look as if its camera had stopped answering."""
    def __init__(self, client):
        self.client, self.quiet, self.kinds = client, False, []

    def __getattr__(self, name):
        return getattr(self.client, name)

    def status(self):
        return {**self.client.status(), **({"answering": False} if self.quiet else {})}

    def send(self, kind, payload):
        self.kinds.append((kind, bytes(payload)))
        if not self.quiet:
            self.client.send(kind, payload)


def test_exposure_set_over_ndi_while_visca_is_away_ends_as_the_head_shows(ctx):
    """From a priority mode, auto goes over NDI though it knows no priority; and once VISCA answers
    again the camera gets the head's exposure settings, which NDI can't all give it."""
    fake, cam, t0 = FakePtz(), FakeCamera(), time.monotonic()
    host = _beside_ndi(ctx, cam.address)
    try:
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        host.watch(["ndi1"])
        head = host.service("ptz1", "ptz")
        assert _frames(host, WAIT, t0, until=lambda: head.settings.last is not None)
        host.apply_control_message("/lumensynth/ptz1/exposure", ["iris_priority"])
        _frames(host, 0.3, t0)
        head.client = Quiet(head.client)
        head.client.quiet = True
        _frames(host, 0.3, t0)
        assert not any("exposure" in m for m, _ in fake.methods())
        host.apply_control_message("/lumensynth/ptz1/exposure", ["auto"])
        assert _frames(host, 1.0, t0, until=lambda: ("exposure_auto", ()) in fake.methods())
        host.apply_control_message("/lumensynth/ptz1/exposure", ["shutter_priority"])
        _frames(host, 0.3, t0)
        host.apply_control_message("/lumensynth/ptz1/white_balance", ["one_push"])      # NDI sends nothing for it
        _frames(host, 0.3, t0)
        head.client.quiet, head.client.kinds = False, []
        _frames(host, 0.3, t0)
        sent = dict(head.client.kinds)
        assert sent["exposure"] == visca.exposure_mode("shutter_priority") and {"iris", "gain", "shutter"} <= set(sent)
        assert sent["white_balance"] == visca.white_balance_mode("one_push")        # or its button would do nothing
        head.client.kinds = []
        _frames(host, 0.2, t0)
        assert "exposure" not in dict(head.client.kinds)                # once
    finally:
        host.release()
        cam.close()


def test_a_run_over_ndi_stops_when_visca_comes_back(ctx):
    fake, cam, host, t0 = FakePtz(), FakeCamera(), _beside_ndi(ctx, "none"), time.monotonic()
    try:
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        host.graph.instances["ptz1"].values.set("focus_mode", ["manual"], now=True)
        host.watch(["ndi1"])
        _frames(host, 0.3, t0)
        host.apply_control_message("/lumensynth/ptz1/zoom", [1.0])
        host.apply_control_message("/lumensynth/ptz1/focus", [1.0])
        assert _frames(host, 1.0, t0, until=lambda: {"zoom", "focus"} <= {m for m, _ in fake.methods()})
        host.apply_control_message("/lumensynth/ptz1/address", [cam.address])
        assert _frames(host, WAIT, t0, until=lambda: host.service("ptz1", "ptz").report().get("answering"))
        _frames(host, 0.4, t0)
        last, sent = dict(fake.methods()), len(fake.calls)
        assert (last["zoom"], last["focus"]) == ((0.0,), (0.0,))
        _frames(host, 0.5, t0)
        assert len(fake.calls) == sent                          # and NDI is left alone from then on
    finally:
        host.release()
        cam.close()


def test_a_head_whose_camera_answers_keeps_ndi_out_of_it(ctx):
    """With the camera answering over VISCA, the head drives it and NDI In is left alone."""
    cam = FakeCamera()
    host, t0 = _beside_ndi(ctx, cam.address), time.monotonic()
    try:
        assert _frames(host, WAIT, t0, until=lambda: host.service("ptz1", "ptz").report().get("answering"))
        host.apply_control_message("/lumensynth/ptz1/pan_mode", ["speed"])
        host.apply_control_message("/lumensynth/ptz1/pan_speed", [0.5])
        _frames(host, 0.2, t0)
        assert host.graph.values(host.graph.instances["ndi1"])["pan_speed"] == 0.0
    finally:
        host.release()
        cam.close()


def test_ndi_in_sends_nothing_while_the_head_beside_it_has_the_camera(ctx):
    """Two at once drove one camera, and its lens control hung (2026-12-24)."""
    fake, cam = FakePtz(), FakeCamera()
    host, t0 = _beside_ndi(ctx, cam.address), time.monotonic()
    try:
        host.service("ndi1", "ndi")._ptz = lambda inst, params: host.service("ndi1", "ndi").ptz.tick(
            inst, params, types.SimpleNamespace(source="Cam", ptz_target=lambda: fake), host.graph.frame_time)
        host.watch(["ndi1"])
        ndi = host.service("ndi1", "ndi").ptz
        assert _frames(host, WAIT, t0, until=lambda: ndi.report()["yields"])
        _frames(host, 0.3, t0)
        fake.calls.clear()
        host.apply_control_message("/lumensynth/ndi1/pan_speed", [1.0])
        host.apply_control_message("/lumensynth/ndi1/zoom", [0.7])
        _frames(host, 0.6, t0)
        assert not fake.calls
        host.apply_control_message("/lumensynth/ndi1/stop", [])             # but Stop always stops
        assert _frames(host, 1.0, t0, until=lambda: ("pan_and_tilt", (0.0, 0.0)) in fake.methods())
        host.apply_control_message("/lumensynth/ptz1/address", ["none"])    # VISCA is gone: NDI takes over
        assert _frames(host, WAIT, t0, until=lambda: not ndi.report()["yields"])
        _frames(host, 0.2, t0)
        host.apply_control_message("/lumensynth/ptz1/pan_mode", ["speed"])
        host.apply_control_message("/lumensynth/ptz1/pan_speed", [1.0])
        assert _frames(host, 1.0, t0, until=lambda: any(m == "pan_and_tilt" and a[0] < 0 for m, a in fake.methods()))
    finally:
        host.release()
        cam.close()


def test_a_focus_speed_held_at_its_end_stops_pushing(ctx):
    cam = FakeCamera(focus=724)                             # its near end
    host, t0 = _beside_ndi(ctx, cam.address), time.monotonic()
    try:
        head = host.service("ptz1", "ptz")
        host.graph.instances["ptz1"].values.set("profile", ["Tongveo"], now=True)
        assert _frames(host, WAIT, t0, until=lambda: head.settings is not None and head.settings.last is not None)
        host.apply_control_message("/lumensynth/ptz1/focus_mode", ["manual"])
        host.apply_control_message("/lumensynth/ptz1/focus_speed", [-1.0])
        assert _frames(host, 1.0, t0, until=lambda: visca.focus_drive(-1, 7) in cam.commands_since())
        assert _frames(host, 5.0, t0, until=lambda: cam.commands_since()[-1] == visca.focus_drive(0))
        host.apply_control_message("/lumensynth/ptz1/focus_speed", [1.0])   # the other way is free
        assert _frames(host, 1.0, t0, until=lambda: visca.focus_drive(1, 7) in cam.commands_since())
    finally:
        host.release()
        cam.close()


class _Found:
    """An NDI receiver that found the source it was asked for, on this computer's NDI."""
    size = (8, 4)
    last_frame = via = lost = None
    rate = dropped = 0
    top_first = True

    def __init__(self, source):
        self.source = source

    def texture(self, ctx):
        return None

    def poll(self):
        pass

    def waiting(self):
        return "waiting"

    def ptz_target(self):
        return None

    def release(self):
        pass


def _auto(ctx, sources, address="auto", wanted="Cam"):
    """_beside_ndi with NDI's sources being `sources`, {name: url}; NDI In is set to `wanted`."""
    host = _beside_ndi(ctx, address)
    receives = host.graph.receives
    receives.open_receiver = lambda system, name, options, r: _Found(next((n for n in sources if name in n), None))
    receives.unavailable.clear()                    # a computer without NDI (CI's) found that as the patch loaded
    receives.ndi_addresses = ndi_runtime.Addresses(lambda: ((lambda: list(sources.items())), lambda: None))
    host.apply_control_message("/lumensynth/ndi1/source", [wanted])
    return host, host.service("ptz1", "ptz")


def test_a_head_on_auto_drives_the_camera_its_ndi_in_shows(ctx):
    """The address comes from the NDI source chosen beside the head, and follows it to another."""
    sources = {"PC (Cam)": "192.0.2.7:5961", "PC (Other)": "192.0.2.8:5961"}
    (host, head), t0 = _auto(ctx, sources), time.monotonic()
    try:
        assert _frames(host, WAIT, t0, until=lambda: head.opened == ("192.0.2.7", visca.PORT))
        sources.clear()                                 # NDI loses it for a moment: the camera is kept
        _frames(host, 1.0, t0)
        assert head.opened == ("192.0.2.7", visca.PORT)
        host.apply_control_message("/lumensynth/ndi1/source", ["Other"])
        _frames(host, 0.1, t0)
        assert head.opened is None and "waiting for the NDI source" in head.report()["status"]   # never the old camera
        sources["PC (Other)"] = "192.0.2.8:5961"
        host.graph.receives.receivers.clear()           # as its receiver finds it
        assert _frames(host, WAIT, t0, until=lambda: head.opened == ("192.0.2.8", visca.PORT))
    finally:
        host.release()


def test_an_ndi_hx_cameras_name_says_its_address(ctx):
    (host, head), t0 = _auto(ctx, {"CAMERA (Cam, 192.0.2.9)": "192.0.2.7:5961"}), time.monotonic()
    try:
        assert _frames(host, WAIT, t0, until=lambda: head.opened == ("192.0.2.9", visca.PORT))
    finally:
        host.release()


@pytest.mark.parametrize("address, opened", [("none", None), ("192.0.2.1:99", ("192.0.2.1", 99))])
def test_an_address_set_by_hand_is_left_alone(ctx, address, opened):
    (host, head), t0 = _auto(ctx, {"PC (Cam)": "192.0.2.7:5961"}, address), time.monotonic()
    try:
        _frames(host, 0.8, t0)
        assert head.opened == opened
    finally:
        host.release()


def test_addresses_without_the_ndi_runtime_come_from_names_alone():
    def missing():
        raise OSError("no runtime")
    addresses = ndi_runtime.Addresses(missing)
    assert addresses.of("PC (Cam)") is None and addresses.of("CAMERA (Cam, 192.0.2.9)") == "192.0.2.9"
    assert ndi_runtime.address_in("PC (Version 1.2.3)") is None and ndi_runtime.address_in("any") is None
    addresses.close()


def test_connecting_takes_the_cameras_position_and_moves_nothing(running):
    r = running(FakeCamera(pan=20080, tilt=3120, zoom=718))
    # pan, tilt and zoom come back in separate inquiries: wait for all three
    assert r.run(WAIT, until=lambda: abs(r.value("pan") - 0.6) < 1e-3 and abs(r.value("zoom") - 0.4996) < 1e-3)
    assert r.value("tilt") == pytest.approx(-0.5, abs=1e-3) and r.value("zoom") == pytest.approx(0.4996, abs=1e-3)
    assert r.cam.position() == (20080, 3120, 718)
    assert "VISCA 127.0.0.1" in r.host.service("ptz1", "ptz").report()["status"]


@pytest.mark.timing
def test_pan_goes_where_its_set_within_max_speed(running):
    r = running(max_speed=1.0)
    r.run(0.5)
    r.send("pan", 0.1)
    t0 = time.monotonic()
    assert r.run(WAIT, until=lambda: abs(r.cam.position()[0] - TONGVEO.to_raw("pan", 0.1)) <= 2)
    took = time.monotonic() - t0
    assert took >= (TONGVEO.to_raw("pan", 0.1) - 12550) / PAN_TOP * 0.8   # no faster than the camera's top


def test_speed_mode_moves_while_held(running):
    r = running(pan_mode="speed", max_speed=0.5)
    r.ready()
    start = r.cam.position()[0]
    r.send("pan_speed", -1.0)
    assert r.run(WAIT, until=lambda: r.cam.position()[0] < start - 200)
    assert r.cam.moving()
    r.send("pan_speed", 0.0)
    assert r.run(WAIT, until=lambda: not r.cam.moving())
    assert r.run(WAIT, until=lambda: abs(r.value("pan") - TONGVEO.from_raw("pan", r.cam.position()[0])) <= 0.01)


def test_stop_halts_the_camera(running):
    r = running(pan_mode="speed", max_speed=1.0)
    r.ready()
    r.send("pan_speed", 1.0)
    assert r.run(WAIT, until=r.cam.moving)
    r.send("stop")
    assert r.run(WAIT, until=lambda: not r.cam.moving())
    assert r.value("pan_speed") == 0.0


def test_leaving_the_camera_mid_drive_stops_it(running):
    r = running(pan_mode="speed", max_speed=1.0)
    r.ready()
    r.send("pan_speed", 1.0)
    assert r.run(WAIT, until=r.cam.moving)
    r.send("address", "none")                                   # or the module is removed
    assert r.run(WAIT, until=lambda: not r.cam.moving())


def test_the_range_is_a_limit_nothing_passes(running):
    r = running(max_speed=1.0)
    r.ready()
    r.send("pan/range", -0.2, 0.05)
    r.send("pan", 1.0)                                          # clamped
    limit = TONGVEO.to_raw("pan", 0.05) // 2 * 2
    assert r.run(WAIT, until=lambda: r.cam.position()[0] == limit and not r.cam.moving())
    r.run(0.3)
    assert r.cam.position()[0] == limit
    r.send("pan_mode", "speed")
    r.send("pan_speed", 1.0)                                    # a drive stops at it too
    r.run(1.0)
    assert r.cam.position()[0] <= TONGVEO.to_raw("pan", 0.05)


def test_readback_updates_the_module_and_osc_feedback(running):
    r = running()
    r.ready()
    with r.cam.lock:
        r.cam.pan.go(18825, 2000)                               # its own remote: to pan 0.5
    r.run(WAIT, until=lambda: abs(r.value("pan") - 0.5) <= FOLLOWED and not r.cam.moving())   # 3.1 s of travel
    r.run(ADOPT_AFTER + 0.2)
    assert r.value("pan") == pytest.approx(0.5, abs=FOLLOWED)
    sent = dict(r.host.controls())
    assert sent["/lumensynth/ptz1/pan"] == [pytest.approx(r.value("pan"))]


@pytest.mark.timing
def test_the_rate_holds_under_a_modulator_driving_pan_every_frame(running):
    r = running(max_speed=1.0, command_rate=10)
    r.host.apply_control_message("/lumensynth/ptz1/pan/mod/shape", ["sine"])
    r.host.apply_control_message("/lumensynth/ptz1/pan/mod/sync", [0])
    r.host.apply_control_message("/lumensynth/ptz1/pan/mod/rate", [2.0])
    r.host.apply_control_message("/lumensynth/ptz1/pan/mod/depth", [0.2])
    r.run(0.5)
    t0 = time.monotonic()
    r.run(2.0)
    times = [at for at, p in r.cam.commands if at >= t0 and p[:4] == b"\x81\x01\x06\x02"]
    assert len(times) >= 15                                      # it moves...
    for t in times:
        assert sum(t <= u < t + 1.0 for u in times) <= 10 + 1   # ...within 10 a second


def test_a_live_edit_keeps_the_camera_open(running):
    r = running()
    r.ready()
    client = r.host.service("ptz1", "ptz").client
    r.host.apply_control_message("/lumensynth/instance/add", ["ptz", "ptz2"])
    r.run(0.3)
    assert r.host.service("ptz1", "ptz").client is client       # handed over, not reopened
    assert len(r.cam.controls) == 1                             # the warm-up opened nothing
    assert r.host.service("ptz2", "ptz").client is None         # no address: no camera


class _WatchedSocket:
    """A socket that notes which thread calls each of its methods, and otherwise is the socket."""

    def __init__(self, sock):
        self._sock, self.calls = sock, []

    def __getattr__(self, name):
        attr = getattr(self._sock, name)
        if not callable(attr):
            return attr

        def call(*args, **kwargs):
            self.calls.append((threading.get_ident(), name))
            return attr(*args, **kwargs)
        return call


def test_a_silent_camera_never_stalls_a_frame(running, monkeypatch):
    """A camera that never answers can't hold up the frame: the frame thread never touches the
    camera's socket, which only the client's own thread sends on and waits at, nor looks up its
    name (#608). Checked by who calls them rather than by timing frames, which a loaded runner
    slows anyway."""
    lookups, resolve = [], visca.socket.gethostbyname

    def gethostbyname(name):
        lookups.append(threading.get_ident())
        return resolve(name)
    monkeypatch.setattr(visca.socket, "gethostbyname", gethostbyname)
    r = running()
    r.cam.answering = False
    r.run(0.1)
    client = r.host.service("ptz1", "ptz").client
    assert wait_for(lambda: client._sock is not None, WAIT)
    watched = client._sock = _WatchedSocket(client._sock)
    frame_thread, t0, frames = threading.get_ident(), time.monotonic(), 0
    while time.monotonic() - t0 < 1.0 or frames < 30:
        s = time.monotonic()
        r.host.set_time(s - r.t0)
        r.host.run_frame()
        r.send("pan", math.sin(s))
        frames += 1
    assert [name for ident, name in watched.calls if ident == frame_thread] == []
    assert frame_thread not in lookups and lookups                   # the client's thread found the camera
    sent = [name for ident, name in watched.calls if ident != frame_thread]
    assert "sendto" in sent and "recvfrom" in sent           # the client's thread: sends, and waits for replies
    assert "not answering" in r.host.service("ptz1", "ptz").report()["status"]


# ---------------------------------------------------------------- the real camera (by hand)

@pytest.mark.skipif(not os.environ.get("LUMENSYNTH_PTZ_CAMERA"),
                    reason="set LUMENSYNTH_PTZ_CAMERA to a VISCA camera's host[:port] to run it")
def test_the_real_camera_moves_and_comes_back():
    """A small, slow pan and zoom on the real camera, put back where it was."""
    client = visca.Client(visca.parse_address(os.environ["LUMENSYNTH_PTZ_CAMERA"]))
    if not wait_for(lambda: {"pan", "tilt", "zoom"} <= set(client.status()["readback"]), 3.0):
        client.close()
        pytest.fail("the camera didn't answer")
    start = dict(client.status()["readback"])
    try:
        client.send("pan_tilt", visca.pan_tilt_absolute(start["pan"] + 200, start["tilt"]))
        assert wait_for(lambda: abs(client.status()["readback"]["pan"] - start["pan"] - 200) <= 4, 5.0)
        client.send("pan_tilt", visca.pan_tilt_absolute(start["pan"], start["tilt"]))
        assert wait_for(lambda: abs(client.status()["readback"]["pan"] - start["pan"]) <= 4, 5.0)
    finally:
        client.send("pan_tilt", visca.pan_tilt_absolute(start["pan"], start["tilt"]))
        time.sleep(1.0)
        client.close()


# ---------------------------------------------------------------- focus, exposure, white balance, presets

def test_setting_commands_are_sonys_bytes():
    assert visca.focus_mode("auto") == bytes.fromhex("8101043802FF")
    assert visca.focus_mode("manual") == bytes.fromhex("8101043803FF")
    assert visca.focus_one_push() == bytes.fromhex("8101041801FF")
    assert visca.focus_absolute(0x1234) == bytes.fromhex("8101044801020304FF")
    assert visca.focus_absolute(-93) == bytes.fromhex("81010448 0F0F0A03 FF".replace(" ", ""))   # signed
    assert visca.exposure_mode("manual") == bytes.fromhex("8101043903FF")
    assert visca.exposure_mode("shutter_priority") == bytes.fromhex("810104390AFF")
    assert visca.exposure_mode("iris_priority") == bytes.fromhex("810104390BFF")
    assert visca.setting("gain", 9) == bytes.fromhex("8101044C00000009FF")
    assert visca.setting("shutter", 0x15) == bytes.fromhex("8101044A00000105FF")
    assert visca.setting("iris", 0x0B) == bytes.fromhex("8101044B0000000BFF")
    assert visca.setting("red_gain", 0xC8) == bytes.fromhex("810104430000 0C08 FF".replace(" ", ""))
    assert visca.white_balance_mode("manual") == bytes.fromhex("8101043505FF")
    assert visca.white_balance_mode("outdoor") == bytes.fromhex("8101043502FF")
    assert visca.white_balance_one_push() == bytes.fromhex("8101041005FF")
    assert visca.home() == bytes.fromhex("81010604FF")
    assert visca.preset_recall(3) == bytes.fromhex("8101043F0203FF")
    assert visca.preset_store(127) == bytes.fromhex("8101043F017FFF")


def commands_of(cam, code):
    """The setting commands (81 01 04 <code> ...) the camera got."""
    return [p for p in cam.commands_since() if p[:4] == bytes([0x81, 0x01, 0x04, code])]


def test_connecting_takes_the_cameras_settings_and_sends_none(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    assert r.value("gain") == pytest.approx(3 / 99)                     # the fake's gain 3 of 0..99
    assert r.value("shutter") == pytest.approx((10 - 9) / 18)           # shutter 10 of 9..27
    assert r.value("iris") == pytest.approx(8 / 15)
    assert r.value("focus_mode") == "auto" and r.value("exposure") == "auto"
    assert r.value("white_balance") == "auto"                           # it reads EE: left as it was
    assert not any(p[:3] == b"\x81\x01\x04" and p[3] != 0x47 for p in r.cam.commands_since())


def test_each_setting_sends_its_command(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("exposure", "manual")
    r.send("gain", 0.6)
    r.send("shutter", 1.0)
    r.send("white_balance", "manual")
    r.send("red_gain", 0.25)
    r.send("focus_mode", "manual")
    want = {0x39: 0x03, 0x4C: round(0.6 * 99), 0x4A: 27, 0x35: 0x05, 0x43: round(0.25 * 99), 0x38: 0x03}
    assert r.run(WAIT, until=lambda: all(r.cam.settings.get(k) == v for k, v in want.items()))
    r.send("focus_one_push")
    r.send("white_balance", "one_push")
    r.send("white_balance_one_push")
    assert r.run(WAIT, until=lambda: len(r.cam.one_pushes) >= 2)
    r.run(0.3)
    assert r.cam.one_pushes == ["focus", "white_balance"]


def test_focus_speed_drives_the_focus_and_a_position_is_never_sent_to_the_tongveo(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.send("focus_speed", 1.0)                                          # far
    assert r.run(WAIT, until=lambda: visca.signed16(r.cam.focus) < visca.signed16(0xF830) - 10)
    r.send("focus_speed", 0.0)
    assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)
    r.run(0.1)
    sent = r.cam.commands_since()
    assert visca.focus_drive(1, 7) in sent and sent[-1] == visca.focus_drive(0)
    assert not any(p[:4] == b"\x81\x01\x04\x48" for p in sent)
    focus = visca.signed16(r.cam.focus)
    assert focus < visca.signed16(0xF830) - 10                          # it went towards far
    r.run(0.3)
    assert visca.signed16(r.cam.focus) == focus                         # and stopped
    assert "focus" not in r.report()["unsupported"]                     # it is driven to a position instead


def _focused(r):
    """Where the fake's focus is, near (0) to far (1)."""
    return TONGVEO.from_raw("focus", r.cam.focus)


def test_a_focus_position_is_driven_to_by_readback_on_a_camera_that_takes_none(running):
    """scoobiekw/MagicLumenSynth#865: the Focus wheel plays `focus`, and the Tongveo ignores a direct
    position, so its focus is driven there, slowly once it is near, and stops. The parameter keeps
    what was asked. In auto the parameter follows the camera, and turning it moves nothing."""
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    assert r.run(WAIT, until=lambda: abs(r.value("focus") - _focused(r)) < 0.003)       # taken from the camera
    start = _focused(r)
    r.send("focus", start + 0.3)                                        # in auto: it goes back to the camera's
    assert r.run(WAIT, until=lambda: abs(r.value("focus") - start) < 0.003)
    assert not commands_of(r.cam, 0x08)
    r.send("focus_mode", "manual")
    for by in (0.05, -0.05):                                              # far, then near again
        target = start + max(by, 0.0)
        r.send("focus", target)
        assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
        assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)
        r.run(1.0)
        assert abs(_focused(r) - target) < 0.01 and not r.cam.focus_axis.moving
        assert r.value("focus") == pytest.approx(target)
    sent = commands_of(r.cam, 0x08)
    assert visca.focus_drive(1, 7) in sent and visca.focus_drive(-1, 7) in sent and sent[-1] == visca.focus_drive(0)
    assert not commands_of(r.cam, 0x48)
    assert sent.count(visca.focus_drive(1, 7)) > 2                      # sent again on the way: one may be missed


class ReadsLate(FakeCamera):
    """Its focus reads where it was 0.45 s ago, as the Tongveo's does."""
    def _inquiry(self, m):
        if m != visca.FOCUS_INQUIRY:
            return super()._inquiry(m)
        was, now = self.__dict__.setdefault("was", collections.deque()), time.monotonic()
        was.append((now, self.focus_axis.reading))
        while len(was) > 1 and was[1][0] <= now - 0.45:
            was.popleft()
        return b"\x90\x50" + visca.nibbles(was[0][1] & 0xFFFF) + b"\xFF"


def test_a_small_step_of_the_focus_is_one_short_run_whatever_readback_says(running):
    """A tap of the controller's focus + or \u2212: the lens goes that way for a moment and stops, by
    time, since readback comes too late to stop it by. Back takes it back; quick taps add up."""
    r = running(ReadsLate())
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.run(1.0)

    def taps(*ways, apart=0.12):
        start, asked = r.cam.focus_axis.pos, r.value("focus")
        for way in ways:
            asked += way * 0.005
            r.send("focus", asked)
            t = time.monotonic()
            r.run(apart)
        assert r.run(3.0, until=lambda: not r.cam.focus_axis.moving)
        return (start - r.cam.focus_axis.pos) / 47.0, time.monotonic() - t      # seconds of travel at full speed, far +

    for way in (1, 1, -1, -1, 1):
        ran, took = taps(way, apart=0.1)
        assert 0.15 < ran * way < 0.42 and took < 0.6, (way, ran, took)
        r.run(0.2)
    ran, _ = taps(1, 1, 1)
    assert 0.6 < ran < 1.0
    ran, _ = taps(1, -1, -1)                                            # turned round on the way
    assert -0.45 < ran < -0.05
    r.run(2.5)
    assert r.value("focus") == pytest.approx(_focused(r), abs=0.006) and not commands_of(r.cam, 0x48)


def test_a_focus_step_as_the_rocker_is_let_go_runs_no_longer_than_any_other(running):
    """Both in one frame, the other way (a scene recalled, two fingers): the step's clock had stood
    still since the last step, so the lens was sent back for all of that time, to its end."""
    r = running(ReadsLate())
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.run(0.5)
    r.send("focus_speed", -1.0)
    r.run(1.5)
    r.send("focus_speed", 0.0)
    r.send("focus", r.value("focus") + 0.005)
    at = r.cam.focus_axis.pos
    r.run(1.5)
    assert not r.cam.focus_axis.moving and abs(r.cam.focus_axis.pos - at) < 47 * 0.6


def test_a_small_step_of_the_zoom_is_one_short_run_and_quick_ones_join_up(running):
    """A tap of the controller's zoom + or \u2212, 2%: the lens drives that way for a moment, no jump to
    a position (one sent during another's move pauses the lens: measured on the Tongveo), and taps
    a finger's pace apart are one movement. The value then takes where the lens rests."""
    r = running(FakeCamera(zoom=400))
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.run(0.5)

    def taps(*ways, apart):
        at, asked, starts, was = r.cam.zoom.pos, r.value("zoom"), 0, False
        for k, way in enumerate(ways):
            asked += way * 0.02
            r.send("zoom", asked)
            end = time.monotonic() + (apart if k < len(ways) - 1 else 1.0)
            while time.monotonic() < end:
                r.run(0.02)
                r.cam.advance()
                starts, was = starts + (r.cam.zoom.moving and not was), r.cam.zoom.moving
        assert not was
        return (r.cam.zoom.pos - at) / 1437, starts

    for way in (1, -1, -1, 1):
        moved, starts = taps(way, apart=0)
        assert 0.012 < moved * way < 0.03 and starts == 1, (way, moved, starts)
    for way in (1, -1):
        moved, starts = taps(*[way] * 4, apart=0.18)
        assert 0.055 < moved * way < 0.1 and starts <= 2, (way, moved, starts)
    moved, _ = taps(1, -1, -1, apart=0.1)                               # turned round on the way
    assert -0.035 < moved < -0.005
    r.run(2.0)
    assert r.value("zoom") == pytest.approx(r.cam.zoom.pos / 1437, abs=0.005) and not commands_of(r.cam, 0x47)


def test_a_zoom_stop_the_camera_misses_is_sent_again(running):
    """After a step of it, else the lens runs on to its end."""
    r = running(MissesStops(zoom=400))
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.cam.missed = 3
    r.send("zoom", r.value("zoom") + 0.02)
    assert r.run(5.0, until=lambda: r.cam.missed == 0 and not r.cam.zoom.moving)
    r.run(2.0)
    assert not r.cam.zoom.moving and r.value("zoom") == pytest.approx(r.cam.zoom.pos / 1437, abs=0.005)


class MissesStops(FakeCamera):
    """Acknowledges its next `missed` focus or zoom stops and drives on, as the Tongveo does now and then."""
    missed = 0

    def _command(self, m):
        if m in (visca.focus_drive(0), visca.zoom_stop()) and self.missed:
            self.missed -= 1
            return True
        return super()._command(m)


@pytest.mark.parametrize("by", ["position", "speed", "stop"])
def test_a_focus_stop_the_camera_misses_is_sent_again(running, by):
    """Else the lens runs on to its end, with nothing left to stop it."""
    r = running(MissesStops())
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.run(0.3)
    r.cam.missed = 3                                                     # both of one, and one of the next
    if by == "position":
        r.send("focus", _focused(r) + 0.01)
    else:
        r.send("focus_speed", 1.0)
    assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
    if by == "stop":
        r.send("stop")
    r.send("focus_speed", 0.0)
    assert r.run(WAIT, until=lambda: not r.cam.missed)
    assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)
    r.run(2.0)
    sent = len(commands_of(r.cam, 0x08))
    r.run(1.0)
    assert len(commands_of(r.cam, 0x08)) == sent and not r.cam.focus_axis.moving      # at rest: nothing more to say


def test_a_stopped_focus_leaves_autofocus_alone(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.send("focus_speed", 1.0)
    assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
    r.send("focus_speed", 0.0)
    assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)
    r.send("focus_mode", "auto")
    r.run(0.2)
    sent = len(commands_of(r.cam, 0x08))
    r.cam.focus_axis.drive(-47.0)                                       # the camera focuses for itself
    r.run(2.0)
    assert len(commands_of(r.cam, 0x08)) == sent


def test_a_focus_the_lens_cant_reach_is_given_up_and_the_parameter_says_where_it_is(running):
    """A drive that gets no nearer stops, not to run on."""
    r = running(FakeCamera(focus_range=(-2200, -1973), focus=-2150 & 0xFFFF))
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.send("focus", 0.9)
    assert r.run(WAIT, until=lambda: commands_of(r.cam, 0x08)[-1:] == [visca.focus_drive(1, 7)])
    assert r.run(WAIT, until=lambda: commands_of(r.cam, 0x08)[-1:] == [visca.focus_drive(0)])
    assert r.run(WAIT, until=lambda: abs(r.value("focus") - _focused(r)) < 0.003)
    r.run(0.4)                                                          # its stop goes twice
    before = len(commands_of(r.cam, 0x08))
    r.run(0.5)
    assert len(commands_of(r.cam, 0x08)) == before                      # and it stays there


def test_stop_autofocus_and_a_lost_camera_end_a_focus_on_its_way(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    for end in (("stop",), ("focus_mode", "auto"), ("address", "none")):
        r.send("focus_mode", "manual")
        r.run(0.3)
        r.send("focus", 1.0)
        assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
        r.send(*end)
        assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving), end
        r.run(0.5)
        assert not r.cam.focus_axis.moving, end


def test_manual_focus_stays_manual_through_a_zoom(running):
    """The Tongveo turns its autofocus on with any zoom: manual is asked for again once it rests.
    With autofocus on, a zoom asks for nothing."""
    r = running(profile="Tongveo", max_speed=1.0)
    r.ready()
    manual = visca.focus_mode("manual")
    r.send("zoom", 0.2)
    assert r.run(WAIT, until=lambda: r.cam.position()[2] > 100 and not r.cam.moving())
    r.run(2.0)
    assert manual not in r.cam.commands_since()
    r.send("focus_mode", "manual")
    assert r.run(WAIT, until=lambda: r.cam.settings[0x38] == 0x03)
    r.send("zoom", 0.5)
    assert r.run(WAIT, until=lambda: r.cam.settings[0x38] == 0x02)        # the camera's own doing
    # A frame a second late, on a busy machine, asks for manual just before the zoom's last small move, which
    # turns autofocus on again: manual is then asked for once more, a second after that move (#945).
    assert r.holds(1.5, lambda: r.cam.settings[0x38] == 0x03 and not r.cam.moving())
    assert r.value("focus_mode") == "manual"
    r.send("focus_speed", 0.5)                                          # the focus held, then a zoom
    assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
    r.send("zoom", 0.3)
    assert r.run(WAIT, until=lambda: r.cam.settings[0x38] == 0x02)
    r.run(3.0)
    r.send("focus_speed", 0.0)
    assert r.run(WAIT, until=lambda: r.cam.settings[0x38] == 0x03)


def test_stop_and_leaving_the_camera_stop_the_focus_drive_too(running):
    r = running()
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("focus_mode", "manual")
    r.send("focus_speed", -1.0)
    assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
    r.send("stop")
    assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)
    assert r.value("focus_speed") == 0.0
    r.send("focus_speed", -1.0)
    assert r.run(WAIT, until=lambda: r.cam.focus_axis.moving)
    r.send("address", "none")
    assert r.run(WAIT, until=lambda: not r.cam.focus_axis.moving)


def test_autofocus_is_followed_and_manual_starts_where_it_left_off(running):
    r = running(FakeCamera(pan=0, tilt=0, pan_range=SONY.pan, tilt_range=SONY.tilt, zoom_range=SONY.zoom,
                           direct_focus=True, focus_range=(0, 0xFFFF), focus=0x1000), profile="Sony")
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.cam.focus = SONY.to_raw("focus", 0.3)                             # the camera focuses
    assert r.run(WAIT, until=lambda: abs(r.value("focus") - 0.3) < 0.001)
    before = len(r.cam.commands_since())
    r.send("focus_mode", "manual")
    assert r.run(WAIT, until=lambda: len(r.cam.commands_since()) > before)
    r.run(0.5)
    assert r.cam.commands_since()[before:] == [visca.focus_mode("manual")]   # and no focus move


def test_recall_with_an_argument_sets_the_preset_and_the_faders_follow(running):
    r = running()
    r.ready()
    with r.cam.lock:
        r.cam.presets[3] = (18825, 6240, 0)                             # stored: pan 0.5
    r.send("recall", 3)
    assert r.value("preset") == 3
    assert r.run(WAIT, until=lambda: abs(r.value("pan") - 0.5) <= FOLLOWED and not r.cam.moving())   # followed
    assert visca.preset_recall(3) in r.cam.commands_since()
    assert abs(r.cam.position()[0] - 18825) <= 2                        # and nothing pulled it back


def test_store_and_home(running):
    r = running(FakeCamera(pan=20000))
    r.ready()
    r.send("store", 7)
    assert r.run(WAIT, until=lambda: 7 in r.cam.presets)
    assert r.cam.presets[7][0] == 20000
    r.send("home")
    assert r.run(WAIT, until=lambda: abs(r.value("pan")) <= FOLLOWED and not r.cam.moving()), \
        (r.value("pan"), r.cam.position(), r.readback())                # home: the middle
    assert r.cam.position()[0] == 12550


def test_a_trigger_fired_while_the_settings_are_read_still_goes():
    # #381: Home, or a preset stored or recalled, before the module had taken the camera's
    # settings (it waits up to TAKE_SETTINGS for them) was dropped.
    class Client:
        def __init__(self):
            self.sent = []

        def ask(self, names):
            pass

        def send(self, key, payload):
            self.sent.append(key)

    params = {"focus_mode": "auto", "exposure": "auto", "white_balance": "auto", "gain": 0.0, "shutter": 0.0,
              "iris": 0.0, "red_gain": 0.0, "blue_gain": 0.0, "focus": 0.0, "focus_speed": 0.0, "preset": 7.0,
              **{t: 0 for t in ptz.Settings.TRIGGERS}}
    settings, client = ptz.Settings(TONGVEO), Client()
    reading = {"readback": {}, "unread": []}
    settings.step(params, reading, 0.0, client)
    fired = {**params, "store": 1, "home": 1}                           # fired while it reads them
    settings.step(fired, reading, 0.1, client)
    assert settings.last is None and client.sent == []
    settings.step(fired, reading, ptz.TAKE_SETTINGS + 0.1, client)      # taken (here: given up on)
    settings.step(fired, reading, ptz.TAKE_SETTINGS + 0.2, client)
    assert client.sent == ["home", "store"]
    settings.step(fired, reading, ptz.TAKE_SETTINGS + 0.3, client)
    assert client.sent == ["home", "store"]                             # once


def test_what_the_camera_refuses_shows_as_not_supported(running):
    r = running(FakeCamera(refuse={"home", "gain"}))
    assert r.run(WAIT, until=lambda: r.value("gain") != 0)
    r.send("home")
    r.send("gain", 0.5)
    assert r.run(WAIT, until=lambda: {"home", "gain"} <= set(r.host.service("ptz1", "ptz").report()["unsupported"]))
    assert "shutter" not in r.host.service("ptz1", "ptz").report()["unsupported"]


def test_what_the_profile_says_the_camera_cant_do_is_never_sent(running):
    lacking = dataclasses.replace(TONGVEO, name="NoPresets", supports=TONGVEO.supports - {"presets"})
    ptz.PROFILES["nopresets"] = lacking
    try:
        r = running(profile="NoPresets")
        r.ready()
        r.send("recall", 2)
        r.run(0.3)
        assert not any(p[:4] == b"\x81\x01\x04\x3F" for p in r.cam.commands_since())
        assert {"preset", "recall", "store"} <= set(r.host.service("ptz1", "ptz").report()["unsupported"])
    finally:
        del ptz.PROFILES["nopresets"]


@pytest.mark.parametrize("change", [
    lambda ps: ps["recall"].update(takes="address"),            # a text, not a float
    lambda ps: ps["recall"].update(takes="nothing"),            # not a parameter of the module
    lambda ps: ps["max_speed"].update(takes="preset"),          # only a trigger takes an argument
])
def test_takes_names_a_float_of_its_module_on_a_trigger(tmp_path, change):
    raw = json.loads((MODULES_DIR / "ptz" / "manifest.json").read_text(encoding="utf-8"))
    change({p["id"]: p for p in raw["parameters"]})
    (tmp_path / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


# ---------------------------------------------------------------- profiles, degrees, Learn (part 3)
def test_a_profile_keeps_as_json_and_a_bad_one_is_refused():
    for p in (SONY, TONGVEO):
        assert ptz.profile_from_dict(json.loads(json.dumps(p.to_dict()))) == p
    for bad in ({"name": "x", "pan": [0, 1], "tilt": [0, 1]},                       # no zoom
                {"name": "x", "pan": [5, 5], "tilt": [0, 1], "zoom": [0, 1]},       # flat
                {"name": "x", "pan": [0, 1], "tilt": [0, 1], "zoom": [0, 1], "signed": ["roll"]},
                {"name": "x", "pan": [0, 1], "tilt": [0, 1], "zoom": [0, 1], "colour": 3},
                {"name": "", "pan": [0, 1], "tilt": [0, 1], "zoom": [0, 1]}, ["not", "a", "profile"]):
        with pytest.raises(ValueError):
            ptz.profile_from_dict(bad)


def test_degrees_and_focal_length_map_through_the_profile():
    assert TONGVEO.degrees("pan", 0.0) == pytest.approx(0.0)
    assert TONGVEO.degrees("pan", 1.0) == pytest.approx(25100 / 96.5 / 2)          # 96.5 counts a degree
    assert TONGVEO.from_degrees("tilt", 30.0) == pytest.approx(30 * 90.9 * 2 / 12480)
    assert SONY.degrees("tilt", -1.0) == pytest.approx(-20.0) and SONY.from_degrees("pan", 170) == pytest.approx(1.0)
    assert dataclasses.replace(SONY, pan_degrees=None).degrees("pan", 0.5) is None
    assert TONGVEO.focal_length(0) == pytest.approx(3700) and TONGVEO.focal_length(1437) == pytest.approx(56500)
    mid = TONGVEO.focal_length(599)                                                # ln f halfway
    assert mid == pytest.approx(math.sqrt(3700 * 26600))


def test_learned_ends_say_which_axes_are_signed():
    ranges, signed = ptz_learn.learned({"pan": [0xF725, 0x08DB], "tilt": [0, 12480], "zoom": [None, 5]},
                                       frozenset({"tilt", "focus"}))
    assert ranges == {"pan": (-2267, 2267), "tilt": (0, 12480)}
    assert signed == {"pan", "focus"}


def sweep_until(sweep, readback_at, start, stop, dt=0.05):
    """Steps `sweep` from `start` to `stop` on a clock of its own (no wall clock): readback_at(now)
    gives (readback, read_at). Returns the commands sent."""
    sent, n = [], 0
    while start + n * dt <= stop and not sweep.done:
        now = start + n * dt
        sent += sweep.step(*readback_at(now), now)
        n += 1
    return sent


def test_a_sweep_started_on_a_readback_older_than_lost_still_runs():
    # Learn may start on a camera answering within visca.ANSWERING but read back 1.5 s ago (#426)
    assert ptz_learn.LOST < 1.5 < visca.ANSWERING
    here = {"pan": 1000, "tilt": 500, "zoom": 100}
    sweep = ptz_learn.Sweep(here, now=10.0)

    def readback_at(now):           # the next read comes 0.3 s in, then every 0.2 s (visca.POLL)
        return (here, 8.5) if now < 10.3 else (here, 10.3 + (now - 10.3) // 0.2 * 0.2)

    sent = sweep_until(sweep, readback_at, 10.0, 11.0)
    assert not sweep.returning and sweep.error is None, sweep.status()
    assert sent[0] == ptz_learn.Sweep(here, 0.0)._drive()                  # it drove to the left end


def test_a_camera_that_goes_silent_mid_sweep_ends_it_after_lost():
    here = {"pan": 1000, "tilt": 500, "zoom": 100}
    sweep = ptz_learn.Sweep(here, now=0.0)
    silent = 2.0                    # the last readback there will be

    def readback_at(now):           # driving left until it goes silent: no end found yet
        heard = min(now, silent)
        return {**here, "pan": 1000 - round(heard * 100)}, heard

    sweep_until(sweep, readback_at, 0.0, silent + ptz_learn.LOST - 0.05)
    assert not sweep.returning, sweep.status()                             # not yet
    sweep_until(sweep, readback_at, silent + ptz_learn.LOST + 0.05, silent + ptz_learn.LOST + 0.05)
    assert sweep.returning and sweep.error == "the camera stopped answering"


def test_a_sweep_with_no_fresh_readback_since_it_started_ends_after_lost():
    here = {"pan": 1000, "tilt": 500, "zoom": 100}
    sweep = ptz_learn.Sweep(here, now=10.0)
    sweep_until(sweep, lambda now: (here, 8.5), 10.0, 10.0 + ptz_learn.LOST - 0.05)
    assert not sweep.returning
    sweep_until(sweep, lambda now: (here, 8.5), 10.0 + ptz_learn.LOST + 0.05, 10.0 + ptz_learn.LOST + 0.05)
    assert sweep.error == "the camera stopped answering"


def test_profiles_are_kept_in_settings_over_the_built_in_ones(tmp_path):
    store = ptz.ProfileStore(str(tmp_path))
    assert store.get("tongveo") == TONGVEO and "Sony" in store.names()
    mine = dataclasses.replace(TONGVEO, pan=(10, 20000))
    store.save(mine)
    again = ptz.ProfileStore(str(tmp_path))
    assert again.get("Tongveo") == mine and again.get("Studio B") is None
    with pytest.raises(ValueError):
        ptz.ProfileStore(None).save(mine)                                       # nowhere to keep it


SMALL = dict(pan=1000, tilt=500, zoom=100, pan_range=(100, 2100), tilt_range=(50, 1050), zoom_range=(0, 300))


@pytest.mark.timing
def test_learns_sweep_finds_the_end_stops_and_goes_back(running):
    r = running(FakeCamera(**SMALL))
    r.ready()                   # Learn needs pan, tilt and zoom read back, not only an answer (#423)
    r.learn()
    assert r.report()["learning"]
    assert r.run(40.0, until=lambda: not r.report()["learning"])
    assert "Learned" in r.report()["learn"], r.report()["learn"]
    copy = r.copy()
    assert (copy["pan"], copy["tilt"], copy["zoom"]) == ([100, 2100], [50, 1050], [0, 300])
    assert r.run(WAIT, until=lambda: not r.cam.moving())
    assert r.cam.position() == (1000, 500, 100)                            # back where it started
    assert r.report()["profile_state"] == "differs"                        # from the built-in Tongveo
    assert r.report()["profile"]["pan"] == [100, 2100]                     # and it is used
    assert r.cam.position() == (1000, 500, 100)                            # which moves nothing


@pytest.mark.timing
def test_the_sweep_keeps_to_a_narrowed_range_by_not_starting_and_stop_cancels_it(running):
    r = running(FakeCamera(**SMALL))
    r.ready()                   # Learn needs pan, tilt and zoom read back, not only an answer (#423)
    r.send("pan/range", -0.5, 0.5)
    ok, why = r.ptz("learn", "sweep")
    assert not ok and "widen" in why, why
    r.send("pan/range", -1, 1)
    r.learn()
    assert r.run(WAIT, until=r.cam.moving)
    r.send("stop")
    r.run(0.3)
    assert r.run(WAIT, until=lambda: not r.report()["learning"] and not r.cam.moving())
    assert "stopped" in r.report()["learn"]
    assert r.cam.position() == (1000, 500, 100)
    assert r.copy()["pan"] == [0, 25100]                                   # nothing learned
    r.learn()
    assert r.run(WAIT, until=r.cam.moving)
    left = time.monotonic()
    r.send("address", "none")                                              # leaving the camera ends it
    assert r.run(WAIT, until=lambda: visca.pan_tilt_stop() in r.cam.commands_since(left))   # stopped,
    assert r.run(WAIT, until=lambda: not r.cam.moving())                   # not left to run on
    assert not r.report()["learning"]


def test_jog_and_mark_records_each_end(running):
    r = running(FakeCamera(**SMALL))
    assert r.run(WAIT, until=lambda: r.report()["answering"])
    for mark, axis, at in (("left", "pan", 300), ("right", "pan", 1900), ("up", "tilt", 900), ("wide", "zoom", 20)):
        with r.cam.lock:
            getattr(r.cam, axis).pos = float(at)                           # jogged there
        assert r.run(WAIT, until=lambda: r.readback().get(axis) == at)
        assert r.ptz("mark", mark)[0]
    copy = r.copy()
    assert copy["pan"] == [300, 1900] and copy["tilt"] == [0, 900] and copy["zoom"] == [20, 1437]
    assert not r.ptz("mark", "sideways")[0]


def test_a_patch_carries_its_profile_and_a_differing_copy_asks_which(running, tmp_path):
    folder = str(tmp_path)
    ptz.ProfileStore(folder).save(dataclasses.replace(TONGVEO, pan=(10, 20000)))
    r = running(folder=folder, extra={"ptz_profile": TONGVEO.to_dict()})   # made on another machine
    r.run(0.5)
    rep = r.report()
    assert rep["profile_state"] == "differs" and rep["profile"]["pan"] == [0, 25100]   # the patch's, as saved
    assert r.ptz("use", "settings")[0]
    r.run(0.2)
    assert r.report()["profile_state"] == "same" and r.copy()["pan"] == [10, 20000]
    assert r.ptz("edit", "pan", 5, 24000)[0]                               # edited on the module
    r.run(0.2)
    assert r.report()["profile_state"] == "differs"
    assert r.ptz("use", "patch")[0]                                        # kept in settings
    assert ptz.ProfileStore(folder).get("Tongveo").pan == (5, 24000)
    assert r.ptz("save", "Studio B")[0]                                    # under a new name
    r.run(0.2)
    assert r.value("profile") == "Studio B" and r.report()["profile_state"] == "same"
    assert "Studio B" in r.report()["profiles"]
    assert not r.ptz("edit", "pan", 7, 7)[0]                               # not a range


def test_an_edit_of_the_patchs_copy_in_place_is_seen(running):
    """The copy is compared every frame, without reading it again while it stays as it was."""
    r = running(extra={"ptz_profile": TONGVEO.to_dict()})
    r.run(0.2)
    was = r.report()
    assert was["profile_state"] == "same"
    r.host.graph.instances["ptz1"].extra["ptz_profile"]["pan"] = [5, 24000]
    r.run(0.2)
    assert r.report()["profile_state"] == "differs" and r.report()["profile"]["pan"] == [5, 24000]


def test_a_profile_found_in_settings_becomes_the_patchs_copy(running):
    r = running()
    r.run(0.3)
    assert r.copy() == TONGVEO.to_dict() and r.report()["profile_state"] == "same"


def test_a_camera_outside_its_profile_is_matched_to_the_one_other_it_fits(tmp_path):
    known = ptz.ProfileStore(str(tmp_path))
    middle = {"pan": 13341, "tilt": 6745, "zoom": 0}                       # the Tongveo's, as read
    assert ptz.matching(SONY, middle, known) == TONGVEO
    assert ptz.matching(TONGVEO, {"pan": -900 & 0xFFFF, "tilt": 100, "zoom": 9000}, known) == SONY
    assert ptz.matching(TONGVEO, middle, known) is None                     # it fits
    assert ptz.matching(SONY, {"pan": 13341, "tilt": 6745}, known) is None  # the zoom isn't read yet
    assert ptz.matching(SONY, {"pan": 30000, "tilt": 30000, "zoom": 0}, known) is None     # nothing fits
    edited = dataclasses.replace(SONY, zoom=(0, 9999))
    assert ptz.matching(edited, middle, known) is None                      # someone's own numbers
    known.save(dataclasses.replace(TONGVEO, name="Studio B"))
    assert ptz.matching(SONY, middle, known) is None                        # which of the two?


def test_a_tongveo_on_the_default_profile_gets_its_own_and_the_zoom_its_whole_fader(running):
    r = running(profile="Sony", extra={"ptz_profile": SONY.to_dict()}, max_speed=1.0)      # as such a patch was saved
    r.ready()
    assert r.run(WAIT, until=lambda: r.value("profile") == "Tongveo" and r.copy() == TONGVEO.to_dict())
    assert "using Tongveo" in r.report()["note"]
    r.ready()
    r.run(0.5)
    assert r.cam.position() == (12550, 6240, 0)                             # matching moved nothing
    r.send("zoom", 0.5)
    assert r.run(WAIT * 2, until=lambda: abs(r.cam.position()[2] - 718) <= 2)      # half the fader, half the zoom
    r.send("profile", "Sony")                                               # picked by hand: kept
    r.run(1.0)
    assert r.value("profile") == "Sony"


def test_a_tongveo_first_seen_where_both_profiles_fit_is_matched_once_it_moves(running):
    r = running(FakeCamera(pan=1500, tilt=800), profile="Sony")
    r.ready()
    r.run(0.5)
    assert r.value("profile") == "Sony"                                     # it could be either
    r.cam.pan.go(12000, 8000.0)                                             # by its own remote, or a preset
    assert r.run(WAIT, until=lambda: r.value("profile") == "Tongveo")
    assert r.run(WAIT, until=lambda: not r.cam.moving())
    assert r.cam.position()[0] == 12000                                     # matching didn't stop or turn it


def test_the_zoom_turns_round_through_a_stop_the_camera_needs():
    with FakeCamera(zoom=700) as cam:
        c = visca.Client(("127.0.0.1", cam.port), rate=20)
        try:
            c.send("zoom", visca.zoom_drive(1, 7))
            end = time.monotonic() + WAIT
            while cam.position()[2] < 800 and time.monotonic() < end:
                time.sleep(0.01)
            c.send("zoom", visca.zoom_stop())
            c.send("zoom", visca.zoom_drive(-1, 7))                         # the newest alone would be ignored
            while cam.position()[2] > 600 and time.monotonic() < end:
                time.sleep(0.01)
            assert cam.position()[2] <= 600
            assert cam.commands_since() == [visca.zoom_drive(1, 7), visca.zoom_stop(), visca.zoom_drive(-1, 7)]
        finally:
            c.close()


def test_the_tongveos_picture_settings_reach_their_measured_ends():
    ends = {n: (TONGVEO.to_raw(n, 0.0), TONGVEO.to_raw(n, 1.0)) for n in visca.SETTING_CODES}
    assert ends == {"gain": (0, 99), "shutter": (9, 27), "iris": (0, 15), "red_gain": (0, 99), "blue_gain": (0, 99)}


def test_pan_and_tilt_can_be_set_in_degrees(running):
    r = running(max_speed=1.0)
    r.ready()
    assert r.ptz("degrees", "pan", 30)[0]
    assert r.value("pan") == pytest.approx(TONGVEO.from_degrees("pan", 30))
    assert r.run(WAIT, until=lambda: abs(r.report()["degrees"].get("pan", 0) - 30) < 0.2)
    assert not r.ptz("degrees", "zoom", 3)[0]


@pytest.mark.timing
def test_the_sweep_keeps_within_max_speed_and_home_cancels_it(running):
    r = running(FakeCamera(**SMALL), max_speed=0.1)
    r.ready()                   # Learn needs pan, tilt and zoom read back, not only an answer (#423)
    r.learn()
    def drives():
        return [c for c in r.cam.commands_since() if c[:4] == bytes([0x81, 0x01, 0x06, 0x01]) and c[6:8] != b"\x03\x03"]
    assert r.run(WAIT, until=drives)
    assert drives()[0][4] == TONGVEO.drive_byte("pan", 0.1 * PAN_TOP)    # slowed to max_speed
    r.send("home")
    assert r.run(WAIT, until=lambda: not r.report()["learning"]), (r.report()["learn"], r.cam.position())
    assert "sent elsewhere" in r.report()["learn"]
