"""A pane whose box the page builds late, after the panes were laid out (MagicLumenSynth#747): the
Shader manager builds its box in its first update, which render runs after tiles.update, so a page
loaded with the Shader manager already in its layout showed the pane's tile empty until the next
change to the layout. This loads the page, in a headless Edge or Chrome, with every pane shown and
checks that every tile has its pane in it. Skips without Edge or Chrome."""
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
from lumensynth import layout  # noqa: E402
from lumensynth.app import App  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "mapping_two_projector_blend.json")    # has the Mapping and Canvas panes too

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# As in test_lumensynth_page_redraw.py: on the Linux CI job's software GL (Mesa llvmpipe) the patch's
# 12 instances didn't reach the page within the 120 s settle time. Where a pane goes doesn't depend on
# the platform, so Windows, which has a GPU, checks it.
on_windows = pytest.mark.skipif(sys.platform != "win32",
                                reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time")

# each tile: its pane, whether the pane's element is in the tile's body, and whether it is on screen
TILES = ("[...document.querySelectorAll('#tiles .tile')].map(t => { const body = t.querySelector('.tile-body');"
         " const e = body && body.firstElementChild;"
         " return [t.dataset.pane, !!e && !$('parked').contains(e), !!e && e.offsetParent !== null]; })")


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    check_context(330)
    folder = str(tmp_path_factory.mktemp("settings"))
    before = os.environ.get("LUMENSYNTH_CONFIG_DIR")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
    a = App(folder, (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=5, advertise=False)
    a.start()
    try:
        opened = a.open_patch_file(PATCH)
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


def tiles_once_laid_out(page, want, timeout=30):
    """The tiles, once the page shows `want` panes and every tile has its pane (or at the timeout)."""
    end = time.monotonic() + timeout
    while True:
        got = page.evaluate(f"typeof STATE !== 'undefined' && STATE ? {TILES} : []")
        if (len(got) >= want and all(placed for _, placed, _ in got)) or time.monotonic() > end:
            return got
        time.sleep(0.25)


@needs_browser
@on_windows
def test_a_page_loaded_with_every_pane_shown_has_each_pane_in_its_tile(app):
    for pane in layout.STARTS_HIDDEN:                  # the Shader manager, DMX, Audio and OSC monitor start hidden
        shown = app.edit_layout({"op": "show", "pane": pane})
        assert shown["ok"], shown
    instances = len(app.state()["instances"])
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as page:
        page_probe.settle(page, instances, still=0.5)
        got = tiles_once_laid_out(page, want=len(layout.STARTS_HIDDEN))
    panes = [p for p, _, _ in got]
    assert set(layout.STARTS_HIDDEN) <= set(panes), panes
    empty = [p for p, placed, _ in got if not placed]
    assert not empty, f"these panes' tiles are empty (their box is still parked): {empty}"
    off = [p for p, _, on in got if not on]
    assert not off, f"these panes aren't on screen: {off}"


@on_windows
@needs_browser
def test_tap_sits_right_under_the_bar_and_beat(app):
    with page_probe.Browser(app.url) as page:
        page_probe.settle(page, 2)
        tiles_once_laid_out(page, 1)
        count, tap, source = page.evaluate("[$('clock').querySelector('.big'), $('tap'), $('clock').querySelector('.clock-source')]"
                                           ".map(e => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; })")
        assert 0 <= tap[0] - count[1] <= 8 and tap[1] <= source[0], (count, tap, source)
        # Tap was what kept the checkbox under it off the Quantize's line, apart from its own words
        quantize, restart = page.evaluate("[$('globalQuantize'), $('restartOnBar').closest('label')]"
                                          ".map(e => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; })")
        assert restart[0] >= quantize[1], (quantize, restart)
