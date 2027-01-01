"""A viewport placed by numbers, and 1:1 (#972, spec #969): a surface with `pixels` [x, y], the
top-left of its viewport in canvas px, shows exactly the output's size of the canvas from there,
copied, not sampled, and stays on those pixels as the canvas or the output changes size.

Through the headless Host seam: what a Mapping sends is compared with that rectangle of the canvas,
read back from the wire into it. The GL tests skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from lumensynth import mapping  # noqa: E402
from lumensynth.host import ManifestError  # noqa: E402
from lumensynth.services import MappingService  # noqa: E402
from test_lumensynth_mapping import ctx  # noqa: E402, F401
from test_lumensynth_mapping import make_host  # noqa: E402

FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]


def rect(x, y, w, h, canvas):
    """The viewport [x, y, w, h] canvas px as a surface's `from`."""
    cw, ch = canvas
    return [[x / cw, y / ch], [(x + w) / cw, y / ch], [(x + w) / cw, (y + h) / ch], [x / cw, (y + h) / ch]]


def patch(canvas, size, maps=None, spacing=0.002, **fields):
    """Fine stripes into map1 (its output `size`, px) with one surface of `fields`, and into a
    Video Out, which sends the canvas itself."""
    surface = {"id": "surface1", "from": FULL, "to": FULL, **fields}
    instances = [{"id": "src1", "module": "pattern", "params": {"spacing": spacing, "angle": 17}},
                 {"id": "out1", "module": "video_out", "params": {"sender": "Canvas"}}]
    wires = [{"from": ["src1", "picture"], "to": ["out1", "picture"]}]
    for mid, more in (maps or {"map1": {}}).items():
        params = {"sender": mid, **({"width": size[0], "height": size[1]} if size else {}), **more.get("params", {})}
        instances.append({"id": mid, "module": "mapping", "params": params,
                          "mapping": {"surfaces": [{**surface, **more.get("surface", {})}]}})
        wires.append({"from": ["src1", "picture"], "to": [mid, "picture1"]})
    return {"format": 3, "canvas": list(canvas), "instances": instances, "wires": wires}


def floats(texture):
    """The texture's numbers, top row first, once the frame drawn into it is done: Mesa's llvmpipe
    (CI's Linux) can read one it is still drawing, and give all or some of the frame before."""
    texture.ctx.finish()
    w, h = texture.size
    kind = {"f2": np.float16, "f4": np.float32}[texture.dtype]
    return np.frombuffer(texture.read(), kind).reshape(h, w, 4)[::-1]     # top row first


def canvas_picture(host):
    return floats(host.graph.instances["src1"].outputs["picture"].texture)


def output_picture(host, iid="map1"):
    return floats(next(s for s in host.graph.instances[iid].services if isinstance(s, MappingService)).output)


def surface(host, iid="map1", n=0):
    return host.mapping(iid)["mapping"]["surfaces"][n]


def part(host, x, y, w, h):
    return canvas_picture(host)[y:y + h, x:x + w]


def assert_exact(host, x, y, w, h, iid="map1"):
    """The Mapping's output is that rectangle of the canvas, to the last digit, and so is what
    it sends."""
    out, want = output_picture(host, iid), part(host, x, y, w, h)
    assert out.shape == want.shape == (h, w, 4)
    wrong = np.any(out != want, axis=-1)
    assert not wrong.any(), f"{wrong.mean():.2%} of pixels differ, by up to {np.abs(out - want.astype(float)).max()}"
    assert np.array_equal(host.sent_frame(iid), host.sent_frame("out1")[y:y + h, x:x + w])


def edit(host, *edits):
    host.apply_edits(list(edits))
    host.run_frame()


def one_to_one(x, y, sid="surface1", iid="map1", **more):
    return {"op": "map_surface", "id": iid, "surface": sid, "pixels": None if x is None else [x, y], **more}


