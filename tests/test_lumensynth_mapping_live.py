"""The Outputs window's own live picture (#952): the page asks the Viewer feed for it by a
"mapping:<id>" key (viewer_feed.py). It moves while the Mapping is on air, thumbnails and what is
sent stay as they were, and a pane not shown asks for none.

The app runs for real, with a stand-in for Spout and Syphon, so the Mapping is on air; the last test
is the real page in a headless Edge or Chrome, and skips without one."""
import base64
import io
import os
import sys
import time

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from lumensynth.viewer_feed import ViewerFeed  # noqa: E402
from lumensynth.viewer_feed import mapping_pictures  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402
from test_lumensynth_viewer_feed import Socket  # noqa: E402
from test_lumensynth_viewer_feed import frames_in  # noqa: E402

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)
# red into the Mapping's picture 1 (what its one surface shows), green into picture 2 (through a
# Color, which passes it on as it is)
PATCH = {"format": 3, "canvas": [640, 360], "instances": [
    {"id": "red", "module": "solid", "params": {"color": "#ff0000"}},
    {"id": "green", "module": "solid", "params": {"color": "#00ff00"}},
    {"id": "pass", "module": "color"},
    {"id": "map1", "name": "Mapping 1", "module": "mapping"}],
    "wires": [{"from": ["red", "picture"], "to": ["map1", "picture1"]},
              {"from": ["green", "picture"], "to": ["pass", "picture"]},
              {"from": ["pass", "picture"], "to": ["map1", "picture2"]}]}


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.open_sender = Senders()      # sends on any platform (Spout won't open on Linux)
        app.host.sends.unavailable = {}
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        yield app


def until(what, seconds=20):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "never"
        time.sleep(0.05)


def recolour(app, iid, colour):
    assert app.host.apply_control_message(f"/lumensynth/{iid}/color", ["#%02x%02x%02x" % colour])


def sent(app):
    ok, frame = app.on_frame_thread(lambda: app.host.sent_frame("map1"))
    assert ok, frame
    return frame


