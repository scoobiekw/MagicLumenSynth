"""The window's side of a Full Screen in a process of its own (full_screen_process.py says why, and how the two
talk): its loop opens, moves and closes the window as the app orders, and draws it at every refresh.

    python -m lumensynth.full_screen_window <the Block's name> <the app's process id>
    MagicLumenSynth.exe --full-screen-window <...> <...>        the same, in a build (lumensynth_app.py)
"""
import ctypes
import logging
import sys
import time
from collections import deque

from . import present_log
from . import process_end
from . import screens
from .full_screen_process import ABSENT
from .full_screen_process import BEFORE
from .full_screen_process import COUNTS
from .full_screen_process import DONE
from .full_screen_process import HEARD
from .full_screen_process import IDLE
from .full_screen_process import KEYS
from .full_screen_process import NEW
from .full_screen_process import ORDER
from .full_screen_process import RING
from .full_screen_process import RING_KEYS
from .full_screen_process import SAID
from .full_screen_process import SPARE
from .full_screen_process import STOP
from .full_screen_process import Block

COUNTS_EVERY = 1.0      # s between the counts it sends


class Holding:
    """Which frame each sender holds (screens.Handover.held's, for this window), read as it is now."""

    def __init__(self, block, sender, before):
        self.block, self.at = block, {sender: NEW, before: BEFORE}

    def __contains__(self, sender):
        return self.block.get(self.at[sender]) != ABSENT

    def get(self, sender):
        number = self.block.get(self.at[sender])
        return number if number > 0 else None

    def items(self):
        return [(s, n or None) for s, n in ((s, self.block.get(at)) for s, at in self.at.items()) if n != ABSENT]


class Saying(logging.Handler):
    """What the window has to say, one thing in the Block at a time. Nothing waits for the app to hear it."""

    def __init__(self, block):
        super().__init__(logging.WARNING)
        self.block, self.waiting = block, deque(maxlen=200)

    def say(self, kind, text):
        self.waiting.append({kind: str(text)[:4000]})
        self.flush()

    def emit(self, record):
        self.say("warning", record.getMessage())

    def flush(self):
        if self.waiting and self.block.get(SAID) == self.block.get(HEARD):
            self.block.write(SAID, self.waiting.popleft())


def here(display, lib):
    """`display` as this process's own GLFW gives it: what is where can differ with how each scales the desktop."""
    for name, device, x, y, w, h, *_ in lib.displays():
        if device == display.device:
            return display._replace(x=x, y=y, width=w, height=h)
    return display


class Loop:
    def __init__(self, block, alive):
        self.block, self.alive = block, alive
        self.saying = Saying(block)
        logging.getLogger("lumensynth").addHandler(self.saying)
        self.lib = screens._Glfw()
        self.window = self.shown = None
        self.counted = 0.0

    def key(self, window, key, scancode, action, mods):
        if action == self.lib.glfw.PRESS:               # which keys do something is the app's to say: they can be changed
            n = self.block.get(KEYS)
            for i, value in enumerate((key, scancode, mods)):
                self.block.put(RING + 3 * (n % RING_KEYS) + i, value)
            self.block.put(KEYS, n + 1)

    def close(self):
        window, shown, self.window, self.shown = self.window, self.shown, None, None
        try:
            if shown is not None:
                shown.close()
            if window is not None:
                window.close()
        except Exception as e:                          # its display or GL context went first
            self.saying.say("warning", f"closing the window: {e}")

    def carry_out(self, order):
        if order is None or self.window is not None and self.window.sender != order["sender"]:
            self.close()
        if order is None:
            return
        sender, display = order["sender"], here(screens.Display(*order["display"]), self.lib)
        if self.window is None:
            self.window = screens._Window(self.lib.glfw, display, sender, on_key=self.key, show=order["show"])
            self.window.held = Holding(self.block, sender, screens.BEFORE.format(sender=sender))
            self.shown = present_log.Shown(screens.owner_of(sender), say=lambda line: self.saying.say("present", line))
        self.window.place(display)
        self.window.scaling = order["scaling"]

    def turn(self):
        start = time.perf_counter()
        self.lib.poll()
        messages = time.perf_counter() - start
        block, number = self.block, self.block.get(ORDER)
        if number != block.get(DONE):
            try:
                self.carry_out(block.read(ORDER))
            except Exception as e:
                self.close()
                self.saying.say("error", e or type(e).__name__)
            block.put(DONE, number)
        self.saying.flush()
        if self.window is None:
            time.sleep(IDLE)
            return
        try:
            self.window.spare = bool(block.get(SPARE))
            self.window.draw(vsync=True)
            self.shown.swap(self.window.frame, True, self.window.display, {"messages": messages, **self.window.spent})
            if time.monotonic() - self.counted >= COUNTS_EVERY:
                self.counted = time.monotonic()
                block.write(COUNTS, self.shown.counts())
        except Exception as e:
            self.close()
            self.saying.say("error", e or type(e).__name__)

    def run(self):
        try:
            while not self.block.get(STOP) and self.alive():
                self.turn()
        finally:
            self.close()
            self.lib.terminate()


def running(pid):
    """A function: whether the process `pid` still runs."""
    SYNCHRONIZE, WAIT_TIMEOUT = 0x100000, 0x102
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    return lambda: bool(handle) and kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT


def before_others():
    """Let the window's turns come before other programs' work: each is well under a millisecond of it."""
    ABOVE_NORMAL_PRIORITY_CLASS = 0x8000
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS)


def main(args):
    name, pid = args
    block = Block(name)
    before_others()
    Loop(block, running(int(pid))).run()
    return 0


if __name__ == "__main__":
    process_end.run(lambda: main(sys.argv[1:]))
