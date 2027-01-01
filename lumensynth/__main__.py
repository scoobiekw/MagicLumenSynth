"""python -m lumensynth: MagicLumenSynth. Opens its window (app.py, window.py) and runs the
current patch live at 60 fps, sending its Outputs over Spout or Syphon.

    python -m lumensynth [--patch patch.json] [--size 1920x1080]     the window
        --browser       the page in the browser instead;  --no-window  no window (tests, dev)
        --self-test     open the window, check the page started and its preview gets frames,
                        write self-test.json in the settings folder and exit 0, 1 or 2
        --self-test-wait S   how long it waits for the page to start (default 120 s)
        --no-gl         don't draw (no GL): with --self-test it checks the window alone, and
                        exits 2 if it works (a computer without a GPU to test it with)
        --port, --osc-port, --feedback-port, --rtpmidi-port, --oscquery-port, --controller-port
                        other ports than 8775 (or the next free), 9010, 9011, 5004, 9109 (TCP:
                        OSCQuery) and 9110 (TCP: the web controller, while File > Settings has it on)
        --artnet-port, --sacn-port   listen for DMX elsewhere than 6454 and 5568, for this run
                        (0: any free port); only while DMX settings watch a universe
        --no-advertise  don't list the OSC port and OSCQuery on the network (TouchOSC's Browse,
                        Chataigne's OSCQuery module find them)
        --hold-clock    the master clock stays on its first beat, so nothing quantized lands
                        (tests: a Take stays armed however slow the computer)
    python -m lumensynth --headless [--patch patch.json] [--size WxH] [--seconds S]
        the live run without a window or HTTP, until Ctrl+C (or S seconds)
    python -m lumensynth --out frame.png [--patch patch.json] [--size WxH] [--time T]

The current patch is the one the host had last (in its settings folder), else the starter
patch; --patch opens another, which becomes the current one; --size is the canvas of a patch
that doesn't set its own. With --out it renders one frame instead and saves the first
instance's main output as an sRGB PNG (straight alpha); without --patch that frame is one
Pattern (lines).
"""
import argparse
import faulthandler
import json
import logging
import os
import signal
import sys
import webbrowser

from PIL import Image

from . import compiled
from . import ffgl
from . import logfile
from . import present_log
from . import process_end
from . import settings
from . import window
from .app import HTTP_PORT
from .app import App
from .dmx import ARTNET_PORT
from .dmx import SACN_PORT
from .feedback import FEEDBACK_PORT
from .host import PATCH_FORMAT
from .host import Host
from .live import report
from .live import run_live
from .live import to_srgb8
from .manifest import ManifestError
from .midi import RTPMIDI_PORT
from .osc import OSC_PORT
from .oscquery import OSCQUERY_PORT
from .receives import OPEN_GRACE
from .version import APP_VERSION
from .web_controller import PORT as CONTROLLER_PORT

