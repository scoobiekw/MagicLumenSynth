"""The page's text box for a multiline text parameter: Shift+Enter starts a new line, Enter alone or
leaving the box applies, it grows with its lines, and nothing typed in it is overwritten or runs a
shortcut. Real key events in a headless Edge or Chrome, on a module made up here (the manifest's
"multiline"; test_lumensynth_multiline_text.py tests the rest). Skips without Edge or Chrome."""
import functools
import json
import os
import socket
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import app as lumen_app  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_multiline_text import MESSAGE  # noqa: E402
from test_lumensynth_multiline_text import PATCH  # noqa: E402
from test_lumensynth_multiline_text import TITLE  # noqa: E402
from test_lumensynth_multiline_text import write_module  # noqa: E402

BOX = "document.querySelector('#instances textarea')"
# The host's value of the message, as the page's last poll had it
HOST_HAS = "STATE.instances[0].params.find(p => p.id === 'message').value"
SHIFT = 8                   # Input.dispatchKeyEvent's modifiers


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    check_context(330)
    modules = tmp_path / "modules"
    modules.mkdir()
    write_module(modules, MESSAGE, TITLE)
    patch = tmp_path / "words.json"
    patch.write_text(json.dumps(PATCH))
    folder = str(tmp_path / "settings")
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", folder)
    monkeypatch.setattr(lumen_app, "Host", functools.partial(Host, module_dirs=[MODULES_DIR, str(modules)]))
    a = lumen_app.App(folder, (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
                      feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
                      oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=10, advertise=False,
                      patch=str(patch))          # not a new patch's rig, whose Output would send over Spout
    a.start()
    try:
        yield a
    finally:
        a.stop()
        a.join()


def press(page, key, code, number, modifiers=0, text=""):
    """A key pressed and let go, as the keyboard sends it: `text` is what it types."""
    what = dict(key=key, code=code, windowsVirtualKeyCode=number, modifiers=modifiers)
    page.call("Input.dispatchKeyEvent", type="keyDown", text=text, unmodifiedText=text, **what)
    page.call("Input.dispatchKeyEvent", type="keyUp", **what)


def type_keys(page, words):
    for c in words:
        upper = c.upper()
        code = "Space" if c == " " else f"Digit{c}" if c.isdigit() else f"Key{upper}"
        press(page, c, code, ord(upper), text=c)


def enter(page, modifiers=0):
    press(page, "Enter", "Enter", 13, modifiers, text="\r")


def from_elsewhere(page, text):
    """The message set by something other than the box (another page, OSC), and the page told."""
    page.evaluate(f"send('/lumensynth/words1/message', {json.dumps(text)})")
    until_true(page, f"{HOST_HAS} === {json.dumps(text)}")


@in_a_browser
def test_the_text_box_takes_lines_and_applies_them_on_enter_or_leaving(app):
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, 1, still=0.5)
        page.evaluate("api('/api/select', {instance: 'words1'}); 1")
        until_true(page, f"!!{BOX} && {BOX}.value === 'Hello'", why="the message has no text box")
        assert page.evaluate(f"{BOX}.rows") == 2
        assert page.evaluate("document.querySelectorAll('#instances .param > input[type=text]').length") == 1, \
            "the one-line text is still a one-line field"

        # Shift+Enter is a new line, applying nothing; the keys typed run no shortcut (T taps the
        # tempo, 1 and Space play a router, outside a field): each lands in the box
        page.evaluate(f"{BOX}.focus(); {BOX}.select()")
        type_keys(page, "t 1")
        enter(page, SHIFT)
        type_keys(page, "two")
        assert page.evaluate(f"{BOX}.value") == "t 1\ntwo"
        from_elsewhere(page, "elsewhere")
        assert page.evaluate(f"{BOX}.value") == "t 1\ntwo", "the poll wrote over what was being typed"

        enter(page)
        until_true(page, f"{HOST_HAS} === 't 1\\ntwo'", why="Enter didn't apply the text")
        assert page.evaluate(f"{BOX}.value") == "t 1\ntwo", "Enter added a line"
        assert page.evaluate(f"document.activeElement === {BOX}")

        # leaving after Enter doesn't send it again, over what has since been set elsewhere
        from_elsewhere(page, "later")
        page.evaluate(f"{BOX}.blur()")
        until_true(page, f"{BOX}.value === 'later'")
        assert page.evaluate(HOST_HAS) == "later"

        # it grows with its lines to 6, then scrolls; Esc does nothing, and leaving applies
        page.evaluate(f"{BOX}.focus(); {BOX}.select()")
        type_keys(page, "a")
        for c in "bcd":
            enter(page, SHIFT)
            type_keys(page, c)
        assert page.evaluate(f"{BOX}.rows") == 4
        for c in "efghij":
            enter(page, SHIFT)
            type_keys(page, c)
        assert page.evaluate(f"[{BOX}.rows, {BOX}.scrollHeight > {BOX}.clientHeight]") == [6, True]
        press(page, "Escape", "Escape", 27)
        assert page.evaluate(f"[document.activeElement === {BOX}, {BOX}.value.length, {HOST_HAS}]") == [True, 19, "later"]
        page.evaluate(f"{BOX}.blur()")
        until_true(page, f"{HOST_HAS} === 'a\\nb\\nc\\nd\\ne\\nf\\ng\\nh\\ni\\nj'", why="leaving didn't apply the text")

        # a shorter value from elsewhere shrinks it again
        from_elsewhere(page, "short")
        until_true(page, f"{BOX}.value === 'short' && {BOX}.rows === 2")
