"""The other programs holding a lot of the graphics card's memory as the app starts, for a note in its
window: a live edit needs room for a second copy of the patch (edit_room.py), and a browser left open
can be what it lacks. Windows only: it counts what each program asked for.

    apps = GpuApps(card)        # card(): edit_room.card_name of the card the app draws on, or None yet
    apps.start(stopped)         # looks once the patch has loaded, on a thread of its own
    apps.text                   # the note, or "": gone once those programs are closed, or dismissed
"""
import ctypes
import logging
import os
import re
import sys
import threading

from . import pdh

log = logging.getLogger(__name__)
HEAVY = 200 << 20       # bytes a program holds, all its processes together, to be named
AFTER = 8.0             # s from the start to the first look: the patch has loaded, and drawing is steady
EVERY = 10.0            # s between looks while the note shows
COUNTER = r"\GPU Process Memory(*)\Total Committed"
INSTANCE = re.compile(r"pid_(\d+)_(luid_0x[0-9a-f]+_0x[0-9a-f]+_)")
SYSTEM = {"dwm", "csrss", "explorer", "system", "msedgewebview2"}       # Windows' own, and web views inside programs
NAMES = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "firefox": "Firefox", "brave": "Brave", "obs64": "OBS",
         "claude": "Claude", "arena": "Resolume Arena", "avenue": "Resolume Avenue",
         "magiclumensynth": "Another copy of MagicLumenSynth"}


def heavy(readings, card, program, own):
    """[(name, bytes)], the largest first, of the programs holding HEAVY or more on `card`: `readings`
    are COUNTER's, `program(pid)` a process's exe name without .exe (None: unknown), `own` this
    process's id."""
    held = {}
    for instance, size in readings:
        m = INSTANCE.match(instance.lower())
        if m is None or m.group(2) != card.lower() or int(m.group(1)) == own:
            continue
        name = program(int(m.group(1))) if size > 0 else None
        if name and name.lower() not in SYSTEM:
            name = NAMES.get(name.lower(), name)
            held[name] = held.get(name, 0) + size
    return sorted(((n, b) for n, b in held.items() if b >= HEAVY), key=lambda x: (-x[1], x[0]))


def note(found):
    """What the window says about `found` (heavy's), or ""."""
    if not found:
        return ""
    if len(found) == 1:
        return (f"{found[0][0]} is using {found[0][1] >> 20} MB of graphics memory. "
                "Close it before a show, to leave room for live edits.")
    return (f"Other programs are using graphics memory: {', '.join(f'{n} ({b >> 20} MB)' for n, b in found)}. "
            "Close those the show doesn't need, to leave room for live edits.")


def program(pid):
    """The exe name, without .exe, of process `pid`, or None: it ended, or Windows doesn't say."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        path, size = ctypes.create_unicode_buffer(1024), ctypes.c_uint32(1024)
        ok = kernel.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, path, ctypes.byref(size))
        return os.path.splitext(os.path.basename(path.value))[0] if ok else None
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def look(card):
    """heavy's answer now, for `card`: [] where Windows doesn't count it."""
    counter = pdh.Counter(COUNTER)          # opened each time: a program started since is in it
    try:
        return heavy(counter.read() or [], card, program, os.getpid())
    finally:
        counter.close()


class GpuApps:
    def __init__(self, card, look=look, after=AFTER, every=EVERY):
        self._card, self._look, self._after, self._every = card, look, after, every
        self._dismissed = threading.Event()
        self.text = ""

    def start(self, stopped):
        """Look until nothing heavy is open, the note is dismissed, or `stopped` is set."""
        if sys.platform == "win32":
            threading.Thread(target=self.run, args=(stopped,), name="gpu apps", daemon=True).start()

    def run(self, stopped):
        wait = self._after
        while not stopped.wait(wait) and not self._dismissed.is_set():
            wait = self._every
            card = self._card()
            if card is None:            # no frame has run yet (or this driver doesn't name its card)
                continue
            text = note(self._look(card))
            if text and not self.text:
                log.info("%s", text)
            self.text = "" if self._dismissed.is_set() else text
            if not text:
                return

    def dismiss(self):
        """Got it: not again until the app starts anew."""
        self._dismissed.set()
        self.text = ""
