"""A pane dragged out of its window gets one of its own where it was let go, and a pane window dragged
onto another docks there. The page, in a headless Edge or Chrome, is given its own mouse (in the app,
where it follows a drag itself) and real DragEvents (elsewhere), never the computer's; the host's side
is in test_lumensynth_pane_drag.py. Skips without Edge or Chrome."""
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
        assert time.monotonic() < end, f"never: {expression}; the page: {page.where()}"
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
        end = time.monotonic() + 10
        while len(app.state()["layout"]["windows"]) < 2 and time.monotonic() < end:     # sent: it lands a moment later
            time.sleep(0.05)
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
        

# --- in the app on Windows the page follows the mouse itself (tiles.js pull), and the host says what is under it

APP = """window.under = 'main'; window.answer = {window: 'main'}; window.heard = [];
  window.pywebview = {api: {sync_windows: () => {}, pane_drags: async () => true,
    pane_over: async (wid, pane, ...size) => { heard.push(pane); window.size = size; return pane && {window: under}; },
    pane_let_go: async (wid, pane, w, h) => { heard.push(['let go', wid, pane, w > 100, h > 30]); return answer; }}};"""
BAR = """(p => { const t = document.querySelector(`#tiles .tile[data-pane="${p}"]`);
  const b = (t.querySelector(`.tab[data-pane="${p}"]`) || t.querySelector('.tile-bar')).getBoundingClientRect(),
        r = t.getBoundingClientRect();
  return {bar: [b.left + 20, b.top + 6], middle: [r.left + r.width / 2, r.top + r.height / 2],
          left: [r.left + 12, r.top + r.height / 2]}; })(%r)"""
MARK = "(m => m && [m.textContent, m.closest('.tile') ? m.closest('.tile').dataset.pane : 'all'])(document.querySelector('.drop span'))"


class Mouse:
    """The page's own mouse, pressed on a pane's bar and moved in steps."""

    def __init__(self, page, at):
        self.page, self.at = page, at
        self.send("mouseMoved")
        self.send("mousePressed", button="left", clickCount=1)

    def send(self, kind, **more):
        self.page.call("Input.dispatchMouseEvent", type=kind, x=self.at[0], y=self.at[1], **more)

    def to(self, at, steps=6):
        (x, y), (u, v) = self.at, at
        for k in range(1, steps + 1):
            self.at = (x + (u - x) * k / steps, y + (v - y) * k / steps)
            self.send("mouseMoved", button="left", buttons=1)
        self.page.evaluate("new Promise(r => setTimeout(r, 60))")

    def up(self):
        self.send("mouseReleased", button="left", clickCount=1)
        self.page.evaluate("new Promise(r => setTimeout(r, 60))")


@pytest.fixture
def followed(app):
    fresh(app)
    with page_probe.Browser(app.url, size=(1400, 900), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('clock')}")
        page.evaluate(SPY + APP)
        wait_for(page, "!document.querySelector('#tiles [draggable=true]')")         # its own drag, not the browser's
        yield page


@needs_browser
@on_windows
def test_a_pane_the_page_follows_shows_where_it_goes_and_goes_there(followed):
    clock, graph = followed.evaluate(BAR % "clock"), followed.evaluate(BAR % "graph")
    mouse = Mouse(followed, clock["bar"])
    mouse.to(graph["middle"])
    assert followed.evaluate(MARK) == ["Add as a tab", "graph"]
    assert followed.evaluate("getComputedStyle(document.querySelector('#graph') || document.body).cursor") == "grabbing"
    mouse.to(graph["left"])
    assert followed.evaluate(MARK) == ["Split left", "graph"] and followed.evaluate("asked.length") == 0
    mouse.up()
    assert followed.evaluate("asked.splice(0)") == [{"op": "move", "pane": "clock", "to": "graph", "side": "left"}]
    assert followed.evaluate(MARK) is None and not followed.evaluate("document.documentElement.matches('.pulling')")


