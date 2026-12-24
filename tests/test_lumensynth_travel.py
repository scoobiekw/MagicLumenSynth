"""A parameter's Travel in a patch (scoobiekw/MagicLumenSynth#908): the span inside a float's Range that
live controls cover (whatever sends /norm: MIDI, DMX, pads, TouchOSC, the web controller) and their
feedback shows. Everything in real units, Presets and modulators keep the whole Range.

Each live path plays twice: with no Travel, giving what it gave before there was one, and with one.
Most tests read the dial test module: level is linear 0..10, gain log 0.01..100."""
import copy
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402

pytest.importorskip("moderngl")
import page_probe  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.gamepad import SPEED_RATE  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.touchosc_export import _Patch  # noqa: E402
from lumensynth.touchosc_serve import patch_signature  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_dmx_learn import Console  # noqa: E402
from test_lumensynth_gamepad import Pad  # noqa: E402
from test_lumensynth_midi_feedback import CC  # noqa: E402
from test_lumensynth_midi_feedback import Controller  # noqa: E402
from test_lumensynth_params import seen  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
DIAL = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "dial2", "module": "dial"}]}
LEVEL, GAIN = "/lumensynth/dial1/level", "/lumensynth/dial1/gain"
WHOLE, SET = (0.0, 10.0), (2.0, 6.0)
BOTH = pytest.mark.parametrize("span", [WHOLE, SET], ids=["no Travel", "Travel 2..6"])


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(DIAL))
        yield h


def send(host, address, *args):
    assert host.apply_control_message(address, list(args)), (address, args)


def dial(host, iid="dial1"):
    return next(i for i in host.patch()["instances"] if i["id"] == iid)


def level(host):
    return dial(host)["params"]["level"]


def give(host, span):
    """Set level's Travel to span, or leave it without one for the whole Range."""
    if span != WHOLE:
        send(host, LEVEL + "/travel", *span)


# ---------------------------------------------------------------- every live path
@BOTH
@pytest.mark.parametrize("suffix", ["/norm", "/norm/now"])      # OSC, TouchOSC and the web controller send these
def test_osc_norm_covers_it(host, span, suffix):
    give(host, span)
    for norm in (0.0, 0.25, 1.0):
        send(host, LEVEL + suffix, norm)
        assert level(host) == pytest.approx(span[0] + norm * (span[1] - span[0]))


@BOTH
def test_a_midi_cc_covers_it_and_its_feedback_shows_where_it_is(host, span):
    give(host, span)
    knob = Controller(host)
    host.midi_map.learn(LEVEL)
    knob.send(CC, 7, 30)
    for cc, end in ((127, 1), (0, 0)):
        knob.send(CC, 7, cc)
        assert level(host) == pytest.approx(span[end])
    knob.sent()
    send(host, LEVEL, 5.0)                          # 0.5 of the Range, 0.75 of the Travel
    assert knob.sent()[-1] == (CC, 7, round((5.0 - span[0]) / (span[1] - span[0]) * 127))


@BOTH
def test_a_dmx_channel_covers_it(host, span):
    give(host, span)
    desk = Console(host)
    host.midi_map.learn(LEVEL)
    desk.send(ch12=100)
    desk.send(ch12=200)
    for value, end in ((255, 1), (0, 0)):
        desk.send(ch12=value)
        assert level(host) == pytest.approx(span[end])


@BOTH
def test_a_pads_stick_covers_it_as_a_position_and_as_a_speed(host, span):
    give(host, span)
    wide = span[1] - span[0]
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)
    for x, norm in ((1.0, 1.0), (-1.0, 0.0), (0.0, 0.5)):
        pad.move(left_x=x)
        assert level(host) == pytest.approx(span[0] + norm * wide)
    host.midi_map.set_pad(LEVEL, mode="speed")
    send(host, LEVEL, span[0])
    pad.move(left_x=1.0, dt=0.1)
    assert level(host) == pytest.approx(span[0] + 0.1 * SPEED_RATE * wide)
    for _ in range(40):
        pad.move(left_x=1.0, dt=0.1)
    assert level(host) == pytest.approx(span[1])


