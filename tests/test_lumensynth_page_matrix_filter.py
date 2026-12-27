"""The Matrix pane with a Filter (scoobiekw/MagicLumenSynth#941): a crosspoint the Matrix would refuse
is marked and a click on it does nothing; the others route, and Filter mode still checks it in. The
real page, in a headless Edge or Chrome. Skips without one."""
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

SOURCES = ["Rings", "Dots", "Waves"]
PATCH = {"format": 3, "instances": [
    *({"id": n.lower(), "name": n, "module": "pattern", "position": [0, 200 * k]} for k, n in enumerate(SOURCES)),
    {"id": "m", "name": "Sends", "module": "matrix", "position": [300, 0], "labels": {"output1": "Deck"},
     "params": {"output1": 1, "output2": 1, "quantize": "immediate"}, "filter": {"output1": [1, 2]}},
    *({"id": f"view{n}", "module": "viewer", "position": [600, 200 * n]} for n in (1, 2))],
    "wires": [*({"from": [n.lower(), "picture"], "to": ["m", f"input{k}"]} for k, n in enumerate(SOURCES, 1)),
              *({"from": ["m", f"output{n}"], "to": [f"view{n}", "picture"]} for n in (1, 2))]}
CELL = "document.querySelector('#matrix table').tBodies[0].rows[{}].cells[{}]"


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
        (tmp_path / "sends.json").write_text(json.dumps(PATCH), encoding="utf-8")
        opened = a.open_patch_file(str(tmp_path / "sends.json"))
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()


def until(check, seconds=15):
    end = time.monotonic() + seconds
    while not (got := check()) and time.monotonic() < end:
        time.sleep(0.1)
    return got


def live(app, output):
    grid = next(i for i in app.state()["instances"] if i["id"] == "m")["matrix"]
    return grid["outputs"][output - 1]["live"]


def test_a_left_out_crosspoint_is_marked_and_a_click_doesnt_route_it(app):
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(PATCH["instances"]))
        page.evaluate("api('/api/select', {instance: 'm'}); 1")
        marked = lambda row, col: page.evaluate(f"{CELL.format(row, col)}?.classList.contains('left-out')")    # noqa: E731
        assert until(lambda: marked(1, 1)), page.evaluate("document.querySelector('#matrix')?.innerHTML.slice(0, 400)")
        assert "Filter" in page.evaluate(CELL.format(1, 1) + ".title")
        assert not marked(0, 1)                             # left out too, but Deck still shows it: a click takes it off
        assert not marked(2, 1) and not marked(1, 2)        # offered, and another output's
        page.evaluate(CELL.format(1, 1) + ".click(); 1")
        page.evaluate(CELL.format(1, 2) + ".click(); 1")    # Dots, to output 2: it goes
        assert until(lambda: live(app, 2) == 2)
        assert live(app, 1) == 1 and not page.evaluate("!!document.querySelector('dialog[open]')")
        page.evaluate(CELL.format(2, 1) + ".click(); 1")    # Waves, offered
        assert until(lambda: live(app, 1) == 3)
        assert until(lambda: marked(0, 1))                  # Rings can't come back now
