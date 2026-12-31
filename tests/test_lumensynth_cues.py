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

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import cues  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import layout as layout_module  # noqa: E402
from lumensynth import menu as menu_module  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402
from test_lumensynth_media import srgb_encode  # noqa: E402
from test_lumensynth_media_transport import free_port  # noqa: E402

GO, BACK, GOTO, RESET = (cues.ADDRESS + w for w in ("go", "back", "goto", "reset"))
FRAME = 1 / 50                      # the host's frames: five to one of the clips'
INTRO, LOOP = 10, 5                 # the clips' frames


# ---------------------------------------------------------------- the list alone

class FakeDeck:
    def __init__(self):
        self.did, self.finished, self.broken = [], set(), set()

    def start(self, media):
        self.did.append(("start", media))

    def line_up(self, media):
        self.did.append(("line up", media))

    def go_round(self, media, on):
        self.did.append(("loop" if on else "once", media))

    def over(self, media, dt):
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


# ---------------------------------------------------------------- the patch's "cues" field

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
    assert patch["cues"] == [{"id": 2, "media": "m1", "end": "next", "name": "Opener"}, {"id": 1, "media": "m2", "end": "loop"}]
    for wrong in (None, [{"media": "m1", "end": "explode"}], [{"end": "next"}], [{"media": "gone", "end": "next"}]):
        with pytest.raises(ManifestError):
            edits.apply(rig(), [{"op": "set_cues", "cues": wrong}])
    assert "cues" not in edits.apply(patch, [{"op": "set_cues", "cues": []}])
    assert "set_cues" in edits.IN_PLACE and graph_history.label(rig(), [{"op": "set_cues", "cues": []}]) == "Change the cues"


def test_removing_a_media_takes_its_cues():
    patch = rig(cues=[{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}])
    assert edits.apply(patch, [{"op": "remove_instance", "id": "m1"}])["cues"] == [{"id": 2, "media": "m2", "end": "loop"}]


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


def test_an_intro_runs_straight_into_a_loop_with_no_frame_missed_or_held(host, clips):
    """Every host frame's picture, from Go: five of each of the intro's frames, then the loop's round and round."""
    show(host, clips)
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
    assert value(host, "r1", "program") == 2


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
    assert "cues" not in before and host.patch() == before
    assert not [a for a, _ in host.controls() if a.startswith(cues.ADDRESS)]
    assert not [t for t in host.triggers() if t["address"].startswith(cues.ADDRESS)]


def test_a_saved_list_a_rename_undo_and_the_feedback(host, clips):
    show(host, clips)
    listed = host.patch()["cues"]
    assert listed == [{"id": 1, "media": "m1", "end": "next"}, {"id": 2, "media": "m2", "end": "loop"}]
    assert {t["address"] for t in host.triggers()} >= {GO, BACK, RESET}
    host.midi_map.learn(GO)                             # as the pane's MIDI button asks
    host.midi_map.cancel()
    host.apply_edits([{"op": "set_cues", "cues": listed[:1]}])
    assert host.history()["undo"] == "Change the cues"
    host.undo()
    assert host.patch()["cues"] == listed
    tell(host, GO)
    step(host, 1)
    sent = dict(host.controls())
    assert sent[cues.ADDRESS + "current"] == [1] and sent[cues.ADDRESS + "next"] == [2]
    host.rename_instance("m2", "walkin")
    assert host.patch()["cues"][1]["media"] == "walkin"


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
            page.evaluate(f"{button('Go')}.click()")
            until(page, marks, "RUNNING,NEXT")
            until(page, marks, ",RUNNING")                  # a second later, by itself
            until(page, f"{button('Go')}.disabled", True)   # the end of the list
            page.evaluate(f"{button('Back')}.click()")
            until(page, marks, "RUNNING,NEXT")
            page.evaluate("[...document.querySelectorAll('#cues .cue-row button')].find(b => b.textContent === '×').click()")
            until(page, marks, "NEXT")
        assert [c["media"] for c in app.host.patch()["cues"]] == ["m2"]
    finally:
        app.stop()
        app.join()