DEFAULT_PATCH = {"format": PATCH_FORMAT, "wires": [],
                 "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}}]}


def parser():
    """The command line's options (the docs list them too: tools/docs_reference.py)."""
    ap = argparse.ArgumentParser(prog="python -m lumensynth", description=__doc__.splitlines()[0])
    ap.add_argument("--patch", help="open this patch (JSON) instead of the current one")
    ap.add_argument("--size", default="1920x1080", help="canvas WIDTHxHEIGHT in px")
    ap.add_argument("--headless", action="store_true", help="run live with no window or HTTP")
    ap.add_argument("--seconds", type=float, help="with --headless: stop after this many seconds")
    ap.add_argument("--out", help="render one frame and save the first instance's main output here (PNG)")
    ap.add_argument("--time", type=float, default=0.0, help="with --out: seconds on the clock")
    ap.add_argument("--browser", action="store_true", help="show the page in the browser, not a window")
    ap.add_argument("--no-window", action="store_true", help="show nothing; serve the page over HTTP")
    ap.add_argument("--self-test", action="store_true", help="check the window works, then exit")
    ap.add_argument("--self-test-wait", type=float, default=window.PAGE_WAIT,
                    help="seconds --self-test waits for the page to start")
    ap.add_argument("--no-gl", action="store_true",
                    help="don't draw at all (no GL): the page says so; --self-test then checks the window alone")
    # The ports: File > Settings keeps them (settings.read_ports); a flag here wins for this run.
    ap.add_argument("--port", type=int, help=f"HTTP port (the next free of 20; default {HTTP_PORT})")
    ap.add_argument("--osc-port", type=int, help=f"OSC in (default {OSC_PORT})")
    ap.add_argument("--feedback-port", type=int, help=f"OSC feedback out (default {FEEDBACK_PORT})")
    ap.add_argument("--rtpmidi-port", type=int, help=f"rtpMIDI's control port (default {RTPMIDI_PORT})")
    ap.add_argument("--oscquery-port", type=int, help=f"the OSCQuery server's TCP port (default {OSCQUERY_PORT})")
    ap.add_argument("--controller-port", type=int,
                    help=f"the web controller's TCP port, while File > Settings has it on (default {CONTROLLER_PORT})")
    ap.add_argument("--artnet-port", type=int, default=ARTNET_PORT,
                    help=f"listen for Art-Net here, for this run (default {ARTNET_PORT}; 0: any free port)")
    ap.add_argument("--sacn-port", type=int, default=SACN_PORT,
                    help=f"listen for sACN here, for this run (default {SACN_PORT}; 0: any free port)")
    ap.add_argument("--no-advertise", action="store_true",
                    help="don't list the OSC port and OSCQuery on the network (Bonjour/Zeroconf, as TouchOSC browses)")
    ap.add_argument("--hold-clock", action="store_true",
                    help="keep the master clock on its first beat, so nothing quantized lands (tests)")
    return ap


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ap = parser()
    args = ap.parse_args(argv)
    try:
        size = tuple(int(v) for v in args.size.lower().split("x"))
        if len(size) != 2 or min(size) < 1:
            raise ValueError
    except ValueError:
        ap.error(f"--size must be WIDTHxHEIGHT, not {args.size!r}")
    if not args.out:                            # a run, not one frame: stderr and logs/lumensynth.log (#347)
        logfile.setup(settings.config_dir())
        present_log.setup(settings.config_dir())
        logging.getLogger("lumensynth").info("MagicLumenSynth %s starting: %s", APP_VERSION, " ".join(argv))
    if args.out or args.headless:
        return run_headless(args, size)
    return run_app(args, argv, size)


SELF_TEST_STACKS = 80       # seconds after its page wait to print a --self-test's stacks, if it's still running


def show_stacks_if_stuck(wait):
    """For --self-test (waiting up to wait seconds for the page): print every thread's stack (to
    stderr) if it is still running SELF_TEST_STACKS seconds after that, or when sent SIGUSR1 (CI
    does, before it gives up), so a self-test that hangs says where."""
    try:
        faulthandler.dump_traceback_later(wait + SELF_TEST_STACKS, exit=False)
        if hasattr(signal, "SIGUSR1"):
            faulthandler.register(signal.SIGUSR1, all_threads=True)
    except (RuntimeError, ValueError, AttributeError):   # no stderr (a windowed build on Windows)
        pass


def launch_ports(args, folder):
    """The ports this run uses: those kept in File > Settings (settings.read_ports), with any given
    on the command line instead; and which keys the command line gave."""
    given = {"http": args.port, "osc": args.osc_port, "feedback": args.feedback_port, "rtpmidi": args.rtpmidi_port,
             "oscquery": args.oscquery_port, "controller": args.controller_port}
    ports = settings.read_ports(folder)
    ports.update({k: v for k, v in given.items() if v is not None})
    return ports, {k for k, v in given.items() if v is not None}


def run_app(args, argv, size):
    folder = settings.config_dir()
    if args.self_test:
        show_stacks_if_stuck(args.self_test_wait)
    ports, flags = launch_ports(args, folder)
    mode = "window" if args.self_test else window.launch_mode(argv, os.environ)
    app = App(folder, size, port=ports["http"], osc_port=ports["osc"], feedback_port=ports["feedback"],
              rtpmidi_port=ports["rtpmidi"], oscquery_port=ports["oscquery"],
              controller_port=ports["controller"],
              dmx_ports={"artnet": args.artnet_port, "sacn": args.sacn_port}, patch=args.patch, draw=not args.no_gl, port_flags=flags,
              advertise=not (args.no_advertise or args.self_test),     # a self-test isn't a show
              hold_clock=args.hold_clock,
              window=mode == "window", projector_windows=mode != "none")
    app.updater.cleanup_old()                   # the exe the last update replaced
    app.start()
    if not args.self_test and mode != "none":
        app.gpu_apps.start(app.stopped)         # a note about other programs holding graphics memory
    # The update check, on its own thread (the window doesn't wait for GitHub): not in a self-test,
    # nor with no window (tests, dev), nor once the performer has turned it off (Help menu).
    if not args.self_test and mode != "none" and app.updater.check_on_start:
        app.updater.check_async()
    report = {} if args.self_test else None
    try:
        def closed(wid):                        # a pane window the performer closed: its panes come home
            app.edit_layout({"op": "close_window", "window": wid})
        renderer = app.host.renderer if app.host is not None else None
        if mode == "window":
            app.screens = window.screens        # the View menu's "Fullscreen on screen n"
        if mode == "window" and not window.run(app.url, app.stopped, app.stop, folder, report, closed, app,
                                                     page_wait=args.self_test_wait, drawn=lambda: app.frame):
            if report is not None:
                report["error"] = "no app window"
            else:
                mode = "browser"
        if mode == "browser":
            webbrowser.open(app.url)
        if mode != "window":
            app.wait()
    finally:
        app.stop()
        app.join()
        app.updater.restart(argv)               # an update was installed: start the new exe, as this one was
    if report is not None:
        faulthandler.cancel_dump_traceback_later()
        report["renderer"] = renderer            # window.too_slow_to_start
        report["version"] = APP_VERSION          # release.ps1 checks the built app's version
        report["graph_walk"] = compiled.form()   # "compiled" in a release build made with a C compiler (#699)
        result = window.write_report(report, os.path.join(folder, "self-test.json"))
        # End now: on macOS pywebview can leave a thread waiting for ever on a script the page
        # never answered, and Python would wait for it before exiting. That skips atexit, so the
        # FFGL plugins are deinitialised first: one may wait on a thread of its own as it unloads.
        process_end.end(result, before=(ffgl.Library.deinitialise_all,))
    return 0


def run_headless(args, size):
    with Host(size) as host:
        host.clock.held = args.hold_clock
        print(host.renderer)
        if host.gpu_warning:
            print(host.gpu_warning, file=sys.stderr)
        if args.out:
            return render_one(host, args)
        session = settings.Session(host, settings.config_dir())
        session.start()
        if session.error:
            print(session.error, file=sys.stderr)
        try:
            if args.patch:
                host.open_patch(args.patch)
        except (OSError, ValueError) as e:              # ManifestError is a ValueError
            print(f"can't open the patch: {e}", file=sys.stderr)
            session.close()
            return 1
        print("running live; Ctrl+C stops")
        frames, late = run_live(host, args.seconds)
        session.close()
        print(f"ran {frames} frames, {late} late")
    return 0


def render_one(host, args):
    if args.patch:
        with open(args.patch, encoding="utf-8") as f:
            patch = json.load(f)
    else:
        patch = DEFAULT_PATCH
    host.receives.grace = OPEN_GRACE        # one frame is all there is: a source that opens at once is on it
    try:                                    # (set before the patch loads, which already opens its sources)
        host.load_patch(patch)
    except ManifestError as e:
        print(f"can't load the patch: {e}", file=sys.stderr)
        return 1
    host.set_time(args.time)
    host.run_frame()
    report(host)
    if patch.get("instances"):
        Image.fromarray(to_srgb8(host.read_output(patch["instances"][0]["id"])), "RGBA").save(args.out)
        print("saved", args.out)
    return 0


if __name__ == "__main__":
    process_end.run(main, before=(ffgl.Library.deinitialise_all,))
