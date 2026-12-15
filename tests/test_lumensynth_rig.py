"""The starter rig (#78) through the headless Host seam: what the app opens first, and a bundled patch. Two
Routers, routera and routerb, each with two Groups (Patterns into Interference, from the built-in
Groups that were the built-in Looks, #246) on its inputs;
their Program buses into the Mixer's A and B; the Mixer's picture, the Composition, into Video
Out; and Viewers on A, B, the Composition and the last Preview. The old starter chain (two line
Patterns into Interference) ships as a built-in Group, Fringes, in the Group library.

Time is the Host's own (set_time): the master clock runs at tap tempo's default 120 BPM, so beat
b falls at b / 2 seconds. Control messages come through the OSC server, as a controller's do.
The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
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
from lumensynth import rig  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

W, H = 96, 64
CONTROLLER = "192.168.1.20"         # a tablet on the LAN

# The starter patch before the rig (MagicLumenSynth 0.1): the Look it ships as, and a patch
# saved from it, which must still open as it was.
OLD_STARTER = {
    "format": 1,
    "stage_white": 5200.0,
    "clock": {"priority": ["pulse", "resolume", "rtpmidi", "usb_midi", "tap"], "beats_per_bar": 4},
    "instances": [
        {"id": "interference1", "module": "interference", "name": "Interference", "seed": 3,
         "params": {"fringe_spacing": 2.0}},
        {"id": "pattern1", "module": "pattern", "name": "Pattern A", "seed": 1,
         "params": {"pattern": "lines", "spacing": 0.02}},
        {"id": "pattern2", "module": "pattern", "name": "Pattern B", "seed": 2,
         "params": {"pattern": "lines", "spacing": 0.02, "angle": 4.0}},
        {"id": "output1", "module": "video_out", "name": "Output", "seed": 4,
         "params": {"sender": "Magic LumenSynth"}}],
    "wires": [{"from": ["pattern1", "phase"], "to": ["interference1", "beam_a"]},
              {"from": ["pattern2", "phase"], "to": ["interference1", "beam_b"]},
              {"from": ["interference1", "picture"], "to": ["output1", "picture"]}],
}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def senders():
    return Senders()


@pytest.fixture
def host(ctx, senders, tmp_path):
    with Host((W, H), ctx=ctx, senders=senders, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(rig.starter())
        yield h


def frame(host, beat):
    host.set_time(beat / 2)
    host.run_frame()


def wired(patch, to):
    return next((tuple(w["from"]) for w in patch["wires"] if w["to"] == list(to)), None)


def chain_on(patch, router, n):
    """The interference instance wired into a Router's input n, checking it is fed by two
    Patterns."""
    modules = {i["id"]: i["module"] for i in patch["instances"]}
    fringes, port = wired(patch, [router, f"input{n}"])
    assert (modules[fringes], port) == ("interference", "picture")
    for beam in ("beam_a", "beam_b"):
        pattern, out = wired(patch, [fringes, beam])
        assert (modules[pattern], out) == ("pattern", "phase")
    return fringes


# --- A new patch is the rig

def test_a_new_patch_is_two_routers_into_the_mixer_into_video_out(host):
    patch = host.patch()
    modules = {i["id"]: i["module"] for i in patch["instances"]}
    assert modules["routera"] == modules["routerb"] == "router"
    assert modules["mixer"] == "mixer"
    assert wired(patch, ["mixer", "a"]) == ("routera", "program")
    assert wired(patch, ["mixer", "b"]) == ("routerb", "program")
    outputs = [i for i, m in modules.items() if m == "video_out"]
    assert [wired(patch, [o, "picture"]) for o in outputs] == [("mixer", "picture")]     # the Composition
    assert patch["canvas"] == [W, H]


def test_each_router_has_two_looks_of_patterns_into_interference_and_a_spare_input(host):
    patch = host.patch()
    chains = [chain_on(patch, r, n) for r in ("routera", "routerb") for n in (1, 2)]
    assert len(set(chains)) == 4
    for r in ("routera", "routerb"):
        assert wired(patch, [r, "input3"]) is None
        assert host.inputs(r) == ["input1", "input2", "input3"]


def test_viewers_show_mixer_inputs_a_and_b_the_composition_and_the_last_preview(host):
    frame(host, 0)
    viewers = host.viewers()
    shows = {v["follows"] + ":" + "/".join(v["shows"]): v for v in viewers.values()}
    patch = host.patch()
    assert len(viewers) == 4
    assert set(shows) == {"its_wire:routera/program", "its_wire:routerb/program", "output:mixer/picture",
                          "last_preview:" + chain_on(patch, "routera", 2) + "/picture"}   # Router A's Preview
    panes = [p for w in host.layout()["windows"] for p in json.dumps(w["root"]).split('"') if p.startswith("viewer:")]
    assert sorted(panes) == sorted("viewer:" + v for v in viewers)
    assert viewers["composition"]["output"] == {"id": "output1", "name": "Video Out"}     # what leaves Video Out (#401)


def test_an_effect_before_video_out_shows_in_the_composition_viewer(host):
    frame(host, 0)
    host.apply_edits([{"op": "insert_instance", "instance": {"module": "color", "id": "color1"},
                       "on": ["output1", "picture"]}])
    frame(host, 1)
    assert host.viewers()["composition"]["shows"] == ("color1", "picture")


def test_the_rigs_instances_have_names_a_performer_reads(host):
    names = {i["id"]: i["name"] for i in host.patch()["instances"]}
    assert {k: names[k] for k in ("routera", "routerb", "mixer", "output1", "viewer_a", "viewer_b",
                                  "composition", "last_preview")} == {
        "routera": "Router A", "routerb": "Router B", "mixer": "Mixer", "output1": "Video Out",
        "viewer_a": "Viewer A", "viewer_b": "Viewer B", "composition": "Composition", "last_preview": "Last preview"}


def test_the_rigs_own_layout_names_only_panes_the_page_has(host):
    # the main view pane is gone (Viewers replaced it): the rig's layout, as saved, doesn't name it
    saved = json.dumps(host.patch()["layout"])
    assert '"view"' not in saved
    assert sorted(p for w in host.layout()["windows"] for p in json.dumps(w["root"]).split('"')
                  if p in ("clock", "groups", "parameters", "graph", "view")) == ["clock", "graph", "groups", "parameters"]


def test_the_rig_sends_its_composition_over_video_out(host, senders):
    frame(host, 0)
    frame(host, 1)
    sent = senders.live()["Magic LumenSynth"]
    assert sent.system == "spout" and len(sent.frames) == 2
    assert sent.frames[-1][..., :3].any()                                       # fringes, not black
    assert_same_render(host.read_output("mixer"), host.read_output("routera", "program"))   # crossfade 0: A


def test_what_runs_is_the_mixers_side_on_air_and_each_routers_preview(host):
    frame(host, 0)
    ran = set(host.status()["ran"])
    patch = host.patch()
    assert {"routera", "mixer", chain_on(patch, "routera", 1)} <= ran           # crossfade 0: A is on air
    assert not {"routerb", chain_on(patch, "routerb", 1)} & ran                 # B's Program reaches no Output
    assert {chain_on(patch, "routera", 2), chain_on(patch, "routerb", 2)} <= ran    # lined up on Preview
    host.apply_control_message("/lumensynth/mixer/crossfade/now", [0.5])
    frame(host, 0.1)
    assert {"routera", "routerb", chain_on(patch, "routerb", 1)} <= set(host.status()["ran"])


# --- Take and Auto over OSC

def crossfade(host):
    return next(i for i in host.patch()["instances"] if i["id"] == "mixer")["params"]["crossfade"]


def test_take_on_a_router_over_osc_puts_its_preview_on_air_at_the_next_beat(host):
    patch = host.patch()
    first, second = chain_on(patch, "routera", 1), chain_on(patch, "routera", 2)
    osc = OscServer(host)
    frame(host, 0.25)
    assert osc.handle("/lumensynth/routera/take", [], sender=CONTROLLER)
    frame(host, 0.75)                                               # waits for the beat
    assert_same_render(host.read_output("routera", "program"), host.read_output(first))
    frame(host, 1.0)
    assert_same_render(host.read_output("routera", "program"), host.read_output(second))
    assert_same_render(host.read_output("routera", "preview"), host.read_output(first))
    assert_same_render(host.read_output("mixer"), host.read_output(second))           # on air


def test_auto_on_the_mixer_over_osc_fades_the_composition_to_b_over_four_beats(host):
    osc = OscServer(host)
    assert osc.handle("/lumensynth/mixer/auto", [], sender=CONTROLLER)
    frame(host, 0)                                                  # lands: the fade starts at beat 0
    frame(host, 2)
    assert crossfade(host) == pytest.approx(0.5)                    # halfway, two beats in
    frame(host, 4.5)
    assert crossfade(host) == pytest.approx(1.0)
    assert_same_render(host.read_output("mixer"), host.read_output("routerb", "program"))


# --- The old starter chain is a built-in Group

def test_the_old_starter_chain_is_a_group_in_a_fresh_library(ctx, tmp_path):
    with Host((W, H), ctx=ctx, senders=Senders(), folder=str(tmp_path)) as host:
        assert "Fringes" in host.group_library.names()
    with Host((W, H), ctx=ctx, senders=Senders()) as host:                     # no settings folder
        assert "Fringes" in host.group_library.names()


def test_the_fringes_look_loaded_onto_a_router_gives_the_old_starter_patchs_picture(ctx, host):
    with Host((W, H), ctx=ctx, senders=Senders()) as old:
        old.load_patch(OLD_STARTER)
        frame(old, 2)
        want = old.read_output("interference1")
    osc = OscServer(host)
    assert osc.handle("/lumensynth/routerb/look", [3, "Fringes"], sender=CONTROLLER)
    assert osc.handle("/lumensynth/routerb/preview", [3], sender=CONTROLLER)
    frame(host, 2)
    assert_same_render(host.read_output("routerb", "preview"), want)


def test_a_saved_library_group_of_the_same_name_is_the_one_loaded(host):
    frame(host, 0)
    host.save_look("routerb", 1, "fringes")                           # the performer's own, saved over it
    assert [n for n in host.group_library.names() if n.lower() == "fringes"] == ["fringes"]
    host.load_look("routera", 3, "Fringes")
    host.apply_control_message("/lumensynth/routera/preview", [3])
    frame(host, 1)
    assert_same_render(host.read_output("routera", "preview"), host.read_output("routerb", "program"))


# --- Saved patches are unaffected

def test_a_last_patch_saved_from_the_old_starter_still_opens_as_it_was(ctx, tmp_path):
    (tmp_path / "last_patch.json").write_text(json.dumps(OLD_STARTER), encoding="utf-8")
    with Host((W, H), ctx=ctx, senders=Senders()) as host:
        session = settings.Session(host, str(tmp_path))
        session.start()
        patch = host.patch()
        session.close()
    assert [i["id"] for i in patch["instances"]] == ["interference1", "pattern1", "pattern2", "output1"]
    assert patch["wires"] == OLD_STARTER["wires"]
    assert np.isclose(next(i for i in patch["instances"] if i["id"] == "pattern2")["params"]["angle"], 4.0)
