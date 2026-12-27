"""A pane dragged out of its window gets one of its own where it was let go, in place of the window
picker its bar had. The page, in a headless Edge or Chrome, is given real DragEvents (never the
mouse); the host's side of "outside every window" is in test_lumensynth_window.py. Skips without
Edge or Chrome."""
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

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# as test_lumensynth_page_late_panes.py: a patch doesn't reliably reach the page on software GL
on_windows = pytest.mark.skipif(sys.platform != "win32",
                                reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time")

# drag a pane's bar (or its tab) and end the drag: taken by a pane (effect "move") or not ("none"),
# at (dx, dy) right of and below the window's right-bottom corner
DRAG = """(async ({pane, effect, dx, dy}) => {
  const data = new DataTransfer(), tile = document.querySelector(`#tiles .tile[data-pane="${pane}"]`);
  const from = tile.querySelector(`.tab[data-pane="${pane}"]`) || tile.querySelector('.tile-bar');
  const send = (type, more) => from.dispatchEvent(new DragEvent(type, {dataTransfer: data, bubbles: true, ...more}));
  send('dragstart');
  Object.defineProperty(data, 'dropEffect', {value: effect});     // Chrome only sets it during a real drag
  send('dragend', {screenX: screenX + outerWidth + dx, screenY: screenY + outerHeight + dy});
  await new Promise(r => setTimeout(r, 50));
})(%s)"""
# every layout change the page asks for, kept (and still sent)
SPY = ("window.asked = []; window.opened = []; window.open = (...a) => { opened.push(a); };"
       " if (!window.plainApi) { window.plainApi = api; window.api = (path, body) =>"
       " { if (path === '/api/layout') asked.push(body); return plainApi(path, body); }; }")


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
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


def wait_for(page, expression, timeout=60):
    end = time.monotonic() + timeout
    while not page.evaluate(expression):
        assert time.monotonic() < end, f"never: {expression}"
        time.sleep(0.2)


def on_screen(pane):
    return f"!!document.querySelector('#tiles .tile[data-pane=\"{pane}\"]')"


def drag(page, pane, effect="none", dx=200, dy=100):
    page.evaluate(DRAG % f"{{pane: '{pane}', effect: '{effect}', dx: {dx}, dy: {dy}}}")
    return page.evaluate("asked.splice(0)")


def fresh(app):
    assert app.edit_layout({"op": "reset"})["ok"]


@needs_browser
@on_windows
def test_in_a_browser_a_pane_dragged_out_opens_in_a_window_there(app):
    fresh(app)
    with page_probe.Browser(app.url, size=(1400, 900), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('clock')}")
        page.evaluate(SPY)
        assert page.evaluate("document.querySelectorAll('.tile-bar select').length") == 0    # no window picker
        assert drag(page, "clock", effect="move") == []                  # a pane took it
        assert drag(page, "clock", dx=-200, dy=-200) == []               # let go inside the window
        [op] = drag(page, "clock")
        x, y = page.evaluate("[screenX + outerWidth + 200, screenY + outerHeight + 100]")
        assert {k: op[k] for k in ("op", "pane", "window")} == {"op": "window", "pane": "clock", "window": None}
        assert op["bounds"][:2] == [x - 40, y - 12] and op["bounds"][2] >= 480 and op["bounds"][3] >= 320, op
        wait_for(page, "opened.length === 1")
        url, name, features = page.evaluate("opened[0]")
        assert (url, name) == ("/?window=window2", "window2") and f"left={op['bounds'][0]}" in features


@needs_browser
@on_windows
def test_in_the_app_the_host_says_whether_and_where_a_window_opens(app):
    fresh(app)
    with page_probe.Browser(app.url, size=(1400, 900), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('clock')}")
        page.evaluate(SPY)
        page.evaluate("window.answer = null; window.sizes = []; window.pywebview = {api: {sync_windows: () => {},"
                      " drop_bounds: async (w, h) => { sizes.push([w, h]); return answer; }}}")
        assert drag(page, "clock") == []                                 # over a window, or Esc
        width, height = page.evaluate("sizes[0]")
        assert width > 100 and height > 30, (width, height)              # the pane's own size
        page.evaluate("answer = [-1800, 50, 600, 400]")
        assert drag(page, "clock", effect="move") == []
        assert page.evaluate("sizes.length") == 1                        # not even asked
        assert drag(page, "clock") == [{"op": "window", "pane": "clock", "window": None,
                                        "bounds": [-1800, 50, 600, 400]}]
        assert app.state()["layout"]["windows"][1]["bounds"] == [-1800, 50, 600, 400]


@needs_browser
@on_windows
def test_the_only_pane_of_a_pane_window_stays_and_one_of_two_leaves(app):
    fresh(app)
    assert app.edit_layout({"op": "window", "pane": "clock", "window": None})["ok"]
    with page_probe.Browser(app.url + "/?window=window2", size=(900, 700), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('clock')}")
        page.evaluate(SPY)
        assert drag(page, "clock") == []
        assert app.edit_layout({"op": "tab", "pane": "groups", "to": "clock"})["ok"]
        wait_for(page, "!!document.querySelector('.tab[data-pane=\"clock\"]')")
        [op] = drag(page, "groups")                                      # its tab, dragged out
        assert (op["op"], op["pane"], op["window"]) == ("window", "groups", None)


@needs_browser
@on_windows
def test_a_pane_from_another_window_dropped_on_a_pane_tabs_or_splits_there(app):
    fresh(app)
    assert app.edit_layout({"op": "window", "pane": "clock", "window": None})["ok"]
    with page_probe.Browser(app.url + "/?window=window2", size=(900, 700), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('clock')}")
        page.evaluate(SPY)
        # no dragstart in this page: the drag began in the main window, which only its data says
        drop = """(({pane, x, y}) => {
          const data = new DataTransfer(), tile = document.querySelector('#tiles .tile[data-pane="clock"]');
          data.setData('text/x-pane', pane);
          const box = tile.getBoundingClientRect(), body = tile.querySelector('.tile-body');
          const at = {dataTransfer: data, bubbles: true, cancelable: true,
                      clientX: box.left + box.width * x, clientY: box.top + box.height * y};
          const taken = !body.dispatchEvent(new DragEvent('dragover', at));
          body.dispatchEvent(new DragEvent('drop', at));
          return [taken, asked.splice(0)];
        })(%s)"""
        taken, ops = page.evaluate(drop % "{pane: 'groups', x: 0.5, y: 0.5}")
        assert taken and ops == [{"op": "tab", "pane": "groups", "to": "clock"}]
        wait_for(page, "!!document.querySelector('.tab[data-pane=\"groups\"]')")
        assert app.edit_layout({"op": "untab", "pane": "groups"})["ok"]
        wait_for(page, f"{on_screen('groups')} && !document.querySelector('.tab[data-pane=\"groups\"]')")
        taken, ops = page.evaluate(drop % "{pane: 'parameters', x: 0.5, y: 0.95}")
        assert taken and ops == [{"op": "move", "pane": "parameters", "to": "clock", "side": "bottom"}]


@needs_browser
@on_windows
def test_a_main_window_with_no_panes_left_takes_one_dropped_anywhere_in_it(app):
    fresh(app)
    assert app.edit_layout({"op": "window", "pane": "clock", "window": None})["ok"]
    for pane in layout.windows(app.state()["layout"])["main"]:
        assert app.edit_layout({"op": "hide", "pane": pane})["ok"]
    with page_probe.Browser(app.url, size=(1400, 900), gpu=False) as page:
        wait_for(page, "typeof CFG !== 'undefined' && !!CFG && !!document.querySelector('#tiles > .empty')")
        page.evaluate(SPY)
        assert page.evaluate("""(() => {
          const data = new DataTransfer(), tiles = document.getElementById('tiles');
          data.setData('text/x-pane', 'clock');
          const at = {dataTransfer: data, bubbles: true, cancelable: true, clientX: 30, clientY: 700};
          const taken = !tiles.dispatchEvent(new DragEvent('dragover', at));
          tiles.dispatchEvent(new DragEvent('drop', at));
          return [taken, asked.splice(0)];
        })()""") == [True, [{"op": "window", "pane": "clock", "window": "main"}]]
        wait_for(page, on_screen("clock"))
        assert page.evaluate("document.getElementById('tiles').ondrop === null")     # its panes take them now
