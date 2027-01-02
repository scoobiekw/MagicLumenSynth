"""The page's poll (page_state.py, scoobiekw/MagicLumenSynth#508): the state kept between
polls and only what changed sent. A page that merges what it is sent must always have what
GET /api/state builds from nothing: a stale page is worse than a slow poll."""
import json
import os
import re
import socket
import statistics
import sys
import threading
import time
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import check_context  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import layout  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import page_state  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import store  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.page_state import Deltas  # noqa: E402
from lumensynth.page_state import Kept  # noqa: E402
from lumensynth.page_state import merged  # noqa: E402


# ---------------------------------------------------------------- Kept
class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def counted(calls, name, value=None):
    def build():
        calls.append(name)
        return value if value is not None else len(calls)
    return build


def poll_with(kept, changes=0, lists=0):
    kept.begin(changes, lists)
    return kept


def test_a_slow_part_is_built_again_only_when_something_says_it_changed_or_a_second_has_passed():
    clock, calls = Clock(), []
    kept = Kept(clock)
    assert poll_with(kept).slow("patch", counted(calls, "patch")) == 1
    kept.end()
    assert poll_with(kept).slow("patch", counted(calls, "patch")) == 1      # nothing said so: kept
    kept.end()
    assert poll_with(kept, changes=1).slow("patch", counted(calls, "patch")) == 2     # the host told its listeners
    kept.end()
    assert poll_with(kept, changes=1, lists=1).slow("patch", counted(calls, "patch")) == 3    # a page posted
    kept.end()
    clock.now += page_state.RECHECK                 # the safety net: whatever changed and told no one
    assert poll_with(kept, changes=1, lists=1).slow("patch", counted(calls, "patch")) == 4
    kept.end()
    assert kept.rebuilt == 4


def test_a_part_kept_under_what_it_was_built_from_is_built_again_only_when_that_differs():
    kept, calls = Kept(Clock()), []
    poll_with(kept)
    assert kept.memo("rows", ([1.0, 2.0], {}), counted(calls, "rows")) == 1
    assert kept.memo("rows", ([1.0, 2.0], {}), counted(calls, "rows")) == 1
    assert kept.memo("rows", ([1.0, 2.5], {}), counted(calls, "rows")) == 2
    assert kept.memo("rows", ([1.0, 2.0], {}), counted(calls, "rows")) == 3      # only the last is kept


def test_a_list_of_files_is_read_again_for_a_post_or_a_write_but_not_for_a_fader():
    clock, calls = Clock(), []
    kept = Kept(clock)
    for changes in range(5):                        # a fader moves: the host tells its listeners each time
        poll_with(kept, changes=changes, lists=0).listed("presets", counted(calls, "presets"))
        kept.end()
    assert calls == ["presets"]
    poll_with(kept, changes=5, lists=1).listed("presets", counted(calls, "presets"))
    kept.end()
    assert len(calls) == 2
    clock.now += page_state.RECHECK                 # a file put there by hand shows within a second
    poll_with(kept, changes=5, lists=1).listed("presets", counted(calls, "presets"))
    kept.end()
    assert len(calls) == 3
    poll_with(kept, changes=5, lists=1).listed("presets", counted(calls, "presets"), key="rescanned")
    assert len(calls) == 4


def test_a_yes_is_kept_until_its_key_or_the_gate_changes_and_a_no_only_while_nothing_does():
    """"unsaved": one edit makes it so, and no other edit but an undo (which opens the gate) or a save
    (its key) makes it saved again."""
    clock, calls, answer = Clock(), [], [False]
    kept = Kept(clock)

    def asked(changes, key=0, gate=0):
        value = poll_with(kept, changes=gate).latched("unsaved", key, changes, lambda: calls.append(1) or answer[0])
        kept.end()
        return value
    assert asked(1) is False and asked(1) is False and len(calls) == 1
    answer[0] = True
    assert asked(2) is True and asked(3) is True and asked(4) is True and len(calls) == 2       # a fader moves
    answer[0] = False
    assert asked(4, key=1) is False and len(calls) == 3                 # saved
    answer[0] = True
    assert asked(5, key=1) is True and len(calls) == 4
    answer[0] = False
    assert asked(5, key=1, gate=1) is False and len(calls) == 5         # an edit
    answer[0] = True
    assert asked(6, key=1, gate=1) is True
    answer[0] = False
    clock.now += page_state.RECHECK                                     # a fader put back where it was saved
    assert asked(6, key=1, gate=1) is False


