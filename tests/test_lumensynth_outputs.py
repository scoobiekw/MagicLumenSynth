"""Outputs (#55) through the headless Host seam: Spout Out and Syphon Out send the frame a
receiving app would see, sRGB RGBA8 with straight alpha, under the sender names the patch gives.

Sends go to a recording stand-in for Spout and Syphon (the Host's `senders`), so these run where
neither library exists. The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux
(Mesa llvmpipe) and macOS. The Syphon test needs syphon-python: the macOS CI job installs it."""
import importlib
import json
import os
import re
import subprocess
import sys
import threading

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, live  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.sends import open_sender  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 24


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Senders:
    """Stands in for Spout and Syphon: records every sender opened, what it was sent (as top-down
    RGBA8, as a receiver sees it) and whether it was released."""

    def __init__(self):
        self.opened = []            # Sender, in the order opened

    def __call__(self, system, name):
        sender = Sender(system, name)
        self.opened.append(sender)
        return sender

    def live(self):
        return {s.name: s for s in self.opened if not s.released}


class Sender:
    def __init__(self, system, name):
        self.system, self.name = system, name
        self.frames = []
        self.released = False

    def send(self, texture):
        w, h = texture.size
        self.frames.append(np.frombuffer(texture.read(), np.uint8).reshape(h, w, 4)[::-1].copy())

    def release(self):
        self.released = True


def make_host(ctx, senders):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=senders)


def flat_into_output(level, coverage=1.0, module="spout_out", **output):
    return {"format": 1, "wires": [{"from": ["flat1", "picture"], "to": ["out1", "picture"]}],
            "instances": [{"id": "flat1", "module": "flat", "params": {"level": level, "coverage": coverage}},
                          {"id": "out1", "module": module, "params": output}]}


def sent(ctx, patch, instance="out1"):
    """The frame the host would send for `instance` after one frame, top row first."""
    with make_host(ctx, Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        return host.sent_frame(instance)


# --- What an Output sends: sRGB RGBA8, straight alpha

def test_an_output_sends_srgb_rgba8_with_straight_alpha(ctx):
    frame = sent(ctx, flat_into_output(0.2, coverage=0.25))
    assert frame.dtype == np.uint8 and frame.shape == (H, W, 4)
    # 0.2 linear is 0.4845 in sRGB (IEC 61966-2-1): 124 of 255, whatever the coverage (straight);
    # coverage 0.25 is alpha 64
    assert (frame == [124, 124, 124, 64]).all()


def test_an_output_clips_above_one_by_default(ctx):
    assert (sent(ctx, flat_into_output(2.0)) == 255).all()
    assert (sent(ctx, flat_into_output(16.0)) == 255).all()


@pytest.mark.parametrize("level, want", [
    (0.2, 124),         # below the knee (0.5): as clipped
    (1.0, 225),         # 0.5 + 0.5 * 0.5 / 1.0 = 0.75 linear, 0.8808 sRGB
    (2.0, 240),         # 0.5 + 0.5 * 1.5 / 2.0 = 0.875 linear, 0.9429 sRGB
    (4.0, 248),         # 0.5 + 0.5 * 3.5 / 4.0 = 0.9375 linear, 0.9720 sRGB
])
def test_the_soft_roll_off_brings_values_above_one_under_white(ctx, level, want):
    frame = sent(ctx, flat_into_output(level, coverage=0.25, highlights="roll_off"))
    assert np.abs(frame[..., :3].astype(int) - want).max() <= 1
    assert (frame[..., 3] == 64).all()


# --- Senders

def two_outputs():
    """A Pattern's picture and a flat grey, each sent under its own name."""
    return {"format": 1,
            "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.2}},
                          {"id": "flat1", "module": "flat", "params": {"level": 0.2}},
                          {"id": "lines", "module": "spout_out", "params": {"sender": "Lines"}},
                          {"id": "grey", "module": "syphon_out", "params": {"sender": "Grey"}}],
            "wires": [{"from": ["pattern1", "picture"], "to": ["lines", "picture"]},
                      {"from": ["flat1", "picture"], "to": ["grey", "picture"]}]}


