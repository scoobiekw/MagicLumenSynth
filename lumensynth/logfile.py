"""The app's log file (#347): what it logs goes to stderr (a terminal) and to logs/lumensynth.log
in the settings folder, which rotates at MAX_BYTES and keeps BACKUPS older files
(lumensynth.log.1 is the newest of them). The Windows exe is built --windowed and has no
stderr, so the file is the only log a hardware test session keeps.

    folder(settings_folder) -> path         the log folder (Help > Show the log folder)
    setup(settings_folder) -> path or None  log to stderr and the file; the file's path, None if
                                            it can't be written (stderr alone then)
    reveal(path)                            open a folder in the system's file manager (the window)
"""
import logging
import logging.handlers
import os
import subprocess
import sys
import threading

FOLDER = "logs"
NAME = "lumensynth.log"
MAX_BYTES = 2 * 1024 * 1024
BACKUPS = 4
STDERR_FORMAT = "%(name)s: %(message)s"
UNCAUGHT = "lumensynth.uncaught"
FILE_FORMAT = "%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"


def folder(settings_folder):
    return os.path.join(os.path.abspath(settings_folder), FOLDER)


def setup(settings_folder, level=logging.INFO):
    """Send the root logger's records at `level` and up to stderr (when there is one) and to the
    rotating log file, and log uncaught exceptions (any thread's) there too. Replaces handlers an
    earlier setup() added, so calling it twice doesn't log each line twice."""
    root = logging.getLogger()
    root.setLevel(level)
    for h in [h for h in root.handlers if getattr(h, "_lumensynth", False)]:
        root.removeHandler(h)
        h.close()
    if sys.stderr is not None:              # a --windowed build has none
        stream = logging.StreamHandler()
        stream.addFilter(lambda r: r.name != UNCAUGHT)      # Python's own hook prints those there
        _add(root, stream, STDERR_FORMAT)
    path = os.path.join(folder(settings_folder), NAME)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS,
                                                       encoding="utf-8", delay=True)
    except OSError as e:
        logging.getLogger(__name__).warning("no log file (%s): %s", path, e)
        return None
    _add(root, handler, FILE_FORMAT)
    _hook_uncaught()
    return path


def _add(root, handler, fmt):
    handler.setFormatter(logging.Formatter(fmt))
    handler._lumensynth = True
    root.addHandler(handler)


def _hook_uncaught():
    """Log an uncaught exception, then let Python's own hook print it as before."""
    if getattr(sys.excepthook, "_lumensynth", False):
        return
    log = logging.getLogger(UNCAUGHT)
    before, thread_before = sys.excepthook, threading.excepthook

    def hook(kind, value, tb):
        if not issubclass(kind, KeyboardInterrupt):
            log.critical("uncaught exception", exc_info=(kind, value, tb))
        before(kind, value, tb)

    def thread_hook(args):
        if args.exc_type is not SystemExit:
            name = args.thread.name if args.thread is not None else "?"
            log.critical("uncaught exception in thread %s", name,
                         exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        thread_before(args)

    hook._lumensynth = thread_hook._lumensynth = True
    sys.excepthook, threading.excepthook = hook, thread_hook


def reveal(path):
    """Open the folder `path` (made if missing) in Explorer, Finder or the desktop's file manager."""
    os.makedirs(path, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
