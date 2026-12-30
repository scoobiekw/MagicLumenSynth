"""The Mapping output (#64, #65) through the headless Host seam: what a Mapping sends for its
surfaces (input region, corner pin, flips, corner cycle, order), at its own size, and its
control path (live edits in place, a drag as one undo step, OSC with feedback, mapping files,
patches).

Pictures come from the test-only Markers module (tests/lumensynth_modules/markers): coloured
squares at the corners, a magenta one at the centre and a cyan line at x = 0.25. Expected places
come from the spec's worked examples, not from the module's own maths. Sends go to a recording
stand-in for Spout and Syphon. The GL tests skip without an OpenGL 3.3 context."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.thumbs import Thumbnails  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 64, 64
FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]
COLOURS = {"red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "yellow": (1, 1, 0),
           "magenta": (1, 0, 1), "cyan": (0, 1, 1)}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Senders:
    """Stands in for Spout and Syphon: records each sender opened and whether it was released."""

    def __init__(self):
        self.opened = []

    def __call__(self, system, name):
        sender = Sender(system, name)
        self.opened.append(sender)
        return sender

    def live(self):
        return {s.name: s for s in self.opened if not s.released}


class Sender:
    def __init__(self, system, name):
        self.system, self.name, self.frames, self.released = system, name, 0, False

    def send(self, texture):
        self.frames += 1

    def release(self):
        self.released = True


def make_host(ctx, senders=None, folder=None, size=(W, H)):
    return Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=senders or Senders(),
                folder=folder)


def mapped(mapping=None, inputs=("markers",), **params):
    """A patch: Markers (or other sources) into a Mapping, map1."""
    instances, wires = [], []
    for n, module in enumerate(inputs, 1):
        module, values = module if isinstance(module, tuple) else (module, {})
        instances.append({"id": f"src{n}", "module": module, "params": values})
        wires.append({"from": [f"src{n}", "picture"], "to": ["map1", f"picture{n}"]})
    out = {"id": "map1", "module": "mapping", "params": {"sender": "Map 1", **params}}
    if mapping is not None:
        out["mapping"] = mapping
    return {"format": 1, "instances": [*instances, out], "wires": wires}


def surfaces(*surfaces):
    return {"surfaces": [{"id": f"surface{n}", **s} for n, s in enumerate(surfaces, 1)]}


def sent(ctx, patch, instance="map1"):
    with make_host(ctx) as host:
        host.load_patch(patch)
        host.run_frame()
        return host.sent_frame(instance)


def where(frame, colour):
    """The centre (frame-relative x, y, +y down) of the pixels of a marker colour, or None."""
    want = np.array(COLOURS[colour]) > 0.5
    rgb = frame[..., :3].astype(int)
    hit = np.all(np.where(want, rgb > 200, rgb < 60), axis=-1)
    if not hit.any():
        return None
    ys, xs = np.nonzero(hit)
    h, w = hit.shape
    return (xs.mean() + 0.5) / w, (ys.mean() + 0.5) / h


def extent(frame, colour):
    """(x0, y0, x1, y1): the frame-relative box a marker colour covers."""
    want = np.array(COLOURS[colour]) > 0.5
    rgb = frame[..., :3].astype(int)
    ys, xs = np.nonzero(np.all(np.where(want, rgb > 200, rgb < 60), axis=-1))
    h, w = frame.shape[:2]
    return xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h


# --- What a Mapping sends

def test_a_new_mapping_sends_its_input_unchanged(ctx):
    with make_host(ctx) as host:
        host.load_patch({**mapped(), "instances": [*mapped()["instances"],
                                                    {"id": "out1", "module": "video_out", "params": {"sender": "Out"}}],
                         "wires": [*mapped()["wires"], {"from": ["src1", "picture"], "to": ["out1", "picture"]}]})
        host.run_frame()
        frame, direct = host.sent_frame("map1"), host.sent_frame("out1")
    assert frame.shape == (H, W, 4)
    assert np.abs(frame.astype(int) - direct.astype(int)).max() <= 1
    assert host_patch_instance(ctx, mapped(), "map1")["mapping"] == mapping.default()   # as a new one is


def host_patch_instance(ctx, patch, iid):
    with make_host(ctx) as host:
        host.load_patch(patch)
        return next(i for i in host.patch()["instances"] if i["id"] == iid)


def test_at_another_size_the_output_fills_it(ctx):
    frame = sent(ctx, mapped(width=128, height=96))
    assert frame.shape == (96, 128, 4)
    # the red corner square, 1/8 of the frame, stays 1/8 of the output: centred at 1/16
    assert where(frame, "red") == pytest.approx((1 / 16, 1 / 16), abs=0.01)
    assert where(frame, "blue") == pytest.approx((15 / 16, 15 / 16), abs=0.01)
    assert where(frame, "magenta") == pytest.approx((0.5, 0.5), abs=0.01)


def test_the_output_size_follows_the_canvas_until_set(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.run_frame()
        assert host.sent_frame("map1").shape == (H, W, 4)
        assert host.mapping("map1")["size"] == [W, H]
        host.apply_control_message("/lumensynth/map1/width", [80])
        host.run_frame()
        assert host.sent_frame("map1").shape == (H, 80, 4)
        saved = next(i for i in host.patch()["instances"] if i["id"] == "map1")["params"]
    assert saved["width"] == 80 and "height" not in saved      # height still follows the canvas


def test_an_input_region_of_the_top_left_quarter_fills_the_output_with_it(ctx):
    frame = sent(ctx, mapped(surfaces({"from": [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]]})))
    # the red square (1/8 of the input) is a quarter of the quarter: 1/4 of the output
    assert extent(frame, "red") == pytest.approx((0, 0, 0.25, 0.25), abs=1.5 / W)
    assert where(frame, "green") is None and where(frame, "blue") is None


def test_a_corner_pin_onto_the_left_half_puts_the_right_edge_at_the_centre_line(ctx):
    frame = sent(ctx, mapped(surfaces({"to": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]})))
    x0, y0, x1, y1 = extent(frame, "green")
    assert x1 == pytest.approx(0.5, abs=1 / W) and x0 == pytest.approx(0.5 - 1 / 16, abs=1 / W)
    assert (frame[:, W // 2 + 1:] == 0).all()               # nothing on the right half


def test_a_worked_trapezoid_puts_the_centre_where_its_diagonals_cross_and_bends_no_line(ctx):
    # the square pinned to a symmetric trapezoid, top 0.25..0.75, bottom 0..1. A perspective
    # mapping takes the square's centre (where its diagonals cross) to where the trapezoid's
    # cross: x = 0.5, and on the diagonal (0.25, 0) -> (1, 1), y = 1/3. (Two affine triangles
    # would put it at y = 0.5.)
    size = 256
    frame = sent(ctx, mapped(surfaces({"to": [[0.25, 0], [0.75, 0], [1, 1], [0, 1]]}), width=size, height=size))
    assert where(frame, "magenta") == pytest.approx((0.5, 1 / 3), abs=0.01)
    # the cyan line (x = 0.25 in the input) stays straight: its centre in each row lies on one line
    rgb = frame[..., :3].astype(int)
    cyan = (rgb[..., 0] < 60) & (rgb[..., 1] > 200) & (rgb[..., 2] > 200)
    rows = [y for y in range(size) if cyan[y].sum() >= 2]
    xs = np.array([np.nonzero(cyan[y])[0].mean() for y in rows])
    fit = np.polyval(np.polyfit(rows, xs, 1), rows)
    assert len(rows) > size // 4 and np.abs(xs - fit).max() < 0.75


@pytest.mark.parametrize("flip, cycle, corner", [
    ([True, False], 0, (15 / 16, 1 / 16)),     # flipped horizontally: red at the top-right
    ([False, True], 0, (1 / 16, 15 / 16)),     # vertically: at the bottom-left
    ([True, True], 0, (15 / 16, 15 / 16)),
    ([False, False], 1, (15 / 16, 1 / 16)),    # one cycle: a quarter turn clockwise
    ([False, False], 2, (15 / 16, 15 / 16)),
    ([False, False], 4, (1 / 16, 1 / 16)),     # four: back where it was
])
def test_flips_and_the_corner_cycle_move_the_top_left_marker(ctx, flip, cycle, corner):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "flip": flip}]
                         + [{"op": "map_cycle", "id": "map1", "surface": "surface1"}] * cycle)
        host.run_frame()
        assert where(host.sent_frame("map1"), "red") == pytest.approx(corner, abs=0.01)
        assert host.mapping("map1")["mapping"]["surfaces"][0]["to"] == FULL     # its corners stay put


def test_later_surfaces_cover_earlier_ones_and_the_order_can_change(ctx):
    swatch = ("swatch", {"r": 0.0, "g": 0.0, "b": 1.0})
    with make_host(ctx) as host:
        host.load_patch(mapped(surfaces({"input": 1}, {"input": 2}), inputs=("markers", swatch)))
        host.run_frame()
        frame = host.sent_frame("map1")
        assert (frame[..., :3] == [0, 0, 255]).all()          # the swatch, over the markers
        host.apply_edits([{"op": "map_order", "id": "map1", "order": ["surface2", "surface1"]}])
        host.run_frame()
        assert where(host.sent_frame("map1"), "red") == pytest.approx((1 / 16, 1 / 16), abs=0.01)


def test_a_surface_picks_among_the_growing_inputs_which_keep_one_spare(ctx):
    swatch = ("swatch", {"r": 0.0, "g": 1.0, "b": 0.0})
    with make_host(ctx) as host:
        host.load_patch(mapped(surfaces({"input": 2}), inputs=("markers", swatch)))
        assert host.inputs("map1") == ["picture1", "picture2", "picture3"]
        host.run_frame()
        assert (host.sent_frame("map1")[..., :3] == [0, 255, 0]).all()
        host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "input": 3}])
        host.run_frame()
        assert (host.sent_frame("map1") == 0).all()          # the spare: nothing wired, nothing drawn


def test_blackout_sends_black(ctx):
    frame = sent(ctx, mapped(blackout=True))
    assert (frame[..., :3] == 0).all()


def test_the_output_wire_shows_the_output_fitted_into_the_canvas(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(width=128, height=64))      # twice as wide as tall: letterboxed
        host.run_frame()
        wire = host.read_output("map1")
    assert wire.shape == (H, W, 4)
    assert (wire[: H // 4 - 1] == 0).all() and (wire[-(H // 4 - 1):] == 0).all()     # bars above and below
    assert wire[H // 2, W // 2, 3] == pytest.approx(1.0)


# --- Editing: in place, one undo step a drag

def test_mapping_edits_apply_without_recompiling(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.run_frame()
        compiles = host.status()["compiles"]
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
                           "points": [[2, 0.5, 0], [3, 0.5, 1]]}])
        host.apply_edits([{"op": "map_add", "id": "map1", "copy": "surface1"}])
        host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface2", "name": "Right",
                           "flip": [True, False]}])
        host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface2"}])
        host.apply_edits([{"op": "map", "id": "map1", "mapping": surfaces({"from": [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]]})}])
        host.run_frame()
        assert host.status()["compiles"] == compiles
        assert extent(host.sent_frame("map1"), "red") == pytest.approx((0, 0, 0.25, 0.25), abs=1.5 / W)


def test_a_drag_undoes_in_one_step_and_redoes(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        start = host.mapping("map1")["mapping"]
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "start"}])
        for x in (0.1, 0.2, 0.3, 0.4):
            host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, x, 0]]}])
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "end"}])
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[3, 0.9, 0.9]]}])
        dragged = host.mapping("map1")["mapping"]["surfaces"][0]["to"]
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert host.mapping("map1")["mapping"]["surfaces"][0]["to"][0] == [0.4, 0.0]   # the nudge undone
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert host.mapping("map1")["mapping"] == start                                 # the whole drag
        host.apply_edits([{"op": "map_redo", "id": "map1"}, {"op": "map_redo", "id": "map1"}])
        assert host.mapping("map1")["mapping"]["surfaces"][0]["to"] == dragged


TWO_PROJECTORS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "patches",
                              "mapping_two_projector_blend.json")


# All outputs' drag (#466): its map_points "from" edits, inside a gesture
def test_a_gesture_of_from_edits_is_one_undo_step_on_that_mapping_and_none_on_the_others(ctx):
    with Host((64, 36), ctx=ctx) as host:
        with open(TWO_PROJECTORS, encoding="utf-8") as f:
            host.load_patch(json.load(f))
        left, right = host.mapping("left")["mapping"], host.mapping("right")["mapping"]
        host.apply_edits([{"op": "map_gesture", "id": "right", "gesture": "start"}])
        for x in (0.95, 0.9, 0.85):
            host.apply_edits([{"op": "map_points", "id": "right", "surface": "surface1", "which": "from",
                               "points": [[2, x, 0.05]]}])
        host.apply_edits([{"op": "map_gesture", "id": "right", "gesture": "end"}])
        assert host.mapping("right")["mapping"]["surfaces"][0]["from"][1] == [0.85, 0.05]
        host.apply_edits([{"op": "map_undo", "id": "left"}])                 # nothing of left's to undo
        assert host.mapping("left")["mapping"] == left
        assert host.mapping("right")["mapping"]["surfaces"][0]["from"][1] == [0.85, 0.05]
        host.apply_edits([{"op": "map_undo", "id": "right"}])
        assert host.mapping("right")["mapping"] == right                     # the whole drag, at once
        assert host.mapping("left")["mapping"] == left


def test_a_gesture_coalesces_only_point_moves_and_a_lost_end_times_out(ctx):

    now = [0.0]
    history = mapping.History(clock=lambda: now[0])
    history.start()
    history.record("a", "b", points_only=True)
    history.record("b", "c", points_only=True)          # the same drag
    assert [(s.before, s.after) for s in history.undo] == [("a", "c")]
    history.record("c", "d", points_only=False)         # another kind of edit: the drag is over
    history.record("d", "e", points_only=True)
    assert [s.before for s in history.undo] == ["a", "c", "d"]
    history.start()
    history.record("e", "f", points_only=True)
    now[0] += mapping.GESTURE_IDLE + 1                  # its end never came
    history.record("f", "g", points_only=True)
    assert [s.before for s in history.undo] == ["a", "c", "d", "e", "f"]


def test_a_failed_batch_leaves_the_undo_as_it_was(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.2, 0.2]]}])
        with pytest.raises(ValueError):
            host.apply_edits([{"op": "map_undo", "id": "map1"},
                              {"op": "map_points", "id": "map1", "surface": "surface1", "points": [[9, 0, 0]]}])
        assert host.mapping("map1")["mapping"]["surfaces"][0]["to"][0] == [0.2, 0.2]
        host.apply_edits([{"op": "map_undo", "id": "map1"}])       # the step is still there
        assert host.mapping("map1")["mapping"]["surfaces"][0]["to"][0] == [0.0, 0.0]


def test_a_bad_mapping_edit_changes_nothing(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        before = host.patch()
        for edit in ({"op": "map_points", "id": "map1", "surface": "surface9", "points": [[1, 0, 0]]},
                     {"op": "map_points", "id": "map1", "surface": "surface1", "points": [[5, 0, 0]]},
                     {"op": "map_order", "id": "map1", "order": []},
                     {"op": "map_points", "id": "src1", "surface": "surface1", "points": [[1, 0, 0]]}):
            with pytest.raises(ValueError):
                host.apply_edits([edit])
        assert host.patch() == before


# --- OSC, with feedback

def test_osc_sets_corners_and_input_corners_with_feedback(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        assert host.apply_control_message("/lumensynth/map1/surface/surface1/corner/2", [0.9, 0.1])
        assert host.apply_control_message("/lumensynth/map1/surface/surface1/from/3", [0.5, 0.5])
        surface = host.mapping("map1")["mapping"]["surfaces"][0]
        assert surface["to"][1] == [0.9, 0.1] and surface["from"][2] == [0.5, 0.5]
        controls = dict(host.controls())
        assert controls["/lumensynth/map1/surface/surface1/corner/2"] == [0.9, 0.1]
        assert controls["/lumensynth/map1/surface/surface1/from/3"] == [0.5, 0.5]
        assert not host.apply_control_message("/lumensynth/map1/surface/surface1/corner/5", [0, 0])
        assert not host.apply_control_message("/lumensynth/map1/surface/nowhere/corner/1", [0, 0])


def test_osc_nudges_a_whole_surface_by_output_pixels(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(width=200, height=100))
        assert host.apply_control_message("/lumensynth/map1/surface/surface1/nudge", [10, -5])
        to = host.mapping("map1")["mapping"]["surfaces"][0]["to"]
    assert to == [pytest.approx(p) for p in ([0.05, -0.05], [1.05, -0.05], [1.05, 0.95], [0.05, 0.95])]


# --- Patches and mapping files

def test_a_saved_patch_reopens_identical_and_one_without_a_mapping_loads_unchanged(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(width=96))
        assert next(i for i in host.patch()["instances"] if i["id"] == "map1")["mapping"] == mapping.default()
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[2, 0.8, 0.1]]},
                          {"op": "map_add", "id": "map1", "surface": {"name": "Floor", "input": 2}}])
        saved = host.patch()
        host.run_frame()
        frame = host.sent_frame("map1")
    with make_host(ctx) as host:
        host.load_patch(saved)
        assert host.patch() == saved
        host.run_frame()
        assert (host.sent_frame("map1") == frame).all()


def test_a_mapping_file_saved_from_one_patch_loads_into_another(ctx, tmp_path):
    with make_host(ctx, folder=str(tmp_path)) as host:
        host.load_patch(mapped(width=120, height=90))
        host.apply_control_message("/lumensynth/map1/surface/surface1/corner/1", [0.1, 0.2])
        assert host.apply_control_message("/lumensynth/map1/mapping/save", ["Venue A"])
        kept = host.mapping("map1")
    assert (tmp_path / "mappings" / "Venue A.lsmap").exists()
    other = {"format": 1, "instances": [{"id": "markers1", "module": "markers"},
                                        {"id": "stage", "module": "mapping", "params": {"sender": "Stage"}}],
             "wires": [{"from": ["markers1", "picture"], "to": ["stage", "picture1"]}]}
    with make_host(ctx, folder=str(tmp_path)) as host:
        host.load_patch(other)
        assert host.mapping_names() == ["Venue A"]
        host.load_mapping("stage", "venue a")
        assert host.mapping("stage") == kept
        host.apply_edits([{"op": "map_undo", "id": "stage"}])        # one undo step
        assert host.mapping("stage")["mapping"]["surfaces"][0]["to"][0] == [0.0, 0.0]
        with pytest.raises(ValueError):
            host.load_mapping("stage", "Nowhere")


# --- Senders, and the Add Module menu

def two_mappings():
    return {"format": 1, "instances": [{"id": "src1", "module": "markers"},
                                       {"id": "map1", "module": "mapping", "params": {"sender": "Left"}},
                                       {"id": "map2", "module": "mapping", "params": {"sender": "Right"}}],
            "wires": [{"from": ["src1", "picture"], "to": ["map1", "picture1"]},
                      {"from": ["src1", "picture"], "to": ["map2", "picture1"]}]}


def test_two_mappings_send_two_senders_that_survive_a_patch_reload(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_mappings())
        host.run_frame()
        assert sorted(senders.live()) == ["Left", "Right"]
        first = dict(senders.live())
        host.load_patch(two_mappings())
        host.run_frame()
        assert senders.live() == first and len(senders.opened) == 2     # the same senders, kept
        assert all(s.frames == 2 for s in first.values())
        assert {o: host.status()["outputs"][o]["sending"] for o in ("map1", "map2")} == {"map1": True, "map2": True}


def test_a_mapping_keeps_its_input_chain_on_air(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.run_frame()
        assert host.status()["ran"] == ["map1", "src1"]


def test_mapping_is_in_add_module_under_outputs_and_new_ones_are_named_mapping_n(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [], "wires": []})
        offered = node_graph.describe(host)
        assert any(m["id"] == "mapping" and m["name"] == "Viewport Out" for m in offered["modules"])
        assert node_graph.category(host.registry.get("mapping")) == "Outputs"
        first, second = host.add_instance({"module": "mapping"}), host.add_instance({"module": "mapping"})
        names = {i["id"]: i["name"] for i in host.patch()["instances"]}
    assert (first, second) == ("mapping1", "mapping2")
    assert names == {"mapping1": "Viewport Out 1", "mapping2": "Viewport Out 2"}


# --- The editor pane's edits (#66): moving, turning and scaling a selection of points

def test_a_selection_moves_by_output_pixels_and_input_points_by_input_pixels(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(width=200, height=100))
        for move, x in (([1, 0], 0.005), ([10, 0], 0.055), ([0.1, 0], 0.0555)):       # step, Shift, Alt
            host.apply_edits([{"op": "map_transform", "id": "map1", "which": "to",
                               "points": [["surface1", 1]], "move": move}])
            assert host.mapping("map1")["mapping"]["surfaces"][0]["to"][0] == [pytest.approx(x), 0]
        host.apply_edits([{"op": "map_transform", "id": "map1", "which": "from",
                           "points": [["surface1", 3]], "move": [0, -16]}])       # the input: the canvas, 64 px
        surface = host.mapping("map1")["mapping"]["surfaces"][0]
    assert surface["from"][2] == [1, pytest.approx(0.75)]
    assert surface["to"][1:] == [[1, 0], [1, 1], [0, 1]]                       # unselected points stay


def test_a_positive_angle_turns_a_selection_clockwise_on_screen():
    # on a 200 x 100 output, about its centre (100, 50) px: a point 50 px right of it turns a
    # quarter turn clockwise to 50 px below it, and one 25 px above it to 25 px right of it
    m = surfaces({"to": [[0.75, 0.5], [0.5, 0.25], [1, 1], [0, 1]]})
    edits = mapping.transform(mapping.normalize(m), {"which": "to", "points": [["surface1", 1], ["surface1", 2]],
                                                     "rotate": 90, "about": [0.5, 0.5]}, (200, 100))
    assert edits == [{"op": "map_points", "surface": "surface1", "which": "to",
                      "points": [[1, pytest.approx(0.5), pytest.approx(1.0)], [2, pytest.approx(0.625), pytest.approx(0.5)]]}]


def test_a_selection_scales_and_turns_about_its_own_centre_by_default():
    m = mapping.normalize(surfaces({}, {}))
    whole = [["surface1", n] for n in (1, 2, 3, 4)]
    turned = mapping.transform(m, {"which": "to", "points": whole, "rotate": 180}, (200, 100))
    assert turned[0]["points"] == [[1, pytest.approx(1), pytest.approx(1)], [2, pytest.approx(0), pytest.approx(1)],
                                   [3, pytest.approx(0), pytest.approx(0)], [4, pytest.approx(1), pytest.approx(0)]]
    half = mapping.transform(m, {"which": "to", "points": whole + [["surface2", 1]], "scale": 0.5}, (200, 100))
    assert [e["surface"] for e in half] == ["surface1", "surface2"]           # one edit per surface
    assert half[0]["points"][0] == [1, pytest.approx(0.25), pytest.approx(0.25)]
    assert half[1]["points"] == [[1, pytest.approx(0.25), pytest.approx(0.25)]]
    with pytest.raises(mapping.MappingError):
        mapping.transform(m, {"which": "to", "points": [["surface1", 5]], "move": [1, 0]}, (200, 100))
    with pytest.raises(mapping.MappingError):
        mapping.transform(m, {"which": "to", "points": [["surface1", 1]], "rotate": "a lot"}, (200, 100))


def test_a_transform_of_several_surfaces_is_one_undo_step(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(mapping=surfaces({}, {})))
        start = host.mapping("map1")["mapping"]
        host.apply_edits([{"op": "map_transform", "id": "map1", "which": "to", "rotate": 30,
                           "points": [[s, n] for s in ("surface1", "surface2") for n in (1, 2, 3, 4)]}])
        assert host.mapping("map1")["mapping"] != start
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert host.mapping("map1")["mapping"] == start


def test_the_pane_is_told_the_input_size_and_the_nudge_steps(ctx):
    with make_host(ctx, size=(64, 48)) as host:
        host.load_patch(mapped(width=200, height=100))
        state = host.mapping("map1")
    assert state["size"] == [200, 100] and state["input_size"] == [64, 48]
    assert mapping.NUDGE == {"step": 1, "shift": 10, "alt": 0.1}                # output px (#66)


def test_a_patch_with_a_viewport_out_has_the_outputs_window_beside_the_parameters(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "src1", "module": "markers"}], "wires": []})
        assert "mapping" not in str(host.layout())
        host.add_instance({"module": "mapping"})
        layout = host.layout()
        row = next(n for n in _nodes(layout["windows"][0]["root"]) if n.get("split") == "row"
                   and {"pane": "parameters"} in n["children"])
        i = row["children"].index({"pane": "parameters"})
        assert row["children"][i + 1] == {"pane": "mapping"}
        host.apply_edits([{"op": "remove_instance", "id": "mapping1"}])
        assert "mapping" not in str(host.layout())


def _nodes(node):
    yield node
    for c in node.get("children", []):
        yield from _nodes(c)


def test_a_mappings_thumbnail_refreshes_after_its_surfaces_change(ctx):
    # the editor's Output view and the node graph show the Mapping's wire: a static thumbnail
    # (thumbs.py) that has to see a mapping edit as a change
    now = [0.0]
    thumbs = Thumbnails(settle=1.0, now=lambda: now[0])
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.run_frame()
        thumbs.due(host)
        now[0] += 5
        assert "map1" in thumbs.due(host)           # its one picture
        now[0] += 5
        assert "map1" not in thumbs.due(host)
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.2, 0.2]]}])
        thumbs.due(host)
        now[0] += 1
        assert "map1" in thumbs.due(host)
