"""The pointer on the wall (#962): while a Mapping's Edit is on and the mouse is over the Mapping
pane's Output view, its output shows a pointer at that place, to aim by while watching the wall.

The first half drives the headless Host (Host.map_pointer, what the page's request calls) and reads
the Mapping's own output; the rest drives the real page in a headless Edge or Chrome with real mouse
events, and skips without one.

The pointer is a ring about the place with a dot at its middle, white with black either side, its
ring's radius 3 % of the output's shorter side: 14.4 px on a 480 px output. The picture is an
opaque black or white Swatch, so what changed is the pointer."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import page_probe  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
S = 480                                 # the output, px: the ring's radius is 14.4
RADIUS = 0.03 * S
FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]
BLACK, WHITE = {"r": 0, "g": 0, "b": 0}, {"r": 1, "g": 1, "b": 1}
AT = (0.6, 0.35)                        # clear of the outlines and handles at the output's edges


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((S, S), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def patch(colour=BLACK, maps=("map1",), **params):
    """A Swatch into each Mapping, its one surface over the whole output."""
    instances = [{"id": "src1", "module": "swatch", "params": colour}]
    wires = []
    for mid in maps:
        instances.append({"id": mid, "module": "mapping", "params": {"sender": mid, "edit": True, **params},
                          "mapping": {"surfaces": [{"id": "surface1", "from": FULL, "to": FULL}], "fit": True}})
        wires.append({"from": ["src1", "picture"], "to": [mid, "picture1"]})
    return {"format": 1, "instances": instances, "wires": wires}


def frame(host, mid="map1"):
    host.run_frame()
    return host.sent_frame(mid).astype(int)


def changed(a, b):
    """The pixels two frames differ on."""
    return np.abs(a - b).max(axis=-1) > 40


def disc(f, at, radius):
    """A mask of the pixels of `f` within `radius` px of `at` (frame fractions)."""
    h, w = f.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    return np.hypot(x + 0.5 - at[0] * w, y + 0.5 - at[1] * h) <= radius


def on_ring(at, angle, radius=RADIUS, size=S):
    """The (row, column) `radius` px from `at` at `angle` degrees."""
    a = np.radians(angle)
    return int(at[1] * size + radius * np.sin(a)), int(at[0] * size + radius * np.cos(a))


# --- In the output

def test_edit_mode_draws_a_pointer_at_its_place(host):
    host.load_patch(patch())
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    with_it = frame(host)
    drawn = changed(plain, with_it)
    assert drawn[int(AT[1] * S), int(AT[0] * S)]                        # the dot at its middle
    assert all(drawn[on_ring(AT, angle)] for angle in (0, 90, 180, 270, 45))
    assert not any(drawn[on_ring(AT, angle, RADIUS * 0.55)] for angle in (0, 90, 180, 270))
    assert not (drawn & ~disc(with_it, AT, RADIUS * 1.6)).any()         # nothing anywhere else: no arms
    host.map_pointer("map1", None)
    assert np.array_equal(frame(host), plain)


def test_it_follows_the_last_place_given(host):
    host.load_patch(patch())
    plain = frame(host)
    host.map_pointer("map1", [0.2, 0.2])
    host.map_pointer("map1", [0.7, 0.8])
    drawn = changed(plain, frame(host))
    assert drawn[int(0.8 * S), int(0.7 * S)] and not drawn[int(0.2 * S), int(0.2 * S)]


def test_there_is_none_while_edit_is_off(host):
    host.load_patch(patch(edit=False))
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    assert np.array_equal(frame(host), plain)
    assert host.apply_control_message("/lumensynth/map1/edit", [1])
    assert changed(plain, frame(host))[on_ring(AT, 0)]
    assert host.apply_control_message("/lumensynth/map1/edit", [0])
    assert np.array_equal(frame(host), plain)


@pytest.mark.parametrize("colour, light", [(BLACK, True), (WHITE, False)], ids=["on black", "on white"])
def test_it_reads_on_black_and_on_white(host, colour, light):
    host.load_patch(patch(colour))
    host.map_pointer("map1", list(AT))
    around = frame(host)[disc(frame(host), AT, RADIUS * 1.6)][:, :3]
    opposite = around.max(axis=1) > 200 if light else around.max(axis=1) < 60
    same = around.max(axis=1) < 60 if light else around.min(axis=1) > 200
    assert opposite.sum() > 100 and same.sum() > 100                    # both a bright and a dark part


def test_it_is_as_large_on_the_wall_at_any_output_size(ctx, tmp_path):
    def reach(size):
        with Host((size, size), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
                  folder=str(tmp_path / str(size))) as h:
            h.load_patch(patch())
            plain = frame(h)
            h.map_pointer("map1", list(AT))
            ys, xs = np.nonzero(changed(plain, frame(h)))
            return (xs.max() - xs.min() + 1) / size, (ys.max() - ys.min() + 1) / size

    small, large = reach(480), reach(1440)
    assert small == pytest.approx(large, abs=0.006)
    assert 0.06 < large[0] < 0.09                                       # about 3 % of it each way


def test_it_shows_over_a_blackout_as_the_outlines_do(host):
    host.load_patch(patch(blackout=True))
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    assert changed(plain, frame(host))[on_ring(AT, 0)]


def test_it_is_not_the_crosshair_of_a_selected_point(host):
    host.load_patch(patch())
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    drawn = changed(plain, frame(host))
    for r, c in ((int(AT[1] * S), int(AT[0] * S) + 100), (int(AT[1] * S) + 100, int(AT[0] * S))):
        assert not drawn[r, c]                                          # no arms
    pointer = frame(host)[drawn][:, :3]
    assert not ((pointer[:, 0] > 200) & (pointer[:, 1] > 100) & (pointer[:, 2] < 60)).any()     # no amber


def test_only_the_mapping_pointed_at_shows_it(host):
    host.load_patch(patch(maps=("map1", "map2")))
    plain1, plain2 = frame(host), host.sent_frame("map2").astype(int)

    def shows():
        host.run_frame()
        return (changed(plain1, host.sent_frame("map1").astype(int)).any(),
                changed(plain2, host.sent_frame("map2").astype(int)).any())

    host.map_pointer("map1", list(AT))
    assert shows() == (True, False)
    host.map_pointer("map2", list(AT))
    assert shows() == (False, True)
    host.map_pointer("map1", None)                                      # not where it is now
    assert shows() == (False, True)
    host.map_pointer("MAP2", None)                                      # its id in any letters, as to set it
    assert shows() == (False, False)


def test_it_leaves_the_wall_by_itself_unless_it_is_said_again(host):
    now = [100.0]
    host.load_patch(patch())
    host.graph.map_pointer.clock = lambda: now[0]
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    now[0] += 1.9
    assert changed(plain, frame(host)).any()
    host.map_pointer("map1", list(AT))                                  # a mouse held still: said again
    now[0] += 1.9
    assert changed(plain, frame(host)).any()
    now[0] += 0.2                                                       # 2.1 s after the last
    assert np.array_equal(frame(host), plain)


def test_a_patch_opened_has_no_pointer(host):
    host.load_patch(patch())
    plain = frame(host)
    host.map_pointer("map1", list(AT))
    host.load_patch(patch())
    assert np.array_equal(frame(host), plain)


def test_it_is_no_edit_of_the_patch(host):
    host.load_patch(patch())
    graph, revision, before = host.graph, host.revision, host.patch()
    host.map_pointer("map1", list(AT))
    host.map_pointer("map1", [0.1, 0.9])
    host.run_frame()
    assert host.patch() == before and not host.unsaved()
    assert host.graph is graph and host.revision == revision            # nothing rebuilt, nobody told
    host.map_pointer("map1", None)
    host.apply_edits([{"op": "map_undo", "id": "map1"}])                # and no step of Undo
    assert host.patch() == before


def test_it_works_while_editing_is_locked_on_air(host, monkeypatch):
    host.load_patch(patch())
    plain = frame(host)
    monkeypatch.setattr(host, "shown_outputs", lambda: ["map1"])        # its projector showing
    host.run_frame()
    assert host.edit_lock()["locked"]
    host.map_pointer("map1", list(AT))
    assert changed(plain, frame(host))[on_ring(AT, 0)]


def test_a_place_off_the_picture_draws_nothing_wrong(host):
    host.load_patch(patch())
    plain = frame(host)
    for place in ([1.5, 0.5], [-4, 7], [1e300, -1e300]):
        host.map_pointer("map1", place)
        assert np.array_equal(frame(host), plain), place


@pytest.mark.parametrize("bad", ["x", [1], [1, 2, 3], [float("nan"), 0], [float("inf"), 0], [True, 0], {}],
                         ids=str)
def test_a_bad_place_is_refused(host, bad):
    host.load_patch(patch())
    with pytest.raises(ValueError):
        host.map_pointer("map1", bad)


def test_only_a_mapping_takes_a_pointer(host):
    host.load_patch(patch())
    for iid in ("src1", "nothing"):
        with pytest.raises(ValueError):
            host.map_pointer(iid, list(AT))
    host.map_pointer("nothing", None)                                   # gone already: nothing to say


# --- The page, in a browser

PAGE_PATCH = {"format": 3, "canvas": [640, 360], "instances": [
    {"id": "black", "module": "solid", "params": {"color": "#000000"}},
    {"id": "map1", "name": "Mapping 1", "module": "mapping", "params": {"edit": True}},
    {"id": "map2", "name": "Mapping 2", "module": "mapping", "params": {"edit": True, "sender": "Map 2"}}],
    "wires": [{"from": ["black", "picture"], "to": ["map1", "picture1"]},
              {"from": ["black", "picture"], "to": ["map2", "picture1"]}]}

in_a_browser = pytest.mark.skipif(sys.platform != "win32" or page_probe.find_browser() is None,
                                  reason="the page's browser tests run on Windows, in headless Edge or Chrome")


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.open_sender = Senders()      # sends on any platform (Spout won't open on Linux)
        app.host.sends.unavailable = {}
        app.on_frame_thread(lambda: app.host.load_patch(PAGE_PATCH))
        yield app


def on_the_wall(app, mid="map1"):
    """Where the pointer is in the Mapping's output, (x, y) as shares of it, or None: the middle
    of the bright pixels inside the margin that holds the surface's outline and corner handles."""
    ok, f = app.on_frame_thread(lambda: app.host.sent_frame(mid))
    assert ok, f
    h, w = f.shape[:2]
    inside = f[20:h - 20, 20:w - 20, :3].max(axis=-1) > 150
    if not inside.any():
        return None
    ys, xs = np.nonzero(inside)
    return (xs.mean() + 20.5) / w, (ys.mean() + 20.5) / h


