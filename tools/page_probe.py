"""Measure the app's page in a headless Edge or Chrome: what a redraw writes, how big the page is,
how long render() takes and its biggest parts, and the node graph's zoom frames. Shared by the page
redraw check (tests/test_lumensynth_page_redraw.py) and tools/page_profile.py, so the two measure
alike. Standard library only: it drives the browser over the DevTools protocol with a small
WebSocket client of its own.

    with Browser(url) as page:
        settle(page, instances=104)
        redraw(page)        # {"writes": ..., "elements": ...}
"""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import warnings
from urllib.parse import urlparse

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]
NAMES = ["msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome"]


def find_browser():
    """An Edge or Chrome to run headless, or None."""
    for path in BROWSERS:
        if os.path.isfile(path):
            return path
    for name in NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


LOAD_WAIT = 30.0        # seconds a browser may take to get its page before another is started (Browser.__enter__)


class ProbeError(Exception):
    pass


class NoPage(ProbeError):
    """The browser runs, but doesn't list its page; the error says what it lists."""


class _Socket:
    """A WebSocket client, just enough for the DevTools protocol: text frames, masked, no extensions."""

    def __init__(self, url, timeout):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
                          .encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ProbeError("the browser closed the DevTools connection")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ProbeError(f"the browser refused the DevTools connection: {head.splitlines()[0]!r}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def _exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 16)
            if not chunk:
                raise ProbeError("the browser closed the DevTools connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode, payload):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 1 << 16:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, text):
        self._frame(0x1, text.encode())

    def recv(self):
        message = b""
        while True:
            b0, b1 = self._exact(2)
            opcode, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            payload = self._exact(n)
            if opcode == 0x8:
                raise ProbeError("the browser closed the DevTools connection")
            if opcode == 0x9:
                self._frame(0xA, payload)
                continue
            if opcode in (0x0, 0x1, 0x2):
                message += payload
                if b0 & 0x80:
                    return message.decode()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Browser:
    """A headless Edge or Chrome showing `url` at width x height, driven over the DevTools protocol.
    A context manager: it closes the browser and removes its throwaway profile."""

    def __init__(self, url, size=(1920, 1080), browser=None, timeout=60, gpu=True, webgl=True):
        """gpu False: the browser draws without the GPU, for a count that needs no frames (a test
        beside others on one GPU). webgl False: its pages get no WebGL, as on CI's Linux, which has no GPU."""
        self.url, self.size, self.timeout, self.gpu, self.webgl = url, size, timeout, gpu, webgl
        self.path = browser or find_browser()
        if not self.path:
            raise ProbeError("no Edge or Chrome to run headless")
        self.proc = self.ws = self.browser_ws = self.log = self.profile = None
        self.next_id = 0

    def __enter__(self):
        """Start the browser and wait for its page. The first browser on a fresh machine now and then never gets it:
        on CI's Linux it stayed on about:blank, or never listed a page, for as long as the test waited, while every
        later one in the same job got its page (#918, #923). So another is started, once, with a warning: pytest
        lists it even for a test that passes."""
        try:
            showed = self._opens()
            if showed:
                warnings.warn(f"the browser still shows {showed}, not {self.url}, after {LOAD_WAIT:g} s: starting another", stacklevel=2)
                self.close()
                shows = self._opens()
                if shows:
                    raise ProbeError(f"the browser never loaded {self.url}: it shows {shows}, as the one before it "
                                     f"showed {showed}{self._said()}")
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def _opens(self):
        """Start the browser: None once its page is there, or what it shows instead."""
        try:
            self._start()
        except NoPage as e:
            return str(e)
        return None if self._arrives() else self.where()

    def _start(self):
        self.profile = tempfile.mkdtemp(prefix="page-probe-")
        # The sandbox stays on. On Ubuntu 23.10 and later AppArmor refuses it (the browser exits before
        # it listens, and the error shows what it said): allow it with
        # `sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`, as the Linux CI job does.
        # /dev/shm is small in containers.
        linux = ["--disable-dev-shm-usage"] if sys.platform.startswith("linux") else []
        self.log = open(os.path.join(self.profile, "browser.log"), "w+b")      # removed with the profile
        self.proc = subprocess.Popen(
            [self.path, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
             f"--window-size={self.size[0]},{self.size[1]}", "--no-first-run", "--no-default-browser-check",
             "--disable-extensions", "--disable-background-timer-throttling",
             "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
             *linux, *([] if self.gpu else ["--disable-gpu"]), *([] if self.webgl else ["--disable-3d-apis"]), self.url],
            stdout=self.log, stderr=subprocess.STDOUT)
        active = os.path.join(self.profile, "DevToolsActivePort")
        end = time.monotonic() + self.timeout
        port = None
        while port is None:        # the process started may hand over to another and exit: wait for the port
            if time.monotonic() > end:
                raise ProbeError(f"{self.path} didn't open its DevTools port{self._said()}")
            try:
                with open(active, encoding="utf-8") as f:
                    port, path = int(f.readline().strip()), f.readline().strip()
            except (OSError, ValueError):
                time.sleep(0.1)
        self.browser_ws = f"ws://127.0.0.1:{port}{path}"
        target, end = None, time.monotonic() + LOAD_WAIT
        while target is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as r:
                    pages = [t for t in json.loads(r.read()) if t.get("type") == "page"]
            except (OSError, ValueError):       # not answering yet
                pages = []
            target = next((t for t in pages if t.get("url", "").startswith(self.url.rstrip("/"))), None)
            if target is None:
                if time.monotonic() > end:
                    raise NoPage(f"only {', '.join(t.get('url') or 'a page with no address' for t in pages)}" if pages else "no page")
                time.sleep(0.2)
        self.ws = _Socket(target["webSocketDebuggerUrl"], self.timeout)

    def _arrives(self):
        """Whether the page at `url` is there within LOAD_WAIT s: the browser lists its address from the start, and
        shows about:blank until the page answers."""
        end = time.monotonic() + LOAD_WAIT
        while not self._look(f"location.origin === new URL({json.dumps(self.url)}).origin"):
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def _look(self, expression):
        """evaluate(), or None while the page is changing for another."""
        try:
            return self.evaluate(expression)
        except ProbeError:
            return None

    def where(self):
        """What the page shows, for an error: its address, how far it has loaded, and for the app's own
        page what it last heard from the app (poll.js)."""
        return self._look("""`${location.href} (${document.readyState}` + (typeof polledAt !== 'number' ? ''
            : polledAt ? `, its last poll asked ${((performance.now() - polledAt) / 1000).toFixed(1)} s ago`
            : CFG ? ', no poll answered yet' : ", without the app's settings yet") + ')'""") or "a page on its way"

    def _said(self):
        """The end of what the browser printed, for an error."""
        try:
            self.log.flush()
            self.log.seek(0)
            text = self.log.read().decode(errors="replace").strip()
        except (OSError, ValueError):
            return ""
        return ("; it said:\n" + "\n".join(text.splitlines()[-15:])) if text else ""

    def call(self, method, **params):
        """One DevTools command; its result."""
        self.next_id += 1
        mine = self.next_id
        self.ws.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mine:
                if "error" in msg:
                    raise ProbeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})

    def evaluate(self, expression):
        """The value of a JavaScript expression in the page (a promise is awaited), as JSON gives it."""
        r = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise ProbeError((d.get("exception") or {}).get("description") or d.get("text") or "an exception")
        return (r.get("result") or {}).get("value")

    def wheel(self, x, y, delta_y):
        self.call("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0, deltaY=delta_y)

    def drag(self, start, end, steps=8):
        """A left-button drag from start (x, y) to end, in steps, as the mouse makes one."""
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=start[0], y=start[1])
        self.call("Input.dispatchMouseEvent", type="mousePressed", x=start[0], y=start[1], button="left", clickCount=1)
        for k in range(1, steps + 1):
            x, y = (start[0] + (end[0] - start[0]) * k / steps, start[1] + (end[1] - start[1]) * k / steps)
            self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="left", buttons=1)
        self.call("Input.dispatchMouseEvent", type="mouseReleased", x=end[0], y=end[1], button="left", clickCount=1)

    def close(self):
        if self.ws:
            self.ws.close()
            self.ws = None
        if self.browser_ws:        # the browser itself, whichever process it ended up in
            try:
                ws = _Socket(self.browser_ws, 10)
                ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
                ws.recv()
                ws.close()
            except (OSError, ProbeError):
                pass
            self.browser_ws = None
            time.sleep(0.5)        # let it let go of its profile before that is removed
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)
        if self.log:
            self.log.close()
            self.log = None
        if self.profile:
            shutil.rmtree(self.profile, ignore_errors=True)


