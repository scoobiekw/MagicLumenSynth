"""The end of the app's process.

When Python exits the ordinary way, Windows unloads every library the process loaded, and each
may run code of its own as it goes. NDI's does: a copy that was still receiving an NDI|HX source
when it exited (a receiver its closing hadn't reached, on a thread that went with the app) waited
there for ever, with one thread left, inside the system; such a process can't be stopped, by
Task Manager or anything else, until Windows restarts (2026-12-22: three copies left behind over
two days, their windows long closed).

So once the app has shut down (its patch and settings kept, its senders and receivers let go,
its threads joined: __main__.run_app), the process ends here and then: end() flushes what was
printed and logged, runs what it is given, and ends the process without unloading anything.
Nothing after it runs: no atexit function, no waiting for a thread, no library's unload.

run(main) is the entry points' (python -m lumensynth, and the built app's lumensynth_app.py):
main(), then the end, directly on Windows and as Python does it elsewhere.
"""
import ctypes
import logging
import os
import sys

WINDOWS = sys.platform == "win32"
INTERRUPTED = 0xC000013A        # the exit code Windows gives a process that Ctrl+C ended, as Python's own exit does


def _quietly(fn):
    try:
        fn()
    except Exception:           # the process is ending: nothing here may keep it
        pass


def end(code, before=()):
    """End this process now with exit code `code`, after calling each of `before` (what an
    ordinary exit would have done that still matters: ffgl.Library.deinitialise_all)."""
    for fn in before:
        _quietly(fn)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:              # a windowed build has neither
            _quietly(stream.flush)
    _quietly(logging.shutdown)              # the log file's last lines
    code = int(code or 0) & 0xFFFFFFFF
    if WINDOWS:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)      # no library's unload runs: os._exit's would
    os._exit(code)


def result(main):
    """main()'s exit code, as Python itself would have made it: what it returned, or what it left
    with. An uncaught error goes to sys.excepthook as it would have (logfile.py's writes it to
    the log file: a windowed build has no stderr to print it on)."""
    try:
        return main() or 0
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        if sys.stderr is not None:
            print(e.code, file=sys.stderr)
        return 1
    except BaseException as e:
        try:
            sys.excepthook(type(e), e, e.__traceback__)
        except Exception:       # the hook's own failure: the process ends all the same
            pass
        return INTERRUPTED if isinstance(e, KeyboardInterrupt) else 1


def run(main, before=()):
    """Run main() and end the process with its exit code: directly on Windows (end), and as
    Python does it elsewhere, where no library's unload has been seen to wait."""
    if not WINDOWS:
        sys.exit(main())
    end(result(main), before)
