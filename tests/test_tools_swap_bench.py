"""tools/swap_bench.py --patch (scoobiekw/MagicLumenSynth#892): a Swap of one Group of a patch, and
the ordinary edits (a module added, wired, moved, removed), each frame after the edit on a line of
its own; the patch file is only read, and nothing in it reaches a camera, a sender or a speaker."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import swap_bench  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from lumensynth import ptz  # noqa: E402

INSTRUMENT = os.path.join(ROOT, "patches", "performance_instrument.json")
SMALL = ["--size", "96", "54", "--switches", "1"]


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.fixture
def small(tmp_path):
    """A patch file of a few modules, two of them in the Group "fx"."""
    path = tmp_path / "small.json"
    path.write_text(json.dumps(swap_bench.swap_patch(["feedback", "twirl"])), encoding="utf-8")
    return path


def section(out, title):
    """The lines of the report called `title`."""
    lines = out.splitlines()
    at = next(n for n, line in enumerate(lines) if line.startswith(title))
    rest = lines[at + 1:]
    return rest[:next((n for n, line in enumerate(rest) if not line.startswith(" ")), len(rest))]


def frames(lines):
    return [m.group(1) for line in lines if (m := re.match(r"\s+frame (\d+) after\s+median +[\d.]+, max +[\d.]+ ms", line))]


def test_a_swap_on_the_bundled_instrument_prints_a_line_per_frame(ctx, capsys):
    before = open(INSTRUMENT, "rb").read()
    swap_bench.main(["--patch", INSTRUMENT, "--group", "fx_loop", *SMALL], ctx=ctx)
    out = capsys.readouterr().out
    wanted = [str(n + 1) for n in range(swap_bench.AFTER)]
    assert frames(section(out, "Swap of fx_loop")) == wanted
    for title, _ in swap_bench.EDITS:
        assert frames(section(out, title)) == wanted, title
    assert "errors" not in out
    assert open(INSTRUMENT, "rb").read() == before


def test_the_edits_run_in_the_patch_and_leave_it_as_it_was(ctx, small, capsys):
    """A cycle adds a module, wires it, moves its box and removes it: the next starts from the same patch."""
    seen = []

    def watch(host, title):
        patch = host.patch()
        inst = next((i for i in patch["instances"] if i["id"] == swap_bench.ADDED), None)
        seen.append((title, inst is not None, any(w["to"][0] == swap_bench.ADDED for w in patch["wires"]),
                     inst is not None and "position" in inst))
    swap_bench.main(["--patch", str(small), *SMALL], ctx=ctx, watch=watch)
    assert [s[1:] for s in seen] == [(True, False, False), (True, True, False), (True, True, True), (False, False, False)]
    assert "Swap of" not in capsys.readouterr().out         # no --group, no Swap


def test_with_a_controller_the_layout_is_served_again_after_an_edit(ctx, small, capsys):
    swap_bench.main(["--patch", str(small), "--group", "fx", "--controller", *SMALL], ctx=ctx)
    swap = "\n".join(section(capsys.readouterr().out, "Swap of fx"))
    assert re.search(r"worst until the controller has it\s+median +[\d.]+", swap)
    assert "never got" not in swap


def test_an_unknown_group_names_those_there_are(small):
    with pytest.raises(SystemExit) as e:
        swap_bench.main(["--patch", str(small), "--group", "side_a", *SMALL])
    assert "side_a" in str(e.value) and "fx" in str(e.value)


def test_a_patch_is_read_so_that_nothing_in_it_moves_shows_or_sounds():
    patch = {"instances": [{"id": "head", "module": "ptz", "params": {"address": "auto"}},
                           {"id": "clip", "module": "media", "params": {"volume": 1.0}},
                           {"id": "full", "module": "fullscreen_out", "params": {"display": "Projector", "on": True}},
                           {"id": "map", "module": "mapping", "mapping": {"screen": {"name": "P1", "window": True}}}]}
    quiet = {i["id"]: i for i in swap_bench.quiet(patch)["instances"]}
    assert quiet["head"]["params"]["address"] == "none"
    assert quiet["clip"]["params"]["volume"] == 0
    assert quiet["full"]["params"] == {"display": "none", "on": True}        # still on air: what it shows still runs
    assert "screen" not in quiet["map"]["mapping"]
    assert patch["instances"][0]["params"]["address"] == "auto"


def test_a_head_that_finds_its_camera_by_its_ndi_source_opens_none(ctx, tmp_path, monkeypatch):
    """Through the Host: an address it doesn't take (as "" is) would leave the head on auto, and so on
    the camera the NDI source's name gives."""
    opened = []

    class Camera(ptz.PtzService.client_factory):
        def __init__(self, address, *args, **kwargs):
            opened.append(address)
            super().__init__(("127.0.0.1", 9), *args, **kwargs)      # (the discard port: no camera)

    monkeypatch.setattr(ptz.PtzService, "client_factory", Camera)
    patch = {"instances": [{"id": "head", "module": "ptz"},
                           {"id": "cam", "module": "ndi_in", "params": {"source": "CAMERA (Cam, 192.0.2.1)"}}],
             "wires": [], "groups": [{"id": "ptz_cam", "name": "Cam", "members": ["head", "cam"]}]}
    for given, found in ((patch, [("192.0.2.1", 52381)]), (swap_bench.quiet(patch), [])):
        opened.clear()
        with swap_bench.open_host((64, 36), ctx, str(tmp_path)) as host:
            host.load_patch(given)
            for n in range(3):
                host.set_time(n / 60)
                host.run_frame()
        assert opened == found