# ---------------------------------------------------------------- what it measures

ELEMENTS = "document.getElementsByTagName('*').length"

# Run what render() left for afterLayout now, as the next frame would: a redraw's writes are its own
# and what it queued, counted without waiting on frames, so the count doesn't hang on timing.
FLUSH = "(() => { const w = [...layoutWork.values()]; layoutWork.clear(); for (const f of w) f(); })()"


def settle(page, instances, timeout=120, still=1.0):
    """Wait until the page has drawn a state with at least `instances` instances and its element
    count has held for `still` seconds. Returns the element count."""
    end = time.monotonic() + timeout
    last, since = None, None
    while True:
        n = page.evaluate(f"(typeof STATE !== 'undefined' && STATE && STATE.instances.length >= {int(instances)})"
                          f" ? {ELEMENTS} : -1")
        now = time.monotonic()
        if n is not None and n >= 0 and n == last:
            if now - since >= still:
                return n
        else:
            last, since = n, now
        if now > end:
            raise ProbeError(f"the page didn't settle in {timeout:g} s (instances >= {instances}; elements {n}; "
                             f"it shows {page.where()})")
        time.sleep(0.25)


def open_output(page, iid="map1", seconds=20):
    """The Outputs window on Viewport Out `iid`'s own view, as a double-click on it in All outputs, which a
    page opens with (scoobiekw/MagicLumenSynth#974). Each half has `seconds`: on a busy computer the window
    alone can take most of them."""
    end = time.monotonic() + seconds
    while not page.evaluate("typeof mappingReport === 'function' && mappingReport().mapping !== null"):
        if time.monotonic() > end:
            raise ProbeError(f"the Outputs window showed no output in {seconds:g} s")
        time.sleep(0.05)
    page.evaluate(f"mappingPane.open({json.dumps(iid)})")
    end = time.monotonic() + seconds
    while not page.evaluate(f"(STATE.selection || {{}}).instance === {json.dumps(iid)}"):     # the host has the pick too
        if time.monotonic() > end:
            raise ProbeError(f"{iid} wasn't picked in {seconds:g} s (it shows {page.where()})")
        time.sleep(0.05)


