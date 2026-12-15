"""Pattern's follow spin (scoobiekw/MagicLumenSynth#139): a spiral's curl that follows the spin
as Magic Moire Studio's does. The arms trail behind the turn, and when the spin reverses the curl
eases through straight to the other side over curl_ease seconds while the spin eases with it
(blend.py: curl_target, bend_at, curl_reach, curl_at, spin_lag). With follow spin off, curl is
as set. The host does the easing (params.py, the manifest's "bend"); the shader scales it by
curl_trail (curl_reach)."""
import json
import math
import os
import sys
import tempfile

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())   # importing the app reads settings

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import blend  # noqa: E402
import moire_studio  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402

PATTERN = load_manifest(os.path.join(MODULES_DIR, "pattern"))
DT = 1 / 60


def following(**params):
    """A Pattern's Values: a spiral on follow spin, spin 10 deg/s, gliding at once."""
    return Values(PATTERN, {"pattern": "spiral", "follow_spin": True, "spin": 10.0, **params},
                  glide={"spin": 0.0, "curl_trail": 0.0})


def run(values, seconds, dt=DT):
    for _ in range(round(seconds / dt)):
        values.advance(dt)


def studio_layer(spin, was, t0, seconds=blend.CURL_SECONDS):
    """The Studio's layer once its spin was set to `spin` at t0, its arms having settled at `was`
    (StateStore._curl)."""
    L = {"kind": "spiral", "curl": "spin", "spin": spin, "period": 20, "count": 3}
    to = blend.curl_target(L, was)
    if to != was:
        L.update(bend=was, bend_t=t0, bend_to=to)
    return L


@pytest.mark.parametrize("before, after", [(10.0, -10.0), (-25.0, 40.0)])
def test_a_reversal_eases_the_curl_and_the_spin_as_the_studio_does(before, after):
    v = following(spin=before)
    run(v, 1.0)
    was = blend.curl_target({"curl": "spin", "spin": before})
    assert v.now()["curl"] == was                       # settled: trailing the turn
    assert v.now()["spin"] == pytest.approx(before)
    v.set("spin", [after])
    L, t0, turn0 = studio_layer(after, was, 1.0), 1.0, v.now()["spin"]
    t, steps = t0, 0
    while t < t0 + blend.CURL_SECONDS + 1:
        v.advance(DT)
        steps += 1
        t = t0 + steps * DT
        now = v.now()
        assert now["curl"] == pytest.approx(blend.bend_at(L, t), abs=1e-9)
        want = turn0 + after * (t - t0) + blend.spin_lag(L, t) - blend.spin_lag(L, t0)
        assert now["spin"] == pytest.approx(want, abs=1e-6)
    assert v.now()["curl"] == -was                      # the other way round, settled


def test_a_reversal_part_way_through_carries_on_from_where_the_curl_is():
    v = following()
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 1.0)
    mid = v.now()["curl"]
    assert -1 < mid < 1
    v.set("spin", [10.0])                               # back again: from mid, not from 1
    L = {"kind": "spiral", "curl": "spin", "spin": 10.0, "bend": mid, "bend_t": 2.0, "bend_to": -1.0}
    for k in range(1, 300):
        v.advance(DT)
        assert v.now()["curl"] == pytest.approx(blend.bend_at(L, 2.0 + k * DT), abs=1e-9)


def test_curl_ease_is_the_seconds_a_whole_reversal_takes():
    v = following(curl_ease=10.0)
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 5.0)
    assert v.now()["curl"] == pytest.approx(0.0, abs=1e-6)   # half way at half of 10 s
    run(v, 5.0 + DT)
    assert v.now()["curl"] == 1.0


def test_a_spin_that_stops_keeps_the_way_its_arms_trail():
    v = following(spin=-10.0)
    run(v, 1.0)
    v.set("spin", [0.0])
    run(v, 6.0)
    assert v.now()["curl"] == 1.0
    v.set("spin", [10.0])
    run(v, DT)
    assert v.now()["curl"] < 1.0                        # and eases from there when it turns


def test_a_gliding_spin_eases_from_where_it_crosses_0():
    v = Values(PATTERN, {"pattern": "spiral", "follow_spin": True, "spin": 10.0}, glide={"spin": 2.0})
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 1.0)                                         # still turning forward, slowing
    assert v.now()["curl"] == -1.0
    run(v, 1.0)
    assert v.now()["curl"] > -1.0


def test_an_lfo_on_spin_that_crosses_0_eases_again_each_time():
    v = following(spin=0.0)
    v.set_mod("spin", "sync", [False])
    v.set_mod("spin", "rate", [0.1])                    # a 10 s sine
    v.set_mod("spin", "depth", [0.25])                  # +-45 deg/s
    curls = []
    for _ in range(round(25 / DT)):
        v.advance(DT)
        curls.append(v.now()["curl"])
    assert min(curls) < -0.99 and max(curls) > 0.99    # one way, then the other


def test_with_follow_spin_off_curl_and_spin_are_as_set():
    v = following(follow_spin=False, curl=0.3)
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 1.0)
    assert v.now()["curl"] == 0.3
    assert v.now()["spin"] == pytest.approx(10.0 - 10.0)


@pytest.mark.parametrize("kind", ["lines", "radial", "circles"])
def test_only_a_spirals_curl_follows_and_eases_its_spin(kind):
    # the Studio's CURLED: spin_lag is 0 for any other pattern
    v = following(pattern=kind, curl=0.3)
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 1.0)
    assert v.now()["curl"] == 0.3
    assert v.now()["spin"] == pytest.approx(0.0, abs=1e-9)


