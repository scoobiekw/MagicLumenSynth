"""tools/delay_meter.html, the page that times how late the projection is behind Pulse: made-up camera
pictures with a known delay, read back to within a few ms. In a headless Edge or Chrome, through a
video file as from a phone and through the browser's fake camera. Skips without one."""
import base64
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import delay_meter  # noqa: E402
import page_probe  # noqa: E402

PAGE = "file:///" + os.path.join(ROOT, "tools", "delay_meter.html").replace(os.sep, "/")
pytestmark = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")


def flashes(seconds, fps, bpm, delay, exposure=1.0):
    """(Pulse's, the projection's) brightness 0..1 in each camera picture: Pulse's edge comes up at
    once and fades, a Strobe is lit for 0.3 of the beat, `delay` s later."""
    fine = 4000                                     # Hz: the light, before the camera's exposure averages it
    t = np.arange(int(seconds * fine)) / fine
    beat = 60 / bpm
    pulse = np.exp(-((t - 0.13) % beat) / 0.09) * (t >= 0.13)
    strobe = (((t - 0.13 - delay) % beat) < 0.3 * beat) * (t >= 0.13 + delay)
    starts = (np.arange(int(seconds * fps)) / fps * fine).astype(int)
    span = max(1, int(fine / fps * exposure))
    total = [np.concatenate([[0], np.cumsum(x)]) for x in (pulse, strobe)]
    ends = np.minimum(starts + span, len(t))
    return [(s[ends] - s[starts]) / np.maximum(ends - starts, 1) for s in total]


def reading(page, seconds, fps, bpm, delay, exposure=1.0, noise=0.0):
    rng = np.random.default_rng(1)
    p, s = (20 + 60 * x + rng.normal(0, noise, len(x)) for x in flashes(seconds, fps, bpm, delay, exposure))
    t = np.arange(len(p)) / fps
    return page.evaluate(f"(({{a, b, ...r}}) => r)(measure({t.tolist()}, {p.tolist()}, {s.tolist()}))")


@pytest.fixture(scope="module")
def page():
    with page_probe.Browser(PAGE, size=(1200, 900), gpu=False) as p:
        yield loaded(p)


@pytest.mark.parametrize("fps, bpm, delay, exposure", [
    (30, 117, 0.083, 1.0), (30, 123, 0.050, 0.3), (60, 128.5, 0.120, 0.5), (240, 120, 0.034, 1.0),
    (30, 117, 0.0, 1.0), (30, 97, -0.040, 0.5), (60, 174, 0.150, 1.0)])
def test_the_gap_is_read_to_a_few_ms_from_a_plain_camera(page, fps, bpm, delay, exposure):
    r = reading(page, 40, fps, bpm, delay, exposure, noise=1.0)
    assert abs(r["gap"] - delay) < max(0.006, 0.15 / fps), r
    assert abs(r["bpm"] - bpm) < 1 and r["n"] > 30 and not r["edge"], r


def test_it_says_when_the_beat_is_in_step_with_the_camera(page):
    r = reading(page, 40, 30, 120, 0.050, 0.3)
    assert r["locked"] and r["error"] >= 1 / 60, r
    assert abs(r["gap"] - 0.050) <= r["error"] + 0.002, r
    assert not reading(page, 40, 30, 117, 0.050, 0.3)["locked"]


def test_no_flash_gives_no_reading(page):
    t = (np.arange(600) / 30).tolist()
    r = page.evaluate(f"measure({t}, {[20.0] * 600}, {[30.0] * 600})")
    assert "gap" not in r and r["found"] == [0, 0]


def pictures(seconds, fps, bpm, delay, size=(640, 360)):
    """The camera's pictures: a dark room, Pulse's edge at the left, the projection at the right."""
    w, h = size
    for p, s in zip(*flashes(seconds, fps, bpm, delay)):
        im = np.full((h, w, 3), 18, np.uint8)
        im[int(h * .3):int(h * .7), int(w * .05):int(w * .25)] = (18 + 220 * p, 18 + 120 * p, 18)      # amber
        im[int(h * .3):int(h * .7), int(w * .55):int(w * .85)] = 18 + int(180 * s)
        yield im


def write_video(path, codec, fps, frames, **options):
    av = pytest.importorskip("av")
    with av.open(str(path), "w") as out:
        stream = out.add_stream(codec, rate=fps, options=options)
        stream.width, stream.height, stream.pix_fmt = 640, 360, "yuv420p" if codec != "mjpeg" else "yuvj420p"
        for im in frames:
            for packet in stream.encode(av.VideoFrame.from_ndarray(im, format="rgb24")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)


def loaded(page):
    assert wait_for(page, "typeof measure === 'function' && typeof listNdi === 'function' && document.readyState === 'complete'", 20)
    return page


def wait_for(page, expression, seconds):
    end = time.monotonic() + seconds
    while not (got := page.evaluate(expression)) and time.monotonic() < end:
        time.sleep(0.2)
    return got