def comes_to(app, want, seconds=10, mid="map1"):
    """Wait till the pointer is at `want` on the wall (None: till there is none)."""
    end = time.monotonic() + seconds
    while True:
        got = on_the_wall(app, mid)
        arrived = got is None if want is None else got is not None and got == pytest.approx(want, abs=0.012)
        if arrived:
            return
        assert time.monotonic() < end, f"the pointer is at {got}, not {want}"
        time.sleep(0.05)


class Pane:
    """The Outputs window in a page, and a mouse over it."""

    def __init__(self, app, browser):
        self.app, self.page = app, browser

    def until(self, js, seconds=20):
        end = time.monotonic() + seconds
        while not self.page.evaluate(js):
            assert time.monotonic() < end, f"never: {js}"
            time.sleep(0.05)

    def rect(self, selector, n=-1):
        """[left, top, width, height] of the n-th of the elements `selector` finds (-1: the last)."""
        return self.page.evaluate(f"(() => {{ const r = [...document.querySelectorAll('{selector}')].at({n})"
                                  ".getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")

    def at(self, u, v, n=-1):
        """The window point of the Output view's frame at (u, v) (n 0, in Both: the input's)."""
        left, top, width, height = self.rect("#mapping .map-frame", n)
        return left + u * width, top + v * height

    def move(self, point):
        self.page.call("Input.dispatchMouseEvent", type="mouseMoved", x=point[0], y=point[1])

    def over(self, u, v):
        self.move(self.at(u, v))

    def press(self, name):
        """The button of that name in the Outputs window's header."""
        self.page.evaluate("[...document.querySelectorAll('#mapping .map-head button')]"
                           f".find(b => b.textContent === '{name}').click()")

    def count_requests(self):
        """From here on, note each of the page's pointer requests: how many, and the most at once."""
        self.page.evaluate("""(() => {
            const real = window.fetch;
            window.pointed = {asked: [], now: 0, most: 0};
            window.fetch = async (path, init) => {
              if (path !== "/api/map_pointer") return real(path, init);
              pointed.asked.push(JSON.parse(init.body).at);
              pointed.most = Math.max(pointed.most, ++pointed.now);
              try { return await real(path, init); } finally { pointed.now--; }
            };
          })()""")