def test_what_a_poll_that_built_the_slow_parts_did_not_ask_for_is_dropped():
    kept, calls = Kept(Clock()), []
    poll_with(kept).memo(("params", "gone"), 1, counted(calls, "gone"))
    kept.end()
    poll_with(kept).memo(("params", "here"), 1, counted(calls, "here"))     # not opened: nothing dropped
    kept.end()
    poll_with(kept).memo(("params", "gone"), 1, counted(calls, "gone"))
    kept.end()
    assert calls == ["gone", "here"]
    poll_with(kept, changes=1).memo(("params", "here"), 1, counted(calls, "here"))
    kept.end()
    poll_with(kept, changes=1).memo(("params", "gone"), 1, counted(calls, "gone"))
    assert calls == ["gone", "here", "gone"]


def test_fresh_keeps_nothing():
    fresh, calls = page_state.Fresh(), []
    fresh.begin(0, 0)
    for _ in range(2):
        fresh.slow("a", counted(calls, "a"))
        fresh.memo("b", 1, counted(calls, "b"))
        fresh.listed("c", counted(calls, "c"))
        fresh.latched("d", 1, 1, counted(calls, "d"))
    fresh.end()
    assert calls == ["a", "b", "c", "d"] * 2


# ---------------------------------------------------------------- Deltas
def state_of(**over):
    return {"frame": 1, "graph": {"instances": ["a", "b"]}, "clock": {"beat": 0.5},
            "instances": [{"id": "a", "name": "A", "params": [{"id": "x", "value": 1.0}]},
                          {"id": "b", "name": "B", "params": []}], **over}


def test_a_page_is_sent_everything_first_and_then_only_what_changed():
    deltas = Deltas()
    assert deltas.update(state_of())
    first = deltas.since(None)
    assert first["full"] and set(first["parts"]) == {"frame", "graph", "clock"}
    assert first["order"] == ["a", "b"] and set(first["instances"]) == {"a", "b"}
    assert not deltas.update(state_of())                    # built again, equal: nothing changed
    same = deltas.since(first["since"])
    assert same == {"since": first["since"], "full": False, "parts": {}, "gone": [], "instances": {}}
    thumb = state_of()
    thumb["instances"][1]["thumb_frame"] = 7                 # sent apart from its module's entry
    assert deltas.update(thumb)
    d = deltas.since(first["since"])
    assert d["instances"] == {} and d["thumbs"] == {"b": 7} and merged(merged(None, first)[1], d)[0] == thumb
    first = d
    moved = state_of(frame=2)
    moved["instances"][0]["params"][0]["value"] = 2.0
    assert deltas.update(moved)
    d = deltas.since(first["since"])
    assert d["parts"] == {"frame": 2} and list(d["instances"]) == ["a"] and "order" not in d
    assert d["instances"]["a"]["params"][0]["value"] == 2.0
    assert d["since"] != first["since"]


def test_a_page_several_polls_behind_gets_every_change_since_its_own():
    deltas = Deltas()
    deltas.update(state_of())
    slow_page = deltas.since(None)["since"]
    deltas.update(state_of(frame=2))
    deltas.since(slow_page)                                 # another window's poll takes nothing away
    deltas.update(state_of(frame=2, clock={"beat": 0.75}))
    assert deltas.since(slow_page)["parts"] == {"frame": 2, "clock": {"beat": 0.75}}


def test_a_token_that_is_not_this_apps_or_is_from_its_future_gets_everything():
    deltas, other = Deltas(), Deltas()
    deltas.update(state_of())
    other.update(state_of())
    for token in ("", "nonsense", other.since(None)["since"], f"{deltas.boot}.999", f"{deltas.boot}.-1", f"{deltas.boot}.",
                  f"{deltas.boot}.\u00b2", f"{deltas.boot}." + "9" * 5000):
        d = deltas.since(token)
        assert d["full"] and set(d["instances"]) == {"a", "b"}, token


