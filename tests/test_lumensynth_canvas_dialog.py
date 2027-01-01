"""The most a canvas may be, over HTTP and on the page (scoobiekw/MagicLumenSynth#970): what the
graphics card can draw, a side; what a size costs in graphics memory, said in the canvas dialog as
it is typed; and its warning. An App in this process on a stand-in card (Host.max_canvas and
Memory.free, so nothing is made at the limit), and the real page in a headless Edge or Chrome. The
host's side is in test_lumensynth_canvas_size.py."""
import json
import os
import socket
import sys
import time
import urllib.request

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth.app import App  # noqa: E402

PATCH = {"format": 1, "canvas": [320, 180],
         "instances": [{"id": "pattern1", "module": "pattern"}, {"id": "geometry1", "module": "geometry"}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["geometry1", "picture"]}]}

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
on_windows = pytest.mark.skipif(sys.platform != "win32",      # as test_lumensynth_page_late_panes.py
                                reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time")


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    check_context(330)
    folder = tmp_path_factory.mktemp("canvas_dialog")
    patch = folder / "small.json"
    patch.write_text(json.dumps(PATCH), encoding="utf-8")
    before = os.environ.get("LUMENSYNTH_CONFIG_DIR")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = str(folder / "settings")
    a = App(str(folder / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), controller_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0},
            fps=5, advertise=False)
    a.start()
    try:
        opened = a.open_patch_file(str(patch))
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()
        if before is None:
            os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        else:
            os.environ["LUMENSYNTH_CONFIG_DIR"] = before


@pytest.fixture
def card(app, monkeypatch):
    """Sets the stand-in card: the most px a side it draws, and its free bytes (None: not told).
    The canvas is 320 x 180 again afterwards."""
    def stand_in(most=16384, free=4 << 30):
        def swap():
            monkeypatch.setattr(app.host, "max_canvas", most)
            monkeypatch.setattr(app.host.memory, "look", lambda: False)     # a frame wouldn't read the card
            monkeypatch.setattr(app.host.memory, "free", free)
        ok, said = app.on_frame_thread(swap)        # between frames: one reading the card would set its own free after this
        assert ok, said

    yield stand_in
    monkeypatch.undo()
    assert call(app, "/api/canvas", {"width": 320, "height": 180})["ok"]