def opened(app, browser):
    pane = Pane(app, browser)
    page_probe.settle(browser, len(PAGE_PATCH["instances"]))
    page_probe.open_output(browser)
    pane.until("!!document.querySelector('#mapping .map-stage')?.offsetParent"
               " && !!window.mappingReport && mappingReport().mapping === 'map1'")
    time.sleep(0.5)                     # its tile and side panels laid out
    return pane


def showing(browser_size=(1600, 1000)):
    return dict(size=browser_size, gpu=False)


@in_a_browser
def test_the_pointer_follows_the_mouse_over_the_output_and_leaves_with_it(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        pane.over(0.3, 0.4)
        comes_to(app, (0.3, 0.4))
        pane.over(0.7, 0.6)
        comes_to(app, (0.7, 0.6))
        assert on_the_wall(app, "map2") is None                 # only the Mapping the pane edits
        left, top, _, _ = pane.rect("#mapping .map-stage")
        pane.move((left + 40, top - 30))                        # up onto the header
        comes_to(app, None, seconds=1)                          # at once, not when it runs out
        pane.over(0.5, 0.5)
        comes_to(app, (0.5, 0.5))
        time.sleep(3.5)                                         # held still: the page says so again
        assert on_the_wall(app) == pytest.approx((0.5, 0.5), abs=0.012)


@in_a_browser
def test_it_goes_when_the_window_loses_the_mouse(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        # another window in front, the mouse out of the window, and a finger lifted off a touch screen
        for lost in ("window.dispatchEvent(new Event('blur'))",
                     "document.documentElement.dispatchEvent(new PointerEvent('pointerleave'))",
                     "window.dispatchEvent(new PointerEvent('pointerup', {pointerType: 'touch', clientX: %f, clientY: %f}))"
                     % pane.at(0.4, 0.5)):
            pane.over(0.4, 0.5)
            comes_to(app, (0.4, 0.5))
            browser.evaluate(lost)
            comes_to(app, None, seconds=1)
            time.sleep(0.6)
            assert on_the_wall(app) is None, lost               # and no timer brings it back


@in_a_browser
def test_it_is_at_the_right_place_zoomed_in_and_panned(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        was = pane.rect("#mapping .map-frame")
        x, y = pane.at(0.2, 0.2)
        browser.wheel(x, y, -400)                               # zoomed about a point left and high
        pane.until(f"document.querySelector('#mapping .map-frame').getBoundingClientRect().width > {was[2] * 1.3}")
        left, top, width, height = pane.rect("#mapping .map-stage")
        middle = (left + width / 2, top + height / 2)
        frame_left, frame_top, frame_width, frame_height = pane.rect("#mapping .map-frame")
        want = ((middle[0] - frame_left) / frame_width, (middle[1] - frame_top) / frame_height)
        assert abs(want[0] - 0.5) > 0.05 or abs(want[1] - 0.5) > 0.05     # off centre: a real test
        pane.move(middle)
        comes_to(app, want)
        browser.wheel(*middle, 150)                             # the view moves under a still mouse
        time.sleep(0.5)
        frame_left, frame_top, frame_width, frame_height = pane.rect("#mapping .map-frame")
        comes_to(app, ((middle[0] - frame_left) / frame_width, (middle[1] - frame_top) / frame_height))
        browser.evaluate("api('/api/settings', {interface: {size: 150}})")     # the whole page in CSS zoom
        pane.until("document.documentElement.style.zoom === '1.5'")
        pane.press("Fill window")                               # in sight, at this size
        time.sleep(0.5)
        pane.press("Fit")
        time.sleep(0.5)
        assert pane.at(0.25, 0.7)[1] < browser.evaluate("innerHeight")
        pane.over(0.25, 0.7)
        comes_to(app, (0.25, 0.7))


@in_a_browser
def test_edit_off_shows_none_and_turned_on_under_a_still_mouse_shows_it(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        assert app.host.apply_control_message("/lumensynth/map1/edit", [0])
        time.sleep(1)
        pane.count_requests()
        for u in (0.3, 0.4, 0.5):
            pane.over(u, 0.5)
        time.sleep(1.5)
        assert on_the_wall(app) is None
        assert browser.evaluate("pointed.asked.length") == 0    # nothing sent with Edit off
        assert app.host.apply_control_message("/lumensynth/map1/edit", [1])
        comes_to(app, (0.5, 0.5))
        assert app.host.apply_control_message("/lumensynth/map1/edit", [0])
        comes_to(app, None, seconds=2)


@in_a_browser
def test_a_page_that_is_gone_leaves_nothing_on_the_wall(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        pane.over(0.5, 0.5)
        comes_to(app, (0.5, 0.5))
        browser.call("Page.navigate", url="about:blank")        # closed, reloaded or the link lost
        gone = time.monotonic()
        comes_to(app, None, seconds=3)
        assert time.monotonic() - gone < 3


@in_a_browser
def test_a_pane_hidden_under_the_pointer_takes_it_with_it(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        pane.over(0.5, 0.5)
        comes_to(app, (0.5, 0.5))
        browser.evaluate("api('/api/layout', {op: 'hide', pane: 'mapping'})")
        comes_to(app, None, seconds=2)


@in_a_browser
def test_another_view_shows_none_and_both_shows_it_over_the_output_only(app):
    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as browser:
        pane = opened(app, browser)
        pane.press("Fill window")                               # a narrow tile shows one stage of the two
        pane.press("Input")
        time.sleep(0.5)
        pane.count_requests()
        pane.over(0.5, 0.5)
        time.sleep(1.5)
        assert on_the_wall(app) is None and browser.evaluate("pointed.asked.length") == 0
        pane.press("Both")
        pane.until("mappingReport().both && document.querySelectorAll('#mapping .map-stage').length === 2")
        time.sleep(0.5)
        pane.move(pane.at(0.3, 0.5, n=0))                       # the input, above
        time.sleep(1.5)
        assert on_the_wall(app) is None and browser.evaluate("pointed.asked.length") == 0
        pane.move(pane.at(0.3, 0.5, n=1))                       # the output, below
        comes_to(app, (0.3, 0.5))
        pane.move(pane.at(0.7, 0.5, n=0))
        comes_to(app, None, seconds=1)


@in_a_browser
def test_the_mapping_picked_in_the_pane_is_the_one_that_shows_it(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        pane.over(0.5, 0.5)
        comes_to(app, (0.5, 0.5))
        browser.evaluate("(() => { const p = document.querySelector('#mapping .map-pick');"
                         " p.value = 'map2'; p.onchange(); })()")
        pane.until("mappingReport().mapping === 'map2'")
        time.sleep(0.3)
        pane.over(0.4, 0.6)
        comes_to(app, (0.4, 0.6), mid="map2")
        comes_to(app, None, seconds=1)


@in_a_browser
def test_a_fast_mouse_sends_no_pile_of_requests(app):
    with page_probe.Browser(app.url, **showing()) as browser:
        pane = opened(app, browser)
        pane.count_requests()
        # 600 moves at once, as a mouse faster than the page draws: one request, of the last place
        burst = """(() => {
            const frame = [...document.querySelectorAll('#mapping .map-frame')].at(-1), r = frame.getBoundingClientRect();
            const svg = frame.querySelector('svg');
            for (let i = 0; i < 600; i++) svg.dispatchEvent(new PointerEvent("pointermove",
                {bubbles: true, clientX: r.left + r.width * (0.2 + 0.6 * i / 599), clientY: r.top + r.height * 0.5}));
          })()"""
        browser.evaluate(burst)
        comes_to(app, (0.8, 0.5))
        assert browser.evaluate("pointed.asked.length") <= 2
        # and moves for 2 s, many to a frame: never two under way, and no more than one a frame of the app's
        browser.evaluate("pointed.asked.length = 0; pointed.most = 0")
        first = app.frame
        moves = browser.evaluate("""(async () => {
            const frame = [...document.querySelectorAll('#mapping .map-frame')].at(-1), r = frame.getBoundingClientRect();
            const svg = frame.querySelector('svg'), end = performance.now() + 2000;
            let n = 0;
            while (performance.now() < end) {
              svg.dispatchEvent(new PointerEvent("pointermove", {bubbles: true,
                  clientX: r.left + r.width * (0.2 + 0.6 * (n++ % 100) / 100), clientY: r.top + r.height * 0.3}));
              await new Promise(done => setTimeout(done, 2));
            }
            return n;
          })()""")
        frames = app.frame - first
        asked, most = browser.evaluate("[pointed.asked.length, pointed.most]")
        assert moves > 2 * frames                               # faster than the app draws
        assert most == 1 and 0 < asked <= frames + 2, (moves, frames, asked, most)
        last = 0.2 + 0.6 * ((moves - 1) % 100) / 100            # the newest place wins
        comes_to(app, (last, 0.3))
