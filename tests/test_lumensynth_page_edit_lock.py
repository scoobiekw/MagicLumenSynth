"""The edit lock in the app (edit_lock.py): what the page asks for is refused while an Output is on
air, and the button above the node graph unlocks it. The second test drives the real page, in a
headless Edge or Chrome, and skips without one."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import patch  # noqa: E402
from test_lumensynth_save import running  # noqa: E402

BUTTON = "document.querySelector('#graph .edit-lock')"
ADD = [{"op": "add_instance", "instance": {"id": "color1", "module": "color"}}]


@pytest.fixture
def app(folder):  # noqa: F811
    """An App whose Output is on air while app.shown says so."""
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        assert app.save_patch("Gig")["ok"]
        app.shown = ["output1"]
        app.host.shown_outputs = lambda: app.shown
        yield app


def boxes(app):
    return sorted(app.host.graph.instances)


def test_what_would_rebuild_the_picture_is_refused_until_editing_is_unlocked(app):
    before, size, quality = boxes(app), tuple(app.host.size), app.host.quality
    other = {"level": "medium" if quality == "high" else "high"}
    asked = {"an edit": lambda: app.edit(ADD), "paste": lambda: app.graph_duplicate(["pattern1"]),
             "another patch": lambda: app.open_patch("Gig"), "a new patch": app.new_patch,
             "a canvas": lambda: app.set_canvas(32, 32), "Quality": lambda: app.save_settings({"quality": other})}
    for what, ask in asked.items():
        r = ask()
        assert not r["ok"] and "Editing is locked" in r["error"], what
    assert boxes(app) == before and tuple(app.host.size) == size and app.host.quality == quality
    assert app.patch_name == "Gig" and app.state()["edit_lock"]["locked"]
    assert app.save_settings({"quality": {"level": quality}})["ok"]         # File > Settings sends it unchanged
    assert app.lock_edits(False)["edit_lock"]["locked"] is False
    for what, ask in asked.items():
        assert ask()["ok"], what


@pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time (#918)")
@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_the_button_above_the_node_graph_unlocks_editing(app):
    with page_probe.Browser(app.url, gpu=False) as page:
        def until(js, seconds=20):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if page.evaluate(js):
                    return
                time.sleep(0.1)
            raise AssertionError(f"never: {js}; the button says {page.evaluate(f'{BUTTON} && {BUTTON}.outerHTML')}")
        page_probe.settle(page, 2)              # (on software GL the page takes its time to load)
        until(f"{BUTTON} && !{BUTTON}.hidden && {BUTTON}.classList.contains('locked')")
        assert "is on air" in page.evaluate(f"{BUTTON}.title")
        swap = page.evaluate("swapGroup('side', 'Rings')")                   # a Swap made here is an edit too
        assert not swap["ok"] and "Editing is locked" in swap["error"]
        page.evaluate(f"{BUTTON}.click()")
        until(f"!{BUTTON}.classList.contains('locked') && !STATE.edit_lock.locked")
        assert not app.host.edit_lock()["locked"]
        page.evaluate(f"{BUTTON}.click()")
        until(f"{BUTTON}.classList.contains('locked')")
        app.shown = []
        until(f"{BUTTON}.hidden")