def test_instances_added_removed_and_reordered_and_keys_that_go_reach_the_page():
    deltas, kept = Deltas(), None
    steps = [state_of(),
             state_of(instances=[{"id": "b", "name": "B", "params": [], "thumb_frame": 4}]),    # a removed
             state_of(instances=[{"id": "b", "name": "B", "params": []}, {"id": "a", "name": "A again", "params": []}]),
             state_of(instances=[{"id": "a", "name": "A again", "params": []}, {"id": "b", "name": "B", "params": []}]),
             {"host_error": "no GL", "instances": [], "frame": 3},                               # most keys go
             state_of()]
    token = None
    for state in steps:
        deltas.update(state)
        d = json.loads(json.dumps(deltas.since(token)))      # as the page gets it
        token = d["since"]
        page, kept = merged(kept, d)
        assert page == state
    assert set(kept["instances"]) == {"a", "b"}


def test_the_page_merges_what_it_is_sent_as_merged_does():
    """page.html's stateFrom, run under Node on the same deltas."""
    deltas, sent, want = Deltas(), [], []
    token = None
    for state in (state_of(), state_of(frame=2), state_of(instances=[{"id": "b", "name": "B", "params": [], "thumb_frame": 9}]),
                  {"host_error": "no GL", "instances": [], "frame": 3}, state_of(frame=4)):
        deltas.update(state)
        d = deltas.since(token)
        token = d["since"]
        sent.append(d)
        want.append(state)
    sent.append(Deltas().since(token))                      # the app started again: everything, of nothing
    want.append({"instances": []})
    got = node(page_code("stateFrom") + f"""
let kept = null;
const out = [];
for (const d of {json.dumps(sent)}) {{ kept = stateFrom(kept, d); out.push([kept.state, kept.since, Object.keys(kept.instances)]); }}
console.log(JSON.stringify(out));
""")
    assert [g[0] for g in got] == want
    assert [g[1] for g in got] == [d["since"] for d in sent]
    assert got[2][2] == ["b"] and got[3][2] == []           # entries of instances that are gone aren't kept


def test_the_page_asks_for_what_changed_since_its_last_poll():
    poll = re.search(r"^async function poll\(\) \{.*?^\}$", page_source.page_text(), re.S | re.M).group(0)
    assert '"/api/state?since="' in poll and "stateFrom(polled" in poll and "render(polled.state)" in poll


# ---------------------------------------------------------------- the app
def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Page:
    """A page polling an app in this process: what it has after each poll, merged as the page does."""

    def __init__(self, app):
        self.app, self.kept, self.token, self.state, self.last = app, None, None, None, None

    def poll(self):
        self.last = json.loads(json.dumps(self.app.poll_state(self.token)))     # as it crosses HTTP
        self.token = self.last["since"]
        self.state, self.kept = merged(self.kept, self.last)
        return self.state


MOVING = ("fps", "osc", "resolume")         # read from other threads' counters and the wall clock


def still(state):
    return json.loads(json.dumps({k: v for k, v in state.items() if k not in MOVING}))


