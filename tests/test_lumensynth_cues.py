"""The cue list (scoobiekw/MagicLumenSynth#980, #982; lumensynth/cues.py, cue_deck.py): Media played one after
another from outside them, an intro into a loop first of all.

The list alone goes against a stand-in Deck; the rest go through the headless Host, stepping its
time, with two clips made here wired to a Bus router and on to a Video Out: a 1 s red intro (frame n
is red 10 n + 40) and a 0.5 s green loop, both 10 frames a second. Skips without an OpenGL 3.3 context."""
import itertools
import json
import os
import socket
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import controller_browser  # noqa: E402
import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import cues  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import layout as layout_module  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import menu as menu_module  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from test_lumensynth_layout_builder import signature  # noqa: E402
from test_lumensynth_media import FakeStream  # noqa: E402
from test_lumensynth_media import make_wav  # noqa: E402
from test_lumensynth_media import srgb_encode  # noqa: E402
from test_lumensynth_media_transport import free_port  # noqa: E402

GO, BACK, GOTO, RESET = (cues.ADDRESS + w for w in ("go", "back", "goto", "reset"))
FRAME = 1 / 50                      # the host's frames: five to one of the clips'
INTRO, LOOP = 10, 5                 # the clips' frames


# ---------------------------------------------------------------- the list alone

class FakeDeck:
    def __init__(self):
        self.did, self.finished, self.broken = [], set(), set()

    def start(self, media, picked=None):
        self.did.append(("start", media))
        return picked or "r", "abc".index(media) + 1

    def line_up(self, media):
        self.did.append(("line up", media))

    def go_round(self, media, on):
        self.did.append(("loop" if on else "once", media))

    def on(self, media, router, n, picked=None):
        return (router, n) == (picked or "r", "abc".index(media) + 1)

    def over(self, media, dt, where):
        return media in self.finished

    def can_show(self, media):
        return media not in self.broken


def three():
    return [{"id": 1, "media": "a", "end": "next"}, {"id": 2, "media": "b", "end": "loop"},
            {"id": 3, "media": "c", "end": "hold"}]


def test_go_starts_the_first_cue_then_each_next_one_and_stops_at_the_end_of_the_list():
    runs, deck = cues.CueList(), FakeDeck()
    for want in ("a", "b", "c"):
        assert runs.handle("go", [], three()) == (True, "")
        assert runs.step(three(), 0.02, deck) is True
        assert ("start", want) in deck.did
        deck.did.clear()
    assert runs.handle("go", [], three())[0] is False
    assert runs.step(three(), 0.02, deck) is False
    assert not [d for d in deck.did if d[0] == "start"]


def test_only_a_next_cue_goes_on_by_itself_and_waits_for_media_that_can_show():
    runs, deck = cues.CueList(), FakeDeck()
    deck.finished, deck.broken = {"a", "b", "c"}, {"b"}
    runs.handle("go", [], three())
    runs.step(three(), 0.02, deck)
    assert runs.step(three(), 0.02, deck) is False      # b can't show yet: a's last frame stays
    deck.broken.clear()
    assert runs.step(three(), 0.02, deck) is True and runs.place(three()) == 1
    assert runs.step(three(), 0.02, deck) is False      # b loops until Go


def test_back_goto_and_reset():
    runs, deck = cues.CueList(), FakeDeck()
    assert runs.handle("back", [], three())[0] is False
    assert runs.handle("goto", [3], three()) == (True, "")
    runs.step(three(), 0.02, deck)
    runs.handle("back", [], three())
    runs.step(three(), 0.02, deck)
    assert runs.place(three()) == 1
    for wrong in ([], [0], [4], [1.5], ["x"]):
        assert runs.handle("goto", wrong, three())[0] is False
    runs.handle("reset", [], three())
    assert runs.place(three()) is None and runs.next(three()) == 0
    assert runs.handle("fly", [], three()) is None
    assert runs.handle("go", [], [])[0] is False


def test_the_running_cue_is_kept_while_the_list_is_edited_around_it():
    runs, deck, a, b, c = cues.CueList(), FakeDeck(), *three()
    runs.handle("goto", [2], [a, b, c])
    runs.step([a, b, c], 0.02, deck)
    assert (runs.place([b, a, c]), runs.next([b, a, c])) == (0, 1)
    assert (runs.place([a, c]), runs.next([a, c])) == (None, 1)     # it was removed: on to what followed it
    assert runs.next([a]) is None


def test_a_running_cue_given_another_media_still_goes_on_at_the_end_of_the_one_it_started():
    runs, deck, (a, b, _) = cues.CueList(), FakeDeck(), three()
    runs.handle("go", [], [a, b])
    runs.step([a, b], 0.02, deck)
    edited, deck.did = [{**a, "media": "c"}, b], []
    assert not runs.step(edited, 0.02, deck) and ("once", "a") in deck.did and not any(m == "c" for _, m in deck.did)
    deck.finished.add("a")
    assert runs.step(edited, 0.02, deck) and runs.current == 2 and ("line up", "a") in deck.did
    runs.handle("back", [], edited)
    assert runs.step(edited, 0.02, deck) and ("start", "c") in deck.did    # started again, it plays its new one


# ---------------------------------------------------------------- the patch's "cue_lists" field

