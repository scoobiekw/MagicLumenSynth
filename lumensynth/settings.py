"""MagicLumenSynth's settings folder and the patch it reopens at start.

The folder is MagicLumenSynth's own, beside Magic Moire Studio's (`MoireStudio`) and never it:
%APPDATA%/MagicLumenSynth on Windows, ~/Library/Application Support/MagicLumenSynth on macOS,
$XDG_CONFIG_HOME (or ~/.config)/MagicLumenSynth elsewhere. LUMENSYNTH_CONFIG_DIR moves it (tests
and dev); Magic Moire Studio's MOIRE_CONFIG_DIR doesn't, so each app can have its own.

It holds last_patch.json: the running patch, written a moment after every change, so the
host reopens where the performer left off; and presets/<module>/<name>.json, the Presets
(presets.py). store.py reads and writes what else is kept here.
"""
import os
import sys
import threading

from . import patch as patch_file

ENV = "LUMENSYNTH_CONFIG_DIR"
FOLDER = "MagicLumenSynth"
LAST_PATCH = "last_patch.json"
UNOPENED = "last_patch.unopened.json"        # a last patch that wouldn't open, kept for later


def config_dir(env=None, platform=None, create=True):
    """The settings folder (made if `create`). env and platform default to os.environ and
    sys.platform."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    if env.get(ENV):
        path = env[ENV]
    else:
        if platform == "win32":
            base = env.get("APPDATA") or os.path.expanduser("~")
        elif platform == "darwin":
            base = os.path.expanduser("~/Library/Application Support")
        else:
            base = env.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        path = os.path.join(base, FOLDER)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


class Session:
    """Keeps a Host's patch in the settings folder: start() reopens the last patch (or starts
    the starter patch), and every change is written `delay` seconds after the last one (so
    dragging a control doesn't write on every step). close() writes what's pending."""

    def __init__(self, host, folder, delay=1.0):
        self.host = host
        self.path = os.path.join(folder, LAST_PATCH)
        self.delay = delay
        self.error = None            # why the last patch didn't reopen, for the UI
        self._lock = threading.Lock()
        self._timer = None
        self._dirty = False

    def start(self):
        if os.path.exists(self.path):
            try:
                self.host.open_patch(self.path)
            except (OSError, ValueError) as e:          # ManifestError is a ValueError
                self.error = f"couldn't reopen the last patch: {e}"
                try:
                    os.replace(self.path, os.path.join(os.path.dirname(self.path), UNOPENED))
                except OSError:
                    pass
        if self.host.graph is None:
            self.host.new_patch()
        self.host.listeners.append(self._changed)
        self._changed()

    def _changed(self):
        with self._lock:
            self._dirty = True
            if self._timer is not None:
                return
            self._timer = threading.Timer(self.delay, self.flush)
            self._timer.daemon = True
            self._timer.start()

    def flush(self):
        with self._lock:
            dirty, self._dirty, self._timer = self._dirty, False, None
        if not dirty:
            return
        try:
            patch_file.write(self.path, self.host.patch())
        except (OSError, RuntimeError, TypeError, ValueError):
            pass                     # a full or read-only disk mustn't stop the show

    def close(self):
        if self._changed in self.host.listeners:
            self.host.listeners.remove(self._changed)
        with self._lock:
            timer = self._timer
        if timer is not None:
            timer.cancel()
            timer.join()            # a write already under way finishes before we exit
        self.flush()
