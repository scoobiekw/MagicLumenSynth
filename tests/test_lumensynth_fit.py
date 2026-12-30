"""The Viewport Out's Fit to a surface switch (#973, spec #969), the mapping's `fit`: off, the
first surface is drawn straight over the whole output, with none of what fits a picture to a
surface (corners, mesh, flips, turn, soft edges, masks, keystone, blend map, black level), and black
past the picture's edge; what was set stays. A new Viewport Out starts with it off; a patch from
before it opens with it off only where that draws the same.

Through the headless Host seam: a straight output is compared with what a plain surface draws, and
with the canvas. The GL tests skip without an OpenGL 3.3 context."""
import base64
import copy
import glob
import io
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from lumensynth import mapping  # noqa: E402
from lumensynth.host import ManifestError  # noqa: E402
from test_lumensynth_mapping import ctx  # noqa: E402, F401
from test_lumensynth_mapping import make_host  # noqa: E402
from test_lumensynth_scan_pane import CAMERA  # noqa: E402
from test_lumensynth_scan_pane import PROJECTOR  # noqa: E402
from test_lumensynth_scan_pane import _target  # noqa: E402
from test_lumensynth_scan_pane import keep  # noqa: E402
from test_lumensynth_scan_pane import world  # noqa: E402, F401
from test_lumensynth_viewport import FULL  # noqa: E402
from test_lumensynth_viewport import canvas_picture  # noqa: E402
from test_lumensynth_viewport import edit  # noqa: E402
from test_lumensynth_viewport import output_picture  # noqa: E402
from test_lumensynth_viewport import rect  # noqa: E402
from test_lumensynth_viewport import surface  # noqa: E402

CANVAS, SIZE = (600, 120), (192, 108)
VIEW = rect(60, 12, 384, 96, CANVAS)
BENT = [[0.1, 0.05], [0.95, 0.0], [1.0, 0.9], [0.0, 1.0]]
MESH = {"rows": 2, "cols": 2, "smooth": True,
        "points": [[0, 0], [0.5, 0], [1, 0], [0, 0.5], [0.7, 0.4], [1, 0.5], [0, 1], [0.5, 1], [1, 1]]}


def plain(**more):
    return {"id": "surface1", "from": VIEW, "to": FULL, **more}


def field(*surfaces, **more):
    return {"surfaces": [*surfaces] if surfaces else [plain()], **more}


def patch(mapping_field, maps=("map1",), **params):
    """Fine stripes into each of `maps`, its mapping `mapping_field` (None: it has none)."""
    instances = [{"id": "src1", "module": "pattern", "params": {"spacing": 0.02, "angle": 17}}]
    wires = []
    for mid in maps:
        inst = {"id": mid, "module": "mapping",
                "params": {"sender": mid, "width": SIZE[0], "height": SIZE[1], **params}}
        if mapping_field is not None:
            inst["mapping"] = copy.deepcopy(mapping_field)
        instances.append(inst)
        wires.append({"from": ["src1", "picture"], "to": [mid, "picture1"]})
    return {"format": 3, "canvas": list(CANVAS), "instances": instances, "wires": wires}


def frame(host, iid="map1"):
    return output_picture(host, iid).copy()


def drawn(ctx, the_patch, iid="map1"):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(the_patch)
        host.run_frame()
        return frame(host, iid)


