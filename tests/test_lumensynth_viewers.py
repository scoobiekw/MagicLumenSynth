"""Viewers (MagicLumenSynth, #75): a module that shows a picture in a pane and sends it nowhere.

Through the headless Host: what a Viewer shows (its wire, or Selected, the last Preview chosen:
the last Router Preview change or the last instance clicked; called "last preview" before #405), and that a shown Viewer is a reader for what
runs (Host.watch takes Viewers' ids) while an unshown one keeps nothing running.

The rig: router1 with flat1 and flat2 on inputs 1 and 2 (Program 1, Preview 2) into Video Out,
router2 with flat5 and flat6, and flat3, idle, wired to viewer1, which follows its wire;
viewer2 follows Selected. Time is the Host's own (set_time); the master clock runs at
tap tempo's default 120 BPM, so beat b falls at b / 2 seconds."""
import glob
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402
from lumensynth.viewers import FOLLOWS_LABELS  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Sender:
    def send(self, texture):
        pass

    def release(self):
        pass


def make_host(ctx):
    return Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=lambda system, name: Sender())


def flat(n):
    return {"id": f"flat{n}", "module": "flat", "params": {"level": n / 8}}


RIG = {"format": 2,
       "instances": [{"id": "router1", "module": "router", "params": {"quantize": "next_beat"}},
                     {"id": "router2", "module": "router", "params": {"quantize": "immediate"}},
                     {"id": "out1", "module": "video_out"},
                     flat(1), flat(2), flat(3), flat(5), flat(6),
                     {"id": "viewer1", "module": "viewer", "params": {"follows": "its_wire", "refresh_cap": 15}},
                     {"id": "viewer2", "module": "viewer", "params": {"follows": "selected"}}],
       "wires": [{"from": ["router1", "program"], "to": ["out1", "picture"]},
                 {"from": ["flat1", "picture"], "to": ["router1", "input1"]},
                 {"from": ["flat2", "picture"], "to": ["router1", "input2"]},
                 {"from": ["flat5", "picture"], "to": ["router2", "input1"]},
                 {"from": ["flat6", "picture"], "to": ["router2", "input2"]},
                 {"from": ["flat3", "picture"], "to": ["viewer1", "picture"]}]}


def frame(host, t):
    host.set_time(t)
    host.run_frame()
    return set(host.status()["ran"])


def shows(host, viewer):
    return host.viewers()[viewer]["shows"]


def test_the_viewer_module_has_one_picture_input_no_outputs_and_follows_and_refresh_cap():
    m = Registry([MODULES_DIR]).get("viewer")
    assert [(p.id, p.kind) for p in m.inputs] == [("picture", "picture")]
    assert m.outputs == ()
    assert m.parameter("follows").choices == ("its_wire", "selected", "output")
    assert m.parameter("follows").default == "its_wire"
    assert m.parameter("output").type == "text" and m.parameter("output").default == "none"
    cap = m.parameter("refresh_cap")
    assert cap.unit == "fps" and cap.range == (1.0, 60.0) and cap.whole


def test_a_viewer_cant_feed_anything(ctx):
    patch = {**RIG, "wires": RIG["wires"] + [{"from": ["viewer1", "picture"], "to": ["out1", "picture"]}]}
    with make_host(ctx) as host:
        with pytest.raises(ManifestError):
            host.load_patch(patch)


def test_a_viewer_following_its_wire_shows_what_is_wired_to_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 0.1)
        assert shows(host, "viewer1") == ("flat3", "picture")
        assert host.viewers()["viewer1"]["refresh_cap"] == 15
        assert host.viewers()["viewer2"]["follows"] == "selected"


# --- "last preview" became Selected (MagicLumenSynth#405): the old name still loads and answers

def test_the_old_last_preview_choice_maps_to_selected():
    p = Registry([MODULES_DIR]).get("viewer").parameter("follows")
    assert p.renamed_choices == (("last_preview", "selected"),)
    values = Values(Registry([MODULES_DIR]).get("viewer"), {"follows": "last_preview"})
    assert values.targets["follows"] == "selected"
    assert values.coerce(p, ["Last_Preview"]) == "selected"         # control names ignore case
    assert values.coerce(p, [1]) == "selected"                      # its index is the same
    assert values.coerce(p, ["previewed"]) is None


@pytest.mark.parametrize("renamed", [{"last_preview": "nowhere"}, {"selected": "its_wire"},
                                     {"Output": "selected"}, ["last_preview"], [], None])