def test_turning_follow_spin_on_starts_where_it_settles():
    v = following(follow_spin=False, spin=-10.0)
    run(v, 1.0)
    v.set("follow_spin", [True])
    turn = v.now()["spin"]
    run(v, 1.0)
    assert v.now()["curl"] == 1.0
    assert v.now()["spin"] == pytest.approx(turn - 10.0)


def test_current_is_what_the_shader_sees():
    v = following()
    run(v, 1.0)
    v.set("spin", [-10.0])
    run(v, 1.0)
    p = PATTERN.parameter("curl")
    assert v.current(p) == v.now()["curl"]


def _manifest(tmp_path, bend, extra=()):
    folder = tmp_path / "bendy"
    folder.mkdir()
    params = [{"id": "spin", "type": "float", "range": [-90, 90], "default": 0, "rate": True},
              {"id": "follow", "type": "toggle", "default": False},
              {"id": "kind", "type": "choice", "choices": ["a", "b"], "default": "a"},
              {"id": "ease", "type": "float", "range": [0, 20], "default": 5},
              {"id": "curl", "type": "float", "range": [-1, 1], "default": 1, "bend": bend}, *extra]
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bendy", "version": "0.1.0", "name": "Bendy", "inputs": [],
        "outputs": [{"id": "picture", "kind": "picture", "name": "Picture"}],
        "parameters": params, "passes": [{"fragment": "b.frag"}]}), encoding="utf-8")
    (folder / "b.frag").write_text("out vec4 o;\nvoid main() { o = vec4(0.0); }\n", encoding="utf-8")
    return folder


def test_a_bend_names_a_rate_its_conditions_and_its_seconds(tmp_path):
    good = {"rate": "spin", "while": ["follow", {"parameter": "kind", "in": ["b"]}], "seconds": "ease"}
    assert load_manifest(_manifest(tmp_path, good)).parameter("curl").bend == \
        ("spin", ("follow", ("kind", ("b",))), "ease")


@pytest.mark.parametrize("bend", [
    {"rate": "ease", "while": ["follow"], "seconds": "ease"},           # not a rate
    {"rate": "spin", "while": ["kind"], "seconds": "ease"},             # a choice, not a toggle
    {"rate": "spin", "while": [{"parameter": "kind", "in": ["c"]}], "seconds": "ease"},
    {"rate": "spin", "while": ["follow"], "seconds": "follow"},         # seconds: a float
    {"rate": "spin", "while": ["follow"]},
    "spin",
])
def test_a_bend_that_names_the_wrong_things_is_refused(tmp_path, bend):
    with pytest.raises(ManifestError, match="bend"):
        load_manifest(_manifest(tmp_path, bend))


# --- What the Pattern draws: the Studio's curl_at, through a reversal

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def studio_alpha(L, size, t, turn):
    """The Studio's coverage of layer L at time t (its curl part way through a change), turned
    `turn` degrees: as render_frame draws it, with the curl curl_at gives at t."""
    big = int(math.ceil(math.hypot(size / 2, size / 2) * 2)) + 4
    big += (big - size) % 2
    a = moire_studio.render_pattern(L["kind"], big, L["period"], L["duty"], L["count"], size, 1.0,
                                    blend.curl_at(L, size, t))
    img = Image.fromarray((a * 255 + 0.5).astype(np.uint8), "L")
    return moire_studio.layer_frame(img, big, 0, 0, size, size, turn)


@pytest.mark.parametrize("kind", ["spiral", "log_spiral"])
def test_a_following_spiral_draws_the_studios_curl_at_through_a_reversal(ctx, kind):
    size, period, t0 = 256, 20.0, 1.0
    patch = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern", "glide": {"spin": 0},
             "params": {"pattern": kind, "spacing": period / size, "weight": 0.45, "count": 3,
                        "follow_spin": True, "spin": 30.0}}], "wires": []}
    L = {"kind": kind, "curl": "spin", "spin": 30.0, "period": period, "duty": 0.45, "count": 3}
    with Host((size, size), ctx=ctx) as host:
        host.load_patch(patch)
        t = 0.0
        while t < t0 - 1e-9:
            t += DT
            host.set_time(t)
        host.apply_control_message("/lumensynth/pattern1/spin", [-30.0])
        L.update(spin=-30.0, bend=-1.0, bend_t=t, bend_to=1.0)
        turn0, start = 30.0 * t, t
        for stop in (1.5, 2.5, 3.5, 7.0):              # easing, straight, coming round, settled
            while t < start + stop - 1e-9:
                t += DT
                host.set_time(t)
            host.run_frame()
            ours = host.read_output("pattern1")[..., 3]
            turn = turn0 - 30.0 * (t - start) + blend.spin_lag(L, t) - blend.spin_lag(L, start)
            want = studio_alpha(L, size, t, turn)
            diff = np.abs(ours - want)
            assert diff.mean() < 0.03, stop
            assert (diff > 0.5).mean() < 0.01, stop


def test_a_bend_stays_inside_the_patchs_range():
    v = Values(PATTERN, {"pattern": "spiral", "follow_spin": True, "spin": 10.0}, ranges={"curl": [-0.5, 1]})
    run(v, 1.0)
    assert v.now()["curl"] == -0.5