@BOTH
def test_osc_feedback_and_touchoscs_default_show_it(host, span):
    give(host, span)
    send(host, LEVEL, 5.0)
    norm = pytest.approx((5.0 - span[0]) / (span[1] - span[0]))
    assert dict(host.controls())[LEVEL + "/norm"] == [norm]
    assert dict(host.controls_of({("dial1", "level")}))[LEVEL + "/norm"] == [norm]
    inst = host.graph.instances["dial1"]
    exported = _Patch(host.patch(), host.graph.instances, host.patch())
    assert exported.saved_norm((inst, inst.manifest.parameter("level"))) == norm


def test_feedback_follows_a_handle_that_moves(host):
    send(host, LEVEL, 5.0)
    assert dict(host.controls())[LEVEL + "/norm"] == [pytest.approx(0.5)]
    send(host, LEVEL + "/travel", *SET)
    assert dict(host.controls())[LEVEL + "/norm"] == [pytest.approx(0.75)]


def test_a_log_parameter_stays_log_inside_it(host):
    send(host, GAIN + "/travel", 0.1, 10)
    send(host, GAIN + "/norm", 0.5)
    assert dial(host)["params"]["gain"] == pytest.approx(1.0)


def test_a_groups_control_shares_its_parameters_travel(host):
    host.apply_edits([{"op": "group", "ids": ["dial1"]},
                      {"op": "show_on_group", "param": ["dial1", "level"], "name": "Level"}])
    send(host, "/lumensynth/group1/level/travel", *SET)
    assert dial(host)["travel"] == {"level": [2.0, 6.0]}
    send(host, "/lumensynth/group1/level/norm", 1.0)
    assert level(host) == pytest.approx(6.0)


# ---------------------------------------------------------------- what keeps the whole Range
def test_real_units_keep_the_whole_range_and_a_value_outside_waits_for_a_live_control(host):
    send(host, LEVEL, 9.0)
    give(host, SET)
    assert level(host) == 9.0                                       # setting it moves nothing
    assert dict(host.controls())[LEVEL + "/norm"] == [1.0]          # the nearest end
    send(host, LEVEL, 0.5)
    assert level(host) == 0.5
    assert dict(host.controls())[LEVEL + "/norm"] == [0.0]
    send(host, LEVEL + "/norm", 0.5)
    assert level(host) == pytest.approx(4.0)


def test_a_modulator_and_a_rates_double_keep_the_whole_range(host):
    send(host, LEVEL, 5.0)
    give(host, SET)
    send(host, LEVEL + "/mod/shape", "square")
    send(host, LEVEL + "/mod/depth", 1.0)
    swung = [seen(host, t / 8)["level"] for t in range(0, 64)]
    assert min(swung) < 2.0 and max(swung) > 6.0
    speed = "/lumensynth/dial1/speed"                               # a rate, 10 of -50..50
    send(host, speed + "/travel", 5, 12)
    send(host, speed + "/double")
    assert dial(host)["params"]["speed"] == 20.0


# ---------------------------------------------------------------- setting it
@pytest.mark.parametrize("args", [[6, 2], [3, 3], [1], ["low", 4], [20, 30]])
def test_a_travel_must_be_from_below_to_inside_the_range(host, args):
    assert not host.apply_control_message(LEVEL + "/travel", args)
    assert "travel" not in dial(host)


def test_only_floats_have_one(host):
    assert not host.apply_control_message("/lumensynth/dial1/mode/travel", [0, 1])


def test_a_patch_without_one_saves_nothing_and_the_whole_range_clears_it(host):
    assert "travel" not in dial(host)
    for clear in ([], [0, 10], [-5, 50]):
        give(host, SET)
        assert dial(host)["travel"] == {"level": [2.0, 6.0]}
        send(host, LEVEL + "/travel", *clear)
        assert "travel" not in dial(host)


def test_it_is_the_part_inside_the_range(host):
    give(host, SET)
    send(host, LEVEL + "/range", 4, 8)                  # narrowed later: 4..6 of it is left
    send(host, LEVEL + "/norm", 0.0)
    assert level(host) == 4.0
    send(host, LEVEL + "/norm", 1.0)
    assert level(host) == 6.0
    send(host, LEVEL + "/range", 7, 9)                  # none of it: the whole Range
    send(host, LEVEL + "/norm", 0.0)
    assert level(host) == 7.0
    send(host, LEVEL + "/range")                        # and back as it was set
    send(host, LEVEL + "/norm", 0.0)
    assert level(host) == 2.0


