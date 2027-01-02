"""A Full Screen's window in a process of its own, so that nothing the app does can hold it up.

Python runs one thread at a time, and a drawing call that waits for the graphics card keeps the others
waiting with it. So while the window was drawn by a thread of the app, 7% of its turns came 8 ms late or more
on the show's laptop, some so late that the display had no new picture in time (2027-01-01). A process has
a Python of its own. The pictures reach it as they did: over Spout, which is made for that.

This is the app's side; full_screen_window.py is the window's. screens.py still decides which window is open
on which display and what its status says. It uses a Remote as it would a screens._Window, and starts a
Process when a window is first needed. A closed window's process waits for the next one to open.

The two share one Block of memory, so neither ever waits for the other:

    the app writes      what should be open (`order`, as JSON, numbered), and as each picture is shared, which
                        frame each of the Full Screen's two senders holds (screens.Handover, Held)
    the window writes   the number of the order it has carried out, the keys pressed on it, what it has to
                        say (a line for the present log, a warning, why it couldn't open), and its counts

The process ends when it is told to, or when the app's process has ended, however that came.
"""
import json
import logging
import mmap
import os
import struct
import subprocess
import sys
import time
import uuid

log = logging.getLogger(__name__)

FLAG = "--full-screen-window"
ALONE = "LUMENSYNTH_WINDOW_ALONE"       # set for the process: lumensynth/__init__.py then leaves the host out
STARTS_IN = 30.0        # s the process gets to start, and to open its first window (a build's first start is slow)
OPENS_IN = 10.0         # s a running one gets to open or close a window
ROUND = 0.02            # s between the app's looks at what the window has to say
IDLE = 0.005            # s between looks while one side waits for the other

ABSENT, WRITING = -1, 0     # in place of a frame's number: the sender holds nothing, and the next is being written
SIZE = 32768
STOP, ORDER, DONE, SPARE, SLOT_1, SLOT_2, KEYS, SAID, HEARD, COUNTS = range(10)    # the Block's numbers, 8 bytes each
RING, RING_KEYS = 16, 16                                                # the last keys pressed: (key, scancode, mods) each
TEXTS = {ORDER: (1024, 4096), SAID: (8192, 16384), COUNTS: (24576, 8192)}   # a text's place and room, by its number


class Block:
    """The memory the two share: numbers, each written whole, and texts, each written by one side and then numbered."""

    def __init__(self, name):
        self.name = name
        self.memory = mmap.mmap(-1, SIZE, tagname=name)

    def get(self, at):
        return struct.unpack_from("<q", self.memory, 8 * at)[0]

    def put(self, at, number):
        struct.pack_into("<q", self.memory, 8 * at, number)

    def write(self, at, doc):
        """Write `doc` as the text of the number `at`, and count it."""
        start, room = TEXTS[at]
        text = json.dumps(doc).encode()
        if len(text) > room - 4:
            raise ValueError(f"{len(text)} bytes don't fit")
        self.memory[start + 4:start + 4 + len(text)] = text
        struct.pack_into("<I", self.memory, start, len(text))
        self.put(at, self.get(at) + 1)

    def read(self, at):
        start, _ = TEXTS[at]
        length = struct.unpack_from("<I", self.memory, start)[0]
        return json.loads(self.memory[start + 4:start + 4 + length])

    def close(self):
        self.memory.close()


class NoProcess(RuntimeError):
    """The process didn't start, or didn't answer: the window can still be drawn by the app itself."""


class Counted:
    """The window's own present_log.Shown, as the app sees it: its counts, as it last sent them."""

    def __init__(self):
        self.last = {"frames": 0, "uneven": 0, "up": {}, "never": 0, "swaps": 0, "late": 0, "stopped": 0.0}

    def counts(self):
        return dict(self.last)

    def close(self):
        """Its last line comes as the window closes."""


def command(name):
    """(the command line, the environment) of a window's process."""
    env = {**os.environ, ALONE: "1"}
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, name, str(os.getpid())], env
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = os.pathsep.join([root, *filter(None, [env.get("PYTHONPATH")])])
    return [sys.executable, "-m", "lumensynth.full_screen_window", name, str(os.getpid())], env


