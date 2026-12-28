"""The Master clock's Lag compensation (scoobiekw/MagicLumenSynth#943), through the headless Host:
the picture beat, which everything drawn reads, runs the amount ahead of the counted beat, which
Tap, Resync and the bar and beat counter keep; and it never runs back or passes over a whole beat.

Time is the Host's own (set_time), so nothing here sleeps. Exact is a clock source whose beat is
worked out, standing in for the network sources; with `bars`, as Link's has, the master's whole
beats are its own. Beats ahead are worked out here from the amount: ms / 1000 * BPM / 60."""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import page_probe  # noqa: E402
from controller_browser import until_true  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.clock import ClockSource  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_clock import PHASE_SOURCES  # noqa: E402
from test_lumensynth_clock import plays  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FRAME = 1 / 60
TEMPOS = (90, 120, 174)
LAG = "/lumensynth/lag_compensation"
COMPENSATE = "/lumensynth/compensate/{}"


class Exact(ClockSource):
    """A network source alive from `start` to `stop` seconds, its beat 0 at `start`."""

    def __init__(self, id, bpm, start=0.0, stop=math.inf, bars=False):
        self.id, self.bars = id, bars
        self.start, self.stop = start, stop
        self.tempo, self.b0, self.t0 = float(bpm), 0.0, start
        self.heard = []                     # what the master told it: (now, bpm, leading)

    def alive(self, now):
        return self.start <= now < self.stop

    def bpm(self, now):
        return self.tempo

    def beat(self, now):
        return self.b0 + (now - self.t0) * self.tempo / 60.0

    def set_bpm(self, bpm, now):
        self.b0, self.t0, self.tempo = self.beat(now), now, float(bpm)

    def time_of(self, beat):
        return self.t0 + (beat - self.b0) * 60.0 / self.tempo

    def on_master(self, now, bpm, leading):
        self.heard.append((now, bpm, leading))


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        yield h


def say(host, address, *args):
    return host.apply_control_message(address, list(args))


def play(host, until, every=None):
    """Run the host's clock in frames up to `until` seconds, calling every(t) before each;
    [(t, counted beat, picture beat)] a frame."""
    seen = []
    t = host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        if every:
            every(t)
        host.set_time(t)
        seen.append((t, host.clock.beat, host.clock.picture_beat))
    return seen


def early_ms(host):
    """How far the picture beat is ahead of the counted one, in ms at the tempo."""
    return (host.clock.picture_beat - host.clock.beat) * 60.0 / host.clock.bpm * 1000


def assert_runs_on(seen):
    """The picture beat never runs back, and moves at most half as fast again as the counted one:
    so it passes no whole beat (a quantize point) over, and meets none twice."""
    assert len(seen) > 1
    for (_, c0, p0), (t, c1, p1) in zip(seen, seen[1:]):
        assert c1 >= c0 - 1e-9, f"the counted beat ran back at {t}"
        assert -1e-9 <= p1 - p0 <= 1.5 * (c1 - c0) + 1e-9, f"at {t}: {p0} to {p1}, counted {c0} to {c1}"
        assert math.floor(p1) - math.floor(p0) in (0, 1), f"at {t}: {p0} to {p1}"


# ---------------------------------------------------------------- what lands early

def rig(ctx, **kw):
    """A Strobe on a swatch, lit for the first half of each beat, and a Bus router on global
    Quantize (next beat)."""
    host = Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], **kw)
    host.load_patch({
        "format": 3,
        "instances": [{"id": "src", "module": "swatch", "params": {"r": 1.0, "b": 1.0, "a": 0.5, "split": True}},
                      {"id": "fx", "module": "strobe", "params": {"on": True}},
                      {"id": "router1", "module": "router"},
                      {"id": "flat1", "module": "flat"}, {"id": "flat2", "module": "flat"},
                      {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]},
                  {"from": ["fx", "picture"], "to": ["out1", "picture"]},
                  {"from": ["flat1", "picture"], "to": ["router1", "input1"]},
                  {"from": ["flat2", "picture"], "to": ["router1", "input2"]}]})
    return host


def show(host, t, every=None):
    play(host, t, every)
    host.run_frame()


def lit(host):
    return np.array_equal(host.read_output("fx"), host.read_output("src"))


