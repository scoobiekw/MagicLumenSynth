"""An Output's frame size (scoobiekw/MagicLumenSynth#427): a Video Out, NDI Out or Full Screen
wired straight from a Mapping or a Combine sends that module's own full-size output, not the
canvas-sized wire; one fed through another module sends the canvas size and says why.

Uses the bundled quad-splitter patch (one 3840 x 2160 Mapping on a 5184 x 1080 canvas). Sends go
to a recording stand-in (the Host's `senders`) and the Full Screen window to a stand-in, so no
display or video library is needed. The GL tests skip without an OpenGL 3.3 context."""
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
from lumensynth import screens  # noqa: E402
from lumensynth import services  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "mapping_quad_splitter_three_projectors.json")
UHD = (3840, 2160)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Sender:
    def __init__(self, system, name):
        self.system, self.name, self.sizes, self.last = system, name, [], None

    def send(self, texture):
        self.sizes.append(tuple(texture.size))
        w, h = texture.size
        self.last = np.frombuffer(texture.read(), np.uint8).reshape(h, w, 4)[::-1].copy()

    def release(self):
        pass


class Senders:
    def __init__(self):
        self.opened = {}

    def __call__(self, system, name):
        self.opened[name] = Sender(system, name)
        return self.opened[name]


class FakeScreens:
    """Stands in for the Full Screen windows."""

    def __init__(self):
        self.shown, self.handover = [], screens.Handover()

    def show(self, owner, display, scaling, sender):
        self.shown.append((owner, display, scaling, sender))

    def end_frame(self, owners):
        pass

    def statuses(self):
        return {}

    def display_list(self):
        return []

    def release(self):
        pass


def quad_splitter(*extra, wires=()):
    with open(PATCH, encoding="utf-8") as f:
        patch = json.load(f)
    patch["instances"] += list(extra)
    patch["wires"] += [{"from": list(a), "to": list(b)} for a, b in wires]
    return patch


def run(ctx, patch, frames=2):
    senders = Senders()
    host = Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR], senders=senders, platform="win32")
    host.sends.screens = FakeScreens()
    host.load_patch(patch)
    for _ in range(frames):
        host.run_frame()
    return host, senders


def frame_of(host, owner):
    return host.status()["outputs"][owner]["frame"]


def test_a_full_screen_wired_from_the_mapping_shares_its_full_size_frame(ctx):
    out = {"id": "fs", "module": "fullscreen_out", "params": {"display": "Projector", "scaling": "one_to_one"}}
    host, senders = run(ctx, quad_splitter(out, wires=[(("splitter", "picture"), ("fs", "picture"))]))
    with host:
        assert tuple(host.size) == (5184, 1080)                     # the canvas: not the Mapping's
        sent = senders.opened[screens.sender_name("fs")]
        assert sent.sizes[-1] == UHD
        assert frame_of(host, "fs") == {"size": list(UHD), "from": "splitter", "note": None}
        assert screens.placement(sent.sizes[-1], UHD, "one_to_one") == (0, 0, *UHD)   # covers it exactly
        # the same picture the Mapping sends itself: its highlights applied once
        assert np.array_equal(sent.last, senders.opened["Quad splitter"].last)


@pytest.mark.parametrize("module", ["video_out", "ndi_out"])
def test_video_out_and_ndi_out_wired_from_the_mapping_send_its_full_size(ctx, module):
    out = {"id": "out", "module": module, "params": {"sender": "Wall"}}
    host, senders = run(ctx, quad_splitter(out, wires=[(("splitter", "picture"), ("out", "picture"))]))
    with host:
        sent = senders.opened["Wall"]
        assert sent.system == ("ndi" if module == "ndi_out" else "spout")
        assert sent.sizes[-1] == UHD
        assert frame_of(host, "out")["from"] == "splitter"


def test_an_output_wired_from_a_combine_sends_the_combines_size(ctx):
    combine = {"id": "combine", "module": "combine", "params": {"sender": "", "width": 2048, "height": 1024}}
    out = {"id": "out", "module": "video_out", "params": {"sender": "Wall"}}
    host, senders = run(ctx, quad_splitter(combine, out, wires=[(("splitter", "picture"), ("combine", "picture1")),
                                                                (("combine", "picture"), ("out", "picture"))]))
    with host:
        assert senders.opened["Wall"].sizes[-1] == (2048, 1024)
        assert frame_of(host, "out") == {"size": [2048, 1024], "from": "combine", "note": None}


def test_an_output_fed_through_another_module_keeps_the_canvas_size_and_says_why(ctx):
    color = {"id": "tint", "module": "color", "params": {}}
    out = {"id": "out", "module": "video_out", "params": {"sender": "Wall"}}
    host, senders = run(ctx, quad_splitter(color, out, wires=[(("splitter", "picture"), ("tint", "picture")),
                                                              (("tint", "picture"), ("out", "picture"))]))
    with host:
        assert senders.opened["Wall"].sizes[-1] == (5184, 1080)
        frame = frame_of(host, "out")
        assert frame["size"] == [5184, 1080] and frame["from"] is None
        assert "the canvas size, not " in frame["note"] and "3840 × 2160" in frame["note"]