def rig(**fields):
    return {"format": 3, "instances": [
        {"id": "m1", "name": "Intro", "module": "media", "params": {}},
        {"id": "m2", "name": "Loop", "module": "media", "params": {}},
        {"id": "blur", "module": "blur"},
        {"id": "r1", "module": "router", "params": {"program": 3, "quantize": "next_bar"}},
        {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["m1", "picture"], "to": ["r1", "input1"]}, {"from": ["m2", "picture"], "to": ["r1", "input2"]},
                  {"from": ["r1", "program"], "to": ["out1", "picture"]}], **fields}


def test_the_edit_sets_the_whole_list_numbers_new_cues_and_refuses_what_isnt_one():
    patch = edits.apply(rig(), [{"op": "set_cues", "cues": [{"media": "M1", "end": "next", "name": " Opener "},
                                                            {"id": 1, "media": "m2", "end": "loop"}]}])
    assert patch["cue_lists"] == [{"id": 1, "cues": [{"id": 2, "media": "m1", "end": "next", "name": "Opener"}, {"id": 1, "media": "m2", "end": "loop"}]}]
    for wrong in (None, [{"media": "m1", "end": "explode"}], [{"end": "next"}], [{"media": "gone", "end": "next"}]):
        with pytest.raises(ManifestError):
            edits.apply(rig(), [{"op": "set_cues", "cues": wrong}])
    assert "cue_lists" not in edits.apply(patch, [{"op": "set_cues", "cues": []}])
    assert "set_cues" in edits.IN_PLACE and graph_history.label(rig(), [{"op": "set_cues", "cues": []}]) == "Change the cues"


def test_removing_a_media_takes_its_cues():
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}])
    assert edits.apply(patch, [{"op": "remove_instance", "id": "m1"}])["cue_lists"] == [{"id": 1, "cues": [{"id": 2, "media": "m2", "end": "loop"}]}]


def test_a_cue_names_the_bus_router_picked_for_it_until_that_goes():
    patch = rig()
    patch["instances"].append({"id": "r2", "module": "router"})
    picked = edits.apply(patch, [{"op": "set_cues", "cues": [{"media": "m1", "router": "R2", "end": "next"}, {"media": "m2", "router": "", "end": "loop"}]}])
    listed = [{"id": 1, "media": "m1", "router": "r2", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}]
    assert picked["cue_lists"] == [{"id": 1, "cues": listed}] and cues.prune(dict(picked))["cue_lists"] == picked["cue_lists"]
    with pytest.raises(ManifestError):
        edits.apply(patch, [{"op": "set_cues", "cues": [{"media": "m1", "router": "r9", "end": "next"}]}])
    assert cues.rename(picked["cue_lists"], "r2", "side_b")[0]["cues"][0]["router"] == "side_b"
    without = edits.apply(picked, [{"op": "remove_instance", "id": "r2"}])
    assert without["cue_lists"] == [{"id": 1, "cues": [{"id": 1, "media": "m1", "end": "next"}, listed[1]]}]
    assert graph_history.restore(without, picked)["cue_lists"] == picked["cue_lists"]


def test_the_flat_list_of_the_first_test_builds_is_read_as_the_first_list():
    flat = [{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}]
    patch = cues.prune(rig(cues=flat))
    assert patch["cue_lists"] == [{"id": 1, "cues": flat}] and "cues" not in patch
    assert cues.prune(patch) == patch


def newer():
    """Cue lists as a later version might save them: a list that plays another one."""
    return [{"id": 1, "name": "Show", "cues": [{"id": 1, "media": "m1", "end": "next", "fade": 2}, {"id": 2, "list": 2, "end": "next"},
                                               {"id": 3, "media": "m2", "end": "follow"}]},
            {"id": 2, "name": "Logo", "cues": [{"id": 4, "media": "m1", "end": "next"}, {"id": 5, "media": "m2", "end": "loop"}]}]


def test_what_a_newer_version_saved_is_kept_through_an_edit_an_undo_and_a_rename():
    assert cues.prune(rig(cue_lists=newer()))["cue_lists"] == newer()
    moved = [newer()[0]["cues"][n] for n in (1, 2, 0)]
    patch = edits.apply(rig(cue_lists=newer()), [{"op": "set_cues", "cues": [*moved, {"media": "m2", "end": "loop"}]}])
    assert patch["cue_lists"] == [{"id": 1, "name": "Show", "cues": [*moved, {"id": 6, "media": "m2", "end": "loop"}]}, newer()[1]]
    assert graph_history.restore(patch, rig(cue_lists=newer()))["cue_lists"] == newer()
    renamed = cues.rename(newer(), "m1", "walkin")
    assert [c.get("media") for x in renamed for c in x["cues"]] == ["walkin", None, "m2", "walkin", "m2"]
    for wrong in ({"id": 2, "list": 3, "end": "next"}, {"list": 2, "end": "next"}, {"id": 1, "media": "m1", "end": "follow"}):     # only as it came
        with pytest.raises(ManifestError):
            edits.apply(rig(cue_lists=newer()), [{"op": "set_cues", "cues": [wrong]}])


def test_go_and_back_pass_over_a_cue_this_version_cant_play():
    deck, listed, run = FakeDeck(), three(), cues.CueList()
    listed[1] = {"id": 2, "list": 7}
    assert run.handle("go", [], listed) == (True, "") and run.step(listed, 0.02, deck)
    assert run.current == 1 and run.next(listed) == 2 and ("line up", "c") in deck.did
    assert run.handle("goto", [2], listed) == run.handle("start", [2], listed) == (False, "this version can't play that cue")
    deck.finished.add("a")
    assert run.step(listed, 0.02, deck) and run.current == 3        # by itself, at the clip's end
    assert run.handle("back", [], listed) == (True, "") and run.step(listed, 0.02, deck, [("r", 1, 2)]) and run.current == 1
    assert run.handle("back", [], listed) == (False, "no cue before this one")