def program(host):
    return host.graph.instances["router1"].values.targets["program"]


def assert_lands(host, time_of, beat, ahead, every=None):
    """The Strobe lights, and a Take pressed half a beat before lands, `ahead` beats before the
    source's `beat` (which falls at time_of(beat); every(t) sends the source's messages)."""
    show(host, time_of(beat - ahead - 0.5), every)
    was = program(host)
    assert say(host, "/lumensynth/router1/take")
    show(host, time_of(beat - ahead - 0.02), every)
    assert (lit(host), program(host)) == (False, was)
    show(host, time_of(beat - ahead + 0.02), every)
    assert lit(host) and program(host) != was


@pytest.mark.parametrize("bpm", TEMPOS)
@pytest.mark.parametrize("ms", [100, -100])
def test_a_strobe_and_a_next_beat_take_land_the_amount_before_the_sources_beat(ctx, bpm, ms):
    source = Exact("fake", bpm, bars=True)
    with rig(ctx) as host:
        host.add_clock_source(source)
        assert say(host, LAG, ms)
        assert_lands(host, source.time_of, 16, ms / 1000 * bpm / 60)    # at 100 ms and 120 BPM, 0.2 beats


@pytest.mark.parametrize("bpm", TEMPOS)
def test_with_compensate_off_both_land_on_the_sources_beat_and_the_amount_is_kept(ctx, bpm):
    source = Exact("fake", bpm, bars=True)
    with rig(ctx) as host:
        host.add_clock_source(source)
        assert say(host, LAG, 100) and say(host, COMPENSATE.format("fake"), 0)
        assert_lands(host, source.time_of, 16, 0.0)
        assert host.status()["clock"]["lag"]["ms"] == 100
        assert say(host, COMPENSATE.format("fake"), 1)
        assert_lands(host, source.time_of, 32, 0.1 * bpm / 60)


@pytest.mark.parametrize("bpm", TEMPOS)
@pytest.mark.parametrize("ms", [0, 500, -100])
@pytest.mark.parametrize("kind", PHASE_SOURCES)
def test_after_a_takeover_they_land_on_a_pulse_or_midi_clocks_own_beats(ctx, kind, ms, bpm):
    """Tap tempo leading, then a source whose beats fall 0.62 of a beat off tap's: the counted
    beat slides onto them, the picture beat with it, and both run on all the way."""
    start = 1.0 + 0.62 * 60 / bpm
    with rig(ctx) as host:
        every = plays(host, kind, bpm, start)
        assert say(host, LAG, ms)
        play(host, 0.5, every)
        assert_runs_on(play(host, 9.0, every))
        assert_lands(host, lambda beat: start + beat * 60 / bpm, 32, ms / 1000 * bpm / 60, every)


