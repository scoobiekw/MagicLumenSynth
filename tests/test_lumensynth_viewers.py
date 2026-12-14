"""Viewers (MagicLumenSynth, #75): a module that shows a picture in a pane and sends it nowhere.

Through the headless Host: what a Viewer shows (its wire, or the last Preview chosen: the last
Router Preview change or the last instance clicked), and that a shown Viewer is a reader for what
runs (Host.watch takes Viewers' ids) while an unshown one keeps nothing running.

The rig: router1 with flat1 and flat2 on inputs 1 and 2 (Program 1, Preview 2) into Video Out,
router2 with flat5 and flat6, and flat3, idle, wired to viewer1, which follows its wire;
viewer2 follows the last Preview. Time is the Host's own (set_time); the master clock runs at
tap tempo's default 120 BPM, so beat b falls at b / 2 seconds."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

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
                     {"id": "viewer2", "module": "viewer", "params": {"follows": "last_preview"}}],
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
    assert m.parameter("follows").choices == ("its_wire", "last_preview")
    assert m.parameter("follows").default == "its_wire"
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
        assert host.viewers()["viewer2"]["follows"] == "last_preview"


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
