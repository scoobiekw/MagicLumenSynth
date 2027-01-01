"""The names (#971): the Mapping module shows as Viewport Out. Only what is shown changes, so its id,
a patch's boxes, their OSC addresses and sender names are as they were; the add menu still finds it
by the old word; and the Outputs' tips say when to use which."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import layout  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from test_lumensynth_add_search import run_js  # noqa: E402

SENDER = "Magic LumenSynth Mapping"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def host(ctx, *instances, wires=()):
    h = Host((64, 36), ctx=ctx)
    h.load_patch({"format": 4, "instances": [dict(i) for i in instances], "wires": list(wires)})
    return h


def names(h):
    return {i["id"]: i["name"] for i in h.patch()["instances"]}


def test_the_shown_names_and_the_kept_ids():
    m = Registry().get("mapping")
    assert (m.id, m.name) == ("mapping", edits.SHOWN[mapping.MODULE])
    assert next(p for p in m.parameters if p.id == "sender").default == SENDER
    assert layout.PANE_NAMES["mapping"] == "Outputs"


def test_an_old_patch_keeps_its_names_addresses_and_sender(ctx):
    old = [{"id": "mapping1", "module": "mapping", "name": "Mapping 1"},
           {"id": "mapping2", "module": "mapping"},                             # unnamed: shows its id, as before
           {"id": "left", "module": "mapping", "name": "Left wall", "params": {"sender": "Left"}}]
    with host(ctx, *old) as h:
        assert names(h) == {"mapping1": "Mapping 1", "mapping2": "mapping2", "left": "Left wall"}
        for iid in ("mapping1", "mapping2", "left"):
            assert h.apply_control_message(f"/lumensynth/{iid}/blackout", [1])
        h.run_frame()
        kept = {i["id"]: i for i in h.patch()["instances"]}
        assert [kept[i]["module"] for i in kept] == ["mapping"] * 3
        assert kept["mapping1"]["params"]["blackout"] is True
        assert h.graph.instances["mapping1"].values.targets["sender"] == SENDER
        assert h.graph.instances["left"].values.targets["sender"] == "Left"


def test_a_new_box_is_named_viewport_out_with_the_id_it_always_had(ctx):
    with host(ctx) as h:
        assert [h.add_instance({"module": "mapping"}) for _ in range(2)] == ["mapping1", "mapping2"]
        assert names(h) == {"mapping1": "Viewport Out 1", "mapping2": "Viewport Out 2"}
        assert h.graph.instances["mapping2"].values.targets["sender"] == SENDER
        assert h.apply_control_message("/lumensynth/mapping2/blackout", [1])


def test_an_id_of_the_users_own_still_names_its_box():
    assert edits.default_name("mapping3", "mapping") == "Viewport Out 3"
    assert edits.default_name("stage_left", "mapping") == "Stage Left"
    assert edits.default_name("video_out1", "video_out") == "Video Out 1"       # other modules as before


@pytest.mark.parametrize("was, becomes", [("Mapping 1", "Viewport Out 2"),      # a default name, old
                                          ("Viewport Out 1", "Viewport Out 2"),     # ... and new
                                          ("Left wall", "Left wall 2")])            # the performer's own
def test_a_copy_of_a_box_is_named_as_a_new_one(was, becomes):
    patch = {"format": 4, "instances": [{"id": "mapping1", "module": "mapping", "name": was}], "wires": []}
    batch, ids = looks.paste_edits(patch, looks.cut(patch, ["mapping1"]))
    after = edits.apply(patch, batch)
    assert ids == ["mapping2"]
    assert {i["id"]: i["name"] for i in after["instances"]} == {"mapping1": was, "mapping2": becomes}


def test_the_undo_label_says_viewport_out():
    before = {"instances": [], "wires": []}
    add = [{"op": "add_instance", "instance": {"module": "mapping", "id": "mapping1"}}]
    assert graph_history.label(before, add) == "Add Viewport Out 1"
    assert graph_history.label(before, add, edits.apply(before, add)) == "Add Viewport Out 1"
    assert graph_history.label(before, [{"op": "add_instance", "instance": {"module": "mapping"}}]) == "Add Viewport Out"


def menu(ctx):
    with host(ctx) as h:
        shown = node_graph.describe(h)
    return [g for g in shown["menu"] if g["label"] != "Shaders"]


@pytest.mark.parametrize("typed", ["viewport", "mapping", "projector", "LED", "wall"])
def test_the_add_menu_finds_viewport_out_by(ctx, typed):
    items = [{"label": g["label"], "items": [{"label": i["label"], "search": i.get("search")}
                                             for i in g["items"] if "module" in i]} for g in menu(ctx)]
    found = run_js(f"""
      menubar.popup({json.dumps(items)}.map(g => ({{...g, items: g.items.map(i => ({{...i, fn: () => 0}}))}})),
                    10, 10, {{search: true}});
      type({json.dumps(typed)});
      return shown();
    """)
    assert "Viewport Out" in found, found


def test_the_outputs_tips_say_when_to_use_which(ctx):
    titles = {i["module"]: i["title"] for g in menu(ctx) for i in g["items"] if "module" in i}
    for module in ("fullscreen_out", "video_out", "ndi_out", "omt_out"):
        tip, plain = titles[module].split("\n")
        assert tip.startswith("All of the canvas") and "Viewport Out" in tip, tip
        assert module in plain                                  # the name and id are still there
    tip = titles["mapping"].split("\n")[0]
    assert tip.startswith("Part of the canvas") and "Full Screen" in tip, tip
    assert "\n" not in titles["geometry"]                       # a module without a tip: as before


def test_the_combines_trigger_keeps_its_address(ctx):
    fit = next(p for p in Registry().get("combine").parameters if p.id == "fit_mappings")
    assert fit.name == "Fit Viewport Outs"
    with host(ctx, {"id": "combine1", "module": "combine"}) as h:
        assert h.apply_control_message("/lumensynth/combine1/fit_mappings", [1])