@needs_browser
@on_windows
def test_a_pane_followed_outside_the_window_opens_one_where_the_host_says(followed):
    mouse = Mouse(followed, followed.evaluate(BAR % "clock")["bar"])
    followed.evaluate("under = null; answer = {bounds: [-1800, 50, 600, 400]}")
    mouse.to((1500, 450))                                                # right of the page: its moves still come
    assert followed.evaluate("heard.length") > 0 and followed.evaluate(MARK) is None
    width, height, name = followed.evaluate("size")                      # what the host outlines
    assert width > 100 and height > 30 and name == followed.evaluate("CFG.layout.names.clock || 'clock'")
    mouse.up()
    assert followed.evaluate("heard.at(-1)") == ["let go", "main", "clock", True, True]
    assert followed.evaluate("asked.splice(0)") == [{"op": "window", "pane": "clock", "window": None,
                                                    "bounds": [-1800, 50, 600, 400]}]


@needs_browser
@on_windows
def test_esc_a_click_and_another_window_over_this_one_move_nothing_here(followed):
    clock, graph = followed.evaluate(BAR % "clock"), followed.evaluate(BAR % "graph")
    mouse = Mouse(followed, clock["bar"])                                # a click: no drag
    mouse.up()
    assert followed.evaluate("[heard.length, asked.length]") == [0, 0]
    mouse = Mouse(followed, clock["bar"])
    mouse.to(graph["middle"])
    followed.evaluate("window.left = 0; pywebview.api.leave_fullscreen = () => { left += 1; }")
    followed.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
    assert followed.evaluate(MARK) is None and followed.evaluate("heard.at(-1)") is None
    assert followed.evaluate("left") == 0                                # Esc only cancelled the drag
    mouse.up()
    mouse = Mouse(followed, clock["bar"])
    followed.evaluate("under = 'window2'; answer = {}")                  # a window on top of the graph took it
    mouse.to(graph["middle"])
    assert followed.evaluate(MARK) is None
    mouse.up()
    assert followed.evaluate("asked.splice(0)") == []


@needs_browser
@on_windows
def test_a_finger_starts_no_drag_the_host_would_follow_by_the_mouse(followed):
    press = """((kind) => { const b = document.querySelector('#tiles .tile[data-pane="clock"] .tile-bar'), r = b.getBoundingClientRect();
      const send = (type, d) => b.dispatchEvent(new PointerEvent(type, {pointerId: 1, pointerType: kind, button: 0, buttons: 1,
        bubbles: true, clientX: r.left + 20 + d, clientY: r.top + 6 + d}));
      document.getElementById('tiles').setPointerCapture = () => {};
      send('pointerdown', 0); send('pointermove', 30); send('pointerup', 30); return heard.splice(0).length; })(%r)"""
    assert followed.evaluate(press % "touch") == 0
    assert followed.evaluate(press % "pen") > 0


@needs_browser
@on_windows
def test_a_window_dragged_over_this_one_shows_where_it_docks_and_docks(app):
    fresh(app)
    assert app.edit_layout({"op": "window", "pane": "clock", "window": None})["ok"]
    with page_probe.Browser(app.url, size=(1400, 900), gpu=False) as page:
        wait_for(page, f"typeof CFG !== 'undefined' && !!CFG && {on_screen('graph')} && !{on_screen('clock')}")
        page.evaluate(SPY)
        x, y = page.evaluate(BAR % "graph")["left"]
        assert page.evaluate(f"paneDrag.over({{window: 'window2'}}, {x}, {y})") is True      # as the host says it
        assert page.evaluate(MARK) == ["Split left (hold Ctrl to keep it a window)", "graph"]
        assert page.evaluate("paneDrag.over(null, 0, 0)") is False and page.evaluate(MARK) is None
        assert page.evaluate("paneDrag.over({window: 'main'}, %s, %s)" % (x, y)) is False
        assert page.evaluate(f"paneDrag.drop({{window: 'window2'}}, {x}, {y})") is True
        assert page.evaluate("asked.splice(0)") == [{"op": "dock", "window": "window2", "to": "graph", "side": "left"}]
        wait_for(page, on_screen("clock"))
        assert [w["id"] for w in app.state()["layout"]["windows"]] == ["main"]