def test_an_output_behind_a_mixer_landed_on_the_mappings_side_keeps_the_canvas_size(ctx):
    """A Mixer landed on a side cuts to it (scoobiekw/MagicLumenSynth#884), as a Color with every
    value neutral rests (#887: the test above): each shows the Mapping's wire, at the canvas size,
    so the Output's frame doesn't change size as the crossfade leaves its end. Bypass is a switch:
    behind it the Mapping's full-size frame goes on, as before."""
    mixer = {"id": "mix", "module": "mixer", "params": {"crossfade": 0.0}}
    out = {"id": "out", "module": "video_out", "params": {"sender": "Wall"}}
    host, senders = run(ctx, quad_splitter(mixer, out, wires=[(("splitter", "picture"), ("mix", "a")),
                                                              (("picture", "picture"), ("mix", "b")),
                                                              (("mix", "picture"), ("out", "picture"))]))
    with host:
        sent = senders.opened["Wall"]
        assert host.graph.cuts_to(host.graph.instances["mix"]) == "a"       # no pass: the Mapping's wire
        assert sent.sizes[-1] == (5184, 1080) and frame_of(host, "out")["from"] is None
        assert "the canvas size, not " in frame_of(host, "out")["note"]
        assert host.apply_control_message("/lumensynth/mix/crossfade", [0.5])
        host.run_frame()
        assert sent.sizes[-1] == (5184, 1080)
        assert host.apply_control_message("/lumensynth/mix/bypass", [1])
        host.run_frame()
        assert sent.sizes[-1] == UHD and frame_of(host, "out")["from"] == "splitter"


def test_the_note_is_kept_until_the_way_to_the_larger_frame_changes(ctx, monkeypatch):
    """LargerFrame: looked for once, then only when what it goes by changes; and after every change, whatever it is,
    the kept note is the one a fresh look gives."""
    looks = []
    plain = services.LargerFrame._look
    monkeypatch.setattr(services.LargerFrame, "_look", lambda self, inst: looks.append(inst.id) or plain(self, inst))
    extra = [{"id": "grade", "module": "color", "params": {"saturation": 0.5}},
             {"id": "mix", "module": "mixer", "params": {"crossfade": 0.5}},
             {"id": "pick", "module": "router", "params": {"program": 1, "quantize": "immediate"}},
             {"id": "out", "module": "video_out", "params": {"sender": "Wall"}}]
    host, _ = run(ctx, quad_splitter(*extra, wires=[
        (("splitter", "picture"), ("grade", "picture")), (("grade", "picture"), ("mix", "a")),
        (("picture", "picture"), ("mix", "b")), (("mix", "picture"), ("pick", "input1")),
        (("picture", "picture"), ("pick", "input2")), (("pick", "program"), ("out", "picture"))]))

    def frames(n=1):
        for _ in range(n):
            host.set_time(host.time + 1 / 30)
            host.run_frame()
        note, before = frame_of(host, "out")["note"], list(looks)
        out = host.graph.instances["out"]
        assert note == services.LargerFrame(host.graph, out, host.size).note
        looks[:] = before
        return note

    with host:
        assert "3840 × 2160" in frames(3)
        del looks[:]
        assert "3840 × 2160" in frames(20) and looks == []          # nothing changed: never looked for again
        name = host.graph.instances["splitter"].name
        for address, value, says in (("mix/crossfade/now", 1.0, None), ("mix/crossfade/now", 0.5, name),
                                     ("grade/bypass", 1, name), ("grade/bypass", 0, name),
                                     ("pick/program", 2, None), ("pick/program", 1, name),
                                     ("splitter/width/now", 1920, "1920 × 2160"),
                                     ("splitter/width/now", 3840, "3840 × 2160")):
            assert host.apply_control_message(f"/lumensynth/{address}", [value]), address
            note = frames(2)
            assert (note is None) if says is None else (says in note), (address, value, note)
            assert looks, address
            del looks[:]
            frames(5)
            assert looks == [], address
        host.graph.instances["splitter"].name = "Wall map"
        assert "Wall map" in frames()
        host.rename_instance("splitter", "wall")
        assert "Wall map" in frames(2)


def test_rewiring_an_output_resizes_its_frame(ctx):
    out = {"id": "out", "module": "video_out", "params": {"sender": "Wall"}}
    host, senders = run(ctx, quad_splitter(out, wires=[(("picture", "picture"), ("out", "picture"))]), frames=1)
    with host:
        assert senders.opened["Wall"].sizes[-1] == (5184, 1080)
        assert frame_of(host, "out")["note"] is None                # nothing larger upstream
        host.add_wire(["splitter", "picture"], ["out", "picture"])
        host.run_frame()
        assert senders.opened["Wall"].sizes[-1] == UHD


def test_a_full_screen_switched_off_reports_no_output(ctx):
    # it sends nothing, so it has no outputs entry for live.report to read
    out = {"id": "fs", "module": "fullscreen_out", "params": {"display": "Projector", "on": False}}
    host, _ = run(ctx, quad_splitter(out, wires=[(("splitter", "picture"), ("fs", "picture"))]), frames=1)
    with host:
        assert "fs" not in host.status()["outputs"]
