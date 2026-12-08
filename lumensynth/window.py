"""MagicLumenSynth's window: its page (page.html, served by app.py) in a native window titled
"Magic LumenSynth", so it never looks like Magic Moire Studio's on screen or to capture tools.

pywebview shows the page in the system's web view (Edge WebView2 on Windows, WKWebView on
macOS). Closing the window quits the app. Without a web view the page opens in the browser.
webview.start must run on the main thread (macOS); the app's frames run on their own.

--self-test opens the window, waits for the page to start, its preview to receive frames and
its Viewer panes (if the patch has Viewers) to receive them for two seconds,
writes what it read to self-test.json in the settings folder and exits with check()'s verdict.

Adapted from Magic Moire Studio's app_window.py (copied, not imported).
"""
import json
import os
import threading
import time

TITLE = "Magic LumenSynth"
NO_WINDOW_ENV = "LUMENSYNTH_NO_WINDOW"


def launch_mode(argv, env):
    """How to show the page: "window", "browser", or "none" (no window: tests, dev)."""
    if "--no-window" in argv or env.get(NO_WINDOW_ENV) == "1":
        return "none"
    if "--browser" in argv:
        return "browser"
    return "window"


class WindowApi:
    """What the page can ask of its window, as window.pywebview.api.*. pywebview shows the page
    every public attribute, so the windows themselves stay private."""

    def __init__(self, url):
        self._url = url
        self._window = None
        self._full = None

    def fullscreen(self):
        self._window.toggle_fullscreen()

    def full_preview(self):
        """Open (or close) the full-resolution preview window, for a second screen."""
        import webview
        if self._full is not None:
            full, self._full = self._full, None
            full.destroy()
            return
        self._full = webview.create_window(f"{TITLE} - full preview", self._url + "/full",
                                           background_color="#000000")

        def closed():
            self._full = None
        self._full.events.closed += closed


# --self-test: the page as it is once it has started, read from inside the window.
PROBE = """(() => {
  const ready = typeof CFG !== "undefined" && !!CFG && !!document.getElementById("clock");
  return { ready, title: document.title,
           instances: document.querySelectorAll(".instance").length,
           frames: window.previewFrames || 0,
           viewers: typeof window.viewerReport === "function" ? window.viewerReport() : [],
           host_error: ready ? CFG.host_error : null };
})()"""
FRAMES_WAIT = 15            # seconds the self-test waits for the preview's frames once the page is up
VIEWER_TOLERANCE = 0.5      # a Viewer pane's frames a second may be this much off its refresh cap


def viewer_ok(viewer):
    """Whether a Viewer pane (PROBE's viewers) received frames at its refresh cap: measured over
    at least a second, within VIEWER_TOLERANCE of it."""
    cap, fps = viewer.get("cap") or 0, viewer.get("fps") or 0
    return viewer.get("seconds", 0) >= 1 and (1 - VIEWER_TOLERANCE) * cap <= fps <= (1 + VIEWER_TOLERANCE) * cap + 1


def check(report):
    """The self-test's verdict: 0 the window works, its preview gets frames and every Viewer pane
    receives frames at its refresh cap, 2 the page works but no frames come (the host can't draw:
    no GPU), 1 it doesn't work."""
    if not report.get("ready") or report.get("title") != TITLE:
        return 1
    if not (report.get("instances") and report.get("frames")):
        return 2
    return 0 if all(viewer_ok(v) for v in report.get("viewers") or []) else 1


def self_test(window, report, timeout=60):
    """Waits for the page to start in the window and its preview to get frames, reads PROBE
    into report, closes the window."""
    end = time.monotonic() + timeout
    started = None
    while time.monotonic() < end:
        try:
            r = window.evaluate_js(PROBE)
        except Exception as e:                   # not loaded yet
            r = {"error": str(e)}
        r = r if isinstance(r, dict) else {"error": repr(r)}
        report.clear()
        report.update(r)
        if r.get("ready"):
            started = started or time.monotonic()
            measured = all(v.get("seconds", 0) >= 2 for v in r.get("viewers") or [])
            if (r.get("frames", 0) >= 3 and measured) or time.monotonic() - started > FRAMES_WAIT:
                break
        time.sleep(0.5)
    else:
        report["error"] = report.get("error") or "the page didn't start in time"
    window.destroy()


def run(url, stopped, stop, storage, report=None):
    """Shows url in a window until it's closed (then calls stop()) or stopped is set. With a
    report dict (--self-test) it reads the started page into report and closes (self_test).
    Returns False if no window could be made; the caller then opens the browser."""
    try:
        import webview
    except Exception as e:                       # not installed / no web view backend
        print(f"App window unavailable ({e}); opening the browser instead.", flush=True)
        return False
    api = WindowApi(url)
    window = webview.create_window(TITLE, url, width=1400, height=900, min_size=(720, 480),
                                   background_color="#0b0c0e", js_api=api)
    api._window = window

    def close_when_stopped():
        stopped.wait()
        for w in list(webview.windows):
            try:
                w.destroy()
            except Exception:
                pass

    threading.Thread(target=close_when_stopped, daemon=True).start()
    if report is not None:
        threading.Thread(target=self_test, args=(window, report), daemon=True).start()
    window.events.closed += stop
    try:
        # private_mode off + a storage folder: the page's localStorage survives restarts.
        webview.start(private_mode=False, storage_path=os.path.join(storage, "webview"))
    except Exception as e:                       # e.g. no WebView2 runtime
        print(f"App window failed ({e}); opening the browser instead.", flush=True)
        return False
    return True


def write_report(report, path):
    """Saves a self-test's report (with its verdict) where CI and the release script read it."""
    report["result"] = check(report)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print("Self-test:", json.dumps(report), flush=True)
    return report["result"]
