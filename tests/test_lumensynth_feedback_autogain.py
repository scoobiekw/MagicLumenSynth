"""The Feedback's Auto gain (scoobiekw/MagicLumenSynth#294) through the headless Host: in Trails,
the loop's mean brightness, read back a frame late, steers an extra gain on the loop (x0.5 .. x2
per second, on top of Decay) toward Target, Response seconds fast, so a loop neither dies to black
nor blows out to white. Reset puts the gain back to 1, Freeze holds it; Copies ignores it.

The rig and pictures are test_lumensynth_feedback_effect.py's (96 x 64 px). They skip without an
OpenGL 3.3 context."""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.services import FeedbackService  # noqa: E402
from test_lumensynth_feedback_effect import BLACK  # noqa: E402
from test_lumensynth_feedback_effect import WHITE  # noqa: E402
from test_lumensynth_feedback_effect import Rig  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def service(r):
    return next(s for s in r.host.graph.instances["fb1"].services if isinstance(s, FeedbackService))


def mean(r):
    """The loop's mean luminance (linear, premultiplied: transparent counts as black)."""
    return float(np.mean(r.loop()[..., :3] @ (0.2126, 0.7152, 0.0722)))


DIM = {"decay": 0.5, "zoom": 1.3, "combine": "max"}                     # trails fade, spreading out
BRIGHT = {"decay": 0.2, "zoom": 1.2, "combine": "add"}                  # trails build up for ever


# -- the module ---------------------------------------------------------------------------------

def test_its_controls_are_in_their_own_group_and_shown_only_in_trails():
    m = load_manifest(MODULES_DIR / "feedback")
    auto, target, response = (m.parameter(k) for k in ("auto_gain", "target", "response"))
    assert (auto.type, auto.default) == ("toggle", False)
    assert (tuple(target.range), target.default) == ((0, 1), 0.35)
    assert (response.unit, response.default) == ("s", 1)
    assert {p.group for p in (auto, target, response)} == {"Auto gain"}
    assert {p.shown_by for p in (auto, target, response)} == {("repeat", ("trails",))}


def write(folder, shown_by):
    folder.mkdir(exist_ok=True)
    (folder / "x.frag").write_text("void main() {}")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bad", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
        "parameters": [{"id": "mode", "type": "choice", "choices": ["a", "b"], "default": "a"},
                       {"id": "amount", "type": "float", "range": [0, 1], "default": 0, "shown_by": shown_by}],
        "passes": [{"fragment": "x.frag"}]}))
    return folder


@pytest.mark.parametrize("shown_by", [{"parameter": "mode", "in": ["c"]}, {"parameter": "amount", "in": [0]},
                                      {"parameter": "mode", "in": []}, {"parameter": "mode"}, {"in": ["a"]}])
def test_a_parameter_shown_by_a_choice_names_its_values(tmp_path, shown_by):
    with pytest.raises(ManifestError, match="shown_by"):
        load_manifest(write(tmp_path / "bad", shown_by))
    good = load_manifest(write(tmp_path / "good", {"parameter": "mode", "in": ["b"]}))
    assert good.parameter("amount").shown_by == ("mode", ("b",))


def test_the_page_shows_a_choice_shown_parameter_only_for_its_values():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        page = f.read()
    assert "setHidden(row, !shownBy(inst, p.shown_by));" in page
    assert "s.in.includes(liveValue(inst, s.parameter))" in page


# -- off, and in Copies: nothing changes ----------------------------------------------------------

def test_off_the_gain_is_1(ctx):
    with Rig(ctx, **DIM) as off, Rig(ctx, **DIM, auto_gain=True, repeat="copies") as copies:
        for k in range(40):
            picture = square(48, 32, 12, WHITE) if k < 5 else flat(BLACK)
            off.frame(picture)
            copies.frame(picture)
            assert service(off).gain == 1.0 and service(copies).gain == 1.0