def move_from(*points, sid="surface1", iid="map1", **more):
    return {"op": "map_points", "id": iid, "surface": sid, "which": "from",
            "points": [[n, x, y] for n, x, y in points], **more}


# --- exactness

@pytest.mark.parametrize("quality", ["high", "medium"])
def test_a_1_to_1_viewport_is_that_rectangle_of_the_canvas_to_the_last_digit(ctx, quality):  # noqa: F811
    with make_host(ctx) as host:
        host.quality = quality
        host.load_patch(patch((6000, 1200), (1920, 1080), pixels=[3780, 60]))
        host.run_frame()
        assert surface(host)["from"] == rect(3780, 60, 1920, 1080, (6000, 1200))
        assert canvas_picture(host)[60:1140, 3780:5700, 0].astype(np.float32).std() > 0.1   # detail there, not flat
        assert_exact(host, 3780, 60, 1920, 1080)


@pytest.mark.parametrize("canvas, size, at", [((1001, 499), (333, 177), (7, 301)),
                                               ((1001, 499), (333, 177), (667, 321)),
                                               ((199, 97), (101, 53), (1, 1)),
                                               ((641, 363), (640, 362), (1, 0))])
def test_it_is_exact_at_odd_places(ctx, canvas, size, at):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch(canvas, size, pixels=list(at), spacing=0.01))
        host.run_frame()
        assert_exact(host, *at, *size)


def test_it_stays_on_its_pixels_when_the_canvas_grows(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[378, 6], spacing=0.01))
        host.run_frame()
        host.apply_control_message("/lumensynth/canvas", [811, 233])
        host.run_frame()
        assert host.size == (811, 233)
        assert surface(host)["pixels"] == [378, 6]
        assert surface(host)["from"] == rect(378, 6, 192, 108, (811, 233))
        assert_exact(host, 378, 6, 192, 108)


def test_the_viewport_follows_the_outputs_size_at_once(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        host.apply_control_message("/lumensynth/map1/width", [301])
        host.apply_control_message("/lumensynth/map1/height", [77])
        assert surface(host)["from"] == rect(30, 4, 301, 77, (600, 120))       # before a frame is drawn
        host.run_frame()
        assert_exact(host, 30, 4, 301, 77)


def test_an_output_that_follows_the_canvas_keeps_following_it(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((320, 180), None, pixels=[0, 0], spacing=0.01))
        host.run_frame()
        assert_exact(host, 0, 0, 320, 180)
        host.apply_control_message("/lumensynth/canvas", [400, 100])
        host.run_frame()
        assert surface(host)["from"] == FULL
        assert_exact(host, 0, 0, 400, 100)


def test_without_1_to_1_a_viewport_keeps_its_share_of_the_picture(ctx):  # noqa: F811
    share = [[0.25, 0.25], [0.5, 0.25], [0.5, 0.75], [0.25, 0.75]]
    with make_host(ctx) as host:
        host.load_patch({**patch((600, 120), (192, 108), spacing=0.01, **{"from": share})})
        host.run_frame()
        host.apply_control_message("/lumensynth/canvas", [800, 200])
        host.run_frame()
        assert surface(host)["from"] == share and "pixels" not in surface(host)
        assert "pixels" not in next(i for i in host.patch()["instances"] if i["id"] == "map1")["mapping"]["surfaces"][0]


def test_soft_edges_and_opacity_still_multiply_the_copied_pixels(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((320, 180), (128, 72), maps={"map1": {"params": {"surface1_opacity": 0.5}}},
                              pixels=[64, 36], soft=[0.25, 0, 0, 0], spacing=0.01))
        host.run_frame()
        out, want = output_picture(host), part(host, 64, 36, 128, 72) * 0.5
        assert np.array_equal(out[:, 32:], want[:, 32:])                       # past the soft edge
        assert np.array_equal(out[..., 3], want[..., 3])                       # soft edges dim light, not coverage
        lit = want[:, :32, :3] > 0.01
        assert lit.any() and np.all(out[:, :32, :3][lit] < want[:, :32, :3][lit])


def test_past_the_pictures_edge_its_last_pixels_smear_as_before(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((200, 100), (90, 40), pixels=[-20, 80], spacing=0.01))
        edit(host, {"op": "map_fit", "id": "map1", "fit": True})                # off, black there (#973)
        canvas = canvas_picture(host)
        rows, columns = np.clip(np.arange(80, 120), 0, 99), np.clip(np.arange(-20, 70), 0, 199)
        assert np.array_equal(output_picture(host), canvas[rows][:, columns])


# --- the switch

def test_it_is_turned_on_and_off_in_place_and_undone(ctx):  # noqa: F811
    share = rect(10, 20, 100, 50, (600, 120))
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), spacing=0.01, **{"from": share}))
        host.run_frame()
        graph = host.graph
        edit(host, one_to_one(10, 4))
        assert surface(host)["pixels"] == [10, 4]
        assert surface(host)["from"] == rect(10, 4, 192, 108, (600, 120))
        edit(host, one_to_one(None, None))
        assert "pixels" not in surface(host)
        assert surface(host)["from"] == rect(10, 4, 192, 108, (600, 120))       # it stays where it was
        edit(host, {"op": "map_undo", "id": "map1"})
        assert surface(host)["pixels"] == [10, 4]
        edit(host, {"op": "map_undo", "id": "map1"})
        assert "pixels" not in surface(host) and surface(host)["from"] == share
        assert host.graph is graph                                              # nothing was rebuilt


