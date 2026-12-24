"""The master clock through the headless Host (MagicLumenSynth, #56): tap tempo, the priority
order, failover with continuous beats and a gliding tempo, the 4-bar return, Host status, and
beats reaching modules in rendered frames.

Time is the Host's own (set_time), so nothing here sleeps. A fake source stands in for the
network sources (#57, #58) through the same adapter interface they use."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.clock import BeatSource  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")

FRAME = 1 / 60


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        yield h


class FakeSender(BeatSource):
    """A network source over the control path, as Pulse's will be (#57): /fake/beat is a beat,
    /fake/bpm a tempo."""

    def handle(self, address, args, now):
        if address == f"/{self.id}/beat":
            self.on_beat(now)
            return True
        if address == f"/{self.id}/bpm":
            return self.on_bpm(now, args[0])
        return False


def sender(host, name, bpm, start, stop):
    """Send name's beats at bpm from start until stop (seconds): call each frame."""
    period, sent = 60 / bpm, []

    def every(t):
        due = start + len(sent) * period
        if start <= t and due <= t < stop:
            host.apply_control_message(f"/{name}/bpm", [float(bpm)])
            host.apply_control_message(f"/{name}/beat", [len(sent) % 4])
            sent.append(t)
    return every


def watch(host, until, *senders):
    """Play to `until`; [(t, leader, beat, bpm)] each frame."""
    seen = []

    def every(t):
        for s in senders:
            s(t)
    t = host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        every(t)
        host.set_time(t)
        c = host.status()["clock"]
        seen.append((t, c["leader"], c["beat"], c["bpm"]))
    return seen


def at(seen, t):
    """The frame nearest t."""
    return min(seen, key=lambda frame: abs(frame[0] - t))


def assert_continuous(seen):
    """No jump in the beat count: every frame moves it on by about its tempo, never back."""
    for (_, _, b0, bpm0), (_, _, b1, bpm1) in zip(seen, seen[1:]):
        assert 0 <= b1 - b0 <= max(bpm0, bpm1) / 60 * FRAME * 1.5 + 1e-9


def play(host, until, every=None):
    """Run the host's clock in frames up to `until` seconds, calling every(t) each frame."""
    t = host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        if every:
            every(t)
        host.set_time(t)


def tap_at(host, *times):
    for t in times:
        play(host, t)
        assert host.apply_control_message("/lumensynth/tap", [])


@pytest.mark.parametrize("bpm, per_second", [(120, 2.0), (90, 1.5)])
def test_with_tap_tempo_only_the_beat_advances_at_the_tapped_tempo(host, bpm, per_second):
    gap = 60 / bpm
    tap_at(host, *(1 + i * gap for i in range(4)))
    start = host.status()["clock"]["beat"]
    play(host, host.time + 2.0)
    clock = host.status()["clock"]
    assert clock["beat"] - start == pytest.approx(2 * per_second, abs=1e-6)
    assert clock["bpm"] == pytest.approx(bpm)
    assert clock["leader"] == "tap"


def test_a_held_clock_keeps_its_beat_tempo_and_leader_as_time_and_taps_go_on_and_carries_on_when_let_go(host):
    # --hold-clock (scoobiekw/MagicLumenSynth#421): a test's quantized Take waits for ever
    play(host, 1.0)
    before = host.status()["clock"]
    host.clock.held = True
    tap_at(host, 2.0, 2.25, 2.5)
    play(host, 30.0)
    held = host.status()["clock"]
    assert (held["beat"], held["bpm"], held["leader"]) == (before["beat"], before["bpm"], before["leader"])
    host.clock.held = False                 # let go: it carries on from the held beat, at the tapped tempo
    play(host, 31.0)
    assert host.status()["clock"]["beat"] == pytest.approx(before["beat"] + 4.0, abs=4 * FRAME + 1e-6)   # its first frame re-bases


def test_a_higher_source_takes_over_and_its_silence_fails_over_with_continuous_beats_and_a_gliding_tempo(host):
    host.clock.add_source(FakeSender("fake"))
    fake = sender(host, "fake", 100, start=1.0, stop=8.0)
    seen = watch(host, 14.0, fake)
    assert_continuous(seen)
    leaders = [(t, leader) for t, leader, _, _ in seen]
    took = next(t for t, leader in leaders if leader == "fake")
    assert took == pytest.approx(1.0, abs=2 * FRAME)                # at its first beat
    assert at(seen, took + 1.0)[3] == pytest.approx(110, abs=1)     # half way from 120 to 100
    assert at(seen, 7.0)[3] == pytest.approx(100)
    # silent from 7.6 (its last beat); 2 beats at 100 BPM later the tap leads again, gliding
    back = next(t for t, leader in leaders if t > took and leader == "tap")
    assert back == pytest.approx(7.6 + 1.2, abs=2 * FRAME)
    assert at(seen, back + 1.0)[3] == pytest.approx(110, abs=1)     # half way from 100 to 120
    assert seen[-1][3] == pytest.approx(120)
    steady = [b for t, _, b, _ in seen if t > back + 3]
    assert (steady[-1] - steady[0]) / (len(steady) - 1) == pytest.approx(2 * FRAME, rel=1e-6)


@pytest.mark.parametrize("beats_per_bar", [4, 3])
def test_a_returning_higher_source_leads_again_only_after_4_steady_bars(host, beats_per_bar):
    assert host.apply_control_message("/lumensynth/beats_per_bar", [beats_per_bar])
    host.clock.add_source(FakeSender("fake"))
    watch(host, 9.0, sender(host, "fake", 120, start=1.0, stop=5.0))
    assert host.status()["clock"]["leader"] == "tap"                # it went silent
    seen = watch(host, 30.0, sender(host, "fake", 120, start=9.0, stop=60.0))
    assert_continuous(seen)
    back = next(t for t, leader, _, _ in seen if leader == "fake")
    assert back == pytest.approx(9.0 + 4 * beats_per_bar * 0.5, abs=2 * FRAME)
    assert host.status()["clock"]["beats_per_bar"] == beats_per_bar