def test_two_clocks_that_arent_tied_are_no_delay(page):
    """The gap slides: no number to set, and it says why."""
    t = np.arange(1200) / 30
    p, s = flashes(40, 30, 120, 0.10)[0], flashes(40, 30, 120.3, 0.10)[1]
    r = page.evaluate(f"(({{a, b, ...r}}) => r)(measure({t.tolist()}, {(20 + 60 * p).tolist()}, {(20 + 60 * s).tolist()}))")
    assert r["slide"] < -0.05, r
    assert reading(page, 40, 30, 117, 0.083, noise=1.0)["slide"] == 0


def test_a_flash_that_fades_up_is_told_from_a_sharp_one(page):
    t = np.arange(1200) / 30
    slow = np.clip((t % (60 / 117)) / 0.2, 0, 1)
    sharp = flashes(40, 30, 117, 0.083)[1]
    said = page.evaluate(f"[{(20 + 60 * slow).tolist()}, {(20 + 60 * sharp).tolist()}].map(p => measure({t.tolist()}, p, {(20 + 60 * sharp).tolist()}).rise)")
    assert said[0] > 0.09 and said[1] < 0.06, said


def test_a_changed_setting_waits_for_a_new_reading(page):
    """The old gap isn't taken off the new setting again: that said it was further out."""
    p, s = (20 + 60 * x for x in flashes(30, 30, 117, 0.083))
    page.evaluate(f"kind = 'camera'; seen = {{t: {(np.arange(900) / 30).tolist()}, pulse: {p.tolist()}, screen: {s.tolist()}}};"
                  " $('now').value = '0'; offset = 0; result = reading(); show(); 1")
    assert page.evaluate("$('set').hidden") is False and int(page.evaluate("$('setting').textContent").split()[0]) < -70
    page.evaluate("$('now').value = '-85'; $('now').oninput(); 1")
    assert page.evaluate("$('set').hidden") is True and "Press Measure" in page.evaluate("$('say').textContent")
    page.evaluate("kind = null; clear(); $('now').value = '0'; 1")


def test_it_says_when_lumensynth_isnt_following_pulse(page):
    p, s = (20 + 60 * x for x in flashes(30, 30, 117, 0.083))
    page.evaluate(f"kind = 'camera'; seen = {{t: {(np.arange(900) / 30).tolist()}, pulse: {p.tolist()}, screen: {s.tolist()}}};"
                  " result = reading(); clock = {leader: 'tap', name: 'Tap', bpm: 120}; show(); 1")
    assert page.evaluate("$('set').hidden") is True and "follows Tap, not Pulse" in page.evaluate("$('warn').textContent")
    page.evaluate("clock = {leader: 'link', name: 'Link', bpm: 117}; show(); 1")
    assert page.evaluate("$('set').hidden") is False and "Tap" not in page.evaluate("$('warn').textContent")
    page.evaluate("clock = null; kind = null; clear(); 1")


@pytest.mark.parametrize("fps, slowed", [(30, 1), (120, 1), (30, 4)])
def test_a_phones_video_is_read_whole(page, tmp_path, fps, slowed):
    """As filmed, and as a phone's slow motion is shared: 120 fps written out at 30."""
    path = tmp_path / "phone.mp4"
    seconds = 6 if fps * slowed > 30 else 12
    write_video(path, "libx264", fps, pictures(seconds, fps * slowed, 117, 0.083), crf="18")
    root = page.call("DOM.getDocument")["root"]["nodeId"]
    node = page.call("DOM.querySelector", nodeId=root, selector="#file")["nodeId"]
    page.call("DOM.setFileInputFiles", nodeId=node, files=[str(path)])
    assert wait_for(page, "!$('go').disabled", 20), page.evaluate("$('hint').textContent")
    page.evaluate(f"$('slow').value = '{slowed if slowed == 1 else 0}'; $('now').value = '-20'; $('now').oninput(); $('go').click(); 1")
    assert wait_for(page, "!running", 60)
    r = page.evaluate("(({a, b, ...r}) => ({...r, frames: seen.t.length}))(result)")
    assert abs(r["gap"] - 0.083) < 0.007 and abs(r["bpm"] - 117) < 1.5, r
    assert r["frames"] > 0.9 * seconds * fps * slowed and r["by"] == slowed, r
    assert page.evaluate("$('set').hidden") is False
    assert abs(int(page.evaluate("$('setting').textContent").split()[0]) + 103) <= 7       # -20, and 83 more


class FakeCamera(page_probe.Browser):
    """The browser with a video as its camera, allowed without asking."""

    def __init__(self, url, picture, **kw):
        super().__init__(url, **kw)
        self.flags = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                      f"--use-file-for-fake-video-capture={picture}"]

    def _start(self):
        real = page_probe.subprocess.Popen
        page_probe.subprocess.Popen = lambda args, **kw: real([args[0], *self.flags, *args[1:]], **kw)
        try:
            super()._start()
        finally:
            page_probe.subprocess.Popen = real