def test_undo_takes_the_pixels_back_at_the_outputs_size_now(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        edit(host, one_to_one(100, 8))
        host.apply_control_message("/lumensynth/map1/width", [301])
        host.run_frame()
        edit(host, {"op": "map_undo", "id": "map1"})
        assert surface(host)["pixels"] == [30, 4]
        assert surface(host)["from"] == rect(30, 4, 301, 108, (600, 120))


BENT = {"a corner moved": ({"to": [[0.1, 0], [1, 0], [1, 1], [0, 1]]}, "corners on the output are moved"),
        "turned": ({"turn": 1}, "turned"),
        "flipped": ({"flip": [True, False]}, "flipped"),
        "a mesh": ({"mesh": {"rows": 2, "cols": 2, "smooth": False}}, "mesh")}


@pytest.mark.parametrize("fields, why", list(BENT.values()), ids=list(BENT))
def test_1_to_1_is_refused_for_a_surface_that_doesnt_fill_its_output_straight(ctx, fields, why):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), spacing=0.01, **fields))
        host.run_frame()
        assert why in host.mapping("map1")["no_one_to_one"]["surface1"]
        before = host.patch()
        with pytest.raises(ManifestError, match=why):
            host.apply_edits([one_to_one(10, 4)])
        assert host.patch() == before


def test_a_straight_surface_over_its_whole_output_can_be_1_to_1(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), soft=[0.1, 0, 0, 0], spacing=0.01))
        assert host.mapping("map1")["no_one_to_one"] == {}


BENDING = {
    "a corner on the output": {"op": "map_points", "which": "to", "points": [[2, 0.9, 0.05]]},
    "a quarter turn": {"op": "map_cycle"},
    "a flip": {"op": "map_surface", "flip": [False, True]},
    "a mesh": {"op": "map_mesh", "rows": 2, "cols": 2}}


@pytest.mark.parametrize("change", list(BENDING.values()), ids=list(BENDING))
def test_bending_the_surface_turns_1_to_1_off_and_leaves_the_viewport(ctx, change):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        edit(host, {"id": "map1", "surface": "surface1", **change})
        assert "pixels" not in surface(host)
        assert surface(host)["from"] == rect(30, 4, 192, 108, (600, 120))
        edit(host, {"op": "map_undo", "id": "map1"})
        assert surface(host)["pixels"] == [30, 4]