def test_in_copies_auto_gain_changes_nothing(ctx):
    with Rig(ctx, repeat="copies", **DIM) as off, Rig(ctx, repeat="copies", **DIM, auto_gain=True, target=1) as on:
        for _ in range(30):
            off.frame(square(48, 32, 12))
            on.frame(square(48, 32, 12))
        assert np.array_equal(off.picture(), on.picture())


# -- settling -------------------------------------------------------------------------------------

@pytest.mark.parametrize("fps", [30, 60])
@pytest.mark.parametrize("scene, side", [(DIM, 16), (BRIGHT, 4)], ids=["dim", "bright"])
def test_a_loop_settles_near_the_target(ctx, fps, scene, side):
    picture = square(48, 32, side)
    with Rig(ctx, **scene) as without:
        for _ in range(8 * fps):
            without.frame(picture, dt=1 / fps)
        drift = mean(without)
    with Rig(ctx, **scene, auto_gain=True, target=0.35, response=1) as r:
        gains = []
        for _ in range(8 * fps):
            r.frame(picture, dt=1 / fps)
            gains.append(service(r).gain)
        assert abs(drift - 0.35) > 0.1                                  # left alone, it wouldn't be there
        assert mean(r) == pytest.approx(0.35, rel=0.1)
        assert 0.5 <= min(gains) and max(gains) <= 2


def test_an_empty_loop_doesnt_hold_the_gain_at_its_limit(ctx):
    with Rig(ctx, **BRIGHT, auto_gain=True, target=0.35) as r:
        for _ in range(120):
            r.frame(flat(BLACK))
        assert service(r).gain == pytest.approx(2)                      # nothing in it: as high as it goes
        for _ in range(600):
            r.frame(square(48, 32, 4))
            if mean(r) > 0.35:
                break
        else:
            pytest.fail("the loop never reached the target")
        for _ in range(6):                                              # a tenth of a second on
            r.frame()
        assert service(r).gain < 1                                      # past it: the gain comes down at once


# -- Reset and Freeze -----------------------------------------------------------------------------

def test_reset_puts_the_gain_back_to_1_and_freeze_holds_it(ctx):
    with Rig(ctx, **BRIGHT, auto_gain=True, target=0.35) as r:
        for _ in range(240):
            r.frame(square(48, 32, 4))
        held = service(r).gain
        assert held < 0.9
        r.set(freeze=1)
        for _ in range(30):
            r.frame(flat(BLACK))
        assert service(r).gain == held
        r.set(freeze=1, reset=1)
        r.frame()
        assert service(r).gain == 1.0


def test_its_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    set_ = {"auto_gain": True, "target": 0.6, "response": 2.5}
    with Rig(ctx, folder=tmp_path) as r:
        def now():
            v = r.host.graph.instances["fb1"].values.now()
            return {k: v[k] for k in set_}
        r.set(**set_)
        r.frame(dt=10)
        assert now() == pytest.approx(set_)
        saved = r.host.patch()
        r.host.save_preset("fb1", "mine")
        r.set(auto_gain=False, target=0.1, response=1)
        r.host.recall_preset("fb1", "mine")
        r.frame(dt=10)
        assert now() == pytest.approx(set_)
        r.host.load_patch(saved)
        assert now() == pytest.approx(set_)


def test_the_controller_is_the_same_at_any_frame_rate():
    """The controller alone: a loop whose brightness grows by its gain each second (the plant
    d ln(mean)/dt = ln(gain) + c, c = 0.3) is brought to the target alike at 30 and 60 fps."""
    ends = []
    for fps in (30, 60):
        s = FeedbackService.__new__(FeedbackService)
        s.reset()
        y = math.log(0.05)
        for _ in range(10 * fps):
            s.steer(math.exp(y), 0.35, 1.0, 1 / fps)
            y += (math.log(s.gain) + 0.3) / fps
        ends.append(math.exp(y))
    assert ends == pytest.approx([0.35, 0.35], rel=0.03)