def test_a_live_camera_is_measured(tmp_path):
    path = tmp_path / "camera.mjpeg"
    write_video(path, "mjpeg", 30, pictures(20, 30, 117, 0.083), **{"qscale": "3"})
    with FakeCamera(PAGE, path, size=(1200, 900), gpu=False) as page:
        loaded(page).evaluate("$('useCamera').click(); 1")
        assert wait_for(page, "!$('go').disabled", 20), page.evaluate("$('hint').textContent")
        page.evaluate("$('go').click(); 1")
        time.sleep(15)
        page.evaluate("$('go').click(); 1")
        r = page.evaluate("(({a, b, ...r}) => r)(result)")
        assert r["n"] >= 15 and abs(r["gap"] - 0.083) < 0.015, r
        assert page.evaluate("$('say').textContent") == "The projection is late."


class Phone:
    """An NDI source as LumenSynth's receiver gives it: pictures sent on time and arriving in fits,
    each with the time it was sent."""

    def __init__(self, seconds, fps, bpm, delay):
        self.pictures, self.fps, self.began = list(pictures(seconds, fps, bpm, delay)), fps, time.monotonic()
        self.next, self._stamp, self.closed = 0, None, False
        self.late = np.random.default_rng(2).uniform(0.05, 0.14, len(self.pictures))

    def latest(self):
        n = self.next
        if n >= len(self.pictures) or time.monotonic() - self.began < n / self.fps + self.late[n]:
            return None
        self.next, self._stamp = n + 1, 1.7e9 + n / self.fps
        rgba = np.full((*self.pictures[n].shape[:2], 4), 255, np.uint8)
        rgba[..., :3] = self.pictures[n]
        return rgba

    def waiting(self):
        return "waiting"

    def close(self):
        self.closed = True


def serve(meter):
    server = ThreadingHTTPServer(("127.0.0.1", 0), delay_meter.handler(meter))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def test_a_phones_video_is_read_by_the_program(tmp_path):
    """240 fps slow motion written out at 30: every picture of it, faster than it plays, and again
    with the boxes moved."""
    path = tmp_path / "PXL_slow.mp4"
    write_video(path, "libx264", 30, pictures(10, 240, 117, 0.083), crf="20", preset="ultrafast")
    meter = delay_meter.Meter(sources=lambda: [], lumensynth="http://127.0.0.1:9")
    server, url = serve(meter)
    try:
        with page_probe.Browser(url, size=(1200, 900), gpu=False) as page:
            root = loaded(page).call("DOM.getDocument")["root"]["nodeId"]
            node = page.call("DOM.querySelector", nodeId=root, selector="#file")["nodeId"]
            page.call("DOM.setFileInputFiles", nodeId=node, files=[str(path)])
            assert wait_for(page, "!$('go').disabled", 20), page.evaluate("$('hint').textContent")
            for _ in range(2):
                page.evaluate("$('go').click(); 1")
                assert wait_for(page, "!running", 40)
                r = page.evaluate("(({a, b, ...r}) => ({...r, frames: seen.t.length}))(result)")
                assert r["by"] == 8 and r["frames"] == 2400, r
                assert abs(r["gap"] - 0.083) < 0.005 and abs(r["bpm"] - 117) < 1, r
            page.evaluate("boxes.screen.x = 0.9; boxes.screen.w = 0.05; $('go').click(); 1")
            assert wait_for(page, "!running", 40) and page.evaluate("result.gap") is None
            copy = os.path.dirname(meter.watcher.receiver.path)
            assert os.path.isdir(copy)
            meter.close()
            assert not os.path.exists(copy)
    finally:
        server.shutdown()
        server.server_close()


def test_an_ndi_phone_is_measured_by_when_it_sent_each_picture():
    made = []
    meter = delay_meter.Meter(open_source=lambda name: made.append(Phone(20, 30, 117, 0.083)) or made[-1],
                              sources=lambda: ["PHONE (Camera)"], lumensynth="http://127.0.0.1:9")
    server, url = serve(meter)
    try:
        with page_probe.Browser(url, size=(1200, 900), gpu=False) as page:
            loaded(page)
            assert wait_for(page, "$('ndi').options.length === 2", 10)
            page.evaluate("$('ndi').value = 'PHONE (Camera)'; $('ndi').onchange({target: $('ndi')}); 1")
            assert wait_for(page, "!$('go').disabled", 20), page.evaluate("$('hint').textContent")
            page.evaluate("$('go').click(); 1")
            time.sleep(14)
            shot = os.environ.get("DELAY_METER_SHOT")
            if shot:
                with open(shot, "wb") as f:
                    f.write(base64.b64decode(page.call("Page.captureScreenshot")["data"]))
            page.evaluate("$('go').click(); 1")
            r = page.evaluate("(({a, b, ...r}) => r)(result)")
            assert r["n"] >= 15 and abs(r["gap"] - 0.083) < 0.008 and abs(r["bpm"] - 117) < 1, r
            # a box moved is read where it now is
            page.evaluate("boxes.screen.x = 0.9; boxes.screen.w = 0.05; ask('/boxes', {boxes}); 1")
            assert wait_for(page, "Math.max(...recent.screen.slice(-10)) < 25", 5)
        assert not made[0].closed
        meter.close()
        assert made[0].closed
    finally:
        server.shutdown()
        server.server_close()