def test_the_shaders_beat_rates_and_modulators_run_ahead(ctx):
    """Tap tempo's own 120 BPM: with 250 ms set, everything is where it would be half a beat on."""
    def patch():
        return {"format": 1, "instances": [
            {"id": "m", "module": "metronome"},
            {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.25, "flow": 1.0}, "per_beat": ["flow"]}]}

    seen = {}
    for ms, at in ((250, 3.0), (0, 3.25)):
        with Host((32, 8), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
            host.load_patch(patch())
            assert say(host, LAG, ms)
            assert say(host, "/lumensynth/pattern1/angle/mod/shape", "sine")
            assert say(host, "/lumensynth/pattern1/angle/mod/rate", "1")
            assert say(host, "/lumensynth/pattern1/angle/mod/depth", 0.5)
            show(host, at)
            seen[ms] = (host.read_output("m")[0, 0][1], host.read_output("pattern1")[..., 3],
                        dict(host.controls())["/lumensynth/pattern1/angle"][0])
    assert seen[250][0] == pytest.approx(seen[0][0], abs=1e-5)      # the shader's beat
    assert seen[250][0] == pytest.approx(6.5, abs=1e-5)             # 3 s is beat 6, and half a beat
    assert np.abs(seen[250][1] - seen[0][1]).mean() < 0.02          # a rate per beat
    assert seen[250][2] == pytest.approx(seen[0][2], abs=1e-4)      # an LFO


@pytest.mark.parametrize("bpm", TEMPOS)
def test_an_auto_lands_and_fades_ahead(ctx, bpm):
    source = Exact("fake", bpm, bars=True)
    ahead = 0.1 * bpm / 60
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch({"format": 1, "instances": [
            {"id": "mixer1", "module": "mixer", "params": {"crossfade": 0.0, "auto_length": "4", "quantize": "next_beat"}}]})
        host.add_clock_source(source)
        assert say(host, LAG, 100)
        show(host, source.time_of(9.5 - ahead))
        assert say(host, "/lumensynth/mixer1/auto")
        crossfade = lambda: host.graph.instances["mixer1"].values.targets["crossfade"]  # noqa: E731
        show(host, source.time_of(9.98 - ahead))
        assert crossfade() == 0.0
        for t in (10.001, 12.0):
            show(host, source.time_of(t - ahead))
        assert crossfade() == pytest.approx(0.5, abs=0.01)


# ---------------------------------------------------------------- never back, nothing passed over

@pytest.mark.parametrize("bpm", TEMPOS)
def test_a_change_of_the_amount_while_playing_runs_on(host, bpm):
    host.add_clock_source(Exact("fake", bpm, bars=True))
    play(host, 4.0)                                             # the takeover's glide and bar line-up are over
    for ms in (500, -200, 200, 0, 100):
        assert say(host, LAG, ms)
        assert_runs_on(play(host, host.time + 3.0))
        assert early_ms(host) == pytest.approx(ms, abs=1e-6)
    # a fader swept over the whole range, a new amount every frame
    assert_runs_on(play(host, host.time + 3.0, every=lambda t: say(host, LAG, 150 + 350 * math.sin(7 * t))))


@pytest.mark.parametrize("bpm", TEMPOS)
def test_a_switch_flipped_while_playing_runs_on(host, bpm):
    host.add_clock_source(Exact("fake", bpm, bars=True))
    assert say(host, LAG, 500)
    play(host, 4.0)
    for on in (0, 1, 0, 1):
        assert say(host, COMPENSATE.format("fake"), on)
        assert_runs_on(play(host, host.time + 3.0))
        assert early_ms(host) == pytest.approx(500 * on, abs=1e-6)
    frames = iter(range(10_000))                                # and flipped every 7 frames, mid-glide
    assert_runs_on(play(host, host.time + 3.0,
                        every=lambda t: say(host, COMPENSATE.format("fake"), int(next(frames) % 14 < 7))))


@pytest.mark.parametrize("bpm, other", [(90, 128), (120, 120), (174, 100)])
def test_a_handover_between_a_compensated_source_and_one_that_isnt_runs_on(host, bpm, other):
    a, b = Exact("a", bpm), Exact("b", other)
    host.add_clock_source(a)
    host.add_clock_source(b)
    assert say(host, LAG, 500) and say(host, COMPENSATE.format("b"), 0)
    assert say(host, "/lumensynth/clock_priority", "a", "b")
    assert_runs_on(play(host, 6.0))
    assert early_ms(host) == pytest.approx(500)
    for first, ms in (("b", 0), ("a", 500), ("b", 0), ("a", 500)):      # the order changed
        assert say(host, "/lumensynth/clock_priority", first, "a" if first == "b" else "b")
        assert_runs_on(play(host, host.time + 4.0))
        assert (host.clock.leader, early_ms(host)) == (first, pytest.approx(ms, abs=1e-6))
    a.stop = host.time + 0.5                                            # it goes silent
    assert_runs_on(play(host, host.time + 4.0))
    assert (host.clock.leader, early_ms(host)) == ("b", pytest.approx(0, abs=1e-6))
    a.start, a.stop = host.time, math.inf                               # and comes back, after 4 steady bars
    assert_runs_on(play(host, host.time + 16.0))
    assert (host.clock.leader, early_ms(host)) == ("a", pytest.approx(500, abs=1e-6))


@pytest.mark.parametrize("bpm, to", [(240, 40), (40, 240), (174, 90), (90, 174)])
def test_a_sudden_change_of_the_leaders_tempo_runs_on(host, bpm, to):
    source = Exact("fake", bpm, bars=True)
    host.add_clock_source(source)
    assert say(host, LAG, 500)
    play(host, 4.0)
    source.set_bpm(to, host.time)
    assert_runs_on(play(host, host.time + 10.0))
    assert early_ms(host) == pytest.approx(500, abs=1e-6)


@pytest.mark.parametrize("bpm", TEMPOS)
def test_each_take_pressed_as_the_amount_or_the_switch_changes_lands_once(ctx, bpm):
    source = Exact("fake", bpm, bars=True)
    with rig(ctx) as host:
        host.add_clock_source(source)
        assert say(host, LAG, 500)
        play(host, 4.0)
        changes = [(LAG, -200), (LAG, 500), (COMPENSATE.format("fake"), 0), (COMPENSATE.format("fake"), 1), (LAG, 0)]
        for address, value in changes:
            play(host, source.time_of(math.floor(source.beat(host.time)) + 2 - 0.1))
            was, point = program(host), math.floor(host.clock.picture_beat) + 1
            assert say(host, "/lumensynth/router1/take") and say(host, address, value)
            took = []
            for _ in range(int(4 * 60 / bpm / FRAME)):
                play(host, host.time + FRAME)
                host.run_frame()
                if program(host) != was:
                    was = program(host)
                    took.append(host.clock.picture_beat)
            assert len(took) == 1 and point - 1e-6 <= took[0] < point + 1.5 * bpm / 60 * FRAME, (address, value, point, took)


# ---------------------------------------------------------------- what stays with the music

@pytest.mark.parametrize("bpm", TEMPOS)
def test_how_far_ahead_follows_the_tempo(host, bpm):
    source = Exact("fake", bpm, bars=True)
    host.add_clock_source(source)
    assert say(host, LAG, 100)
    for tempo in (bpm, bpm + 30, bpm / 2):
        source.set_bpm(tempo, host.time)
        play(host, host.time + 6.0)
        assert host.clock.bpm == pytest.approx(tempo)
        assert (host.clock.picture_beat - host.clock.beat) == pytest.approx(0.1 * tempo / 60)


@pytest.mark.parametrize("bpm", TEMPOS)
def test_a_tap_and_a_resync_put_the_counted_beat_where_they_were_pressed(ctx, bpm):
    """Tap tempo leading from the start, with 300 ms set and with none: the counted beat is the
    same, a tap makes it whole there and then, and a Resync makes the nearest beat a bar's first."""
    gap, counted = 60 / bpm, {}
    for ms in (0, 300):
        with Host((8, 6), ctx=ctx) as host:
            assert say(host, LAG, ms)
            beats = []
            for t in [1 + i * gap for i in range(4)] + [1 + 5.1 * gap]:     # and one a little late
                play(host, t)
                assert say(host, "/lumensynth/tap")
                host.set_time(host.time)
                beats.append(host.status()["clock"]["beat"])
                assert beats[-1] == pytest.approx(round(beats[-1]), abs=1e-6)
            play(host, host.time + 2.3 * gap)
            assert say(host, "/lumensynth/resync")
            host.set_time(host.time)
            clock = host.status()["clock"]
            assert round(clock["beat"]) % clock["beats_per_bar"] == 0
            assert clock["picture_beat"] - clock["beat"] == pytest.approx(ms / 1000 * clock["bpm"] / 60)
            counted[ms] = [*beats, clock["beat"]]
    assert counted[300] == pytest.approx(counted[0])


def test_at_0_the_picture_beat_is_the_counted_beat(host):
    host.add_clock_source(Exact("fake", 100, start=1.0, stop=8.0))
    for t, counted, picture in play(host, 14.0):
        assert picture == counted, t


def test_the_sources_hear_the_same_tempo_whatever_the_amount(ctx):
    heard = {}
    for ms in (0, 400):
        source = Exact("fake", 128, start=1.0, stop=5.0)
        with Host((8, 6), ctx=ctx) as host:
            host.add_clock_source(source)
            assert say(host, LAG, ms)
            play(host, 9.0)
        heard[ms] = source.heard
    assert heard[400] == heard[0]


# ---------------------------------------------------------------- the setting

def test_the_amount_and_the_switches_survive_a_restart_and_another_patch(ctx, tmp_path):
    with Host((8, 6), ctx=ctx, folder=str(tmp_path)) as host:
        assert say(host, LAG, 87) and say(host, COMPENSATE.format("pulse"), 0)
        host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}],
                         "clock": {"priority": ["tap"]}})
        assert host.status()["clock"]["lag"]["ms"] == 87
        assert set(host.patch()["clock"]) == {"priority", "beats_per_bar", "quantize"}
    with Host((8, 6), ctx=ctx, folder=str(tmp_path)) as host:
        clock = host.status()["clock"]
        assert clock["lag"]["ms"] == 87
        assert {s["id"]: s["compensate"] for s in clock["sources"]} == {
            "link": True, "pulse": False, "resolume": True, "tap": True}
        assert early_ms(host) == pytest.approx(87)             # from the first frame


