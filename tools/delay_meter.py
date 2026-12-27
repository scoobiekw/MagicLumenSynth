"""How late the projection is behind Pulse, measured with one camera that sees both: Pulse's window,
whose edges flash on the beat, and the projection, which a Strobe flashes on the beat. The gap between
the two flashes is the delay of everything after Pulse; both are in the same camera picture, so the
camera's and the network's own delay cancels out.

    python tools/delay_meter.py            opens the meter in the browser; Ctrl+C or closing this ends it

The camera may be an NDI source (a phone with an NDI|HX app, a PTZ), received here with LumenSynth's
own receiver (lumensynth/receives.py) and timed by when each picture left the camera, not when it
arrived; it may be in use in LumenSynth at the same time. Or a video filmed with a phone, read here
picture by picture. The page itself (delay_meter.html, which also works opened alone) takes a USB
camera, and does the measuring. It asks the LumenSynth open on this computer what its clock follows,
to say so when that isn't Pulse. It listens on this computer only."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.parse import urlparse

import av
import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.clock import SOURCE_NAMES  # noqa: E402
from lumensynth.receives import Receives  # noqa: E402
from lumensynth.receives import Unavailable  # noqa: E402
from lumensynth.receives import list_sources  # noqa: E402
from lumensynth.receives import open_receiver  # noqa: E402

PAGE = os.path.join(ROOT, "tools", "delay_meter.html")
PICTURE_WIDTH = 960         # px: the preview's
PICTURE_EVERY = 1 / 15      # s between previews: only to aim by, the measuring reads every frame
LOOK_EVERY = 0.003          # s between looks for a new frame
KEPT = 40000                # samples kept for the page to fetch
VIDEO_WIDTH = 640           # px: a video is read at this width


def brightness(image, box):
    """The mean of a picture's red, green and blue (any color of flash alike) in `box`, {"x", "y",
    "w", "h"} as shares of the picture."""
    h, w = image.shape[:2]
    x, y = int(box["x"] * w), int(box["y"] * h)
    part = image[y:max(y + 2, int((box["y"] + box["h"]) * h)), x:max(x + 2, int((box["x"] + box["w"]) * w)), :3]
    return float(part.mean()) if part.size else 0.0


class VideoFile:
    """A video filmed with a phone, as a receiver gives a source's frames: its first picture, to aim
    by, and then, each time play() is called, all of them from the start as fast as they decode.
    _stamp is when each was filmed (s), by the file."""

    def __init__(self, path):
        self.path, self._stamp = path, None
        self.play_number = self.ended = 0
        self._frames, self._again = None, threading.Event()
        try:
            self._first = next(self._pictures())
        except (av.FFmpegError, StopIteration) as e:
            raise Unavailable("That file has no video that can be read.") from e

    def _pictures(self):
        with av.open(self.path) as video:
            stream = video.streams.video[0]
            stream.thread_type = "AUTO"
            for frame in video.decode(stream):
                if frame.time is None:
                    continue
                high = max(2, round(frame.height * VIDEO_WIDTH / frame.width / 2) * 2)
                image = frame.to_ndarray(width=VIDEO_WIDTH, height=high, format="rgb24")
                yield frame.time, np.rot90(image, round(getattr(frame, "rotation", 0) / 90))

    def play(self, number):
        self.wanted = number
        self._again.set()

    def latest(self):
        if self._first is not None:
            (self._stamp, image), self._first = self._first, None
            return image
        if self._again.is_set():
            self._again.clear()
            self.play_number, self._frames = self.wanted, self._pictures()
        if self._frames is None:
            return None
        got = next(self._frames, None)
        if got is None:
            self._frames, self.ended = None, self.play_number
            return None
        self._stamp, image = got
        return image

    def waiting(self):
        return "reading the video"

    def close(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)       # the copy the page sent


class Watcher:
    """Receives one source on a thread of its own and keeps the brightness of the two boxes in each
    of its frames. `receiver` has LumenSynth's CpuReceiver's latest(); its _stamp, if it has one, is
    when the source sent the frame (NDI's)."""

    def __init__(self, receiver, boxes):
        self.receiver, self.boxes = receiver, boxes
        self.samples, self.first = [], 0            # [(t, pulse, screen)], and the number of the first one kept
        self.play = self.ended = 0                  # a video's: the play the samples are of, the last that ended
        self.picture = self.size = self.error = None
        self._lock, self._stopped, self._pictured = threading.Lock(), threading.Event(), 0.0
        self._thread = threading.Thread(target=self._run, name="delay meter", daemon=True)
        self._thread.start()

    def _run(self):
        try:
            while not self._stopped.is_set():
                image = self.receiver.latest()
                if image is None:
                    self.ended = getattr(self.receiver, "ended", 0)
                    self._stopped.wait(LOOK_EVERY)
                    continue
                self._take(image, getattr(self.receiver, "_stamp", None) or time.monotonic())
        except Exception as e:                      # said on the page
            self.error = str(e)
        finally:
            self.receiver.close()

    def _take(self, image, t):
        boxes = self.boxes
        sample = (t, brightness(image, boxes["pulse"]), brightness(image, boxes["screen"]))
        with self._lock:
            play = getattr(self.receiver, "play_number", 0)
            if play != self.play:                   # the video from its start again: only its samples
                self.first += len(self.samples)
                self.samples, self.play = [], play
            self.samples.append(sample)
            if len(self.samples) > KEPT:
                gone = len(self.samples) - KEPT
                del self.samples[:gone]
                self.first += gone
        now = time.monotonic()
        if now - self._pictured >= PICTURE_EVERY:
            self._pictured = now
            h, w = image.shape[:2]
            step = max(1, w // PICTURE_WIDTH)
            ok, jpeg = cv2.imencode(".jpg", cv2.cvtColor(np.ascontiguousarray(image[::step, ::step, :3]), cv2.COLOR_RGB2BGR))
            if ok:
                self.picture, self.size = jpeg.tobytes(), (w, h)

    def since(self, number):
        """{"next", "samples"}: those from sample `number` on, and the number after them."""
        with self._lock:
            return {"next": self.first + len(self.samples), "samples": self.samples[max(0, number - self.first):],
                    "size": self.size, "error": self.error, "play": self.play, "ended": self.ended,
                    "waiting": None if self.size else self.receiver.waiting()}

    def close(self):
        self._stopped.set()
        self._thread.join(3)


BOXES = {k: {"x": 0, "y": 0, "w": 1, "h": 1} for k in ("pulse", "screen")}      # until the page says


class Meter:
    """The sources and the one being watched, for the page."""

    def __init__(self, open_source=None, sources=None, lumensynth="http://127.0.0.1:8775"):
        self.lumensynth = lumensynth
        self.receives = Receives()
        self.sources = sources or (lambda: list_sources("ndi", self.receives))
        self.open_source = open_source or (lambda name: open_receiver("ndi", name, {}, self.receives))
        self.watcher = None
        self.lock = threading.Lock()

    def open(self, name, boxes):
        with self.lock:
            self._stop()
            self.watcher = Watcher(self.open_source(name), boxes)

    def open_file(self, body, length):
        """Read a video the page sends (`length` bytes from the file `body`)."""
        folder = tempfile.mkdtemp(prefix="delay-meter-")
        path = os.path.join(folder, "video")
        try:
            with open(path, "wb") as f:
                while length > 0:
                    part = body.read(min(length, 1 << 20))
                    if not part:
                        break
                    f.write(part)
                    length -= len(part)
            video = VideoFile(path)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        with self.lock:
            self._stop()
            self.watcher = Watcher(video, BOXES)

    def clock(self):
        """{"leader", "name", "bpm"} of the LumenSynth open on this computer, or None."""
        try:
            with urllib.request.urlopen(self.lumensynth + "/api/state", timeout=2) as r:
                clock = json.loads(r.read())["clock"]
            return {"leader": clock["leader"], "name": SOURCE_NAMES.get(clock["leader"], clock["leader"]), "bpm": clock["bpm"]}
        except (OSError, ValueError, KeyError):
            return None

    def _stop(self):
        if self.watcher is not None:
            self.watcher.close()
            self.watcher = None

    def close(self):
        with self.lock:
            self._stop()
        self.receives.release()


def handler(meter):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _send(self, body, kind="application/json", status=200):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _ours(self):
            """Whether the request is the meter's own page's: another site's gets no camera picture."""
            host, origin = (self.headers.get("Host") or "").rsplit(":", 1)[0], self.headers.get("Origin")
            return host in ("127.0.0.1", "localhost") and origin in (None, f"http://{self.headers.get('Host')}")

        def do_GET(self):
            url, watcher = urlparse(self.path), meter.watcher
            if not self._ours():
                self._send({"error": "not from here"}, status=403)
            elif url.path == "/":
                with open(PAGE, "rb") as f:
                    self._send(f.read(), "text/html; charset=utf-8")
            elif url.path == "/sources":
                try:
                    self._send({"sources": sorted(meter.sources())})
                except Unavailable as e:
                    self._send({"sources": [], "error": str(e)})
            elif url.path == "/clock":
                self._send({"clock": meter.clock()})
            elif url.path == "/samples" and watcher is not None:
                self._send(watcher.since(int(parse_qs(url.query).get("from", ["0"])[0])))
            elif url.path == "/picture" and watcher is not None and watcher.picture:
                self._send(watcher.picture, "image/jpeg")
            else:
                self._send({"error": "nothing there"}, status=404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if not self._ours():
                self.close_connection = True                # what it sent is left unread
                return self._send({"error": "not from here"}, status=403)
            try:
                if self.path == "/file":
                    meter.open_file(self.rfile, length)
                    return self._send({"ok": True})
                body = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/open":
                    meter.open(body["name"], body["boxes"])
                elif self.path == "/boxes" and meter.watcher is not None:
                    meter.watcher.boxes = body["boxes"]
                elif self.path == "/play" and meter.watcher is not None:
                    meter.watcher.boxes = body["boxes"]
                    meter.watcher.receiver.play(int(body["play"]))
                self._send({"ok": True})
            except Unavailable as e:
                self._send({"error": str(e)})
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=0, help="the page's port (default: a free one)")
    parser.add_argument("--lumensynth", default="http://127.0.0.1:8775", help="where LumenSynth's page is (%(default)s)")
    parser.add_argument("--no-browser", action="store_true", help="only print the page's address")
    args = parser.parse_args()
    meter = Meter(lumensynth=args.lumensynth.rstrip("/"))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(meter))
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Beat delay meter: {url}\nClose this window when you're done.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        meter.close()


if __name__ == "__main__":
    main()
