"""The app's own window: the control page in a native window instead of a browser tab.

pywebview shows the page in the system's web view (Edge WebView2 on Windows,
WKWebView on macOS), so the app gets one taskbar / Dock entry with its icon and
needs no terminal. The HTTP server still runs, so phones, /view and OSC work as
before. Closing the window quits the app; the page's Quit button closes the window.

If there's no web view (pywebview missing, or no WebView2 runtime), the page
opens in the browser as it always did.
"""
import json
import os
import threading
import time

TITLE = "Magic Moire Studio"


def launch_mode(argv, env, open_in_browser):
    """How to show the page: "window", "browser", or "none" (headless: tests, dev server)."""
    if "--no-browser" in argv or env.get("MOIRE_NO_BROWSER") == "1":
        return "none"
    if "--browser" in argv or open_in_browser:
        return "browser"
    return "window"


class WindowApi:
    """What the page can ask of its window, as window.pywebview.api.* (View > Full screen).
    pywebview shows the page every public attribute, so the window itself stays private."""
    def __init__(self):
        self._window = None

    def fullscreen(self):
        self._window.toggle_fullscreen()


# --self-test: the page as it is once it has started, read from inside the window.
PROBE = """(() => {
  const g = document.createElement("canvas").getContext("webgl2");
  const ready = typeof CFG !== "undefined" && !!CFG && document.querySelectorAll(".menuBtn").length > 0;
  return { ready, version: ready ? CFG.version : null,
           menus: [...document.querySelectorAll(".menuBtn")].map(b => b.firstChild.textContent),
           panes: document.querySelectorAll("#boxes fieldset").length,
           webgl: g ? g.getParameter(g.VERSION) : null,
           shader_error: (document.getElementById("status") || {}).textContent.includes("shader error") };
})()"""
MENUS = ["File", "Edit", "View", "Playback", "Output", "Help"]


def check(report):
    """The self-test's verdict: 0 the window works, 2 it works but has no WebGL (the preview
    can't draw: a GPU-less machine), 1 it doesn't work."""
    if not (report.get("ready") and report.get("menus") == MENUS and report.get("panes") == 5):
        return 1
    if report.get("shader_error"):
        return 1
    return 0 if report.get("webgl") else 2


def self_test(window, report, timeout=60):
    """Waits for the page to start in the window, reads PROBE into report, closes the window."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            r = window.evaluate_js(PROBE)
        except Exception as e:                   # not loaded yet
            r = {"error": str(e)}
        if isinstance(r, dict) and r.get("ready"):
            time.sleep(2)                        # the preview's shader compiles just after
            report.clear()
            report.update(window.evaluate_js(PROBE))
            break
        report.update(r if isinstance(r, dict) else {"error": repr(r)})
        time.sleep(0.5)
    else:
        report["error"] = report.get("error") or "the page didn't start in time"
    window.destroy()


def run(url, stopped, stop, storage, report=None):
    """Shows url in a window until it's closed (then calls stop()) or stopped is set
    (the server has stopped: Quit in the page, or an update restart). With a report dict
    (--self-test), it reads the started page into report and closes (see self_test).

    Returns False if no window could be made; the caller then opens the browser.
    """
    try:
        import webview
    except Exception as e:                       # not installed / no web view backend
        print(f"App window unavailable ({e}); opening the browser instead.", flush=True)
        return False
    # Links that open a new tab (the viewer, "Open in your browser") go to the system browser.
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    api = WindowApi()
    window = webview.create_window(TITLE, url, maximized=True, min_size=(720, 480),
                                   background_color="#0b0c0e", js_api=api)
    api._window = window

    def close_when_stopped():
        stopped.wait()
        try:
            window.destroy()
        except Exception:
            pass

    threading.Thread(target=close_when_stopped, daemon=True).start()
    if report is not None:
        threading.Thread(target=self_test, args=(window, report), daemon=True).start()
    window.events.closed += stop
    try:
        # private_mode off + a storage folder: localStorage (pane layout, widths) survives restarts.
        webview.start(private_mode=False, storage_path=os.path.join(storage, "webview"))
    except Exception as e:                       # e.g. no WebView2 runtime
        print(f"App window failed ({e}); opening the browser instead.", flush=True)
        return False
    return True


def write_report(report, path):
    """Saves a self-test's report (with its verdict) where CI and release.ps1 read it."""
    report["result"] = check(report)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print("Self-test:", json.dumps(report), flush=True)
    return report["result"]