def test_the_pane_is_one_of_every_patchs_and_starts_hidden():
    assert "cues" in layout_module.hidden(layout_module.default(layout_module.panes_for([])))
    view = next(m for m in menu_module.build("main", {})["menus"] if m["label"] == "View")
    item = next(i for i in view["items"] if i.get("label") == "Cues")
    assert item["action"] == "show_pane" and item["args"] == {"pane": "cues", "show": True}


# ---------------------------------------------------------------- through the Host

def make_clip(path, channel, frames):
    av = pytest.importorskip("av")
    with av.open(path, "w") as c:
        s = c.add_stream("mjpeg", rate=10)
        s.width, s.height, s.pix_fmt = 16, 8, "yuvj444p"
        for n in range(frames):
            a = np.zeros((8, 16, 3), np.uint8)
            a[:, :, channel] = 10 * n + 40
            for p in s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return path


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    folder = tmp_path_factory.mktemp("clips")
    return make_clip(str(folder / "intro.avi"), 0, INTRO), make_clip(str(folder / "loop.avi"), 1, LOOP)


@pytest.fixture
def host(ctx):
    with Host((16, 8), ctx=ctx) as h:
        yield h


def service(host, iid):
    return next(s for s in host.graph.instances[iid].services if isinstance(s, MediaService))


def show(host, clips, patch=None, ends=("next", "loop"), **intro):
    """The rig with a cue for each clip, open and standing by before the first Go."""
    patch = patch or rig(cues=[{"id": n + 1, "media": f"m{n + 1}", "end": e} for n, e in enumerate(ends)])
    for inst, clip in zip(patch["instances"], clips):
        inst["params"] = {"file": clip, **(intro if inst["id"] == "m1" else {})}
    host.load_patch(patch)
    step(host, 0)
    for iid in ("m1", "m2"):
        service(host, iid).media.ready.wait(5)
    step(host, 1)


def step(host, frames=1):
    for _ in range(frames):
        host.set_time(host.time + FRAME)
        host.run_frame()


def picture(host):
    """(which clip, which of its frames) is on Program, or None for no picture."""
    p = host.read_output("r1", "program")[0, 0]
    if p[3] == 0:
        return None
    channel = int(p[1] > p[0])
    return ("intro", "loop")[channel], round((srgb_encode(p[channel]) - 40) / 10)


def decoded(host, iid):
    """Wait for the frame its Player was last asked for, as real time would."""
    player = service(host, iid).player
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        got = player.latest()
        if got is not None and got[0] == player.wanted[0]:
            return
        time.sleep(0.002)
    raise AssertionError(f"{iid} never decoded frame {player.wanted}")


def value(host, iid, pid):
    return host.graph.instances[iid].values.targets[pid]


def tell(host, address, *args):
    return host.apply_control_message(address, list(args))


def behind_a_matrix(*listed, shows=(0, 1, 2, 1)):
    """The two clips through a Matrix to two Bus routers: its outputs 1 and 2 are r1's inputs, 3 and 4 r2's.
    `shows`: what each output shows, 1 the intro, 2 the loop. Both Bus routers stand on their empty input 3."""
    patch = two_routers(*listed)
    patch["instances"].append({"id": "mx", "name": "Sources", "module": "matrix",
                               "params": {"quantize": "immediate", **{f"output{n}": i for n, i in enumerate(shows, 1)}}})
    patch["wires"] = wires("m1.picture mx.input1", "m2.picture mx.input2", "mx.output1 r1.input1", "mx.output2 r1.input2",
                           "mx.output3 r2.input1", "mx.output4 r2.input2", "r1.program out1.picture")
    return patch


def two_routers(*listed):
    """The two clips straight into two Bus routers, Side A (r1) and Side B (r2), each on its empty input 3."""
    patch = rig(cue_lists=[{"id": 1, "cues": list(listed)}])
    patch["instances"][3].update(name="Side A", params={"program": 3, "quantize": "immediate"})
    patch["instances"].append({"id": "r2", "name": "Side B", "module": "router", "params": {"program": 3, "quantize": "immediate"}})
    patch["wires"] = wires("m1.picture r1.input1", "m2.picture r1.input2", "m1.picture r2.input1", "m2.picture r2.input2",
                           "r1.program out1.picture")
    return patch


def wires(*listed):
    return [{"from": a.split("."), "to": b.split(".")} for a, b in map(str.split, listed)]


def programs(host):
    return value(host, "r1", "program"), value(host, "r2", "program")


def problems(host):
    return [c["problem"] for c in host.cues()["cues"]]


