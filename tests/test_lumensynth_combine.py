"""The Combine output (scoobiekw/MagicLumenSynth#197) through the headless Host seam: several
Mappings tiled into one output for a splitter or wall controller.

Worked example, the user's rig scaled down: a UHD to 4 x 1080 wall controller is a 2 x 2 grid
over 3840 x 2160, tile 1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right. Here the Combine
is 128 x 72 and each tile 64 x 36: a Mapping 64 x 36 lands in its tile pixel for pixel, so
Combine px (64 + u, v) is tile 2's Mapping px (u, v). Three Mappings leave tile 4 black.

Pictures come from the test-only Swatch (flat colours) and Markers modules; sends go to a
recording stand-in for Spout and Syphon. The GL tests skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import combine  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import projectors  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_projectors import Monitor  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
CW, CH = 128, 72                    # the Combine
TW, TH = 64, 36                     # a 2 x 2 tile
RED, GREEN, BLUE = (1, 0, 0), (0, 1, 0), (0, 0, 1)
UHD = Monitor("Wall controller", 1920, 0, CW, CH)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((TW, TH), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders()) as h:
        yield h


def combined(sources=(RED, GREEN, BLUE), size=(TW, TH), combine_params=None, field=None, mapping=None):
    """A patch: each source (a colour: a Swatch; a module id: that) into its own Mapping (map<n>,
    `size`), each Mapping into Combine `comb` input n."""
    instances, wires = [], []
    for n, src in enumerate(sources, 1):
        module, params = ("swatch", dict(zip("rgb", src))) if isinstance(src, tuple) else (src, {})
        instances.append({"id": f"src{n}", "module": module, "params": params})
        m = {"id": f"map{n}", "module": "mapping", "params": {"sender": "", "width": size[0], "height": size[1]}}
        if mapping and n in mapping:
            m["mapping"] = mapping[n]
        instances.append(m)
        wires += [{"from": [f"src{n}", "picture"], "to": [f"map{n}", "picture1"]},
                  {"from": [f"map{n}", "picture"], "to": ["comb", f"picture{n}"]}]
    comb = {"id": "comb", "module": "combine", "params": {"sender": "Wall", "width": CW, "height": CH,
                                                          **(combine_params or {})}}
    if field is not None:
        comb["combine"] = field
    return {"format": 1, "instances": [*instances, comb], "wires": wires}


def frame(host, iid="comb"):
    host.run_frame()
    return host.sent_frame(iid)


def colour(f, x, y):
    return tuple(int(v) for v in f[y, x, :3])


def flat(f, rect, rgb):
    x, y, w, h = rect
    return bool(np.all(f[y:y + h, x:x + w, :3] == np.array(rgb, np.uint8) * 255))


# --- The layout

def test_the_default_grid_is_a_uhd_wall_controllers_four_1080p_outputs_in_reading_order():
    params = {"width": 3840, "height": 2160, "tiling": "grid", "columns": 2, "rows": 2}
    assert combine.tiles(params, {}) == [[0, 0, 1920, 1080], [1920, 0, 1920, 1080],
                                         [0, 1080, 1920, 1080], [1920, 1080, 1920, 1080]]


def test_grids_of_other_shapes_cover_the_output_with_whole_px():
    params = {"width": 3840, "height": 1080, "tiling": "grid", "columns": 3, "rows": 1}
    assert combine.tiles(params, {}) == [[0, 0, 1280, 1080], [1280, 0, 1280, 1080], [2560, 0, 1280, 1080]]
    odd = combine.tiles({"width": 101, "height": 10, "tiling": "grid", "columns": 2, "rows": 1}, {})
    assert sum(t[2] for t in odd) == 101 and odd[1][0] == odd[0][2]


def test_custom_tiles_come_from_the_field():
    field = combine.normalize({"tiles": [[0, 0, 1920, 1200], [1920, 0, 1280, 800]], "other": 1})
    assert combine.tiles({"width": 3840, "height": 1200, "tiling": "custom"}, field) == [
        [0, 0, 1920, 1200], [1920, 0, 1280, 800]]
    assert field["other"] == 1          # kept


@pytest.mark.parametrize("bad", [[[0, 0, 0, 10]], [[-1, 0, 10, 10]], [[0, 0, 10]], [[0, 0, 1.5, 10]], "x",
                                 [[0, 0, 1, 1]] * (combine.MOST_TILES + 1)])
def test_a_bad_tile_is_refused(bad):
    with pytest.raises(combine.CombineError):
        combine.normalize({"tiles": bad})


def test_placed_fits_a_picture_keeping_its_shape():
    assert combine.placed((1920, 1080), [1920, 0, 1920, 1080]) == [1920, 0, 1920, 1080]
    assert combine.placed((1920, 1200), [0, 0, 1920, 1080]) == [96.0, 0.0, 1728.0, 1080.0]


def test_the_combine_is_an_output_in_the_node_graphs_add_menu(host):
    assert node_graph.category(host.registry.get("combine")) == "Outputs"


# --- What it sends

def test_each_mapping_lands_in_its_tile_pixel_for_pixel_from_the_same_frame(host):
    host.load_patch(combined(sources=("markers", GREEN, BLUE)))
    f = frame(host)
    assert f.shape == (CH, CW, 4)
    assert np.array_equal(f[:TH, :TW], host.sent_frame("map1"))     # tile 1: map1's own send, exactly
    assert flat(f, [TW, 0, TW, TH], GREEN) and flat(f, [0, TH, TW, TH], BLUE)
    assert flat(f, [TW, TH, TW, TH], (0, 0, 0)) and np.all(f[TH:, TW:, 3] == 255)    # tile 4: opaque black


def test_three_mappings_report_their_tiles_and_tile_four_is_empty(host):
    host.load_patch(combined())
    host.run_frame()
    state = host.combine("comb")
    assert state["size"] == [CW, CH] and state["warning"] is None
    assert [(t["n"], t["from"], t["rect"]) for t in state["tiles"]] == [
        (1, "map1", [0, 0, TW, TH]), (2, "map2", [TW, 0, TW, TH]), (3, "map3", [0, TH, TW, TH]),
        (4, None, [TW, TH, TW, TH])]
    assert host.tiles_of("map2") == [{"combine": "comb", "tile": 2, "rect": [TW, 0, TW, TH],
                                      "placed": [TW, 0, TW, TH]}]
    assert host.tiles_of("src1") == []


def test_custom_tiles_put_a_mapping_where_they_say(host):
    host.load_patch(combined(sources=(RED, GREEN), combine_params={"tiling": "custom"},
                             field={"tiles": [[10, 20, TW, TH], [70, 0, TW // 2, TH // 2]]}))
    f = frame(host)
    assert flat(f, [10, 20, TW, TH], RED)
    assert colour(f, 9, 30) == (0, 0, 0) and colour(f, 10 + TW, 30) == (0, 0, 0)
    assert flat(f, [70 + 4, 4, TW // 2 - 8, TH // 2 - 8], GREEN)      # map2 at half size, fitted


def test_a_custom_tiles_edit_moves_a_tile_in_place_and_the_patch_keeps_it(host):
    host.load_patch(combined(sources=(RED,), combine_params={"tiling": "custom"}, field={"tiles": [[0, 0, TW, TH]]}))
    frame(host)
    compiles = host.status()["compiles"]
    host.apply_edits([{"op": "combine", "id": "comb", "combine": {"tiles": [[TW, TH, TW, TH]]}}])
    f = frame(host)
    assert host.status()["compiles"] == compiles
    assert flat(f, [TW, TH, TW, TH], RED) and colour(f, 5, 5) == (0, 0, 0)
    saved = next(i for i in host.patch()["instances"] if i["id"] == "comb")
    assert saved["combine"] == {"tiles": [[TW, TH, TW, TH]]} and saved["params"]["tiling"] == "custom"
    with pytest.raises(ValueError):
        host.apply_edits([{"op": "combine", "id": "comb", "combine": {"tiles": [[0, 0, 0, 0]]}}])
    with pytest.raises(ValueError):
        host.apply_edits([{"op": "combine", "id": "map1", "combine": {"tiles": []}}])


def test_a_mappings_blackout_and_test_card_show_only_in_its_tile(host):
    host.load_patch(combined())
    host.apply_control_message("/lumensynth/map2/blackout", [1])
    f = frame(host)
    assert flat(f, [TW, 0, TW, TH], (0, 0, 0)) and flat(f, [0, 0, TW, TH], RED) and flat(f, [0, TH, TW, TH], BLUE)
    host.apply_control_message("/lumensynth/map2/blackout", [0])
    host.apply_control_message("/lumensynth/map1/test_card", [1])
    f = frame(host)
    assert not flat(f, [0, 0, TW, TH], RED) and np.array_equal(f[:TH, :TW], host.sent_frame("map1"))
    assert flat(f, [TW, 0, TW, TH], GREEN) and flat(f, [0, TH, TW, TH], BLUE)


def test_a_corner_pulled_past_its_tile_never_spills_onto_the_next_projector(host):
    past = {"surfaces": [{"id": "surface1", "to": [[0, 0], [1.6, 0], [1.6, 1.4], [0, 1.4]]}]}   # out right and down
    host.load_patch(combined(mapping={1: past}))
    f = frame(host)
    assert flat(f, [TW, 0, TW, TH], GREEN) and flat(f, [0, TH, TW, TH], BLUE)


def test_the_edit_overlay_stays_in_its_tile(host):
    fitted = {"surfaces": [{"id": "surface1"}], "fit": True}                # outlines are a fitted one's (#973)
    host.load_patch(combined(sources=((0, 0, 0), (0, 0, 0)), mapping={1: fitted}))
    host.apply_control_message("/lumensynth/map1/edit", [1])
    f = frame(host)
    assert f[:TH, :TW, :3].max() > 100                      # map1's outline and handles
    assert f[:, TW:, :3].max() == 0 and f[TH:, :, :3].max() == 0


def test_the_combines_blackout_sends_black_on_every_tile(host):
    host.load_patch(combined(combine_params={"blackout": True}))
    f = frame(host)
    assert f[..., :3].max() == 0 and np.all(f[..., 3] == 255)


def test_a_combine_with_nothing_wired_sends_black_at_its_size(host):
    host.load_patch({"format": 1, "instances": [{"id": "comb", "module": "combine",
                                                 "params": {"sender": "Wall", "width": CW, "height": CH}}]})
    f = frame(host)
    assert f.shape == (CH, CW, 4) and f[..., :3].max() == 0
    assert host.status()["outputs"]["comb"]["sender"] == "Wall"
    assert host.combine("comb")["tiles"][0]["from"] is None


def test_it_sends_under_its_sender_and_a_mapping_in_it_still_sends_under_its_own(ctx):
    senders = Senders()
    with Host((TW, TH), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=senders) as host:
        patch = combined(sources=(RED,))
        patch["instances"][1]["params"]["sender"] = "Projector 1"
        host.load_patch(patch)
        host.run_frame()
        host.run_frame()
        live = senders.live()
        assert live["Wall"].frames >= 1 and live["Projector 1"].frames >= 1
        assert host.status()["outputs"]["comb"]["sending"]


def test_a_wire_from_anything_else_is_fitted_into_its_tile(host):
    patch = {"format": 1, "instances": [{"id": "sw", "module": "swatch", "params": {"g": 1}},
                                        {"id": "comb", "module": "combine",
                                         "params": {"sender": "", "width": CW, "height": CH}}],
             "wires": [{"from": ["sw", "picture"], "to": ["comb", "picture2"]}]}
    host.load_patch(patch)
    f = frame(host)
    assert flat(f, [TW, 0, TW, TH], GREEN) and flat(f, [0, 0, TW, TH], (0, 0, 0))
    assert host.combine("comb")["warning"] is None


def test_a_mapping_not_the_size_of_its_tile_is_fitted_and_fit_mappings_sizes_it(host):
    host.load_patch(combined(sources=(RED, GREEN), size=(TW, TW)))     # square Mappings in 64 x 36 tiles
    f = frame(host)
    warning = host.combine("comb")["warning"]
    assert "map1 is 64 × 64, tile 1 64 × 36" in warning
    assert colour(f, 2, 18) == (0, 0, 0) and colour(f, TW // 2, 18) == (255, 0, 0)     # pillarboxed
    host.apply_control_message("/lumensynth/comb/fit_mappings", [1])
    frame(host)
    f = frame(host)
    assert flat(f, [0, 0, TW, TH], RED) and host.combine("comb")["warning"] is None
    saved = {i["id"]: i for i in host.patch()["instances"]}
    assert (saved["map1"]["params"]["width"], saved["map1"]["params"]["height"]) == (TW, TH)


def test_a_wire_past_the_layouts_tiles_is_warned_of(host):
    host.load_patch(combined(combine_params={"columns": 2, "rows": 1}))
    frame(host)
    assert "picture3" in host.combine("comb")["warning"]


def test_identify_shows_each_tiles_number_only_while_on(host):
    host.load_patch(combined(sources=((0, 0, 0),) * 3))
    assert frame(host)[..., :3].max() == 0
    host.apply_control_message("/lumensynth/comb/identify", [1])
    f = frame(host)
    for x, y in ((0, 0), (TW, 0), (0, TH), (TW, TH)):       # every tile, wired or not, outlined
        assert f[y:y + TH, x:x + TW, :3].max() > 100, (x, y)
    host.apply_control_message("/lumensynth/comb/identify", [0])
    assert frame(host)[..., :3].max() == 0


def test_the_patch_keeps_the_layout(host):
    host.load_patch(combined(combine_params={"columns": 3, "rows": 1, "width": 192, "height": 36}))
    frame(host)
    patch = host.patch()
    host.load_patch(patch)
    f = frame(host)
    assert f.shape == (36, 192, 4) and flat(f, [128, 0, 64, 36], BLUE)


# --- The projector window

def test_its_projector_window_shows_the_combined_output_on_the_splitters_screen(ctx):
    b = Backend(monitors=[Monitor("Built-in Display", 0, 0, 1920, 1080), UHD])
    with Host((TW, TH), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              projectors=projectors.Projectors(backend=b, enabled=True)) as host:
        host.load_patch(combined())
        host.run_frame()
        assert b.open_windows() == []
        compiles = host.status()["compiles"]
        host.apply_edits([{"op": "map_screen", "id": "comb", "screen": {"name": UHD.name, "x": UHD.x, "y": UHD.y,
                                                                        "width": CW, "height": CH}}])
        host.run_frame()
        assert host.status()["compiles"] == compiles
        [w] = b.open_windows()
        assert w.monitor == UHD and w.drawn[-1].size == (CW, CH)
        assert host.status()["outputs"]["comb"]["projector"]["showing"]
        saved = next(i for i in host.patch()["instances"] if i["id"] == "comb")["combine"]["screen"]
        assert saved["window"] and saved["width"] == CW
        w.on_close()                                        # Esc
        host.run_frame()
        host.run_frame()
        assert b.open_windows() == []
        assert next(i for i in host.patch()["instances"] if i["id"] == "comb")["combine"]["screen"]["window"] is False


def test_the_view_menu_offers_a_projector_window_for_a_combine():
    ctx = {"projector_outputs": [{"id": "comb", "name": "Wall", "screen": None}],
           "projector_screens": [{"n": 1, **UHD._asdict()}]}
    view = menu.build("main", ctx)["menus"][2]["items"]
    pw = next(i for i in view if i.get("label") == "Output on a screen")
    wall = next(i for i in pw["items"] if i.get("label") == "Wall")
    assert wall["items"][0]["args"]["id"] == "comb"


def test_the_combines_blackout_hides_identify_too(host):
    host.load_patch(combined(combine_params={"blackout": True, "identify": True}))
    assert frame(host)[..., :3].max() == 0


def test_broken_custom_tiles_are_warned_of_and_the_projector_window_still_opens(host):
    patch = combined(sources=(RED,), combine_params={"tiling": "custom"}, field={"tiles": [[0, 0, 10]]})
    host.load_patch(patch)
    f = frame(host)
    assert f[..., :3].max() == 0 and "custom tiles can't be used" in host.combine("comb")["warning"]
    host.apply_edits([{"op": "map_screen", "id": "comb", "screen": {}}])
    saved = next(i for i in host.patch()["instances"] if i["id"] == "comb")["combine"]
    assert saved["screen"] == {"window": True} and saved["tiles"] == [[0, 0, 10]]