def test_the_keystone_turns_1_to_1_off(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        edit(host, {"op": "map_keystone", "id": "map1", "points": [[1, 0.05, 0.02]]})
        assert "pixels" not in surface(host)


def test_a_mesh_on_a_welded_neighbour_is_never_1_to_1(ctx):  # noqa: F811
    with make_host(ctx) as host:
        half = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        edit(host, {"op": "map_add", "id": "map1", "surface": {"to": half}})
        edit(host, {"op": "map_weld", "id": "map1", "points": [["surface2", 1], ["surface1", 1]]})
        edit(host, {"op": "map_points", "id": "map1", "surface": "surface2", "which": "to", "points": [[1, 0.1, 0.1]]})
        assert "pixels" not in surface(host)                    # the welded corner carried surface1's away


# --- moving and resizing by hand

def test_a_move_keeps_1_to_1_on_whole_pixels(ctx):  # noqa: F811
    canvas = (600, 120)
    with make_host(ctx) as host:
        host.load_patch(patch(canvas, (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        moved = rect(130.4, 2.6, 192, 108, canvas)
        edit(host, move_from(*[(n, *p) for n, p in enumerate(moved, 1)]))
        assert surface(host)["pixels"] == [130, 3]
        assert surface(host)["from"] == rect(130, 3, 192, 108, canvas)
        assert_exact(host, 130, 3, 192, 108)
        edit(host, {"op": "map_transform", "id": "map1", "which": "from", "move": [-10, 1],
                    "points": [["surface1", n] for n in (1, 2, 3, 4)]})
        assert surface(host)["pixels"] == [120, 4]
        assert_exact(host, 120, 4, 192, 108)


RESIZES = {
    "one corner": move_from((3, 0.9, 0.9)),
    "all four, larger": move_from(*[(n, *p) for n, p in enumerate(rect(30, 4, 200, 108, (600, 120)), 1)]),
    "scaled": {"op": "map_transform", "id": "map1", "which": "from", "scale": 1.5,
               "points": [["surface1", n] for n in (1, 2, 3, 4)]},
    "turned half round": {"op": "map_transform", "id": "map1", "which": "from", "rotate": 180,
                          "points": [["surface1", n] for n in (1, 2, 3, 4)]}}


@pytest.mark.parametrize("change", list(RESIZES.values()), ids=list(RESIZES))
def test_a_resize_turns_1_to_1_off_and_shows_what_it_was_given(ctx, change):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        edit(host, change)
        assert "pixels" not in surface(host)
        assert surface(host)["from"] != rect(30, 4, 192, 108, (600, 120))


def test_the_blend_helper_turns_1_to_1_off(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), maps={"map1": {"surface": {"pixels": [0, 0]}},
                                                            "map2": {"surface": {"pixels": [192, 0]}}}, spacing=0.01))
        host.run_frame()
        edit(host, {"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, "overlap": 0.2})
        for iid, x0 in (("map1", 0.0), ("map2", 1 - 1 / 1.8)):
            got = surface(host, iid)
            assert "pixels" not in got
            assert got["from"][0] == pytest.approx([x0, 0])


def test_it_works_while_editing_is_locked_on_air(ctx, monkeypatch):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), spacing=0.01))
        monkeypatch.setattr(host, "shown_outputs", lambda: ["map1"])            # its projector showing
        host.run_frame()
        assert host.edit_lock()["locked"]
        graph = host.graph
        edit(host, one_to_one(30, 4, hand=True))
        moved = rect(50, 8, 192, 108, (600, 120))
        edit(host, move_from(*[(n, *p) for n, p in enumerate(moved, 1)], hand=True))
        assert surface(host)["pixels"] == [50, 8] and host.graph is graph
        assert_exact(host, 50, 8, 192, 108)


def test_a_padlocked_surface_refuses_the_panes_switch(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((600, 120), (192, 108), locked=True, spacing=0.01))
        with pytest.raises(ManifestError, match="locked"):
            host.apply_edits([one_to_one(30, 4, hand=True)])
        edit(host, one_to_one(30, 4))                                           # All outputs', and OSC
        assert surface(host)["pixels"] == [30, 4]


# --- what else reads the viewport, and what is kept

def test_the_overlap_picture_and_the_canvas_wizard_see_the_true_viewport(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch((1024, 512), (256, 256), pixels=[512, 0], spacing=0.01))
        host.run_frame()
        host.apply_control_message("/lumensynth/canvas", [2048, 512])
        shown = host.overlap("src1")
        w, h = shown["size"]
        assert (w, h) == (512, 128)
        columns = np.nonzero(shown["count"].any(axis=0))[0]
        assert (columns.min(), columns.max()) == (128, 191)                     # canvas px 512-767 of 2048
        assert next(o for o in host.output_sizes() if o["id"] == "map1")["region"] == [0.25, 0.0, 0.375, 0.5]


def test_a_patch_and_a_mapping_file_keep_it(ctx, tmp_path):  # noqa: F811
    with make_host(ctx, folder=tmp_path) as host:
        host.load_patch(patch((600, 120), (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        kept = host.patch()
        stored = next(i for i in kept["instances"] if i["id"] == "map1")["mapping"]["surfaces"][0]
        assert stored["pixels"] == [30, 4]
        host.load_patch(kept)
        host.run_frame()
        assert_exact(host, 30, 4, 192, 108)
        host.save_mapping("map1", "Wall")
        host.load_patch(patch((900, 200), (64, 64), spacing=0.01))
        host.run_frame()
        host.load_mapping("map1", "Wall")
        host.run_frame()
        assert surface(host)["pixels"] == [30, 4]
        assert_exact(host, 30, 4, 192, 108)


def test_a_surface_from_a_file_keeps_1_to_1_only_where_it_can():
    ok = mapping.normalize({"surfaces": [{"id": "surface1", "pixels": [3.0, -4]}]})
    assert ok["surfaces"][0]["pixels"] == [3, -4]
    bent = mapping.normalize({"surfaces": [{"id": "surface1", "pixels": [3, 4], "turn": 2}]})
    assert "pixels" not in bent["surfaces"][0]
    none = mapping.normalize({"surfaces": [{"id": "surface1", "pixels": None}]})
    assert "pixels" not in none["surfaces"][0]
    for bad in ([1], [1.5, 0], "0,0", [True, 0], [0, float("nan")], [10 ** 9, 0]):
        with pytest.raises(mapping.MappingError, match="pixels"):
            mapping.normalize({"surfaces": [{"id": "surface1", "pixels": bad}]})


def test_an_output_far_larger_than_the_canvas_still_reads(ctx):  # noqa: F811
    with make_host(ctx) as host:                        # its viewport reaches past what a region may
        host.load_patch(patch((64, 64), (1000, 64), pixels=[0, 0], spacing=0.05))
        host.run_frame()
        assert surface(host)["pixels"] == [0, 0]
        assert np.array_equal(output_picture(host)[:, :64], canvas_picture(host))
        host.load_patch(host.patch())
        host.run_frame()


def test_a_copy_given_a_region_of_its_own_takes_that_region(ctx):  # noqa: F811
    canvas = (600, 120)
    with make_host(ctx) as host:
        host.load_patch(patch(canvas, (192, 108), pixels=[30, 4], spacing=0.01))
        host.run_frame()
        here = rect(300, 8, 96, 54, canvas)
        edit(host, {"op": "map_add", "id": "map1", "copy": "surface1", "surface": {"from": here}},
             {"op": "map_add", "id": "map1", "copy": "surface1"})
        host.run_frame()
        given, plain = surface(host, n=1), surface(host, n=2)
        assert given["from"] == here and "pixels" not in given
        assert plain["pixels"] == [30, 4]                   # a plain copy is the same viewport