# ---------------------------------------------------------------- what carries it
def test_a_patch_keeps_it_and_bad_ones_load_as_none(host):
    give(host, SET)
    patch = json.loads(json.dumps(host.patch()))
    host.load_patch(patch)
    send(host, LEVEL + "/norm", 1.0)
    assert level(host) == 6.0 and dial(host)["travel"] == {"level": [2.0, 6.0]}
    for bad in (None, 3, [], {"level": 3}, {"level": [6, 2]}, {"mode": [0, 1]}, {"nothing": [0, 1]}):
        patch["instances"][0]["travel"] = bad
        host.load_patch(copy.deepcopy(patch))
        assert "travel" not in dial(host), bad


def test_copying_a_box_and_a_parameters_settings_carry_it(host):
    give(host, SET)
    clip = looks.cut(host.patch(), ["dial1"])
    host.apply_edits(looks.paste_edits(host.patch(), clip)[0])
    pasted = [i for i in host.patch()["instances"] if i["id"] not in ("dial1", "dial2")]
    assert [i["travel"] for i in pasted] == [{"level": [2.0, 6.0]}]
    host.copy_parameter("dial1", "level")
    host.paste_parameter("dial2", "level")
    assert dial(host, "dial2")["travel"] == {"level": [2.0, 6.0]}
    host.undo()
    assert "travel" not in dial(host, "dial2")


def test_pasting_a_parameter_without_one_clears_the_targets(host):
    give(host, SET)
    host.copy_parameter("dial2", "level")
    host.paste_parameter("dial1", "level")
    assert "travel" not in dial(host)


def test_reset_to_defaults_clears_it_and_undo_brings_it_back(host):
    give(host, SET)
    host.reset_to_defaults("dial1")
    assert "travel" not in dial(host)
    host.undo()
    assert dial(host)["travel"] == {"level": [2.0, 6.0]}


def test_dragging_a_handle_does_not_remake_the_served_layout(host):
    before = patch_signature(host.patch())
    give(host, SET)
    assert patch_signature(host.patch()) == before


# ---------------------------------------------------------------- the page
def test_the_page_is_told_of_one_only_where_set(host):
    inst = host.graph.instances["dial1"]
    p = inst.manifest.parameter("level")
    assert "travel" not in parameter(p, 5.0, inst.values)
    give(host, SET)
    shown = parameter(p, 5.0, inst.values)
    assert shown["travel"] == [2.0, 6.0] and shown["range"] == [0.0, 10.0]
    assert shown["norm"] == pytest.approx(0.5)              # the slider's place: along the whole Range


def test_the_pages_curve_is_the_hosts():
    script = page_code("curveReal", "curveNorm") + """
      const level = {range: [2, 6], curve: "linear"}, gain = {range: [0.1, 10], curve: "log"};
      console.log(JSON.stringify([curveReal(level, 0.25), curveReal(gain, 0.5), curveNorm(level, 3), curveNorm(gain, 1),
                                  curveReal(gain, 0), curveReal(gain, 1)]));"""
    assert node(script) == pytest.approx([3, 1, 0.25, 0.5, 0.1, 10])


def test_the_handles_never_cross_and_stand_on_whole_numbers():
    got = node(page_code("curveReal", "curveNorm", "movedHandle") + """
      const level = {range: [0, 10], curve: "linear"}, length = {range: [1, 100], curve: "log", whole: true};
      const units = (p, at) => at.map(v => curveReal(p, v));
      console.log(JSON.stringify([movedHandle(level, [0.2, 0.6], "from", 0.9), movedHandle(level, [0.2, 0.6], "to", 0),
        units(length, movedHandle(length, [0, 0.5], "from", 0.9)), units(length, movedHandle(length, [0.5, 1], "to", 0.71))]));""")
    assert got[0] == pytest.approx([0.59, 0.6]) and got[1] == pytest.approx([0.2, 0.21])
    assert got[2] == pytest.approx([9, 10]) and got[3] == pytest.approx([10, 26])