@pytest.mark.parametrize("text", ["not json", json.dumps({"ms": 900, "off": []}), json.dumps({"ms": 5, "off": "pulse"})])
def test_a_damaged_setting_file_is_read_as_none(ctx, tmp_path, text):
    (tmp_path / "lag_compensation.json").write_text(text, encoding="utf-8")
    with Host((8, 6), ctx=ctx, folder=str(tmp_path)) as host:
        assert host.status()["clock"]["lag"]["ms"] == 0


@pytest.mark.parametrize("address, args", [
    (LAG, [501]), (LAG, [-201]), (LAG, ["a"]), (LAG, []), (LAG, [float("nan")]),
    (COMPENSATE.format("nobody"), [0]), (COMPENSATE.format("pulse"), [2]), (COMPENSATE.format("pulse"), [])])
def test_what_it_doesnt_take_is_refused_and_changes_nothing(host, address, args):
    before = host.status()["clock"]
    assert not host.apply_control_message(address, args)
    assert host.status()["clock"] == before


def test_a_source_this_computer_lacks_keeps_its_switch(host):
    assert say(host, COMPENSATE.format("usb_midi"), 0)          # no MIDI port in a headless Host
    assert not host.clock.compensates("usb_midi")


def test_status_and_feedback_say_the_amount_the_switches_and_how_early(host):
    assert say(host, LAG, -200) and say(host, LAG, 500) and say(host, COMPENSATE.format("resolume"), 0)
    play(host, 3.0)
    lag = host.status()["clock"]["lag"]
    assert (lag["ms"], lag["compensated"]) == (500, True)
    assert lag["early_ms"] == pytest.approx(500)
    sent = dict(host.controls())
    assert sent[LAG] == [500.0]
    assert sent[COMPENSATE.format("resolume")] == [0] and sent[COMPENSATE.format("tap")] == [1]
    assert say(host, COMPENSATE.format("tap"), 0)
    play(host, 6.0)
    lag = host.status()["clock"]["lag"]
    assert (lag["compensated"], lag["early_ms"]) == (False, pytest.approx(0))