def both(host):
    return sender(host, "local", 90, start=1.0, stop=60.0), sender(host, "net", 100, start=1.0, stop=60.0)


def test_host_status_reports_the_leader_bpm_beat_and_the_sources_in_priority_order(host):
    host.clock.add_source(FakeSender("local", reach="local"))
    host.clock.add_source(FakeSender("net"))
    watch(host, 4.0, *both(host))
    clock = host.status()["clock"]
    ids = [s["id"] for s in clock["sources"]]
    assert ids.index("net") < ids.index("local") < ids.index("tap") == len(ids) - 1    # network, local, tap
    assert {s["id"]: s["alive"] for s in clock["sources"]}["net"]
    assert {s["id"]: s["alive"] for s in clock["sources"]}["local"]
    assert clock["leader"] == "net"
    assert clock["bpm"] == pytest.approx(100)
    assert clock["beat"] > 0


def test_the_priority_order_comes_from_the_patch_and_over_osc_and_tap_stays_last(host):
    host.clock.add_source(FakeSender("local", reach="local"))
    host.clock.add_source(FakeSender("net"))
    host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}],
                     "clock": {"priority": ["tap", "local", "net"], "beats_per_bar": 7}})
    senders = both(host)
    watch(host, 4.0, *senders)
    clock = host.status()["clock"]
    ids = [s["id"] for s in clock["sources"]]
    assert ids[:2] == ["local", "net"] and ids[-1] == "tap"
    assert (clock["leader"], clock["beats_per_bar"]) == ("local", 7)
    assert host.apply_control_message("/lumensynth/clock_priority", ["net", "local"])
    watch(host, 5.0, *senders)
    assert host.status()["clock"]["leader"] == "net"        # it never went silent: no wait


def test_modules_see_seconds_the_beat_count_bpm_and_beats_per_bar(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "m", "module": "metronome"}],
                         "clock": {"beats_per_bar": 3}})
        tap_at(host, 1.0, 1.75, 2.5, 3.25)                     # 80 BPM
        host.run_frame()
        first = host.read_output("m")[0, 0]
        play(host, 4.75)
        host.run_frame()
        seconds, beat, bpm, beats_per_bar = host.read_output("m")[0, 0]
    assert seconds == pytest.approx(4.75)
    assert bpm == pytest.approx(80)
    assert beats_per_bar == 3
    assert beat - first[1] == pytest.approx(2.0, abs=1e-4)      # 1.5 s at 80 BPM


PER_BEAT = {"per_beat": ["flow"]}
OLD_PER_BEAT = {"sync": {"flow": "beat"}}          # how patches said it before per_beat


def pattern_frames(ctx, taps, times, per_beat=PER_BEAT):
    """Pattern's lines (8 px apart, half on), flowing 1 cycle a beat, at `times`, the tempo
    tapped at `taps`."""
    instance = {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.25, "flow": 1.0}, **per_beat}
    frames = []
    with Host((32, 8), ctx=ctx) as host:
        host.load_patch({"format": 1, "instances": [instance]})
        tap_at(host, *taps)
        for t in times:
            play(host, t)
            host.run_frame()
            frames.append(host.read_output("pattern1")[..., 3])
    return frames


@pytest.mark.parametrize("bpm, per_beat", [(90, PER_BEAT), (150, PER_BEAT), (120, OLD_PER_BEAT)])
def test_a_pattern_flowing_by_the_beat_moves_in_step_with_the_clock(ctx, bpm, per_beat):
    beat = 60 / bpm
    taps = [0.5 + i * beat for i in range(4)]
    t0 = taps[-1] + 0.1
    now, half, whole = pattern_frames(ctx, taps, [t0, t0 + beat / 2, t0 + beat], per_beat)
    assert np.abs(whole - now).mean() < 0.02                    # a beat later: one cycle on
    assert np.abs(half - (1 - now)).mean() < 0.05               # half a beat: half a cycle on


@pytest.mark.parametrize("per_beat", [PER_BEAT, OLD_PER_BEAT])
def test_a_rate_running_per_beat_is_saved_as_per_beat(ctx, per_beat):
    instance = {"id": "pattern1", "module": "pattern", **per_beat}
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch({"format": 1, "instances": [instance]})
        saved = host.patch()["instances"][0]
    assert saved["per_beat"] == ["flow"]
    assert "sync" not in saved


def test_the_clock_settings_survive_a_save_and_load(ctx, tmp_path):
    """The priority order (with a source this host lacks kept in its place) and beats per bar,
    set over OSC, saved, and opened in another host."""
    path = str(tmp_path / "show.json")
    priority = ["resolume", "usb_midi", "pulse"]
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
        assert host.apply_control_message("/lumensynth/clock_priority", priority)
        assert host.apply_control_message("/lumensynth/beats_per_bar", [3])
        host.save_patch(path)
    with Host((8, 6), ctx=ctx) as host:
        host.open_patch(path)
        assert host.patch()["clock"] == {"priority": priority, "beats_per_bar": 3, "quantize": "next_beat"}
        clock = host.status()["clock"]
        assert clock["beats_per_bar"] == 3
        ids = [s["id"] for s in clock["sources"]]
        assert ids.index("resolume") < ids.index("pulse")
