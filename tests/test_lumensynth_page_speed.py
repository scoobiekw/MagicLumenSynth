"""A PTZ speed's slider in the Parameters pane runs the camera only while it is held (instances.js), in a
headless Edge or Chrome."""
import json
import os
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.app import App  # noqa: E402


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
@pytest.mark.skipif(sys.platform != "win32",
                    reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time (#918)")
def test_a_speed_slider_let_go_stops_and_max_speed_stays(tmp_path, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    app = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
              feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
              oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=20, advertise=False)
    app.start()
    try:
        patch = tmp_path / "ptz.json"
        patch.write_text(json.dumps({"format": 3, "instances": [{"id": "p1", "module": "ptz"}], "wires": []}), encoding="utf-8")
        assert app.open_patch_file(str(patch))["ok"]
        targets = app.host.graph.instances["p1"].values.targets

        def until(pid, wanted):
            end = time.monotonic() + 10
            while abs(targets[pid] - wanted) > 0.01:
                assert time.monotonic() < end, (pid, targets[pid], wanted)
                time.sleep(0.05)

        with page_probe.Browser(app.url, gpu=False) as page:
            page_probe.settle(page, 1)
            page.evaluate("api('/api/select', {instance: 'p1'}); 1")
            for pid, held, after in (("pan_speed", 0.5, 0.0), ("max_speed", None, None)):
                slider = (f"[...document.querySelectorAll('.param')].find(r => r.querySelector('.label')?.title"
                          f".includes('/p1/{pid}'))?.querySelector('input[type=range]')")
                end = time.monotonic() + 10
                while not page.evaluate(f"!!{slider}"):
                    assert time.monotonic() < end, pid
                    time.sleep(0.05)
                before = targets[pid]
                page.evaluate(f"(() => {{ const s = {slider}; s.value = 750; s.dispatchEvent(new Event('input')); }})()")
                if held is None:
                    end = time.monotonic() + 10
                    while targets[pid] == before and time.monotonic() < end:
                        time.sleep(0.05)
                    held = after = targets[pid]
                    assert held != before
                until(pid, held)
                page.evaluate(f"{slider}.dispatchEvent(new Event('change'))")
                time.sleep(0.5)
                until(pid, after)
    finally:
        app.stop()