def test_renamed_choices_maps_an_old_name_it_hasnt_to_a_choice_it_has(tmp_path, renamed):
    with open(os.path.join(MODULES_DIR, "viewer", "manifest.json"), encoding="utf-8") as f:
        raw = json.load(f)
    raw["parameters"][0]["renamed_choices"] = renamed
    (tmp_path / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ManifestError, match="renamed_choices"):
        load_manifest(str(tmp_path))


def test_an_old_patch_opens_with_its_viewer_following_selected(ctx, tmp_path):
    old = {**RIG, "instances": [i if i["id"] != "viewer2" else
                                {"id": "viewer2", "module": "viewer", "params": {"follows": "last_preview"}}
                                for i in RIG["instances"]]}
    with make_host(ctx) as host:
        host.load_patch(old)
        frame(host, 0.1)
        assert host.viewers()["viewer2"]["follows"] == "selected"
        assert shows(host, "viewer2") == ("flat2", "picture")           # router1's Preview, as before
        host.choose_preview("flat3")
        assert shows(host, "viewer2") == ("flat3", "picture")           # and the box clicked
        saved = next(i for i in host.patch()["instances"] if i["id"] == "viewer2")
        assert saved["params"]["follows"] == "selected"                 # saved under its name now


def test_no_performer_facing_text_says_last_preview():
    said = re.compile(r"last[ _]preview", re.I)
    assert not [v for v in FOLLOWS_LABELS.values() if said.search(v)]
    assert not [i["name"] for i in rig.starter()["instances"] if said.search(i.get("name", ""))]
    for path in glob.glob(os.path.join(MODULES_DIR, "*", "manifest.json")):     # choices, names, tips
        with open(path, encoding="utf-8") as f:
            for p in json.load(f).get("parameters", []):
                assert not said.search(json.dumps({k: v for k, v in p.items() if k != "renamed_choices"})), path
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        page = f.read()
    quoted = re.findall(r"\"[^\"\n]*\"|'[^'\n]*'|`[^`]*`", page)            # what the page can put on screen
    assert not [q for q in quoted if said.search(q) and "/api/last_preview" not in q]