def redraw(page):
    """What render(STATE) writes to the page when nothing changed: it draws once, then counts the
    DOM mutations (a MutationObserver's records) of a second draw of the same state. Also the
    page's element count. Deterministic: a count, not a time."""
    return page.evaluate("""(() => {
      render(STATE); %s;
      const seen = new MutationObserver(() => {});
      seen.observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
      render(STATE); %s;
      const writes = seen.takeRecords().length;
      seen.disconnect();
      return {writes, elements: %s};
    })()""" % (FLUSH, FLUSH, ELEMENTS))


def layout_reads(page):
    """The layout reads one render(STATE) makes (offsetParent, sizes, getBoundingClientRect,
    getComputedStyle, focus and the other common ones, not every one there is), each with the first
    lines of its stack: {"reads": n, "where": [[what and where, count], ...]}. A read after
    render's writes makes the browser restyle the whole page there and then (~12 ms on the
    Performance instrument, #580); afterLayout's work runs in the next frame instead and isn't
    counted. Deterministic: a count, not a time."""
    return page.evaluate("""(() => {
      const seen = {};
      let on = false, n = 0;
      const note = what => {
        if (!on) return;
        n++;
        const k = what + " @ " + (new Error().stack || "").split("\\n").slice(3, 6).map(l => l.trim()).join(" | ");
        seen[k] = (seen[k] || 0) + 1;
      };
      const undo = [];
      const getter = (proto, prop) => {
        const d = Object.getOwnPropertyDescriptor(proto, prop);
        if (!d || !d.get) return;
        Object.defineProperty(proto, prop, {...d, get() { note(prop); return d.get.call(this); }});
        undo.push(() => Object.defineProperty(proto, prop, d));
      };
      const method = (obj, name) => {
        const f = obj[name];
        obj[name] = function (...a) { note(name); return f.apply(this, a); };
        undo.push(() => { obj[name] = f; });
      };
      for (const p of ["offsetParent", "offsetWidth", "offsetHeight", "offsetTop", "offsetLeft", "innerText"])
        getter(HTMLElement.prototype, p);
      for (const p of ["clientWidth", "clientHeight", "clientTop", "clientLeft", "scrollTop", "scrollLeft",
                       "scrollWidth", "scrollHeight"]) getter(Element.prototype, p);
      for (const p of ["innerWidth", "innerHeight", "scrollX", "scrollY"]) getter(window, p);
      for (const m of ["getBoundingClientRect", "getClientRects", "scrollIntoView"]) method(Element.prototype, m);
      method(HTMLElement.prototype, "focus");
      method(document, "elementFromPoint");
      method(window, "getComputedStyle");
      try {
        render(STATE); %s;
        on = true;
        render(STATE);
      } finally {
        on = false;
        for (const f of undo.reverse()) f();
        %s;
      }
      return {reads: n, where: Object.entries(seen).sort((a, b) => b[1] - a[1])};
    })()""" % (FLUSH, FLUSH))