def call(app, path, body=None):
    req = urllib.request.Request(app.url + path, None if body is None else json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def canvas(app):
    return call(app, "/api/state")["canvas"]


# --- HTTP

def test_the_config_says_the_most_the_card_draws(app, card):
    card(most=400)
    assert call(app, "/api/config")["max_canvas"] == 400


def test_the_canvas_at_the_cards_limit_is_set_and_one_px_past_it_refused_with_the_limit(app, card):
    card(most=400)
    assert call(app, "/api/canvas", {"width": 400, "height": 30})["ok"]
    assert canvas(app) == [400, 30]
    refused = call(app, "/api/canvas", {"width": 401, "height": 30})
    assert not refused["ok"] and "1 to 400 px a side, not 401 × 30" in refused["error"], refused
    assert call(app, "/api/control", {"address": "/lumensynth/canvas", "args": [401, 30]})["ok"] is False
    assert canvas(app) == [400, 30]


def test_the_canvas_wizard_goes_by_the_cards_limit(app, card, monkeypatch):
    monkeypatch.setattr(app.cost, "status",                                 # a frame so cheap any size keeps the rate
                        lambda: {"gpu_ms": 0.001, "cpu_ms": 0.001, "gpu_error": None})
    for most in (600, 16384):
        card(most=most)
        said = call(app, "/api/canvas/wizard?aspect=4:1&feed=controller&input=7680x1920")
        assert said["ok"], said
        assert most - 32 <= said["plan"]["largest"][0] <= most, said["plan"]
        assert said["feed"]["native"][0] == min(most, 7680) and said["recommend"]["size"][0] <= most, said


def wizard(app, size):
    """The Canvas wizard for a surface fed whole to one input of `size` (w, h)."""
    return call(app, f"/api/canvas/wizard?aspect={size[0]}:{size[1]}&feed=controller&input={size[0]}x{size[1]}")


def frames_cost(app, monkeypatch, gpu_ms=0.001, gpu_error=None):
    """Stands in for the frame cost the wizard reads: by default so cheap any size keeps the rate."""
    monkeypatch.setattr(app.cost, "status", lambda: {"gpu_ms": gpu_ms, "cpu_ms": 0.001, "gpu_error": gpu_error})


@pytest.mark.parametrize("gpu_ms, gpu_error", [(0.001, None), (None, "the GPU can't be timed here")])
def test_the_canvas_wizard_warns_of_a_size_that_wont_fit(app, card, monkeypatch, gpu_ms, gpu_error):
    frames_cost(app, monkeypatch, gpu_ms, gpu_error)        # measured, or only the surface's own px to offer
    card(free=0)
    said = wizard(app, (3840, 2160))
    assert said["ok"] and "You can still set it" in said["warning"], said
    assert wizard(app, (320, 180))["warning"] is None       # no bigger than the canvas now
    card(free=4 << 30)
    assert wizard(app, (3840, 2160))["warning"] is None


def test_the_cost_of_a_size_is_said_over_http(app, card):
    card(free=4 << 30)
    said = call(app, "/api/canvas/cost?width=5760&height=1080")
    assert said["ok"] and "95 MiB" not in said["says"] and "47 MiB" in said["says"] and said["warning"] is None, said
    card(free=0)
    assert call(app, "/api/canvas/cost?width=5760&height=1080")["warning"]
    card(most=400)
    refused = call(app, "/api/canvas/cost?width=401&height=30")
    assert not refused["ok"] and "1 to 400 px a side" in refused["error"], refused
    assert not call(app, "/api/canvas/cost?width=wide&height=30")["ok"]


# --- The dialog

def until(page, js, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if page.evaluate(js):
            return
        time.sleep(0.1)
    raise AssertionError(f"never: {js}; the dialog says {page.evaluate(SAID)!r}")


SAID = "document.querySelector('#dialog').textContent"
OPEN = """(() => {
  const press = e => e.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
  press([...document.querySelectorAll('button.top')].find(b => b.textContent === 'Edit'));
  for (const name of ['Canvas size', 'Custom…'])
    press([...document.querySelectorAll('ul.menu li')].find(li => li.querySelector('.label')?.textContent === name));
})()"""


def type_size(page, width, height):
    page.evaluate(f"""[...document.querySelectorAll('#dialog .canvas-custom input')].forEach((input, n) => {{
      input.value = [{width!r}, {height!r}][n];
      input.dispatchEvent(new Event('input', {{bubbles: true}}));
    }})""")


@pytest.fixture
def dialog(app):
    """The canvas dialog, open on the page."""
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as page:
        page_probe.settle(page, 2)
        until(page, "document.querySelectorAll('button.top').length > 0")
        page.evaluate(OPEN)
        until(page, "document.querySelector('#dialog').open")
        yield page


@on_windows
@needs_browser
def test_the_dialog_says_what_a_size_costs_as_it_is_typed_and_warns_where_it_wont_fit(app, card, request):
    card(free=4 << 30)
    page = request.getfixturevalue("dialog")
    until(page, f"{SAID}.includes('MiB')")          # as it opens: the canvas as it is
    type_size(page, 5760, 1080)
    until(page, f"{SAID}.includes('47 MiB')")
    assert page.evaluate("document.querySelector('#dialog .warn').textContent") == ""

    card(free=0)
    type_size(page, 16384, 2160)
    until(page, f"{SAID}.includes('270 MiB') && {SAID}.includes('You can still set it')")
    type_size(page, 64, 36)                         # smaller than the canvas: nothing to warn of
    until(page, "document.querySelector('#dialog .warn').textContent === ''")


@on_windows
@needs_browser
def test_the_dialog_refuses_a_size_past_the_limit_in_words_and_sets_one_at_it(app, card, request):
    card(most=400, free=4 << 30)
    page = request.getfixturevalue("dialog")
    assert "1 to 400 px a side" in page.evaluate(SAID)
    press_set = "[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Set').click()"
    type_size(page, 401, 30)
    until(page, f"{SAID}.includes('not 401 × 30')")     # said as typed, before Set
    page.evaluate(press_set)
    until(page, "document.querySelector('#dialog .bad')?.textContent.includes('1 to 400 px a side, not 401 × 30')")
    assert canvas(app) == [320, 180]
    type_size(page, 400, 30)
    page.evaluate(press_set)
    end = time.monotonic() + 20
    while canvas(app) != [400, 30] and time.monotonic() < end:
        time.sleep(0.2)
    assert canvas(app) == [400, 30]


@on_windows
@needs_browser
def test_a_canvas_warned_of_is_set_from_the_dialog(app, card, request):
    card(free=0)
    page = request.getfixturevalue("dialog")
    type_size(page, 640, 360)
    until(page, f"{SAID}.includes('You can still set it')")
    page.evaluate("[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Set').click()")
    end = time.monotonic() + 20
    while canvas(app) != [640, 360] and time.monotonic() < end:
        time.sleep(0.2)
    assert canvas(app) == [640, 360]


WIZARD = """(() => {
  const press = e => e.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
  press([...document.querySelectorAll('button.top')].find(b => b.textContent === 'Edit'));
  for (const name of ['Canvas size', 'Canvas wizard…'])
    press([...document.querySelectorAll('ul.menu li')].find(li => li.querySelector('.label')?.textContent === name));
})()"""
STEP = "document.querySelector('#dialog').open && document.querySelector('#dialog .canvas-fit').textContent.includes('{} of 3')"


def next_step(page):
    page.evaluate("[...document.querySelectorAll('#dialog button')].find(b => b.textContent === 'Next').click()")


@on_windows
@needs_browser
@pytest.mark.parametrize("free, warns", [(0, True), (4 << 30, False)])
def test_the_canvas_wizard_shows_the_warning_by_the_size_it_would_set(app, card, monkeypatch, free, warns):
    frames_cost(app, monkeypatch)
    card(free=free)
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as page:
        page_probe.settle(page, 2)
        until(page, "document.querySelectorAll('button.top').length > 0")
        page.evaluate(WIZARD)
        until(page, STEP.format(1))
        next_step(page)
        until(page, STEP.format(2))
        page.evaluate("""(() => {
          const radio = document.querySelector('#dialog input[value=controller]');
          radio.click();
        })()""")
        next_step(page)
        until(page, STEP.format(3))
        until(page, f"{SAID}.includes('Set 3840 × 2160')")      # first it may say it is still measuring
        shown = page.evaluate("document.querySelector('#dialog .warn')?.textContent || ''")
        before = page.evaluate("document.querySelector('#dialog .warn')?.previousElementSibling.textContent || ''")
    if warns:
        assert "You can still set it" in shown and before.startswith("Set 3840 × 2160"), (shown, before)
    else:
        assert shown == ""

