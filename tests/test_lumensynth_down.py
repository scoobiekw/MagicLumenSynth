"""Which way a module's Y goes: "down" in its manifest says raising it moves things down the picture,
which a controller's XY pad turns over (touchosc_export.py). Checked against what each module draws."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import manifest  # noqa: E402
from lumensynth.touchosc_export import xy_pair  # noqa: E402

W, H = 96, 64
SIZES = {"scale_y", "spike_y", "source_zoom_y"}         # a Y that is a size, not a place
UP = {("feedback", "offset_y"), ("feedback", "pivot_y"), ("countdown", "offset_y"), ("text_plus", "offset_y")}   # as their tips say


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def bundled():
    return [manifest.load_manifest(os.path.join(manifest.MODULES_DIR, d)) for d in sorted(os.listdir(manifest.MODULES_DIR))
            if os.path.isfile(os.path.join(manifest.MODULES_DIR, d, "manifest.json"))]


def test_every_module_says_which_way_its_y_goes():
    """A pad's Y in a new module is a place that counts down (say "down"), or one listed here."""
    class Box:
        id = "m"
    for m in bundled():
        for x in m.parameters:
            for y in m.parameters:
                if xy_pair((Box, x), (Box, y)) and y.id.endswith("y") and y.id not in SIZES:
                    assert y.down != ((m.id, y.id) in UP), (m.id, y.id)


@pytest.mark.parametrize("module, y, by, params", [
    ("geometry", "position_y", 0.25, {}), ("pattern", "offset_y", 0.1, {"pattern": "circles", "spacing": 0.2}), ("text_plus", "offset_y", 0.3, {"text": "M"})])
def test_down_is_the_way_it_draws(ctx, module, y, by, params):
    """Raising it moves the picture down where the manifest says so, else up: the moved frame is the
    first one shifted that way."""
    boxes = [{"id": "m", "module": module, "params": params}]
    wires = []
    if module == "geometry":
        boxes, wires = boxes + [{"id": "p", "module": "text_plus", "params": {"text": "M"}}], [{"from": ["p", "picture"], "to": ["m", "picture"]}]
    with Host((W, H), ctx=ctx) as host:
        host.load_patch({"format": 3, "instances": boxes, "wires": wires})

        def drawn(v):
            assert host.apply_control_message(f"/lumensynth/m/{y}", [v])
            host.set_time(host.time + 10)
            host.run_frame()
            return host.read_output("m").astype(float).sum(axis=2)          # top row first
        first, moved = drawn(0), drawn(by)
        down = host.graph.instances["m"].manifest.parameter(y).down

    def off(rows):                                  # how unlike `moved` the first frame is, shifted down by `rows`
        a, b = (first[:H - rows], moved[rows:]) if rows > 0 else (first[-rows:], moved[:H + rows])
        return np.abs(a - b).mean()
    assert first.std() > 1e-3
    best = min((r for r in range(-14, 15) if r), key=off)
    assert (best > 0) == down, (best, off(best))


def test_only_a_float_counts_down():
    good = {"id": "y", "type": "float", "range": [0, 1], "default": 0, "down": True}
    assert manifest._parameter(good, "m").down and not manifest._parameter({**good, "down": False}, "m").down
    for bad in ({"id": "y", "type": "toggle", "default": False, "down": True}, {**good, "down": 1}):
        with pytest.raises(manifest.ManifestError):
            manifest._parameter(bad, "m")