# render()'s parts timed: the page's own functions (global, so replacing window[name] reaches its
# calls) and its panels' update methods. A name the page doesn't have is left out.
PARTS = ["buildInstances", "updateGroupPanels", "updateMidiLearn", "renderClock", "renderLink", "renderFps",
         "dimIdle", "showTally", "interfaceSize", "mouseNavigation", "blackoutBadge"]
PANELS = ["groupLibraryPanel", "dmxPanel", "oscMonitorPanel", "audioPanel", "mappingPane", "projectorList",
          "matrixPane", "performPane", "viewerPanes", "graphPane", "tiles"]


def profile_render(page, seconds=5.0):
    """Time render() over the page's own polls for `seconds`: {"renders", "mean_ms", "worst_ms",
    "parts": [[name, ms per render], ...] biggest first, with "other" for the rest of render}."""
    page.evaluate("""(() => {
      const P = window.__probe = {renders: [], parts: {}, depth: 0, rendering: false};
      const timed = (name, f) => function (...a) {
        // only inside render (a timer's or a click's call isn't render's), and a part inside another
        // counts in the outer one
        if (!P.rendering || P.depth) return f.apply(this, a);
        P.depth++; const t = performance.now();
        try { return f.apply(this, a); } finally { P.depth--; P.parts[name] = (P.parts[name] || 0) + performance.now() - t; }
      };
      for (const name of %s) if (typeof window[name] === "function") window[name] = timed(name, window[name]);
      for (const name of %s) {
        let o; try { o = (0, eval)(name); } catch (e) { continue; }
        if (o && typeof o.update === "function") o.update = timed(name, o.update.bind(o));
      }
      const plain = window.render;
      window.render = function (...a) {
        const t = performance.now();
        P.rendering = true;
        try { return plain.apply(this, a); } finally { P.rendering = false; P.renders.push(performance.now() - t); }
      };
    })()""" % (json.dumps(PARTS), json.dumps(PANELS)))
    time.sleep(seconds)
    got = page.evaluate("(() => { const P = window.__probe; P.done = true; "
                        "return {renders: P.renders, parts: P.parts}; })()")
    times = got["renders"]
    n = len(times) or 1
    parts = {k: v / n for k, v in got["parts"].items()}
    total = sum(times) / n
    parts["other (the instances' rows, labels and the rest)"] = max(0.0, total - sum(parts.values()))
    return {"renders": len(times), "mean_ms": total, "worst_ms": max(times, default=0.0),
            "parts": sorted(([k, v] for k, v in parts.items()), key=lambda kv: -kv[1])}


def zoom_frames(page, steps=40, delta=-60):
    """Wheel-zoom the node graph `steps` times, one wheel event a frame, and time the frames:
    {"frames", "mean_ms", "worst_ms"} or {"error"} when the node graph isn't on screen."""
    box = page.evaluate("""(() => {
      const v = document.querySelector('.graph-view');
      if (!v) return null;
      const r = v.getBoundingClientRect();
      return r.width > 20 && r.height > 20 ? {x: r.left + r.width / 2, y: r.top + r.height / 2} : null;
    })()""")
    if not box:
        return {"error": "the node graph isn't on screen"}
    page.evaluate("""(() => {
      const Z = window.__zoom = {times: [], last: performance.now(), on: true};
      const tick = t => { Z.times.push(t - Z.last); Z.last = t; if (Z.on) requestAnimationFrame(tick); };
      requestAnimationFrame(t => { Z.last = t; requestAnimationFrame(tick); });
    })()""")
    for i in range(steps):
        page.wheel(box["x"], box["y"], delta if i < steps // 2 else -delta)
        page.evaluate("new Promise(r => requestAnimationFrame(() => r(0)))")
    times = page.evaluate("(() => { window.__zoom.on = false; return window.__zoom.times; })()")[1:]
    return {"frames": len(times), "mean_ms": sum(times) / (len(times) or 1), "worst_ms": max(times, default=0.0)}


if __name__ == "__main__":
    sys.exit("page_probe is a module: tools/page_profile.py runs it on an app of its own")