@pytest.mark.parametrize("matrix", [False, True])
def test_an_intro_runs_straight_into_a_loop_with_no_frame_missed_or_held(host, clips, matrix):
    """Every host frame's picture, from Go: five of each of the intro's frames, then the loop's round and
    round. Straight into one Bus router, and through a Matrix that brings the loop to its input 1."""
    show(host, clips, behind_a_matrix({"id": 1, "media": "m1", "router": "r1", "end": "next"},
                                      {"id": 2, "media": "m2", "router": "r1", "end": "loop"}, shows=(2, 1, 0, 0)) if matrix else None)
    assert picture(host) is None and host.cues()["next"] == 1
    decoded(host, "m1")                                 # waiting at its first frame, ready
    assert tell(host, GO)
    seen = []
    for n in range(5 * (INTRO + 2 * LOOP)):
        if n == 5 * INTRO:
            decoded(host, "m2")
        step(host)
        if n not in (0, 5 * INTRO):                     # at a cue's first frame its picture is there already
            decoded(host, "m1" if n < 5 * INTRO else "m2")
            host.run_frame()                            # (the same moment again: a test's frames outrun the decoder)
        seen.append(picture(host))
    want = [("intro", n) for n in range(INTRO)] + [("loop", n) for n in range(LOOP)] * 2
    assert [clip for clip, _ in seen] == ["intro"] * 5 * INTRO + ["loop"] * 10 * LOOP
    runs = [(shown, len(list(held))) for shown, held in itertools.groupby(seen)]
    assert [shown for shown, _ in runs] == want
    assert all(4 <= held <= 6 for _, held in runs)      # five, but for a time that rounds to a frame's edge
    assert host.cues()["current"] == 2 and host.cues()["next"] == 0
    assert value(host, "r1", "program") == (1 if matrix else 2)


def test_the_operator_is_never_cut_away_from_and_a_missing_clip_holds_the_last_frame(host, clips):
    show(host, clips)
    tell(host, GO)
    step(host, 10)
    host.graph.instances["r1"].values.set("program", [3])       # taken off by hand
    step(host, 60)
    assert host.cues()["current"] == 1 and value(host, "r1", "program") == 3
    host.graph.instances["r1"].values.set("program", [1])       # and back: its time is up, so on it goes
    step(host, 2)
    assert host.cues()["current"] == 2 and value(host, "r1", "program") == 2
    show(host, (clips[0], clips[1] + ".gone"))
    assert "gone" in host.cues()["cues"][1]["problem"]
    tell(host, GO)
    step(host, 70)
    assert host.cues()["current"] == 1 and value(host, "r1", "program") == 1


def test_a_loop_told_to_go_on_finishes_its_round_first(host, clips):
    show(host, clips, ends=("loop", "hold"))
    tell(host, GO)
    step(host, 70)                                      # into its second round
    assert host.cues()["current"] == 1
    host.apply_edits([{"op": "set_cues", "cues": [{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "hold"}]}])
    step(host, 29)
    assert host.cues()["current"] == 1
    step(host, 3)
    assert host.cues()["current"] == 2
    step(host, 40)
    assert value(host, "m2", "playing") is False and host.cues()["remaining"] == 0


def test_back_starts_the_cue_before_from_its_beginning_and_backwards_clips_run_too(host, clips):
    show(host, clips, speed=-1.0)
    tell(host, GO)
    step(host, 5 * INTRO + 3)
    assert host.cues()["current"] == 2                  # an intro played backwards ends at its first frame
    tell(host, BACK)
    step(host, 1)
    assert host.cues()["current"] == 1 and value(host, "r1", "program") == 1
    assert host.cues()["remaining"] == pytest.approx(INTRO / 10, abs=FRAME)
    tell(host, GOTO, 2)
    step(host, 1)
    assert host.cues()["current"] == 2


def test_its_picture_is_found_through_an_effect_and_one_wired_nowhere_says_so(host, clips):
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}])
    patch["wires"] = [{"from": ["m1", "picture"], "to": ["blur", "picture"]}, {"from": ["blur", "picture"], "to": ["r1", "input2"]},
                      {"from": ["r1", "program"], "to": ["out1", "picture"]}]
    show(host, clips, patch)
    assert host.cues()["cues"][0]["problem"] is None and "Bus router" in host.cues()["cues"][1]["problem"]
    tell(host, GO)
    step(host, 1)
    assert value(host, "r1", "program") == 2


def test_through_a_matrix_a_cue_cuts_only_its_own_bus_router_to_the_input_that_carries_the_clip(host, clips):
    """(The flat list cut every Bus router behind the Matrix, each to its lowest input wired from it.)"""
    show(host, clips, behind_a_matrix({"id": 1, "media": "m1", "router": "r1", "end": "next"}, {"id": 2, "media": "m2", "router": "r2", "end": "loop"}))
    decoded(host, "m1")
    tell(host, GO)
    step(host, 1)
    assert programs(host) == (2, 3) and picture(host) == ("intro", 0)
    step(host, 5 * INTRO + 1)
    assert host.cues()["current"] == 2 and programs(host) == (2, 1)
    assert [value(host, "mx", f"output{n}") for n in (1, 2, 3, 4)] == [0, 1, 2, 1] and problems(host) == [None, None]


def test_a_cue_whose_clip_no_matrix_output_carries_is_marked_and_cuts_nothing_until_one_does(host, clips):
    show(host, clips, behind_a_matrix({"id": 1, "media": "m2", "router": "r1", "end": "next"}, {"id": 2, "media": "m1", "router": "r1", "end": "loop"}))
    assert problems(host) == ["No Matrix output sends it to Side A now: it plays, but nothing is cut", None]
    tell(host, GO)
    step(host, 5 * LOOP + 10)                           # it plays to its end, and waits there: it isn't on Program
    assert host.cues()["current"] == 1 and host.cues()["remaining"] == 0 and programs(host) == (3, 3)
    tell(host, "/lumensynth/mx/output1", 2)
    step(host, 2)
    assert problems(host) == [None, None] and host.cues()["current"] == 1 and programs(host) == (3, 3)
    tell(host, GOTO, 1)
    step(host, 1)
    assert programs(host) == (1, 3)                     # started again, it goes to the input that carries it now