def latest(sock, key):
    """(width, height, the middle pixel's RGB) of the newest picture the fake page got for `key`."""
    found = [f for f in frames_in(list(sock.sent)) if f[0] == key]
    if not found:
        return None
    _, w, h, _, rgb = found[-1]
    return w, h, tuple(np.frombuffer(rgb, np.uint8).reshape(h, w, 3)[h // 2, w // 2])


def near(got, want):
    return got is not None and max(abs(int(a) - b) for a, b in zip(got, want)) <= 8


def test_a_mapping_key_names_the_mappings_output_or_what_is_wired_into_an_input(app):
    instances = app.host.graph.instances
    keys = ["mapping:map1", "mapping:map1/2", "mapping:map1/3", "mapping:red", "mapping:gone", "viewer1"]
    got = mapping_pictures(keys, instances)
    assert {k: v["shows"] for k, v in got.items()} == {
        "mapping:map1": ("map1", "picture"), "mapping:map1/2": ("pass", "picture"), "mapping:map1/3": None,
        "mapping:red": None, "mapping:gone": None}                  # not a Viewer's key: left alone
    assert {v["refresh_cap"] for v in got.values()} == {15}
    assert mapping_pictures([], instances) == {}


def test_a_mapping_picture_is_at_most_1280_px_and_its_size_comes_in_steps():
    feed = ViewerFeed(fps=60)
    client = feed.attach(Socket())
    client.show({"mapping:a": [700, 300], "mapping:b/1": [5000, 2000], "mapping:c": [1, 1], "viewer1": [700, 300]})
    assert feed.shown() == {"mapping:a": (960, 960), "mapping:b/1": (1280, 1280), "mapping:c": (320, 320),
                            "viewer1": (700, 300)}                  # a Viewer's pane: its own size still
    feed.close()


def test_the_picture_moves_on_air_and_what_is_sent_and_the_thumbnails_stay_as_they_were(app):
    until(lambda: "map1" in app._images and app.thumbs_paused)     # on air: each box has its one thumbnail
    before, thumbnail = sent(app), app._images["map1"][1]
    assert "map1" not in app.host.graph.watching and not app.viewer_feed.status()     # no pane: nothing asked
    sock = Socket()
    client = app.viewer_feed.attach(sock)
    client.show({"mapping:map1": [300, 200], "mapping:map1/2": [300, 200]})
    until(lambda: near((latest(sock, "mapping:map1") or (0, 0, None))[2], RED))
    until(lambda: latest(sock, "mapping:map1/2") is not None)
    assert latest(sock, "mapping:map1")[:2] == (320, 180)           # the canvas's shape, in a step of 320
    assert near(latest(sock, "mapping:map1/2")[2], GREEN)
    assert np.array_equal(sent(app), before)                        # the Output gets what it got
    recolour(app, "red", BLUE)
    until(lambda: near(latest(sock, "mapping:map1")[2], BLUE))      # live: no thumbnail is retaken on air
    assert app.thumbs_paused and app._images["map1"][1] == thumbnail
    client.show({})
    until(lambda: "map1" not in app.host.graph.watching)
    offered = app.viewer_feed.status()["mapping:map1"]["offered"]
    time.sleep(0.5)
    assert app.viewer_feed.status()["mapping:map1"]["offered"] == offered


def test_an_input_that_gets_no_picture_says_so_and_does_not_keep_the_last_one(app):
    sock = Socket()
    app.viewer_feed.attach(sock).show({"mapping:map1/2": [300, 200]})
    until(lambda: near((latest(sock, "mapping:map1/2") or (0, 0, None))[2], GREEN))
    assert app.edit([{"op": "remove_wire", "to": ["pass", "picture"]}])["ok"]
    assert app.host.apply_control_message("/lumensynth/pass/bypass", [1])     # bypassed with nothing in: none
    until(lambda: frames_in(list(sock.sent))[-1][1:3] == (0, 0))


def pixel(browser):
    """The colour on screen at the middle of the Outputs window's frame, under its outlines."""
    x, y = browser.evaluate("(() => { document.querySelector('#mapping .map-frame svg').style.visibility = 'hidden';"
                            " const r = document.querySelector('#mapping .map-frame').getBoundingClientRect();"
                            " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
    png = browser.call("Page.captureScreenshot", clip={"x": x, "y": y, "width": 1, "height": 1, "scale": 1})["data"]
    return Image.open(io.BytesIO(base64.b64decode(png))).convert("RGB").getpixel((0, 0))


def press(browser, name):
    """The button of that name in the Outputs window's header."""
    browser.evaluate("[...document.querySelectorAll('#mapping .map-head button')]"
                     f".find(b => b.textContent === '{name}').click()")


@needs_browser
@pytest.mark.parametrize("webgl", [True, False], ids=["webgl", "no webgl"])
def test_the_pane_draws_its_live_picture_and_asks_for_none_when_it_shows_none(app, webgl):
    def keys():
        return sorted(k for k in app.viewer_feed.shown() if k.startswith("mapping:"))

    def view(name):                                         # the header's Output, Input and Camera buttons
        press(browser, name)

    assert app.edit([{"op": "map_fit", "id": "map1", "fit": True}])["ok"]       # the Camera view is a fitted output's
    with page_probe.Browser(app.url, gpu=False, webgl=webgl) as browser:
        assert webgl or browser.evaluate("document.createElement('canvas').getContext('webgl')") is None
        page_probe.settle(browser, len(PATCH["instances"]))
        page_probe.open_output(browser)
        until(lambda: browser.evaluate("mappingReport().live") == "mapping:map1")
        assert keys() == ["mapping:map1"]
        until(lambda: near(pixel(browser), RED))
        recolour(app, "red", BLUE)
        until(lambda: near(pixel(browser), BLUE))
        view("Input")                                       # Input: the current surface's picture, live too
        until(lambda: keys() == ["mapping:map1/1"])
        until(lambda: browser.evaluate("mappingReport().live") == "mapping:map1/1")
        assert app.host.apply_control_message("/lumensynth/pass/bypass", [1])
        assert app.edit([{"op": "remove_wire", "to": ["pass", "picture"]},           # nothing in, so nothing out:
                         {"op": "add_wire", "from": ["pass", "picture"], "to": ["map1", "picture1"]}])["ok"]
        until(lambda: browser.evaluate("mappingReport().live") is None)              # not red's last picture
        assert browser.evaluate("getComputedStyle(document.querySelector('#mapping .map-frame canvas')).visibility") == "hidden"
        view("Camera")                                      # Camera: the camera's picture, not the feed's
        until(lambda: keys() == [])
        view("Output")
        until(lambda: keys() == ["mapping:map1"])
        browser.evaluate("api('/api/layout', {op: 'hide', pane: 'mapping'})")
        until(lambda: keys() == [])
        until(lambda: "map1" not in app.host.graph.watching)


@needs_browser
def test_both_shows_a_live_picture_on_each_of_its_two_stages(app):
    def keys():
        return sorted(k for k in app.viewer_feed.shown() if k.startswith("mapping:"))

    def drawn():
        return browser.evaluate("[mappingReport().live, mappingReport().live_other].filter(Boolean).sort().join(' ')")

    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as browser:
        page_probe.settle(browser, len(PATCH["instances"]))
        page_probe.open_output(browser)
        press(browser, "Fill window")                       # a narrow tile shows one stage of the two
        until(lambda: drawn() == "mapping:map1")
        press(browser, "Both")
        until(lambda: keys() == ["mapping:map1", "mapping:map1/1"])
        until(lambda: drawn() == "mapping:map1 mapping:map1/1")
        assert browser.evaluate("[...document.querySelectorAll('#mapping .map-frame canvas')]"
                                ".filter(c => c.getClientRects().length && c.style.visibility !== 'hidden').length") == 2
        press(browser, "Output")                            # one stage again
        until(lambda: keys() == ["mapping:map1"])
        until(lambda: drawn() == "mapping:map1")