def check(app, *pages):
    """Every page's next poll gives exactly the state built from nothing: with the frames held, so
    nothing moves between the two."""
    app.on_frame_thread(lambda: None)                       # what was asked for has landed in a frame
    app.on_frame_thread(lambda: None)
    with app.host.lock:
        want = still(app.state())
        for page in pages:
            assert still(page.poll()) == want
    return want


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    check_context(330)
    folder = str(tmp_path_factory.mktemp("settings"))
    before = os.environ.get("LUMENSYNTH_CONFIG_DIR")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
    settings.write_thumbnails(folder, {"on_air": True})    # the thumbnails' tests: the rig has an Output on air
    a = App(folder, (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=30, advertise=False)
    a.start()
    for _ in range(5):          # another test process can take the free port before the app binds it (#542)
        if a.osc.port is not None:
            break
        a.osc.start(free_port(socket.SOCK_DGRAM))
    assert a.osc.port is not None, a.osc.error
    try:
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


@pytest.fixture
def no_net(app):
    """The app's poll without the once-a-second safety net: only what says "changed" rebuilds the
    slow parts, so a test proves that it does say so."""
    clock = Clock()
    app._kept, app._deltas = Kept(clock), Deltas()
    yield clock
    app._kept, app._deltas = Kept(), Deltas()


def post(app, path, body):
    req = urllib.request.Request(app.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def get(app, path):
    with urllib.request.urlopen(app.url + path, timeout=30) as r:
        return json.loads(r.read())


def param(state, iid, pid):
    return next(p for i in state["instances"] if i["id"] == iid for p in i["params"] if p["id"] == pid)


def test_the_first_poll_is_the_whole_state_and_the_next_only_what_moves(app, no_net):
    page = Page(app)
    check(app, page)
    assert page.last["full"] and len(page.last["instances"]) == len(page.state["instances"])
    time.sleep(0.2)                                         # frames run
    rebuilt = app._kept.rebuilt
    check(app, page)
    assert not page.last["full"] and "order" not in page.last
    assert "frame" in page.last["parts"]
    for slow in ("graph", "layout", "triggers", "patches", "group_library", "canvas", "perform", "mappings"):
        assert slow not in page.last["parts"], slow
    assert app._kept.rebuilt == rebuilt                     # the slow parts weren't built again


def test_a_parameter_set_from_the_page_reaches_every_window(app, no_net):
    main, pane = Page(app), Page(app)
    check(app, main, pane)
    assert app.control("/lumensynth/pattern1/spacing/norm", [0.25])["ok"]
    want = check(app, main, pane)
    assert param(want, "pattern1", "spacing")["norm"] == pytest.approx(0.25)
    assert list(main.last["instances"]) == ["pattern1"] == list(pane.last["instances"])     # and only that module is sent
    assert "graph" not in main.last["parts"]


def test_a_box_added_and_selected_as_a_poll_is_read_is_named_only_once_it_is_listed(app, no_net, monkeypatch):
    """The page follows a selection once: named in a state without its box, it was lost (#963)."""
    was, added, polls = app.outputs, [], threading.current_thread()

    def outputs(host):                                      # read after the boxes are, before the rest
        if not added and threading.current_thread() is polls:       # the frame thread asks too, and would wait for itself
            added.append(app.edit([{"op": "add_instance", "instance": {"module": "pattern", "id": "late1"}}]))
            assert app.select("late1")["ok"]
        return was(host)
    page = Page(app)
    monkeypatch.setattr(app, "outputs", outputs)
    try:
        for _ in range(2):
            page.poll()
            named, listed = page.state["selection"]["instance"], [i["id"] for i in page.state["instances"]]
            assert named != "late1" or "late1" in listed
        assert added[0]["ok"] and named == "late1"
    finally:
        assert app.edit([{"op": "remove_instance", "id": "late1"}])["ok"]


def test_a_parameter_set_over_osc_reaches_the_page(app, no_net):
    page = Page(app)
    check(app, page)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as controller:
        controller.sendto(build_message("/lumensynth/pattern1/spacing/norm", 0.75), ("127.0.0.1", app.osc.port))
    end = time.monotonic() + 10
    while param(check(app, page), "pattern1", "spacing")["norm"] != pytest.approx(0.75):
        assert time.monotonic() < end
        time.sleep(0.02)


def test_a_fader_moving_builds_no_slow_part_again_and_the_page_has_every_value(app, no_net):
    """It built the patch, the node graph and the menus at every poll for as long as it moved."""
    page = Page(app)
    assert app.control("/lumensynth/pattern1/spacing/norm", [0.1])["ok"]
    check(app, page)
    rebuilt = app._kept.rebuilt
    for n in range(2, 8):
        assert app.control("/lumensynth/pattern1/spacing/norm", [n / 10])["ok"]
        state = check(app, page)
        assert param(state, "pattern1", "spacing")["norm"] == pytest.approx(n / 10) and state["unsaved"]
        assert "graph" not in page.last["parts"] and "triggers" not in page.last["parts"]
    assert app._kept.rebuilt == rebuilt
    assert app.control("/lumensynth/pattern1/angle/mod/shape", ["sine"])["ok"]      # more than a value
    check(app, page)
    assert app._kept.rebuilt == rebuilt + 1
    assert app.control("/lumensynth/pattern1/angle/mod/shape", ["off"])["ok"]
    check(app, page)


def test_a_value_the_frame_thread_moves_without_telling_anyone_reaches_the_page(app, no_net):
    """An Auto's fade, a PTZ camera's readback and a plugin set values with no word to the host's
    listeners: values are read at every poll. That the patch is now unsaved is a slow part
    (page_state), so it shows once the safety net rebuilds them (#542: run alone, the patch was
    saved until then)."""
    page = Page(app)
    check(app, page)
    inst = app.host.graph.instances["pattern2"]
    with app.host.lock:
        was = inst.values.targets["spacing"]
        inst.values.targets["spacing"] = inst.manifest.parameter("spacing").range[1]
    try:
        app.on_frame_thread(lambda: None)
        app.on_frame_thread(lambda: None)
        with app.host.lock:
            want, got = still(app.state()), still(page.poll())
        assert {k: v for k, v in got.items() if k != "unsaved"} == {k: v for k, v in want.items() if k != "unsaved"}
        assert param(want, "pattern2", "spacing")["norm"] == pytest.approx(1.0)
        assert list(page.last["instances"]) == ["pattern2"]
        no_net.now += page_state.RECHECK                        # no one said so: the safety net
        assert check(app, page)["unsaved"]
    finally:
        with app.host.lock:
            inst.values.targets["spacing"] = was


def test_a_modulated_value_moves_at_every_poll(app, no_net):
    page = Page(app)
    assert app.control("/lumensynth/pattern1/angle/mod/shape", ["sine"])["ok"]
    assert app.control("/lumensynth/pattern1/angle/mod/depth", [0.5])["ok"]
    try:
        seen = set()
        for _ in range(4):
            seen.add(param(check(app, page), "pattern1", "angle")["live"])
            time.sleep(0.1)
        assert len(seen) > 1
    finally:
        assert app.control("/lumensynth/pattern1/angle/mod/shape", ["off"])["ok"]
    assert "mod" not in param(check(app, page), "pattern1", "angle")


def test_a_graph_edit_its_undo_and_a_rename_reach_the_page(app, no_net):
    page = Page(app)
    before = check(app, page)
    done = app.edit([{"op": "add_instance", "instance": {"module": "pattern", "position": [40, 900]}}])
    assert done["ok"]
    added = check(app, page)
    new = [i["id"] for i in added["instances"] if i["id"] not in {b["id"] for b in before["instances"]}]
    assert len(new) == 1 and "order" in page.last and new[0] in page.last["instances"]
    assert new[0] in [b["id"] for b in added["graph"]["instances"]]
    assert app.edit([{"op": "rename", "id": new[0], "name": "Renamed"}])["ok"]
    assert next(i for i in check(app, page)["instances"] if i["id"] == new[0])["name"] == "Renamed"
    assert app.edit([{"op": "undo"}])["ok"] and app.edit([{"op": "undo"}])["ok"]
    after = check(app, page)
    assert [i["id"] for i in after["instances"]] == [i["id"] for i in before["instances"]]
    assert new[0] not in page.kept["instances"]
    assert after["history"]["redo"] and after["graph"] == before["graph"]


def test_an_undo_over_osc_reaches_the_page(app, no_net):
    page = Page(app)
    assert app.edit([{"op": "place", "id": "pattern1", "position": [10, 700]}])["ok"]
    moved = check(app, page)
    assert next(b for b in moved["graph"]["instances"] if b["id"] == "pattern1")["position"] == [10, 700]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as controller:
        controller.sendto(build_message("/lumensynth/undo"), ("127.0.0.1", app.osc.port))
    end = time.monotonic() + 10
    while next(b for b in check(app, page)["graph"]["instances"] if b["id"] == "pattern1")["position"] == [10, 700]:
        assert time.monotonic() < end
        time.sleep(0.02)


def test_a_patch_opened_and_a_patch_saved_reach_the_page(app, no_net):
    page = Page(app)
    check(app, page)
    assert post(app, "/api/patch/save", {"name": "Kept for 508"})["ok"]
    saved = check(app, page)
    assert "Kept for 508" in saved["patches"] and saved["patch_name"] == "Kept for 508" and not saved["unsaved"]
    assert app.control("/lumensynth/pattern1/spacing/norm", [0.6])["ok"]
    assert check(app, page)["unsaved"]
    opened = post(app, "/api/patch/open", {"name": "Starter rig", "bundled": True})
    assert opened["ok"]
    after = check(app, page)
    assert not after["unsaved"] and page.last["instances"]      # a new graph: every module is sent again
    assert post(app, "/api/patch/new", {})["ok"]
    check(app, page)
    assert post(app, "/api/patch/open", {"name": "Kept for 508"})["ok"]
    assert check(app, page)["patch_name"] == "Kept for 508"


def test_a_preset_saved_over_osc_or_by_hand_reaches_the_page(app, no_net):
    page = Page(app)
    check(app, page)
    assert app.control("/lumensynth/pattern1/preset/save", ["Poll 508"])["ok"]
    saved = check(app, page)
    for iid in ("pattern1", "pattern2"):                    # every instance of the module lists it
        assert "Poll 508" in next(i for i in saved["instances"] if i["id"] == iid)["presets"]
    library = app.host.presets.library("pattern")
    with open(os.path.join(library.folder, "By hand.json"), "w", encoding="utf-8") as f:
        json.dump(store.read_json(os.path.join(library.folder, "Poll 508.json")), f)
    app.on_frame_thread(lambda: None)
    assert "By hand" not in next(i for i in page.poll()["instances"] if i["id"] == "pattern1")["presets"]
    no_net.now += page_state.RECHECK                        # no one said so: the safety net lists it
    assert "By hand" in next(i for i in check(app, page)["instances"] if i["id"] == "pattern1")["presets"]


def test_a_change_nothing_tells_of_shows_within_a_second(app, no_net):
    """The safety net: a slow part changed with no word to anyone is a second late, never missed."""
    page = Page(app)
    check(app, page)
    with app.host.lock:
        app.host.graph.instances["pattern1"].name = "Changed behind everyone's back"
    try:
        app.on_frame_thread(lambda: None)
        assert next(i for i in page.poll()["instances"] if i["id"] == "pattern1")["name"] != "Changed behind everyone's back"
        no_net.now += page_state.RECHECK
        assert next(i for i in check(app, page)["instances"] if i["id"] == "pattern1")["name"] == "Changed behind everyone's back"
    finally:
        with app.host.lock:
            app.host.graph.instances["pattern1"].name = "Pattern A"
        no_net.now += page_state.RECHECK
        check(app, page)


def test_a_pane_moved_a_box_selected_and_the_interface_size_reach_the_page(app, no_net):
    page = Page(app)
    before = check(app, page)
    assert post(app, "/api/select", {"instance": "pattern2"})["ok"]
    assert check(app, page)["selection"]["instance"] == "pattern2"
    assert post(app, "/api/last_preview", {"instance": "pattern2"})["ok"]
    assert check(app, page)["last_preview"] == "pattern2"
    hidden = next(r for r in (app.edit_layout({"op": "hide", "pane": p}) for p in layout.PANE_NAMES) if r["ok"])
    assert check(app, page)["layout"] == hidden["layout"] != before["layout"]
    assert "layout" in page.last["parts"]
    assert app.edit_layout({"op": "reset"})["ok"]
    check(app, page)


def test_the_plain_state_and_the_poll_are_both_served(app):
    whole = get(app, "/api/state")
    assert "since" not in whole and whole["instances"] and whole["graph"]["instances"]
    first = get(app, "/api/state?since=")
    assert first["full"] and len(first["instances"]) == len(whole["instances"])
    state, _ = merged(None, first)
    assert [i["id"] for i in state["instances"]] == [i["id"] for i in whole["instances"]]
    assert state["graph"] == whole["graph"] and state["layout"] == whole["layout"]
    again = get(app, "/api/state?since=" + first["since"])
    assert not again["full"] and len(json.dumps(again)) < len(json.dumps(first)) / 10


def test_a_patch_saved_to_a_file_is_unsaved_no_longer_at_the_next_poll(app, no_net, tmp_path):
    """File > Save to a file comes from the app's window, not as a post, and tells no listener."""
    page = Page(app)
    assert app.control("/lumensynth/pattern2/spacing/norm", [0.15])["ok"]
    assert check(app, page)["unsaved"]
    app.host.save_patch(str(tmp_path / "kept.json"))
    assert not check(app, page)["unsaved"]


def test_a_post_that_only_asks_does_not_build_the_slow_parts_again(app, no_net):
    page = Page(app)
    check(app, page)
    rebuilt = app._kept.rebuilt
    assert post(app, "/api/shader_thumbs", {"ids": []})["ok"]
    post(app, "/api/scan", {})
    assert post(app, "/api/control", {"address": "/lumensynth/nothing/there", "args": []})["ok"] is False
    check(app, page)
    assert app._kept.rebuilt == rebuilt
    assert post(app, "/api/select", {"instance": "pattern1"})["ok"]
    check(app, page)
    assert app._kept.rebuilt == rebuilt + 1


def test_a_moving_picture_resends_no_module_only_the_thumbnails_frames(app, no_net):
    """With a picture that moves every thumbnail is new at every poll: their frames are sent
    apart, in a few bytes, not each module's whole entry."""
    deadline = time.monotonic() + 10                        # the first thumbnails come a few frames
    while not app._images and time.monotonic() < deadline:  # after the app starts (#542: run alone,
        app.on_frame_thread(lambda: None)                   # none had come yet)
    page = Page(app)
    before = check(app, page)
    frames = {i["id"]: i["thumb_frame"] for i in before["instances"]}
    assert max(frames.values()) >= 0
    with app.host.lock:
        app._images = {k: (image, frame + 1) for k, (image, frame) in app._images.items()}
    after = check(app, page)
    assert {i["id"]: i["thumb_frame"] for i in after["instances"]} != frames
    assert page.last["instances"] == {} and set(page.last["thumbs"]) == set(frames)
    check(app, page)
    assert "thumbs" not in page.last


@pytest.mark.timing
def test_an_unchanged_poll_costs_a_fraction_of_building_the_state(app):
    """#508: the state took about 11 ms of Python ten times a second; an unchanged poll is to cost
    under 1 ms on the maintainer's PC (the pull request has the figures). Here, on any computer:
    under a third of building it all.

    Timed in turns, a poll then (every fifth) a whole state, so a busy machine slows both alike,
    and each by the fastest tenth of its times: load only adds time, so the fast end is the work
    itself. A third, not the fifth this had at first (#521): part of an unchanged poll is fixed
    (the clock, meters, statuses and every value are read at every poll), so on CI's slow Linux
    runner the whole state cost only about five polls and the medians missed the fifth by a few
    percent. The maintainer's PC: about 8 polls. A poll that rebuilt the state (state() without
    its Kept) cost 1.1 of them, so a broken cache still misses the third by a wide margin."""
    page = Page(app)
    page.poll()
    whole, unchanged = [], []
    for i in range(150):
        t = time.perf_counter()
        json.dumps(app.poll_state(page.token))
        unchanged.append(time.perf_counter() - t)
        if i % 5 == 0:                  # building it all costs more: a fifth as many of those
            t = time.perf_counter()
            json.dumps(app.state())
            whole.append(time.perf_counter() - t)
        time.sleep(0.01)
    fast_unchanged, fast_whole = (statistics.quantiles(xs, n=10)[0] for xs in (unchanged, whole))
    assert fast_unchanged < fast_whole / 3, (fast_unchanged, fast_whole)
