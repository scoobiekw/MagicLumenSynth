"""The Canvas view's picture picker (#467, #290's stage 1, docs/adr/0011): a picker at the top
lists, by name, every instance wired into any Mapping's picture<n> inputs; it starts on the one
the most surfaces take and is hidden when there is only one. Surfaces taking another picture
aren't drawn, and their Mapping's row says, greyed, which picture they take. The pick is the
page's view state (not saved): when the picked instance is no longer wired into any Mapping the
view goes back to the default. The overlap shading is the picked picture's.

The page's canvas code runs under Node (skipped where there is none) on the state a running app
gives for the bundled two-projector patch, with the right Mapping rewired to Source A and the left
given a second surface, so the two pictures are taken by two surfaces and one."""
import copy
import io
import os
import sys

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_canvas_list import run_js  # noqa: E402
from test_lumensynth_canvas_view import PATCH  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("canvas_picture"), None, "--patch", PATCH)
    yield a
    a.close()


@pytest.fixture(scope="module")
def two(app):
    """The state with two pictures: Fringes in the left Mapping's two surfaces, Source A in the right's one."""
    single = app.json("/api/state")
    left = instance(single, "left")["mapping"]["mapping"]
    wider = dict(left, surfaces=left["surfaces"] + [dict(left["surfaces"][0], id="surface2", name="Second")])
    assert app.post("/api/edit", {"edits": [
        {"op": "map", "id": "left", "mapping": wider},
        {"op": "remove_wire", "from": ["fringes", "picture"], "to": ["right", "picture1"]},
        {"op": "add_wire", "from": ["source_a", "picture"], "to": ["right", "picture1"]}]})["ok"]
    return single, app.json("/api/state")


def scene(app, state, pick="null", body=""):
    return run_js(app, body + f"""
      const scene = canvasScene(STATE, mappingList.follow(STATE), mappingList.drawn(STATE), {pick});
      return {{picture: scene.picture, pictures: scene.pictures, picker: canvasPicker(scene), takes: scene.takes,
               mappings: [...new Set(scene.regions.map(r => r.mapping))].sort(), url: canvasOverlapUrl(scene)}};""", state)


def test_the_picker_lists_both_pictures_by_name_and_starts_on_the_one_most_surfaces_take(app, two):
    _, state = two
    got = scene(app, state)
    assert [(p["id"], p["name"], p["surfaces"]) for p in got["pictures"]] == [("source_a", "Source A", 1),
                                                                             ("fringes", "Fringes", 2)]   # patch order
    assert got["picture"] == "fringes" and got["mappings"] == ["left"]
    assert got["picker"] == {"hidden": False, "options": [
        {"value": "source_a", "label": "Source A", "selected": False, "disabled": False},
        {"value": "fringes", "label": "Fringes", "selected": True, "disabled": False}]}
    assert got["takes"] == {"right": "takes Source A"}            # its row, greyed


def test_switching_draws_the_other_pictures_regions_and_shades_it(app, two):
    _, state = two
    got = scene(app, state, "'source_a'")
    assert got["picture"] == "source_a" and got["mappings"] == ["right"]
    assert [o["value"] for o in got["picker"]["options"] if o["selected"]] == ["source_a"]
    assert got["takes"] == {"left": "takes Fringes"}
    assert got["url"].startswith("/api/canvas/overlap.png?picture=source_a&")
    body, _ = app.get(got["url"])
    count = np.asarray(Image.open(io.BytesIO(body))) // 64
    assert count.max() == 1 and count[:, 0].max() == 0            # the right Mapping's region alone
    assert scene(app, state)["url"] != got["url"]


def test_a_pick_no_longer_wired_goes_back_to_the_default(app, two):
    _, state = two
    for gone in ("'source_b'", "'nothing'", "'left'"):           # wired elsewhere, not there, a Mapping
        got = scene(app, state, gone)
        assert got["picture"] == "fringes" and got["mappings"] == ["left"]


def test_with_one_picture_the_picker_is_hidden_and_no_row_says_takes(app, two):
    single, _ = two
    got = scene(app, single)
    assert [p["id"] for p in got["pictures"]] == ["fringes"]
    assert got["picker"]["hidden"] and got["takes"] == {}
    assert got["mappings"] == ["left", "right"]


def test_a_mapping_taking_both_says_it_also_takes_the_other(app, two):
    state = copy.deepcopy(two[1])
    right = instance(state, "right")["mapping"]["mapping"]
    right["surfaces"].append(dict(right["surfaces"][0], id="surface2", input=2))
    state["graph"]["wires"].append({"from": ["fringes", "picture"], "to": ["right", "picture2"]})
    got = scene(app, state)
    assert got["picture"] == "fringes" and got["mappings"] == ["left", "right"]
    assert got["takes"] == {"right": "also takes Source A"}



def test_a_picture_only_hidden_surfaces_take_isnt_listed(app, two):
    state = copy.deepcopy(two[1])
    for p in instance(state, "left")["params"]:
        if p["id"] in ("surface1_visible", "surface2_visible"):
            p["value"] = False
    got = scene(app, state, "'fringes'")
    assert [p["id"] for p in got["pictures"]] == ["source_a"] and got["picker"]["hidden"]
    assert got["picture"] == "source_a" and got["mappings"] == ["right"]


def test_with_no_picture_shown_the_picker_offers_every_wired_one(app, two):
    state = copy.deepcopy(two[1])
    left = instance(state, "left")["mapping"]["mapping"]
    left["surfaces"].append(dict(left["surfaces"][0], id="surface3", input=2))       # picture2: nothing wired
    got = scene(app, state, body="mappingList.solo('left'); STATE.graph.wires = STATE.graph.wires.filter(w => w.to[0] !== 'left');")
    assert got["picture"] is None                                 # the solo Mapping takes nothing
    assert not got["picker"]["hidden"]
    assert [(o["value"], o["selected"]) for o in got["picker"]["options"]] == [("", True), ("source_a", False)]
    assert got["picker"]["options"][0]["disabled"]
