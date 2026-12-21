"""Right-click in the app window (scoobiekw/MagicLumenSynth#718): a field you type into, such as the
Paste Shadertoy shader dialog's, gets the web view's own Cut/Copy/Paste menu, and so does selected
text; elsewhere the page's own menus (the node graph's, a row's) or none.

pywebview switches WebView2's default context menus off unless it runs in debug mode, so nothing
showed on a right-click at all; window.native_context_menus switches them back on, and the page
(keys.js: nativeMenu) keeps them to text."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import window  # noqa: E402


class FakeEdgeChrome:
    """pywebview's EdgeChrome, as far as its on_webview_ready touches WebView2's settings."""

    def on_webview_ready(self, sender, args):
        if not args.IsSuccess:
            return
        sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = False     # pywebview's: debug only


def ready(success=True):
    settings = SimpleNamespace(AreDefaultContextMenusEnabled=None)
    sender = SimpleNamespace(CoreWebView2=SimpleNamespace(Settings=settings) if success else None)
    return sender, SimpleNamespace(IsSuccess=success), settings


def test_the_web_views_own_context_menu_is_switched_back_on_once_pywebview_has_set_it_up():
    cls = type("EdgeChrome", (FakeEdgeChrome,), {})
    assert window.native_context_menus(cls)
    sender, args, settings = ready()
    cls().on_webview_ready(sender, args)
    assert settings.AreDefaultContextMenusEnabled is True


def test_patching_twice_wraps_once_and_a_failed_web_view_is_left_alone():
    cls = type("EdgeChrome", (FakeEdgeChrome,), {})
    window.native_context_menus(cls)
    first = cls.on_webview_ready
    window.native_context_menus(cls)
    assert cls.on_webview_ready is first
    sender, args, _ = ready(success=False)
    cls().on_webview_ready(sender, args)       # no CoreWebView2: nothing to set, nothing raised


@pytest.mark.skipif(sys.platform != "win32", reason="WebView2 is Windows'")
def test_on_windows_it_patches_pywebviews_edge_chromium_backend():
    edgechromium = pytest.importorskip("webview.platforms.edgechromium")
    assert window.native_context_menus()
    assert getattr(edgechromium.EdgeChrome.on_webview_ready, window.PATCHED, False)


def native(cases):
    """nativeMenu(target, selected) for each case: whether the right-click keeps the web view's menu."""
    return node(page_code("nativeMenu") + f"""
const t = x => x && Object.assign({{tagName: "DIV", type: "", isContentEditable: false}}, x);
console.log(JSON.stringify({json.dumps(cases)}.map(c => nativeMenu(t(c.target), c.selected || ""))));
""")


def test_text_fields_and_selected_text_keep_the_native_menu_and_the_rest_dont():
    cases = [
        {"target": {"tagName": "TEXTAREA"}},                                # the Paste Shadertoy shader dialog's tabs
        {"target": {"tagName": "INPUT", "type": "text"}},
        {"target": {"tagName": "INPUT", "type": ""}},                       # an input with no type is a text one
        {"target": {"tagName": "INPUT", "type": "search"}},
        {"target": {"tagName": "INPUT", "type": "number"}},
        {"target": {"isContentEditable": True}},                            # a box being renamed
        {"target": {"tagName": "SPAN"}, "selected": "some text"},           # selected text: Copy
        {"target": {"tagName": "DIV"}},
        {"target": {"tagName": "INPUT", "type": "checkbox"}},
        {"target": {"tagName": "INPUT", "type": "range"}},
        {"target": {"tagName": "BUTTON"}},
        {"target": None},
    ]
    assert native(cases) == [True] * 7 + [False] * 5


def test_the_page_keeps_the_native_menu_to_text_in_the_app_window_and_leaves_a_browser_its_own():
    text = page()
    assert 'document.addEventListener("contextmenu"' in text
    handler = text[text.index('document.addEventListener("contextmenu"'):][:400]
    assert "defaultPrevented" in handler           # the page's own menus have already taken theirs
    assert "nativeMenu(" in handler and "window.pywebview" in handler


def selected_at(selection, target):
    return node(page_code("selectedAt") + f"""
const sel = {json.dumps(selection)};
globalThis.window = {{getSelection: () => sel && Object.assign({{toString: () => sel.text,
  containsNode: n => sel.holds.includes(n.id)}}, sel)}};
console.log(JSON.stringify(selectedAt({json.dumps(target)})));
""")


def test_selected_text_counts_only_where_the_right_click_is_on_it():
    sel = {"text": "glow", "isCollapsed": False, "holds": ["label"]}
    assert selected_at(sel, {"id": "label"}) == "glow"
    assert selected_at(sel, {"id": "mapping"}) == ""           # a selection elsewhere: not this click's
    assert selected_at(dict(sel, isCollapsed=True), {"id": "label"}) == ""
    assert selected_at(None, {"id": "label"}) == ""