# ---------------------------------------------------------------- the page

@pytest.mark.skipif(sys.platform != "win32", reason="on software GL the page doesn't reliably load in time (#918)")
@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_the_master_clock_pane_sets_the_amount_and_says_how_early_the_clock_runs(folder):  # noqa: F811
    with running(folder) as app, page_probe.Browser(app.url, gpu=False) as page:
        def amount(ms):
            page.evaluate(f"{{ const i = document.getElementById('lagMs'); i.value = '{ms}'; "
                          "i.dispatchEvent(new Event('change')); }")

        def says(text):
            until_true(page, f"document.getElementById('lagNow').textContent === {json.dumps(text)}",
                       why=f"the pane never said {text!r}: "
                           f"{page.evaluate('document.getElementById(\"lagNow\")?.textContent')!r}")

        def compensate():
            box = "document.querySelector('#sources input[data-source=\"tap\"]')"
            until_true(page, f"!!{box}")
            page.evaluate(f"{box}.click()")

        until_true(page, "!!document.getElementById('lagMs') && document.getElementById('lagMs').max === '500'")
        says("")
        amount(87)
        says("87 ms early")
        page.evaluate("document.getElementById('clockOrder').click()")       # File > Settings > Clock sources
        compensate()
        says("not compensated")
        assert app.host.status()["clock"]["lag"]["ms"] == 87 and not app.host.clock.compensates("tap")
        amount(-50)
        compensate()
        says("50 ms late")
        amount(700)                                                         # past the range: kept as its end
        says("500 ms early")
        assert page.evaluate("document.getElementById('lagMs').value") == "500"