def test_osc_still_takes_the_old_name(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        assert host.apply_control_message("/lumensynth/viewer1/follows", ["last_preview"])
        frame(host, 0.1)
        assert host.viewers()["viewer1"]["follows"] == "selected"


def test_a_shown_viewer_is_a_reader_and_an_unshown_one_keeps_nothing_running(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        assert "flat3" not in frame(host, 0.1)                  # nothing shows viewer1
        host.watch(["viewer1"])                                 # its pane is shown
        assert {"viewer1", "flat3"} <= frame(host, 0.2)
        host.watch([])
        assert not {"viewer1", "flat3"} & frame(host, 0.3)


def test_last_preview_starts_on_the_first_routers_preview_bus(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 0.1)
        assert shows(host, "viewer2") == ("flat2", "picture")


def test_last_preview_follows_a_router_preview_change_and_a_take(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 0.1)
        assert host.apply_control_message("/lumensynth/router2/preview", [1])
        frame(host, 0.2)
        assert shows(host, "viewer2") == ("flat5", "picture")      # router2's Preview, chosen last
        assert host.apply_control_message("/lumensynth/router1/take", [])     # lands on beat 1
        frame(host, 0.3)
        assert shows(host, "viewer2") == ("flat5", "picture")
        frame(host, 0.5)
        assert shows(host, "viewer2") == ("flat1", "picture")      # router1's Preview is now input 1


def test_last_preview_follows_a_clicked_instance_until_the_next_preview_change(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 0.1)
        host.choose_preview("flat3")
        frame(host, 0.2)
        assert shows(host, "viewer2") == ("flat3", "picture")
        host.choose_preview("router2")                             # a Router clicked: its main output
        assert shows(host, "viewer2") == ("router2", "program")
        host.apply_control_message("/lumensynth/router1/preview", [1])
        frame(host, 0.3)
        assert shows(host, "viewer2") == ("flat1", "picture")
        with pytest.raises(KeyError):
            host.choose_preview("nobody")


def test_a_clicked_idle_instance_runs_while_a_last_preview_viewer_shows_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        host.choose_preview("flat3")
        assert "flat3" not in frame(host, 0.1)                  # no Viewer shown
        host.watch(["viewer2"])
        assert {"viewer2", "flat3"} <= frame(host, 0.2)
        host.choose_preview("flat6")                            # flat3 is idle again
        ran = frame(host, 0.3)
        assert "flat3" not in ran and "flat6" in ran


def test_viewers_survive_a_patch_round_trip(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        saved = host.patch()
        host.load_patch(saved)
        assert host.patch() == saved
        assert host.viewers()["viewer1"]["refresh_cap"] == 15


# Following an Output (#401): what is wired into that Output, named in the Viewer's pane.
def following(output="out1"):
    return {**RIG, "instances": RIG["instances"] + [
        {"id": "viewer3", "module": "viewer", "name": "Composition", "params": {"follows": "output", "output": output}}],
        "wires": RIG["wires"] + [{"from": ["flat3", "picture"], "to": ["viewer3", "picture"]}]}


def test_a_viewer_following_an_output_shows_what_is_wired_into_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(following())
        frame(host, 0.1)
        v = host.viewers()["viewer3"]
        assert v["shows"] == ("router1", "program")             # not its own wire (flat3)
        assert v["output"] == {"id": "out1", "name": host.patch()["instances"][2]["name"]}
        assert v["lost"] is None


def test_an_effect_put_before_the_output_changes_what_a_viewer_following_it_shows(ctx):
    with make_host(ctx) as host:
        host.load_patch(following())
        frame(host, 0.1)
        host.apply_edits([{"op": "insert_instance", "instance": {"module": "color", "id": "color1"},
                           "on": ["out1", "picture"]}])
        frame(host, 0.2)
        assert shows(host, "viewer3") == ("color1", "picture")


def test_a_shown_viewer_following_an_output_runs_what_feeds_that_output(ctx):
    patch = following()
    patch = {**patch, "wires": [w for w in patch["wires"] if w["to"] != ["out1", "picture"]]
             + [{"from": ["flat5", "picture"], "to": ["out1", "picture"]}]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        host.watch(["viewer3"])
        assert {"viewer3", "flat5"} <= frame(host, 0.1)
        assert "flat3" not in frame(host, 0.2)                  # its own wire isn't read


def test_a_viewer_whose_output_is_removed_falls_back_to_its_wire_and_says_so(ctx):
    with make_host(ctx) as host:
        host.load_patch(following())
        frame(host, 0.1)
        host.apply_edits([{"op": "remove_instance", "id": "out1"}])
        frame(host, 0.2)
        v = host.viewers()["viewer3"]
        assert v["shows"] == ("flat3", "picture") and v["output"] is None and v["lost"] == "out1"
        host.apply_edits([{"op": "undo"}])                      # the Output back: followed again
        assert host.viewers()["viewer3"]["shows"] == ("router1", "program")


def test_a_viewer_following_no_output_or_one_that_isnt_an_output_shows_its_wire(ctx):
    for name in ("none", "flat1", "viewer1"):
        with make_host(ctx) as host:
            host.load_patch(following(name))
            v = host.viewers()["viewer3"]
            assert v["shows"] == ("flat3", "picture") and v["output"] is None
            assert v["lost"] == (None if name == "none" else name)


def test_a_viewer_follows_its_output_to_a_new_id(ctx):
    with make_host(ctx) as host:
        host.load_patch(following())
        host.rename_instance("out1", "main_out")
        assert host.viewers()["viewer3"]["output"]["id"] == "main_out"
        assert next(i for i in host.patch()["instances"] if i["id"] == "viewer3")["params"]["output"] == "main_out"


def test_a_patch_from_before_following_outputs_opens_as_it_did(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)                                    # its Viewers name no output
        assert host.viewers()["viewer1"]["shows"] == ("flat3", "picture")
        assert host.viewers()["viewer1"]["output"] is None and host.viewers()["viewer1"]["lost"] is None


def test_a_viewer_pasted_with_the_output_it_follows_follows_the_copy(ctx):
    with make_host(ctx) as host:
        host.load_patch(following())
        clip = looks.cut(host.patch(), ["out1", "viewer3"])
        batch, ids = looks.paste_edits(host.patch(), clip, offset=(40, 40))
        host.apply_edits(batch)
        out, viewer = ids
        assert host.viewers()[viewer]["output"]["id"] == out
        assert host.viewers()["viewer3"]["output"]["id"] == "out1"      # the original still follows its own


def test_another_instances_id_change_leaves_a_viewers_output_alone(ctx):
    with make_host(ctx) as host:
        host.load_patch(following("flat1"))                     # names an instance that isn't an Output
        host.rename_instance("flat1", "waves")
        assert host.viewers()["viewer3"]["lost"] == "flat1"