def stored(host, iid="map1"):
    """The mapping as a save keeps it."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["mapping"]


def fit(host, iid="map1"):
    return host.mapping(iid)["mapping"]["fit"]


def switch(on, iid="map1", **more):
    return {"op": "map_fit", "id": iid, "fit": on, **more}


def ramp_map():
    """A blend map: dim at the left, full at the right."""
    png = io.BytesIO()
    Image.fromarray(np.tile(np.linspace(0, 65535, 16), (9, 1)).astype(np.uint16)).save(png, "PNG")
    return {"size": [16, 9], "png": base64.b64encode(png.getvalue()).decode("ascii")}


# name -> (mapping field, parameters): what a patch from before the switch may hold, each drawn
# other than straight
FITTED = {
    "moved corner": (field(plain(to=BENT)), {}),
    "mesh": (field(plain(mesh=MESH)), {}),
    "flip": (field(plain(flip=[True, False])), {}),
    "turn": (field(plain(turn=2)), {}),
    "soft edge": (field(plain(soft=[0.25, 0, 0, 0])), {}),
    "several surfaces": (field(plain(), {"id": "surface2", "from": FULL, "to": rect(1, 1, 2, 2, (4, 4))}), {}),
    "mask": (field(masks=[{"id": "mask1"}]), {}),
    "keystone": (field(plain(to=BENT), keystone=BENT), {}),
    "blend map": (field(blend_map=ramp_map()), {}),
    "black level": (field(), {"black_level": 0.1}),
    "blend check": (field(), {"blend_check": "white"}),
    "outlines on": (field(), {"edit": True}),
}


@pytest.mark.parametrize("name", list(FITTED))
def test_off_it_is_drawn_straight_whatever_is_stored(ctx, name):  # noqa: F811
    what, params = FITTED[name]
    straight = drawn(ctx, patch({**field(), "fit": False}))
    assert np.array_equal(drawn(ctx, patch({**what, "fit": False}, **params)), straight)
    assert not np.array_equal(drawn(ctx, patch({**what, "fit": True}, **params)), straight)   # it would show


@pytest.mark.parametrize("name", list(FITTED))
def test_a_patch_from_before_the_switch_that_needs_it_opens_with_it_on(ctx, name):  # noqa: F811
    what, params = FITTED[name]
    with make_host(ctx) as host:
        host.load_patch(patch(what, **params))
        host.run_frame()
        assert fit(host) is True and stored(host)["fit"] is True
        assert np.array_equal(frame(host), drawn(ctx, patch({**what, "fit": True}, **params)))


@pytest.mark.parametrize("params", [{"mods": {"black_level": {"type": "lfo"}}}, {}])
def test_a_black_level_an_lfo_drives_keeps_it_on(params):
    raw = {"mapping": field(), **params}
    assert mapping.of(raw)["fit"] is bool(params)


@pytest.mark.parametrize("what", [field(), field(plain(flip=[False, False], turn=0, soft=[0, 0, 0, 0])),
                                  None, field(plain(**{"from": FULL}))], ids=["offset", "all said", "no mapping", "whole"])
def test_a_plain_patch_from_before_it_opens_with_it_off_and_draws_the_same(ctx, what):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch(what))
        host.run_frame()
        assert fit(host) is False and stored(host)["fit"] is False
        fitted = {**(what or mapping.default()), "fit": True}
        assert np.array_equal(frame(host), drawn(ctx, patch(fitted)))


def test_loading_keeps_what_was_made_and_a_save_keeps_the_answer(ctx):  # noqa: F811
    what = field(plain(to=BENT, mesh=MESH, soft=[0.2, 0, 0, 0]), masks=[{"id": "mask1"}])
    with make_host(ctx) as host:
        host.load_patch(patch(what))
        host.run_frame()
        kept = stored(host)
        assert kept == mapping.normalize(what)
        assert kept["surfaces"][0]["to"] == BENT and kept["surfaces"][0]["mesh"]["points"] == MESH["points"]
        saved = host.patch()
        host.load_patch(saved)
        host.run_frame()
        assert stored(host) == kept


def test_off_and_on_again_gives_back_the_same_frame(ctx):  # noqa: F811
    what = field(plain(to=BENT, mesh=MESH, soft=[0.2, 0, 0, 0], flip=[True, False]),
                 {"id": "surface2", "from": FULL, "to": rect(1, 1, 2, 2, (4, 4))}, masks=[{"id": "mask1"}])
    with make_host(ctx) as host:
        host.load_patch(patch(what, black_level=0.1))
        host.run_frame()
        before, kept = frame(host), stored(host)
        graph = host.graph
        edit(host, switch(False))
        assert np.array_equal(frame(host), drawn(ctx, patch({**field(), "fit": False})))
        assert stored(host) == {**kept, "fit": False}                  # nothing cleared
        edit(host, switch(True))
        assert np.array_equal(frame(host), before) and stored(host) == kept
        assert host.graph is graph                                      # nothing compiled


def test_a_new_viewport_out_starts_with_it_off(ctx):  # noqa: F811
    assert mapping.default()["fit"] is False
    with make_host(ctx) as host:
        host.load_patch(patch({**field(), "fit": True}))
        host.run_frame()
        edit(host, {"op": "add_instance", "instance": {"module": "mapping", "id": "mapping1"}})
        assert fit(host, "mapping1") is False and stored(host, "mapping1")["fit"] is False
        # what was tried on it while it did nothing doesn't turn it on after a save
        host.apply_control_message("/lumensynth/mapping1/black_level", [0.2])
        host.run_frame()
        saved = host.patch()
        host.load_patch(saved)
        host.run_frame()
        assert fit(host, "mapping1") is False


def test_past_the_pictures_edge_it_is_black_off_and_smeared_on(ctx):  # noqa: F811
    over = rect(408, 12, 384, 96, CANVAS)                               # its right half past the edge
    with make_host(ctx) as host:
        host.load_patch(patch(field(plain(**{"from": over}))))
        host.run_frame()
        assert fit(host) is True                                        # an old one: smeared, as it was
        smeared = frame(host)
        assert smeared[:, 100:, :3].max() > 0.5
        edit(host, switch(False))
        off = frame(host)
        assert not off[:, 96:].any()
        assert np.array_equal(off[:, :96], smeared[:, :96]) and off[:, :96, :3].max() > 0.5


def test_a_1_to_1_viewport_past_the_edge_is_black_there(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(plain(pixels=[504, 6])), "fit": False}))
        host.run_frame()
        out = frame(host)
        assert np.array_equal(out[:, :96], canvas_picture(host)[6:114, 504:600])
        assert not out[:, 96:].any()


def test_1_to_1_is_allowed_off_over_a_stored_warp(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch(field(plain(to=BENT, turn=1))))
        host.run_frame()
        assert "surface1" in host.mapping("map1")["no_one_to_one"]
        with pytest.raises(ManifestError, match="1:1"):
            host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "pixels": [30, 4]}])
        edit(host, switch(False))
        assert host.mapping("map1")["no_one_to_one"] == {}
        edit(host, {"op": "map_surface", "id": "map1", "surface": "surface1", "pixels": [30, 4]})
        assert surface(host)["pixels"] == [30, 4] and surface(host)["to"] == BENT
        assert np.array_equal(frame(host), canvas_picture(host)[4:112, 30:222])
        saved = host.patch()
        host.load_patch(saved)
        host.run_frame()
        assert surface(host)["pixels"] == [30, 4] and fit(host) is False
        assert np.array_equal(frame(host), canvas_picture(host)[4:112, 30:222])


def test_turning_it_on_over_a_warp_turns_1_to_1_off_and_leaves_the_viewport(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(plain(to=BENT, pixels=[30, 4])), "fit": False}))
        host.run_frame()
        region = surface(host)["from"]
        edit(host, switch(True))
        assert "pixels" not in surface(host) and surface(host)["from"] == region == rect(30, 4, 192, 108, CANVAS)
        assert "corners" in host.mapping("map1")["no_one_to_one"]["surface1"]
        edit(host, {"op": "map_undo", "id": "map1"})
        assert fit(host) is False and surface(host)["pixels"] == [30, 4]


def test_turning_it_on_over_a_straight_surface_keeps_1_to_1(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(plain(pixels=[30, 4])), "fit": False}))
        host.run_frame()
        edit(host, switch(True))
        assert surface(host)["pixels"] == [30, 4] and fit(host) is True
        assert np.array_equal(frame(host), canvas_picture(host)[4:112, 30:222])


def test_it_goes_through_on_air_is_undone_and_follows_the_lock(ctx, monkeypatch):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch(field(plain(to=BENT))))
        monkeypatch.setattr(host, "shown_outputs", lambda: ["map1"])
        host.run_frame()
        assert host.edit_lock()["locked"]
        edit(host, switch(False, hand=True))
        assert fit(host) is False
        edit(host, {"op": "map_undo", "id": "map1"})
        assert fit(host) is True
        edit(host, {"op": "map_redo", "id": "map1"})
        assert fit(host) is False
        edit(host, {"op": "lock", "id": "map1", "locked": True})
        with pytest.raises(ManifestError, match="locked"):
            host.apply_edits([switch(True, hand=True)])
        edit(host, switch(True))                                        # as a corner: OSC and scripts
        assert fit(host) is True
        for bad in ("yes", 1, None):
            with pytest.raises(ManifestError, match="Fit to a surface"):
                host.apply_edits([switch(bad)])


def corner(x=0.1, y=0.1, **more):
    return {"op": "map_points", "id": "map1", "surface": "surface1", "which": "to", "points": [[1, x, y]], **more}


def surface_edit(**more):
    return {"op": "map_surface", "id": "map1", "surface": "surface1", **more}


FITTING = {
    "a corner": corner(),
    "a nudge": {"op": "map_transform", "id": "map1", "points": [["surface1", 1]], "move": [3, 3]},
    "a mesh": {"op": "map_mesh", "id": "map1", "surface": "surface1", "bend": [0, 0, 0.1, 0.1]},
    "a soft edge": surface_edit(soft=[0.2, 0, 0, 0]),
    "a flip": surface_edit(flip=[True, False]),
    "a turn": {"op": "map_cycle", "id": "map1", "surface": "surface1"},
    "a mask": {"op": "map_add", "id": "map1", "mask": {}},
    "a surface": {"op": "map_add", "id": "map1", "surface": {"to": rect(1, 1, 2, 2, (4, 4))}},
    "the keystone": {"op": "map_keystone", "id": "map1", "points": [[1, 0.05, 0.05]]},
}


@pytest.mark.parametrize("name", list(FITTING))
def test_an_edit_that_fits_the_picture_turns_it_on(ctx, name):  # noqa: F811
    """What is set is never left unseen: a corner from OSC, the camera or a script shows."""
    with make_host(ctx) as host:
        host.load_patch(patch({**field(), "fit": False}))
        host.run_frame()
        straight = frame(host)
        edit(host, FITTING[name])
        assert fit(host) is True and not np.array_equal(frame(host), straight)
        edit(host, {"op": "map_undo", "id": "map1"})
        assert fit(host) is False and np.array_equal(frame(host), straight)


def test_an_osc_corner_turns_it_on(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch(field()))
        host.run_frame()
        assert fit(host) is False
        host.apply_control_message("/lumensynth/map1/surface/surface1/corner/1", [0.1, 0.1])
        host.run_frame()
        assert fit(host) is True and surface(host)["to"][0] == [0.1, 0.1]


@pytest.mark.parametrize("change", [
    corner(0.0, 0.0),                                                   # where it is already
    {"op": "map_points", "id": "map1", "surface": "surface1", "which": "from", "points": [[1, 0.2, 0.2]]},
    surface_edit(name="Left wall"), surface_edit(input=2), surface_edit(pixels=[30, 4]), surface_edit(locked=True),
    {"op": "map_screen", "id": "map1", "screen": None}], ids=["nothing", "viewport", "name", "input", "1:1", "padlock",
                                                              "screen"])
def test_an_edit_that_only_places_it_leaves_it_off(ctx, change):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(), "fit": False}))
        host.run_frame()
        edit(host, change)
        assert fit(host) is False


def test_the_blend_helper_turns_it_on(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(plain(**{"from": FULL})), "fit": False}, maps=("map1", "map2")))
        host.run_frame()
        edit(host, {"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, "overlap": 0.2})
        assert fit(host, "map1") is True and fit(host, "map2") is True
        assert surface(host, "map2")["soft"][0] > 0


@pytest.mark.parametrize("what", ["apply_scan", "apply_across"])
def test_camera_mapping_turns_it_on(ctx, world, tmp_path, what):  # noqa: F811
    w, corr = world
    keep(str(tmp_path), corr, np.full(CAMERA[::-1], 0.6, np.float32))
    with make_host(ctx, folder=tmp_path) as host:
        host.load_patch({"format": 1, "wires": [], "instances": [
            {"id": "map1", "module": "mapping", "params": {"width": PROJECTOR[0], "height": PROJECTOR[1]}}]})
        host.run_frame()
        assert fit(host) is False
        quad = [[(x + 0.5) / CAMERA[0], (y + 0.5) / CAMERA[1]] for x, y in _target(w)]
        if what == "apply_scan":
            host.apply_scan("map1", "surface1", quad, 4, 4)
        else:
            host.apply_across(["map1"], quad, "Wall", 4, 4)
        assert fit(host) is True


def test_off_the_test_card_is_drawn_straight(ctx):  # noqa: F811
    straight = drawn(ctx, patch({**field(), "fit": False}, test_card=True))
    bent = field(plain(to=BENT, soft=[0.3, 0, 0, 0]), masks=[{"id": "mask1"}])
    assert np.array_equal(drawn(ctx, patch({**bent, "fit": False}, test_card=True, black_level=0.1)), straight)
    assert not np.array_equal(drawn(ctx, patch({**bent, "fit": True}, test_card=True)), straight)


def test_off_the_canvas_view_and_the_wizard_count_the_first_surface_alone(ctx):  # noqa: F811
    what = field(plain(**{"from": rect(0, 0, 150, 120, CANVAS)}),
                 {"id": "surface2", "from": rect(450, 0, 150, 120, CANVAS), "to": FULL})

    def seen(host):
        shown = host.overlap("src1")
        columns = np.nonzero(shown["count"].any(axis=0))[0]
        return columns.max() / shown["size"][0], next(o for o in host.output_sizes() if o["id"] == "map1")["region"][2]

    with make_host(ctx) as host:
        host.load_patch(patch(what))
        host.run_frame()
        assert seen(host)[0] > 0.9 and seen(host)[1] == 1.0
        edit(host, switch(False))
        assert seen(host)[0] < 0.26 and seen(host)[1] == 0.25


def test_it_says_whether_turning_it_on_would_show_anything(ctx):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**field(), "fit": False}))
        assert host.mapping("map1")["fit_changes"] is False
        host.load_patch(patch({**field(plain(turn=1)), "fit": False}))
        assert host.mapping("map1")["fit_changes"] is True


@pytest.mark.parametrize("what, kept", [
    (field(), False),
    (field(plain(**{"from": [[-0.5, 0], [0.5, 0], [0.5, 1], [-0.5, 1]]})), False),     # past the edge: nothing made
    (field(plain(to=BENT)), True),
    (field(plain(soft=[0.1, 0, 0, 0])), True),
    (field(plain(), plain(id="surface2")), True),
    ({**field(), "masks": [mapping.mask("mask1")]}, True),
])
def test_it_says_whether_something_made_is_not_drawn(ctx, what, kept):  # noqa: F811
    with make_host(ctx) as host:
        host.load_patch(patch({**what, "fit": False}))
        assert host.mapping("map1")["kept"] is kept


def test_a_mapping_file_carries_it_and_an_old_file_is_read_as_an_old_patch(ctx, tmp_path):  # noqa: F811
    with make_host(ctx, folder=tmp_path) as host:
        host.load_patch(patch({**field(plain(to=BENT)), "fit": False}))
        host.run_frame()
        host.save_mapping("map1", "Wall")
        host.load_patch(patch({**field(), "fit": True}))
        host.run_frame()
        host.load_mapping("map1", "Wall")
        host.run_frame()
        assert fit(host) is False and surface(host)["to"] == BENT

        path = glob.glob(os.path.join(str(tmp_path), mapping.MAPPINGS, "*" + mapping.EXT))[0]
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        del doc["mapping"]["fit"]                                       # as a version before wrote it
        for surfaces, level, want in ((plain(to=BENT), 0, True), (plain(), 0, False), (plain(), 0.1, True)):
            old = {**doc, "mapping": {**doc["mapping"], "surfaces": [surfaces]},
                   "blend": {**doc["blend"], "black_level": level}}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(old, f)
            assert mapping.Mappings(str(tmp_path)).read("Wall")["mapping"]["fit"] is want


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(ROOT, "patches", "*.json"))), ids=os.path.basename)
def test_every_bundled_viewport_out_draws_as_it_did(ctx, path):  # noqa: F811
    """With the switch on, a patch draws as before it: so each bundled one that isn't plain opens
    with it on, and a plain one draws the same either way."""
    with open(path, encoding="utf-8") as f:
        the_patch = json.load(f)
    outputs = [i["id"] for i in the_patch["instances"] if i.get("module") == "mapping"]
    if not outputs:
        pytest.skip("no Viewport Out")
    forced = copy.deepcopy(the_patch)
    for inst in forced["instances"]:
        if inst.get("module") == "mapping":
            inst["mapping"] = {**(inst.get("mapping") or mapping.default()), "fit": True}

    def sent(loaded):
        with make_host(ctx, size=(600, 120)) as host:
            host.load_patch(loaded)
            host.run_frame()
            host.run_frame()
            return [(fit(host, o), host.sent_frame(o).copy()) for o in outputs]

    for (opened, got), (_, want) in zip(sent(the_patch), sent(forced)):
        assert np.array_equal(got, want), f"fit {opened}"
