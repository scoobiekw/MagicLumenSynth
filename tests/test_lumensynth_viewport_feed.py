"""A Viewport Out's feed (#976): what its Send over (`send_over`) says it sends over (this
computer's own system, Spout or Syphon; NDI; OMT; or nothing), beside its projector window; On and
off cover both. Through the headless Host, and the app's state through its HTTP API, with stand-ins
for the senders and for GLFW: nothing is sent and no window opens on any screen. The GL tests skip
without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_outputs import Sender  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_projectors import PJ  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 64, 48
OWN = {"win32": "spout", "darwin": "syphon"}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Stream(Sender):
    """An NDI or OMT stream as sends.PackedSender behaves: while nobody receives it, it sends
    nothing and says it is waiting."""

    def __init__(self, system, name, senders):
        super().__init__(system, name)
        self.senders = senders

    @property
    def waiting(self):
        return not self.senders.received

    def send(self, texture):
        if not self.waiting:
            super().send(texture)


class Streams(Senders):
    received = False

    def __call__(self, system, name):
        sender = Stream(system, name, self) if system in ("ndi", "omt") else Sender(system, name)
        self.opened.append(sender)
        return sender


def make_host(ctx, senders, platform="win32"):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=senders, platform=platform)


def with_projectors(host):
    """Projector windows as the app has them, on a stand-in for GLFW."""
    backend = Backend()
    host.sends.projectors.backend = backend
    host.sends.projectors.enabled = True
    return backend


def screen(window=True, monitor=PJ):
    return {**monitor._asdict(), "window": window}


def viewport(on=None, over=None, **held):
    """A patch: Markers into a Viewport Out, map1, sending as "Map 1". `on`: its stored screen;
    `over`: its Send over (None: none in the patch, as one saved before it); `held`: more of its
    mapping field."""
    params = {"sender": "Map 1"} if over is None else {"sender": "Map 1", "send_over": over}
    out = {"id": "map1", "module": "mapping", "params": params}
    if on is not None or held:
        out["mapping"] = {**mapping.default(), **({} if on is None else {"screen": on}), **held}
    return {"format": 3, "canvas": [W, H], "instances": [{"id": "src1", "module": "markers"}, out],
            "wires": [{"from": ["src1", "picture"], "to": ["map1", "picture1"]}]}


def turn(host, on):
    host.apply_edits([{"op": "map_on", "id": "map1", "on": on}])
    host.run_frame()


def held(host):
    return host.mapping("map1")["mapping"]


# ---------------------------------------------------------------- old patches

@pytest.mark.parametrize("platform", sorted(OWN))
def test_a_patch_without_send_over_sends_over_the_computers_own_system_under_the_same_name(ctx, platform):
    senders = Senders()
    with make_host(ctx, senders, platform) as host:
        host.load_patch(viewport())
        host.run_frame()
        assert host.graph.instances["map1"].values.targets["send_over"] == "host"
    assert [(s.system, s.name, len(s.frames)) for s in senders.opened] == [(OWN[platform], "Map 1", 1)]


def test_an_old_patch_with_its_window_closed_goes_on_sending(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        backend = with_projectors(host)
        host.load_patch(viewport(on=screen(window=False)))
        host.run_frame()
        assert backend.open_windows() == []
    assert [(s.system, len(s.frames)) for s in senders.opened] == [("spout", 1)]


# ---------------------------------------------------------------- the same viewport everywhere

def test_the_same_viewport_arrives_alike_on_a_screen_over_spout_and_over_ndi(ctx):
    got = {}
    for over, system in (("host", "spout"), ("ndi", "ndi")):
        senders = Senders()
        with make_host(ctx, senders) as host:
            backend = with_projectors(host)
            host.load_patch(viewport(on=screen(), over=over))
            host.run_frame()
            host.present()
            [window] = backend.open_windows()
            texture = window.drawn[-1]
            w, h = texture.size
            got[system] = np.frombuffer(texture.read(), np.uint8).reshape(h, w, 4)[::-1].copy()
        [sender] = senders.opened
        assert (sender.system, sender.name) == (system, "Map 1")
        np.testing.assert_array_equal(sender.frames[-1], got[system])
    np.testing.assert_array_equal(got["spout"], got["ndi"])
    assert got["spout"][..., :3].max() > 200                        # a picture, not black


# ---------------------------------------------------------------- the edit lock

@pytest.mark.parametrize("system", ["ndi", "omt"])
def test_an_ndi_or_omt_feed_with_a_receiver_engages_the_edit_lock(ctx, system):
    senders = Streams()
    with make_host(ctx, senders) as host:
        host.load_patch(viewport(over=system))
        host.run_frame()
        assert host.status()["outputs"]["map1"]["waiting"] == "a receiver"
        assert host.shown_outputs() == [] and not host.edit_lock()["locked"]
        senders.received = True                                     # one connects, late
        host.run_frame()
        assert [(s.system, len(s.frames)) for s in senders.opened] == [(system, 1)]      # and gets the frame
        assert host.shown_outputs() == ["map1"] and host.edit_lock()["locked"]


def test_the_computers_own_feed_does_not_engage_the_edit_lock(ctx):
    with make_host(ctx, Senders()) as host:
        host.load_patch(viewport())
        host.run_frame()
        assert host.shown_outputs() == [] and not host.edit_lock()["locked"]


# ---------------------------------------------------------------- changing it on air

def test_another_system_on_air_opens_its_sender_closes_the_old_one_and_rebuilds_nothing(ctx):
    senders = Streams()
    senders.received = True
    with make_host(ctx, senders) as host:
        host.load_patch(viewport(over="ndi"))
        host.run_frame()
        assert host.edit_lock()["locked"]
        graph, compiles = host.graph, host.status()["compiles"]
        for over in ("omt", "host", "nothing", "ndi"):
            assert host.apply_control_message("/lumensynth/map1/send_over", [over])
            host.run_frame()
            want = {"omt": ["omt"], "host": ["spout"], "nothing": [], "ndi": ["ndi"]}[over]
            assert [s.system for s in senders.opened if not s.released] == want, over
        assert host.graph is graph and host.status()["compiles"] == compiles


def test_a_feed_of_nothing_sends_nothing_and_still_shows_on_its_screen(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        backend = with_projectors(host)
        host.load_patch(viewport(on=screen(), over="nothing"))
        host.run_frame()
        assert senders.opened == [] and "system" not in host.status()["outputs"]["map1"]
        assert len(backend.open_windows()) == 1
        live.report(host)               # what the frame loop prints after its first frame: no send in it


# ---------------------------------------------------------------- On covers the screen and the feed

def test_off_stops_the_window_and_the_feed_and_on_brings_both_back(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        backend = with_projectors(host)
        host.load_patch(viewport(on=screen()))
        host.run_frame()
        before = held(host)
        turn(host, False)
        assert backend.open_windows() == [] and senders.live() == {}
        assert held(host)["feed"] is False and held(host)["screen"] == screen(window=False)
        assert "map1" not in host.status()["outputs"]
        saved = host.patch()
        turn(host, True)
        assert len(backend.open_windows()) == 1 and list(senders.live()) == ["Map 1"]
        assert held(host) == before
    again = Senders()
    with make_host(ctx, again) as host:
        backend = with_projectors(host)
        host.load_patch(saved)                                      # saved off: it opens off
        host.run_frame()
        assert again.opened == [] and backend.open_windows() == []


def test_on_and_off_work_while_editing_is_locked_and_are_not_undo_steps(ctx):
    senders = Streams()
    senders.received = True
    with make_host(ctx, senders) as host:
        host.load_patch(viewport(over="ndi"))
        host.run_frame()
        assert host.edit_lock()["locked"]
        compiles = host.status()["compiles"]
        turn(host, False)
        assert senders.live() == {} and host.status()["compiles"] == compiles
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert held(host)["feed"] is False


def test_a_new_calibration_an_undo_of_it_and_a_screen_keep_the_feed_off(ctx):
    with make_host(ctx, Senders()) as host:
        host.load_patch(viewport())
        host.run_frame()
        turn(host, False)
        host.apply_edits([{"op": "map", "id": "map1", "mapping": mapping.default()}])
        assert held(host)["feed"] is False
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert held(host)["feed"] is False
        host.apply_edits([{"op": "map_screen", "id": "map1", "screen": PJ._asdict()}])
        assert held(host)["feed"] is False


def test_on_is_true_or_false(ctx):
    with make_host(ctx, Senders()) as host:
        host.load_patch(viewport())
        for bad in ("off", 0, None):
            with pytest.raises(ManifestError, match="on is true or false"):
                host.apply_edits([{"op": "map_on", "id": "map1", "on": bad}])


# ---------------------------------------------------------------- the output list's line

@pytest.mark.parametrize("patch, on, partly, window, feed, off", [
    (viewport(), True, False, False, "Spout", False),
    (viewport(on=screen()), True, False, True, "Spout", False),
    (viewport(on=screen(window=False)), False, True, False, "Spout", False),     # an old patch, its window closed
    (viewport(on=screen(), over="nothing"), True, False, True, None, False),
    (viewport(over="nothing"), False, False, False, None, False),
    (viewport(on=screen(window=False), over="ndi", feed=False), False, False, False, "NDI", True),
    (viewport(on=screen(), over="omt", feed=False), False, True, True, "OMT", True),    # its window opened again
])
def test_a_line_is_on_when_all_it_has_is_on(ctx, patch, on, partly, window, feed, off):
    with make_host(ctx, Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        [line] = host.projector_list()
    assert {k: line[k] for k in ("on", "partly", "window", "feed", "off")} == {
        "on": on, "partly": partly, "window": window, "feed": feed, "off": off}


# ---------------------------------------------------------------- what the page is told

@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.open_sender = Senders()      # sends on any platform (Spout won't open on Linux)
        app.host.sends.unavailable = {}
        yield app


def test_the_state_says_what_each_viewport_sends_over_by_its_parameter(app):
    def box(iid, over=None, **held):
        params = {"sender": iid} if over is None else {"sender": iid, "send_over": over}
        return {"id": iid, "module": "mapping", "params": params, **held}
    patch = {"format": 3, "canvas": [W, H], "wires": [], "instances": [
        box("map1"), box("map2", "ndi"), box("map3", "omt"), box("map4", "nothing"),
        box("map5", mapping={**mapping.default(), "feed": False})]}
    app.on_frame_thread(lambda: app.host.load_patch(patch))
    state = {i["id"]: i for i in app.state()["instances"]}
    own = "Syphon" if sys.platform == "darwin" else "Spout"
    assert {i: state[i]["sends_over"] for i in state} == {
        "map1": own, "map2": "NDI", "map3": "OMT", "map4": None, "map5": None}
    send_over = next(p for p in state["map1"]["params"] if p["id"] == "send_over")
    assert send_over["name"] == "Send over" and send_over["choices"] == ["nothing", "host", "ndi", "omt"]
    labels = app.config()["choice_labels"]
    assert [labels[c] for c in send_over["choices"]] == ["Nothing", own, "NDI", "OMT"]