def test_a_clip_sent_elsewhere_by_the_matrix_as_it_plays_is_off_program_and_one_sent_twice_isnt(host, clips):
    listed = {"id": 1, "media": "m1", "router": "r1", "end": "next"}, {"id": 2, "media": "m2", "router": "r1", "end": "loop"}
    for shows, current in (({"output2": 0}, 1), ({"output1": 1}, 2)):       # taken off; on input 1 as well as 2, where it was cut to
        show(host, clips, behind_a_matrix(*listed))
        tell(host, GO)
        step(host, 10)
        for port, n in shows.items():
            tell(host, f"/lumensynth/mx/{port}", n)
        step(host, 5 * INTRO)
        assert host.cues()["current"] == current and value(host, "r2", "program") == 3


def test_a_cue_that_reaches_several_bus_routers_cuts_none_until_one_is_picked_and_then_only_that(host, clips):
    show(host, clips, two_routers({"id": 1, "media": "m1", "end": "loop"}, {"id": 2, "media": "m2", "router": "r2", "end": "loop"}))
    assert host.cues()["routers"] == {"m1": ["r1", "r2"], "m2": ["r1", "r2"]}
    assert problems(host) == ["It can play on several Bus routers: pick one. Until then it plays, but nothing is cut", None]
    tell(host, GO)
    step(host, 10)
    assert host.cues()["current"] == 1 and host.cues()["remaining"] < 0.85 and programs(host) == (3, 3)
    host.apply_edits([{"op": "set_cues", "cues": [{"id": 1, "media": "m1", "router": "r1", "end": "loop"}, {"id": 2, "media": "m2", "router": "r2", "end": "loop"}]}])
    assert problems(host) == [None, None]
    tell(host, GOTO, 1)
    step(host, 1)
    assert programs(host) == (1, 3)
    tell(host, GO)
    step(host, 1)
    assert programs(host) == (1, 2)                     # what the first left on Side A stays there


def test_a_cue_isnt_moved_to_another_bus_router_when_the_picked_one_is_unwired(host, clips):
    patch = two_routers({"id": 1, "media": "m1", "router": "r2", "end": "loop"})
    patch["wires"] = [w for w in patch["wires"] if w["to"] != ["r2", "input1"]]
    show(host, clips, patch)
    assert problems(host) == ["Not wired to Side B, the Bus router picked: it plays, but nothing is cut"]
    tell(host, GO)
    step(host, 1)
    assert host.cues()["current"] == 1 and programs(host) == (3, 3)


def test_only_the_button_of_its_own_bus_router_starts_a_cue(host, clips):
    show(host, clips, two_routers({"id": 1, "media": "m1", "router": "r1", "end": "next"}, {"id": 2, "media": "m2", "router": "r1", "end": "loop"}))
    tell(host, "/lumensynth/r2/program", 1)
    step(host, 1)
    assert host.cues()["current"] == 0 and programs(host) == (3, 1)
    assert pressed(host, 1) == 1 and programs(host) == (1, 1)


def test_a_running_cue_goes_on_from_the_bus_router_it_started_on_though_that_is_renamed_or_another_picked(host, clips):
    listed = [{"id": 1, "media": "m1", "router": "r1", "end": "next"}, {"id": 2, "media": "m2", "router": "r1", "end": "loop"}]
    show(host, clips, two_routers(*listed))
    tell(host, GO)
    step(host, 10)
    host.rename_instance("r1", "side_a")
    saved = host.patch()["cue_lists"][0]["cues"]
    assert saved == [{**c, "router": "side_a"} for c in listed]
    host.apply_edits([{"op": "set_cues", "cues": [{**saved[0], "router": "r2"}, saved[1]]}])
    step(host, 5 * INTRO)
    assert host.cues()["current"] == 2 and value(host, "side_a", "program") == 2 and value(host, "r2", "program") == 3


def test_a_pick_is_one_step_of_undo_and_goes_with_its_bus_router(host, clips):
    listed = [{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}]
    show(host, clips, two_routers(*listed))
    picked = [{**listed[0], "router": "r2"}, listed[1]]
    host.apply_edits([{"op": "set_cues", "cues": picked}])
    assert host.patch()["cue_lists"][0]["cues"] == picked
    host.undo()
    assert host.patch()["cue_lists"][0]["cues"] == listed
    host.redo()
    host.apply_edits([{"op": "remove_instance", "id": "r2"}])
    assert host.patch()["cue_lists"][0]["cues"] == listed and problems(host) == [None, None]     # one left: found by itself
    tell(host, GO)
    step(host, 1)
    assert value(host, "r1", "program") == 1
    host.undo()
    assert host.patch()["cue_lists"][0]["cues"] == picked


def test_nothing_runs_until_go_and_a_patch_without_cues_is_as_it_was(host, clips):
    show(host, clips)
    step(host, 80)
    assert host.cues()["current"] == 0 and value(host, "r1", "program") == 3
    tell(host, GO)
    step(host, 2)
    show(host, clips)                                   # opened again: none running
    assert host.cues()["current"] == 0
    show(host, clips, rig())
    before = host.patch()
    assert tell(host, GO) is False
    step(host, 3)
    assert "cue_lists" not in before and host.patch() == before
    assert not [a for a, _ in host.controls() if a.startswith(cues.ADDRESS)]
    assert not [t for t in host.triggers() if t["address"].startswith(cues.ADDRESS)]


