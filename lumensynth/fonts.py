"""The system's installed fonts, by name, for text a module draws (a Countdown's; #571).

Each font file in the platform's font folders (FOLDERS) is opened with Pillow's FreeType
(ImageFont.truetype), every face of a collection (.ttc) included, and named as its family and
style say: "Arial", "Arial Bold", "Segoe UI Semibold" (a Regular style adds nothing). The first
file found under a name keeps it. Pillow's own FreeType is bundled in its wheel and in the built
apps, so this needs nothing else on Windows, macOS or Linux; reading every face takes about a
second, so `scan()` does it once, on a thread, and `names()` / `find()` wait for it only when
asked to.

DEFAULT is Pillow's own font (ImageFont.load_default), always there: a name that isn't found
draws in it.
"""
import os
import sys
import threading

from PIL import ImageFont

DEFAULT = "Default"                 # Pillow's bundled font: no file of the system's
SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
MOST_FACES = 64                     # a collection's faces read at most (index 0 .. MOST_FACES - 1)


def folders(platform=None, environ=None):
    """The font folders of a platform (sys.platform's by default), per-user ones included."""
    platform, env = platform or sys.platform, os.environ if environ is None else environ
    home = env.get("HOME") or env.get("USERPROFILE") or os.path.expanduser("~")
    if platform.startswith("win"):
        windir = env.get("WINDIR") or env.get("SystemRoot") or r"C:\Windows"
        local = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return [os.path.join(windir, "Fonts"), os.path.join(local, "Microsoft", "Windows", "Fonts")]
    if platform == "darwin":
        return ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
                os.path.join(home, "Library", "Fonts")]
    data = env.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return ["/usr/share/fonts", "/usr/local/share/fonts", os.path.join(data, "fonts"), os.path.join(home, ".fonts")]


def face_name(family, style):
    """A face's name: its family, and its style unless that is Regular."""
    family, style = (family or "").strip(), (style or "").strip()
    return family if not style or style.lower() in ("regular", "normal", "book", "roman") else f"{family} {style}"


def read(paths):
    """{name: (path, face index)} of the font files `paths`, the first file found keeping a name."""
    found = {}
    for path in paths:
        collection = path.lower().endswith((".ttc", ".otc"))
        for index in range(MOST_FACES if collection else 1):
            try:
                family, style = ImageFont.truetype(path, 12, index=index).getname()
            except (OSError, ValueError):
                break               # past a collection's last face, or not a font Pillow reads
            if family:
                found.setdefault(face_name(family, style), (path, index))
    return found


def files(dirs):
    """The font files under `dirs` (and their subfolders), in a stable order."""
    out = []
    for d in dirs:
        for root, subdirs, names in os.walk(d):
            subdirs.sort()
            out += [os.path.join(root, n) for n in sorted(names) if n.lower().endswith(SUFFIXES)]
    return out


class Fonts:
    """The installed fonts, read once on a thread (scan) from `dirs` (folders() by default)."""

    def __init__(self, dirs=None):
        self.dirs = folders() if dirs is None else list(dirs)
        self._found = None
        self._lock = threading.Lock()
        self._thread = None
        self._done = threading.Event()

    def scan(self):
        """Start reading them, unless that has started; returns at once."""
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._read, name="fonts", daemon=True)
                self._thread.start()

    def _read(self):
        try:
            self._found = read(files(self.dirs))
        finally:
            self._done.set()

    def ready(self):
        return self._done.is_set()

    def wait(self, timeout=None):
        self.scan()
        return self._done.wait(timeout)

    def names(self, wait=False):
        """The fonts' names, sorted case-blind, DEFAULT first; until the scan is done (or with
        wait, once it is), only those found so far: none."""
        if wait:
            self.wait()
        found = self._found or {}
        return [DEFAULT, *sorted(found, key=str.casefold)]

    def find(self, name, wait=False):
        """(path, face index) of the font named `name` (case-blind), or None: DEFAULT, not found,
        or not scanned yet (without wait)."""
        if wait:
            self.wait()
        found = self._found or {}
        if name in found:
            return found[name]
        folded = str(name).strip().casefold()
        return next((v for k, v in found.items() if k.casefold() == folded), None)


SYSTEM = Fonts()                    # the system's, shared by every Countdown and the page
