"""What the web controller page's browser tests share: the page open in headless Edge or Chrome
(tools/page_probe.py's Browser), waited for and driven the same way in every test file. A test
of the controller page in a browser takes its waits and its drags from here, so a wait that is
long enough for a machine running the whole suite, or a page not loaded yet, is handled once."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import page_probe  # noqa: E402

# The page's browser tests run on Windows, as the app page's do (test_lumensynth_page_redraw.py): on the
# Linux job's software GL the host behind the page doesn't reliably keep time
in_a_browser = pytest.mark.skipif(sys.platform != "win32" or page_probe.find_browser() is None,
                                  reason="the page's browser tests run on Windows, in headless Edge or Chrome")

WAIT = 30.0                 # s: for the page to hear back from a host that shares the machine with the whole suite


# what a failed wait says of the page: a dropped socket (more than one opened) and an edit never answered look the same from outside
STATE = """(() => { const l = window.__lumen || {}, e = l.builder, text = id => (document.getElementById(id) || {}).textContent, toast = document.getElementById('etoast');
  return JSON.stringify({connected: !!document.body && document.body.className === 'on', connection: text('conn'), sockets: l.sockets && l.sockets(),
    editing: e && e.on, pending: e && e.pending, selected: e && e.selected, items: e && e.items.length, undo: e && e.state && e.state.undo,
    toast: toast && toast.textContent, toast_shows: !!toast && toast.classList.contains('on')}); })()"""


def until_true(b, expression, timeout=WAIT, why=""):
    """Wait until JavaScript `expression` is true in the page; the test fails with `why`, and the page's state, if it never is."""
    end = time.monotonic() + timeout
    while not b.evaluate(expression):
        if time.monotonic() >= end:
            pytest.fail(f"{why or f'never: {expression}'}; the page: {b.evaluate(STATE)}")
        time.sleep(0.05)


def wait_for_the_layout(b):
    """Wait for the page to load, connect and draw the layout."""
    until_true(b, "!!(window.__lumen && window.__lumen.root) && !!document.body && document.body.className === 'on'",
               why="the page never drew the layout")


def canvas_drag(b, start, end, steps=8):
    """A mouse drag between two points of the layout's canvas (x, y in its 1024 x 768), wherever
    the page put the canvas and however it scaled it: real pointer events, as a finger's are."""
    left, top, scale = b.evaluate("(() => { const s = document.getElementById('stage').getBoundingClientRect();"
                                  " return [s.left, s.top, s.width / 1024]; })()")
    b.drag(*([left + x * scale, top + y * scale] for x, y in (start, end)), steps=steps)