def test_a_saved_list_a_rename_undo_and_the_feedback(host, clips):
    show(host, clips)
    listed = host.patch()["cue_lists"][0]["cues"]
    assert listed == [{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}]
    assert {t["address"] for t in host.triggers()} >= {GO, BACK, RESET}
    host.midi_map.learn(GO)                             # as the pane's MIDI button asks
    host.midi_map.cancel()
    host.apply_edits([{"op": "set_cues", "cues": listed[:1]}])
    assert host.history()["undo"] == "Change the cues"
    host.undo()
    assert host.patch()["cue_lists"][0]["cues"] == listed
    tell(host, GO)
    step(host, 1)
    sent = dict(host.controls())
    assert sent[cues.ADDRESS + "current"] == [1] and sent[cues.ADDRESS + "next"] == [2]
    host.rename_instance("m2", "walkin")
    assert host.patch()["cue_lists"][0]["cues"][1]["media"] == "walkin"
    host.rename_instance("m1", "opener")                # the one that is playing: the list goes on from it all the same
    step(host, 70)
    assert host.cues()["current"] == 2 and host.cues()["remaining"] is not None


def pressed(host, n):
    """The router's button for input n, as the page and a controller press it."""
    tell(host, "/lumensynth/r1/program", n)
    step(host, 1)
    return host.cues()["current"]


def test_a_router_button_starts_the_cue_on_that_input_and_the_list_runs_on_from_it(host, clips):
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}])
    patch["instances"][3]["params"]["quantize"] = "immediate"
    show(host, clips, patch)
    decoded(host, "m1")
    assert pressed(host, 1) == 1 and picture(host) == ("intro", 0)
    step(host, 10)
    assert pressed(host, 1) == 1 and host.cues()["remaining"] < 0.85     # on already: it plays on
    step(host, 5 * INTRO)
    assert host.cues()["current"] == 2                                    # by itself, which is no press
    step(host, 20)
    assert pressed(host, 3) == 2                                          # an input with no cue starts nothing
    assert pressed(host, 1) == 1 and host.cues()["remaining"] == pytest.approx(INTRO / 10, abs=FRAME)
    assert pressed(host, 2) == 2
    tell(host, "/lumensynth/r1/preview", 1)
    tell(host, "/lumensynth/r1/take")
    step(host, 1)
    assert host.cues()["current"] == 1 and value(host, "r1", "program") == 1       # and so does a Take


@pytest.mark.parametrize("restart", [True, False])
def test_a_take_to_the_running_cues_own_input_starts_it_again_only_with_restart_same_and_it_still_runs_on(host, clips, restart):
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}])
    patch["instances"][3]["params"].update(quantize="immediate", restart_same=restart)
    show(host, clips, patch, off_air="stop")
    decoded(host, "m1")
    assert pressed(host, 1) == 1
    step(host, 20)
    before = host.cues()["remaining"]
    tell(host, "/lumensynth/r1/preview", 1)
    tell(host, "/lumensynth/r1/take")
    step(host, 1)
    assert host.cues()["current"] == 1
    assert host.cues()["remaining"] == pytest.approx(INTRO / 10 if restart else before - FRAME, abs=1.5 * FRAME)
    step(host, 5 * INTRO)
    assert host.cues()["current"] == 2                                    # and its loop follows it as before


def test_a_go_replaces_a_cut_still_waiting_for_its_bar(host, clips):
    show(host, clips)
    tell(host, "/lumensynth/r1/program", 3)             # the rig's quantize: the next bar
    tell(host, GO)
    step(host, 30)
    assert host.clock.beat >= 1 and value(host, "r1", "program") == 1
    host.set_time(host.time + 5)
    host.run_frame()
    assert value(host, "r1", "program") != 3


def test_a_buttons_release_starts_nothing(host, clips):
    show(host, clips)
    for args in ([1.0], [0.0], [False]):
        assert tell(host, GO, *args)
    step(host, 1)
    assert host.cues()["current"] == 1


def test_a_cue_added_after_the_running_one_is_removed_isnt_running(host, clips):
    show(host, clips)
    listed = host.patch()["cue_lists"][0]["cues"]
    for left in (listed[:1], []):
        tell(host, cues.ADDRESS + "start", 2) if left else tell(host, GOTO, 1)
        step(host, 1)
        assert host.cues()["current"]
        host.apply_edits([{"op": "set_cues", "cues": left}])
        step(host, 1)
        host.apply_edits([{"op": "set_cues", "cues": [*left, {"media": "m2", "end": "loop"}]}])
        step(host, 1)
        assert host.cues()["current"] == 0 and host.cues()["next"] == len(left) + 1


def test_a_cue_is_started_by_its_id_wherever_it_is_in_the_list(host, clips):
    show(host, clips)
    listed = host.patch()["cue_lists"][0]["cues"]
    host.midi_map.learn(cues.ADDRESS + "start", [2])
    host.midi_map.cancel()
    host.apply_edits([{"op": "set_cues", "cues": listed[::-1]}])
    assert tell(host, cues.ADDRESS + "start", 2) and not tell(host, cues.ADDRESS + "start", 9)
    step(host, 1)
    assert host.cues()["current"] == 1 and value(host, "r1", "program") == 2