class Process:
    """A window's process and the Block shared with it."""

    def __init__(self):
        self.block = Block(f"Local\\lumensynth-{os.getpid()}-{uuid.uuid4().hex}")
        for at in (SLOT_1, SLOT_2):
            self.block.put(at, ABSENT)
        line, env = command(self.block.name)
        try:
            self.popen = subprocess.Popen(line, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as e:
            self.block.close()
            raise NoProcess(f"its process couldn't start: {e}") from e
        self.answered = False

    def check(self):
        code = self.popen.poll()
        if code is not None:
            raise NoProcess(f"its process ended (exit code {code})")

    def heard(self):
        """What the window has said since, one thing at most ({"present" | "warning" | "error": text}), or None."""
        said = self.block.get(SAID)
        if said == self.block.get(HEARD):
            return None
        doc = self.block.read(SAID)
        self.block.put(HEARD, said)
        return doc

    def end(self, wait=2.0):
        """Tell it to end, and see to it: a build's files can't be tidied away while it runs."""
        self.block.put(STOP, 1)
        try:
            self.popen.wait(wait)
        except subprocess.TimeoutExpired:
            self.popen.kill()
            self.popen.wait(5)
        self.block.close()


class Remote:
    """A Full Screen's window in `process`, used as a screens._Window is. Raises NoProcess if the process can't
    be used, and RuntimeError for a window that couldn't open or draw."""
    handle = None           # its window is another process's: never one of the app's own
    elsewhere = True        # drawn there too: the app's other windows don't keep time by it

    def __init__(self, process, display, sender, second, on_key, present, give_back=lambda process: None, show=True):
        """`sender`, `second`: its two senders (screens.slots). on_key(key, scancode, mods): a key was pressed on it.
        present(line): a line for the present log. give_back(process): it has closed, and its process is free."""
        self.process, self.sender, self.display, self.scaling, self.spare = process, sender, display.name, "fit", True
        self._on_key, self._present, self._give_back, self._show = on_key, present, give_back, show
        self._places = {sender: SLOT_1, second: SLOT_2}
        self._at, self._sent, self._held, self._error = display, None, None, None
        self.shown = Counted()
        self._keys = process.block.get(KEYS)
        self._order()
        self._settle(OPENS_IN if process.answered else STARTS_IN)
        process.answered = True

    # which frame each sender holds: the frame thread's Held tells the Block itself
    @property
    def held(self):
        return self._held

    @held.setter
    def held(self, held):
        if held is self._held:
            return
        if self._held is not None:
            self._held.tell = None
        self._held = held if hasattr(held, "tell") else None
        if self._held is not None:
            self._held.tell = self._tell                # first, so that nothing written from now on is missed
        for sender in self._places:
            self._tell(sender, held.get(sender, ABSENT))

    def _tell(self, sender, number):
        """`sender` holds frame `number`: None while it is written, ABSENT for none."""
        try:
            self.process.block.put(self._places[sender], number or WRITING)
        except (TypeError, ValueError):                 # the windows' thread has just closed the Block: this is the frame thread
            pass

    def place(self, display):
        self._at, self.display = display, display.name

    def _order(self):
        """Send what should be open now, if that has changed and the last order is carried out."""
        block = self.process.block
        doc = {"display": list(self._at), "sender": self.sender, "scaling": self.scaling, "show": self._show} if self._at else None
        if doc != self._sent and block.get(DONE) == block.get(ORDER):
            block.write(ORDER, doc)
            self._sent = doc

    def _listen(self):
        while (said := self.process.heard()) is not None:
            for kind, text in said.items():
                if kind == "present":
                    self._present(text)
                elif kind == "error":
                    self._error = text
                else:
                    log.warning("%s: %s", self.sender, text)

    def _settle(self, seconds):
        """Wait until the order sent is carried out."""
        block, until = self.process.block, time.monotonic() + seconds
        while block.get(DONE) != block.get(ORDER):
            self._listen()
            self.process.check()
            if time.monotonic() > until:
                raise NoProcess(f"its process didn't answer in {seconds:.0f} s")
            time.sleep(IDLE)
        self._listen()
        self._raise()

    def _raise(self):
        if self._error is not None:
            error, self._error = self._error, None
            raise RuntimeError(error)

    def draw(self, vsync):
        """A round of the app's side: what it wants goes over, and what the window has to say comes back."""
        block = self.process.block
        self.process.check()
        block.put(SPARE, int(self.spare))
        self._order()
        self._listen()
        pressed = block.get(KEYS)
        for n in range(max(self._keys, pressed - RING_KEYS), pressed):
            at = RING + 3 * (n % RING_KEYS)
            self._on_key(*(block.get(at + i) for i in range(3)))
        self._keys = pressed
        if block.get(COUNTS):
            try:
                counts = block.read(COUNTS)
                self.shown.last = {**counts, "up": {int(k): v for k, v in counts["up"].items()}}
            except ValueError:                          # being written: the next round's
                pass
        self._raise()
        if vsync:                                       # the first's, where the app draws none itself: one wait for them all
            time.sleep(ROUND)

    def close(self):
        """Close the window; its process waits for the next. One that doesn't answer is ended."""
        if self._held is not None:
            self._held.tell = self._held = None
        try:
            for _ in range(2):                          # an order on its way first, then this one
                try:
                    self._settle(OPENS_IN)
                except NoProcess:
                    raise
                except RuntimeError:                    # the window had closed by itself
                    pass
                self._at = None
                self._order()
            self._settle(OPENS_IN)
        except NoProcess:
            self.process.end()
            return
        for at in (SLOT_1, SLOT_2):
            self.process.block.put(at, ABSENT)
        self._give_back(self.process)