# The first instance with a linear float slider that isn't whole: its id, the parameter's and its Range
FIND = """(() => { for (const i of STATE.instances) {
  const p = i.params.find(p => p.type === "float" && p.curve === "linear" && !p.whole && !p.hidden && !p.shown_by);
  if (p && !i.layers && !i.matrix && !isBusRouter(i)) return [i.id, p.id, p.range]; } })()"""


@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_dragging_a_handle_sets_it_and_the_slider_keeps_the_whole_range(tmp_path):
    needs_gl()
    app = App(tmp_path)
    try:
        with page_probe.Browser(app.url, gpu=False) as page:
            page_probe.settle(page, len(app.json("/api/state")["instances"]))
            def until(what):
                end = time.monotonic() + 10
                while not (done := what()) and time.monotonic() < end:
                    time.sleep(0.05)
                return done

            iid, pid, (lo, hi) = page.evaluate(FIND)
            page.evaluate(f"updaters[{iid!r}].box.scrollIntoView({{block: 'start'}}); 1")
            assert until(lambda: page.evaluate(f"!!updaters[{iid!r}].rowEls[{pid!r}]"))      # built once near the screen
            row = f"updaters[{iid!r}].rowEls[{pid!r}]"

            def state():
                inst = next(i for i in app.json("/api/state")["instances"] if i["id"] == iid)
                return next(p for p in inst["params"] if p["id"] == pid)

            def where(selector):
                page.evaluate(f"{row}.scrollIntoView({{block: 'center'}})")
                return page.evaluate(f"(() => {{ const r = {row}.querySelector({selector!r}).getBoundingClientRect();"
                                     " return [r.left, r.top + r.height / 2, r.width]; })()")

            assert page.evaluate(f"{row}.querySelector('.travel')") is None     # nothing built until it is wanted
            left, y, width = where("input[type=range]")
            mouse = {"x": left + width / 2, "y": y, "button": "left", "clickCount": 1}
            page.call("Input.dispatchMouseEvent", type="mousePressed", **mouse)     # the slider held, a Travel set elsewhere
            app.control(f"/lumensynth/{iid}/{pid}/travel", lo, (lo + hi) / 2)
            told = f"!!STATE.instances.find(i => i.id === {iid!r}).params.find(p => p.id === {pid!r}).travel"
            assert until(lambda: page.evaluate(told))
            assert page.evaluate(f"{row}.querySelector('.travel')") is None         # moved in the page, it would be let go
            page.call("Input.dispatchMouseEvent", type="mouseReleased", **mouse)
            app.control(f"/lumensynth/{iid}/{pid}/travel")
            assert until(lambda: not page.evaluate(told))

            page.evaluate(f"{row}.closest('.box').querySelector('.rangemode').click()")
            left, y, width = where(".travel")
            page.drag((left + width, y), (left + width * 0.6, y))
            page.drag((left, y), (left + width * 0.2, y))
            assert until(lambda: "travel" in state() and state()["travel"][0] > lo)
            assert state()["travel"] == pytest.approx([lo + 0.2 * (hi - lo), lo + 0.6 * (hi - lo)], abs=0.02 * (hi - lo))
            page.drag((left + width * 0.2, y), (left + width * 0.9, y))         # they can't cross
            start, end = state()["travel"]
            assert lo + 0.5 * (hi - lo) < start < end

            page.evaluate(f"(() => {{ const s = {row}.querySelector('input[type=range]'); s.value = 1000; s.oninput(); }})()")
            assert until(lambda: state()["value"] == pytest.approx(hi))         # past the handles
            app.control(f"/lumensynth/{iid}/{pid}/norm", 1.0)                   # as a live control does
            assert state()["value"] == pytest.approx(end)

            page.evaluate(f"{row}.closest('.box').querySelector('.rangemode').click()")     # Min/Max off: a band, no handles
            shown = page.evaluate(f"['.travel', '.travel .handle'].map(s => getComputedStyle({row}.querySelector(s)))"
                                  ".map(s => s.display)")
            assert shown == ["block", "none"]
            page.evaluate(f"['from', 'to'].forEach(k => {row}.querySelector('.travel .' + k).ondblclick())")
            assert until(lambda: "travel" not in state())
    finally:
        app.close()