def test_a_sound_file_stops_when_its_cue_is_left(host, clips, tmp_path, monkeypatch):
    monkeypatch.setattr(MediaService, "audio_factory", FakeStream)
    show(host, (make_wav(str(tmp_path / "bed.wav"), 1.0), clips[1]), ends=("loop", "loop"))
    step(host, 2)
    assert value(host, "m1", "playing") is False        # lined up, not heard yet
    tell(host, GO)
    step(host, 3)
    assert value(host, "m1", "playing") is True
    tell(host, GO)
    step(host, 2)
    assert value(host, "m1", "playing") is False and value(host, "m2", "playing") is True


# ---------------------------------------------------------------- the pane

def until(page, expression, wanted, seconds=15):
    end = time.monotonic() + seconds
    while (got := page.evaluate(expression)) != wanted:
        assert time.monotonic() < end, f"{expression}: {got!r}, not {wanted!r}"
        time.sleep(0.05)


@pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time (#918)")
@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_the_pane_builds_the_list_and_go_runs_the_intro_into_the_loop(tmp_path, clips, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    app = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
              feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
              oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=20, advertise=False)
    app.start()
    try:
        patch = rig()
        for inst, clip in zip(patch["instances"], clips):
            inst["params"] = {"file": clip}
        (tmp_path / "cues.json").write_text(json.dumps(patch), encoding="utf-8")
        assert app.open_patch_file(str(tmp_path / "cues.json"))["ok"]
        assert app.edit_layout({"op": "show", "pane": "cues"})["ok"]
        with page_probe.Browser(app.url, gpu=False) as page:
            page_probe.settle(page, 5)
            button = "[...document.querySelectorAll('#cues button')].find(b => b.textContent === '{}')".format
            marks = "[...document.querySelectorAll('#cues .cue-row .mark')].map(m => m.textContent).join()"
            until(page, f"!!({button('Add cue')}) && !{button('Add cue')}.disabled", True)
            assert page.evaluate(f"{button('Go')}.disabled") is True
            page.evaluate(f"{button('Add cue')}.click()")
            until(page, marks, "NEXT")
            page.evaluate(f"{button('Add cue')}.click()")
            until(page, marks, "NEXT,")
            chosen = "[...document.querySelectorAll('#cues select')].map(s => s.selectedOptions[0].textContent).join()"
            assert page.evaluate(chosen) == "Intro (intro.avi),Next cue,Loop (loop.avi),Loop"
            page.evaluate("(() => { const n = document.querySelector('#cues input[type=text]'); n.value = 'Opener'; n.onchange();"
                          " [...document.querySelectorAll('#cues select.end')][1].onchange(); })()")     # two edits at once
            until(page, "[...document.querySelectorAll('#cues input[type=text]')].map(n => n.value).join()", "Opener,")
            page.evaluate(f"{button('Go')}.click()")
            until(page, marks, "RUNNING,NEXT")
            until(page, marks, ",RUNNING")                  # a second later, by itself
            until(page, f"{button('Go')}.disabled", True)   # the end of the list
            page.evaluate(f"{button('Back')}.click()")
            until(page, marks, "RUNNING,NEXT")
            page.evaluate("document.querySelector('#cues button[title^=\\'Remove this cue\\']').click()")
            until(page, marks, "NEXT")
            # a clip that reaches two Bus routers: one is picked in its row, which is marked until then
            two = two_routers({"id": 1, "media": "m1", "end": "next"})
            two["instances"][:2] = patch["instances"][:2]       # with their files
            (tmp_path / "two.json").write_text(json.dumps(two), encoding="utf-8")
            assert app.open_patch_file(str(tmp_path / "two.json"))["ok"]
            picker = "[...document.querySelectorAll('#cues select.router')].map(s => [...s.options].map(o => o.textContent + (o.selected ? '*' : '')).join()).join('|')"
            until(page, picker, "Pick a Bus router*,Side A,Side B")
            until(page, "document.querySelector('#cues .problem').textContent.includes('pick one')", True)
            page.evaluate("(() => { const s = document.querySelector('#cues select.router'); s.value = 'r2'; s.onchange(); })()")
            until(page, picker, "Side A,Side B*")
            until(page, "document.querySelector('#cues .problem').textContent", "")
            assert app.host.patch()["cue_lists"][0]["cues"] == [{"id": 1, "media": "m1", "router": "r2", "end": "next"}]
            # a list a newer version saved: what this one can't play shows, kept, with nothing to change in it
            (tmp_path / "newer.json").write_text(json.dumps({**patch, "cue_lists": newer()}), encoding="utf-8")
            assert app.open_patch_file(str(tmp_path / "newer.json"))["ok"]
            until(page, marks, "NEXT,,")
            seen = page.evaluate("[...document.querySelectorAll('#cues .cue-row')].map(r => [r.querySelector('button').disabled,"
                                 " [...r.querySelectorAll('select')].map(s => s.value), r.querySelector('.problem').textContent])")
            assert seen == [[False, ["m1", "next"], ""], [True, [], cues.UNKNOWN], [False, ["m2", "follow"], ""]]
            page.evaluate("document.querySelectorAll('#cues .cue-row')[2].querySelector('button[title=\\'Move up\\']').click()")
            until(page, "document.querySelectorAll('#cues .cue-row')[1].querySelectorAll('select').length", 2)
            assert [c["id"] for c in app.host.patch()["cue_lists"][0]["cues"]] == [1, 3, 2]
            app.host.apply_edits([{"op": "set_cues", "cues": [newer()[0]["cues"][2]]}])
        assert [c["media"] for c in app.host.patch()["cue_lists"][0]["cues"]] == ["m2"]
    finally:
        app.stop()
        app.join()


# ---------------------------------------------------------------- the web controller

@controller_browser.in_a_browser
def test_a_tap_on_the_controllers_lit_program_button_launches_the_cue_on_that_input(host, clips):
    """Input 1 is what a patch opens on, so its button is lit before the intro was ever played."""
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "loop"}, {"id": 2, "media": "m2", "end": "loop"}])
    patch["instances"][3]["params"].update(quantize="immediate", program=1)
    show(host, clips, patch)
    controller = web_controller.WebController(host, OscServer(host), "QNDRVR", title=lambda: "Show")
    assert controller.start(0, bind="127.0.0.1"), controller.error
    try:
        with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k=QNDRVR", size=(1024, 768), gpu=False) as page:
            def until(done):
                end = time.monotonic() + controller_browser.WAIT
                while not done():
                    assert time.monotonic() < end, host.cues()
                    step(host, 1)
                    time.sleep(0.02)
            until(lambda: page.evaluate("!!(window.__lumen && window.__lumen.root) && document.body.className === 'on'"))
            page.evaluate("(() => { const each = n => { if (n.type === 'RADIO' && / .*[/]r1[/]program /.test(n.props.tag)) window.row = n;"
                          " n.children.forEach(each); }; each(__lumen.root); return 0; })()")
            until(lambda: page.evaluate("row.vals.x") == 0)
            tap = "(() => {{ row.set('touch', true, 'touch'); row.set('x', {}, 'touch'); row.set('touch', false, 'touch'); return 0; }})()".format
            assert host.cues()["current"] == 0
            for n in (0, 1, 0):
                page.evaluate(tap(n))
                until(lambda n=n: host.cues()["current"] == n + 1 and page.evaluate("row.vals.x") == n)
    finally:
        controller.stop()


