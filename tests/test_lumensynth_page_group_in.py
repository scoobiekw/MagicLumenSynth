"""The In box of an opened Group: one point per source wired in from outside, named after it, from
which any number of wires can be dragged (adding another effect chain to a send, say). Before, it had
a point per wire, named after the member's port ("picture 2"), and none could be dragged, so another
chain needed a Router inside the Group. The real page, in a headless Edge or Chrome, with real mouse
events. Skips without one."""
import json
import os
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth.app import App  # noqa: E402

pytestmark = [
    pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless"),
    pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't "
                                                       "reliably reach the page in time")]

# in the Group: two members fed by one source, one by a Matrix's named output, one by nothing yet
MEMBERS = ["first", "second", "third", "fourth"]
PATCH = {"format": 3, "instances": [
    {"id": "source", "name": "Rings", "module": "pattern", "position": [0, 0]},
    {"id": "sends", "name": "Sends", "module": "matrix", "position": [0, 300], "labels": {"output2": "FX send"}},
    *({"id": m, "module": "color", "position": [300, 150 * k]} for k, m in enumerate(MEMBERS)),
    {"id": "out", "module": "video_out", "position": [600, 0]}],
    "wires": [{"from": ["source", "picture"], "to": ["sends", "input1"]}, {"from": ["source", "picture"], "to": ["first", "picture"]},
              {"from": ["source", "picture"], "to": ["second", "picture"]}, {"from": ["sends", "output2"], "to": ["third", "picture"]},
              {"from": ["first", "picture"], "to": ["out", "picture"]}],
    "groups": [{"id": "fx", "name": "FX", "members": MEMBERS, "ports": [], "controls": [], "position": [300, 0]}]}

MIDDLE = "(e => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })"
NAMES = "[...document.querySelectorAll('#graph .node.group-edge')][0]?.querySelectorAll('.port-name') || []"
IN_PORTS = "[...document.querySelectorAll('#graph .node.group-edge .port-hit')].filter(h => h.dataset.dir === 'out')"


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    a = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=10, advertise=False)
    a.start()
    try:
        (tmp_path / "group.json").write_text(json.dumps(PATCH), encoding="utf-8")
        opened = a.open_patch_file(str(tmp_path / "group.json"))
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()


def wires(app):
    return sorted((*w["from"], *w["to"]) for w in app.state()["graph"]["wires"])


def until(check, seconds=8):
    end = time.monotonic() + seconds
    while not (got := check()) and time.monotonic() < end:
        time.sleep(0.1)
    return got


def test_in_has_a_named_point_per_source_and_any_number_of_wires_leave_it(app):
    before = wires(app)
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(PATCH["instances"]))
        page.evaluate("graphOpen('fx'); 1")
        named = f"[...({NAMES})].map(t => t.textContent)"
        assert until(lambda: page.evaluate(named) == ["Rings", "FX send"]), page.evaluate(named)
        time.sleep(0.5)                                     # the view has fitted the opened Group
        page.evaluate("document.querySelector('#graph svg').classList.add('far'); 1")       # zoomed out: still read
        assert page.evaluate(f"[...({NAMES})].every(t => getComputedStyle(t).display !== 'none')")
        end = page.evaluate(f"{MIDDLE}(document.querySelector('#graph .port-hit[data-key=\"fourth/picture/in\"]'))")
        for point, source in ((0, ("source", "picture")), (1, ("sends", "output2"))):       # the second takes the input over
            page.drag(page.evaluate(f"{MIDDLE}({IN_PORTS}[{point}])"), end)
            wanted = sorted([*before, (*source, "fourth", "picture")])
            assert until(lambda: wires(app) == wanted), wires(app)          # and every other chain keeps its own
        assert page.evaluate(named) == ["Rings", "FX send"]     # still a point a source
        # a Matrix output renamed: In follows
        assert app.edit([{"op": "label", "id": "sends", "port": "output2", "label": "Wet"}])["ok"]
        assert until(lambda: page.evaluate(named) == ["Rings", "Wet"]), page.evaluate(named)