def test_a_patch_with_two_outputs_sends_two_named_senders(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        for t in (0.0, 0.1):
            host.set_time(t)
            host.run_frame()
        live = senders.live()
        assert {(s.system, s.name) for s in live.values()} == {("spout", "Lines"), ("syphon", "Grey")}
        for name, instance in (("Lines", "lines"), ("Grey", "grey")):
            assert len(live[name].frames) == 2                  # one a frame; none in the warm-up
            np.testing.assert_array_equal(live[name].frames[-1], host.sent_frame(instance))
        assert (live["Grey"].frames[-1] == [124, 124, 124, 255]).all()
        lines = live["Lines"].frames[-1]
        assert lines[..., 3].min() == 0 and lines[..., 3].max() == 255      # lines on transparent
        assert host.status()["outputs"] == {
            "lines": {"system": "spout", "sender": "Lines", "sending": True, "error": None},
            "grey": {"system": "syphon", "sender": "Grey", "sending": True, "error": None}}


def test_renaming_a_sender_over_osc_releases_the_old_name(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        host.run_frame()
        assert host.apply_control_message("/lumensynth/lines/sender", ["Stage left"])
        host.run_frame()
        assert set(senders.live()) == {"Stage left", "Grey"}
        assert [s.name for s in senders.opened if s.released] == ["Lines"]
        assert host.patch()["instances"][2]["params"]["sender"] == "Stage left"
        assert not host.apply_control_message("/lumensynth/lines/sender", [1.0])     # a name is text


def test_two_outputs_cant_share_a_sender_name(ctx):
    patch = two_outputs()
    patch["instances"][3]["module"] = "spout_out"
    patch["instances"][3]["params"]["sender"] = "Lines"
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(patch)
        host.run_frame()
        outputs = host.status()["outputs"]
    assert [s.name for s in senders.opened] == ["Lines"]
    assert len(senders.opened[0].frames) == 1
    sending = [k for k, v in outputs.items() if v["sending"]]
    refused = [v["error"] for v in outputs.values() if not v["sending"]]
    assert len(sending) == 1 and "already sends as Spout 'Lines'" in refused[0]


def test_loading_a_patch_that_keeps_a_sender_name_keeps_the_sender(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        host.run_frame()
        changed = two_outputs()
        changed["instances"][1]["params"]["level"] = 1.0
        host.load_patch(changed)
        host.run_frame()
    assert [(s.name, len(s.frames)) for s in senders.opened] == [("Lines", 2), ("Grey", 2)]
    assert (senders.opened[1].frames[-1] == 255).all()
    assert all(s.released for s in senders.opened)                  # released with the host


def test_outputs_render_where_neither_spout_nor_syphon_exists(ctx, monkeypatch):
    monkeypatch.setitem(sys.modules, "SpoutGL", None)       # import SpoutGL raises ImportError
    monkeypatch.setitem(sys.modules, "syphon", None)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(two_outputs())
        host.run_frame()
        outputs = host.status()["outputs"]
        grey = host.sent_frame("grey")
    assert (grey == [124, 124, 124, 255]).all()
    assert not outputs["lines"]["sending"] and "Spout" in outputs["lines"]["error"]
    assert not outputs["grey"]["sending"] and "Syphon" in outputs["grey"]["error"]


def test_syphon_out_publishes_a_frame_on_macos():
    """Syphon itself: the macOS CI job installs syphon-python and sets REQUIRE_SYPHON, so there a
    missing library fails rather than skips. A Mac tester checks it in Resolume (#61)."""
    if os.environ.get("REQUIRE_SYPHON"):
        importlib.import_module("syphon")
    else:
        pytest.importorskip("syphon")
    if sys.platform != "darwin":
        pytest.skip("Syphon is macOS only")
    metal = importlib.import_module("Metal")        # pyobjc-framework-metal, which syphon-python needs
    if metal.MTLCreateSystemDefaultDevice() is None:
        pytest.skip("syphon-python imports, but this Mac (a CI VM?) has no Metal device to publish on")
    sender = open_sender("syphon", "LumenSynth test")
    try:
        assert sender.name == "LumenSynth test"
        image = np.zeros((H, W, 4), np.uint8)
        image[: H // 2] = [255, 128, 0, 255]
        sender.send_image(image)
        sender.send_image(image[::-1])
    finally:
        sender.release()


# --- Running live

class FakeTime:
    """Stands in for the time module in live.py: a clock that moves only when slept on, run
    frames or read (a little each read, so a busy wait ends)."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []            # when each sleep started

    def perf_counter(self):
        self.now += 1e-5
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(self.now)
        self.now += seconds


class FakeHost:
    """Records when each frame started; frame n (from 1) takes cost(n) seconds on the fake clock."""

    def __init__(self, clock, cost):
        self.clock, self.cost = clock, cost
        self.lock, self.time, self.starts = threading.Lock(), 0.0, []

    def set_time(self, t):
        self.time = t

    def run_frame(self):
        self.starts.append(self.clock.now)
        self.clock.now += self.cost(len(self.starts))

    def status(self):
        return {"errors": {}, "outputs": {}}


def test_the_live_run_paces_frames_at_60_a_second(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.002)
    assert live.run_live(host, seconds=1.0) == (61, 0)                  # at 0 s, 1/60 s, ... 1 s
    gaps = np.diff(host.starts)
    assert np.allclose(gaps, 1 / 60, atol=1e-3)
    assert host.time == pytest.approx(host.starts[-1], abs=1e-3)       # the clock follows the wall clock


def test_after_a_slow_frame_the_live_run_keeps_its_pace_rather_than_rushing(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.1 if n == 10 else 0.002)        # frame 10 takes 6 frames' time
    frames, late = live.run_live(host, seconds=1.0)
    assert late == 1
    assert frames == 61 - 5                                             # the 5 frames it overran are skipped
    assert np.diff(host.starts).min() > 1 / 60 - 1e-3                   # never two frames in a rush


def test_a_live_run_that_cant_keep_up_still_lets_control_messages_in(monkeypatch):
    """Host.lock isn't fair: a frame thread that takes it straight back after each frame kept
    the page and OSC waiting many frames on a slow renderer. Between every two frames it sleeps,
    with the lock free, however late it is."""
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.1)                               # 10 frames a second at most
    frames, late = live.run_live(host, seconds=1.0)
    assert frames >= 9 and late == frames - 1
    for before, after in zip(host.starts, host.starts[1:]):
        assert any(before < s < after for s in clock.sleeps)


def test_python_m_lumensynth_runs_the_patch_live(ctx, tmp_path):
    """The real headless run, end to end. How many frames a second it manages depends on the
    machine (a busy CI runner drops some), so its pacing is tested above, on a fake clock."""
    patch = {"format": 1, "wires": [], "instances": [{"id": "pattern1", "module": "pattern"}]}
    (tmp_path / "patch.json").write_text(json.dumps(patch), encoding="utf-8")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path / "settings")}
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--size", "64x48", "--patch", str(tmp_path / "patch.json"), "--headless",
                           "--seconds", "1"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    frames = int(re.search(r"ran (\d+) frames", done.stdout).group(1))
    assert 1 <= frames <= 61                        # it ran live, and never faster than 60 a second
    kept = json.loads((tmp_path / "settings" / "last_patch.json").read_text(encoding="utf-8"))
    assert [i["module"] for i in kept["instances"]] == ["pattern"]      # what reopens next time