@controller_browser.in_a_browser
def test_go_and_back_put_on_a_page_from_the_library_run_the_list(host, clips):
    """No layout has them until they are added (the builder's Library, Cue list)."""
    show(host, clips, ends=("loop", "loop"))
    builder = layout_builder.Builder(host)
    builder.layout = layout = ServedLayout(
        lambda: touchosc_export.xml_for_patch(host.patch(), dict(host.graph.instances), "Show")[0],
        lambda: signature(host), arrange=builder.arrange, generated=lambda sig: sig[:-1])
    layout.refresh()
    controller = web_controller.WebController(host, OscServer(host), "QNDRVR", layout, builder=builder)
    assert controller.start(0, bind="127.0.0.1"), controller.error
    try:
        with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k=QNDRVR", size=(1060, 700), gpu=False) as page:
            def until(done, why):
                end = time.monotonic() + controller_browser.WAIT
                while not done():
                    assert time.monotonic() < end, (why, host.cues(), page.evaluate(controller_browser.STATE))
                    step(host, 1)
                    time.sleep(0.02)

            def click(selector):
                until(lambda: page.evaluate(f"!!document.querySelector({json.dumps(selector)})"), selector)
                page.evaluate(f"document.querySelector({json.dumps(selector)}).click()")
            until(lambda: page.evaluate("!!(window.__lumen && window.__lumen.root) && document.documentElement.classList.contains('can-edit')"), "no layout")
            find = """(() => { window.pressing = {}; const each = n => { for (const m of n.messages.OSC) if (m.send && m.path && /cues/.test(JSON.stringify(m.path)))
                pressing[JSON.stringify(m.path).includes('back') ? 'back' : 'go'] = n; n.children.forEach(each); };
                each(__lumen.root); return Object.keys(pressing).sort(); })()"""
            assert page.evaluate(find) == []
            click("#ebtn")
            until(lambda: page.evaluate("__lumen.builder.on && __lumen.builder.items.length > 0"), "never edited")
            click("#eaddb")
            click("#elist .eplace[data-key=cues]")
            assert page.evaluate("[...document.querySelectorAll('#elist .erow button:first-child')].map(b => b.textContent)") == ["Go", "Back"]
            for n in (1, 2):
                page.evaluate(f"document.querySelectorAll('#elist .erow button:first-child')[{n - 1}].click()")
                until(lambda n=n: page.evaluate(f"__lumen.builder.pending === 0 && __lumen.builder.items.filter(i => i.id.startsWith('added/')).length === {n}"), "never added")
            click("#edone")
            until(lambda: page.evaluate("!__lumen.builder.on") and page.evaluate(find) == ["back", "go"], "never on the page")
            for name, current in (("go", 1), ("go", 2), ("back", 1)):
                page.evaluate(f"(() => {{ for (const [x, down] of [[1, true], [0, false]]) {{ pressing.{name}.set('touch', down, 'touch'); pressing.{name}.set('x', x, 'touch'); }} return 0; }})()")
                until(lambda current=current: host.cues()["current"] == current, f"{name} never reached cue {current}")
                step(host, 10)                      # its release does nothing more
                assert host.cues()["current"] == current
    finally:
        controller.stop()
