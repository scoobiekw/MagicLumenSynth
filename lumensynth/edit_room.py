"""Whether the graphics card has room for a live edit while an Output is on air.

A live edit builds a whole new Graph beside the running one (ADR 0017), so for a moment the card
holds the patch twice: on NYEE at 1600 x 900, about 750 MB more. Without that room the driver moves
pictures out to the computer's memory and back, and the picture stops meanwhile. So an edit that
rebuilds the patch is refused while an Output is shown or received and the card has less free than
the edit needs. Off air no edit is refused, and neither is one that only places or names boxes.

It doesn't catch a card that is already overfull: what is free counts the room the driver made by
moving pictures out (measured 2026-12-27: 900 MB free, and the same edit held the picture 2.8 s,
not 0.15). Neither what Windows says this program has on the card nor NVIDIA's count of memory
moved out tells that state from a healthy one: both raised false alarms with 2 GB free.

    memory = Memory(ctx)
    memory.look()           # on the frame thread: reads the card at most once every EVERY seconds
    memory.free             # bytes free on the card, or None where the driver doesn't tell
    needed(pictures, spare, grows)
    refusal(names, free, need) -> why not, or ""

The number comes from NVIDIA's GL_NVX_gpu_memory_info, on Windows. Elsewhere nothing is refused."""
import ctypes
import sys
import time

EVERY = 1.0             # seconds between looks
SHARE = 1.25            # of the pictures an edit makes: what modules make for themselves, and rounding
MARGIN = 256 << 20      # bytes left free beside that, for the other programs
AVAILABLE = 0x9049      # GL_GPU_MEMORY_INFO_CURRENT_AVAILABLE_VIDMEM_NVX, in KB
EXTENSION = "GL_NVX_gpu_memory_info"


def _reader(ctx):
    """A function reading the bytes free in ctx, the current context, or None if it can't."""
    if sys.platform != "win32" or EXTENSION not in ctx.extensions:
        return None
    get = ctypes.WinDLL("opengl32").glGetIntegerv
    value = ctypes.c_int(0)

    def read():
        get(AVAILABLE, ctypes.byref(value))
        return max(0, value.value) * 1024
    return read


class Memory:
    def __init__(self, ctx, read=None, now=time.monotonic):
        self._read = read if read is not None else _reader(ctx)
        self._now, self._due = now, None
        self.free = None

    def look(self):
        """Read it again if EVERY seconds have passed: whether it did. On the frame thread, with no
        edit half built."""
        now = self._now()
        if self._read is None or (self._due is not None and now < self._due):
            return False
        self._due = now + EVERY
        self.free = self._read()
        return True


def needed(pictures, spare, grows=1.0):
    """The bytes an edit takes beside the running graph: `pictures`, that graph's, `grows` times
    as many after the edit, less the `spare` ones the pool has ready."""
    return int(max(0, pictures * grows - spare) * SHARE) + MARGIN


def _gb(n):
    return f"{n / (1 << 30):.1f} GB"


def refusal(names, free, need):
    """Why an edit can't go in now, or "": `names` are the Outputs shown or received."""
    if not names or free is None or free >= need:
        return ""
    return (f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} on air, and the graphics card has {_gb(free)} free "
            f"and this edit needs about {_gb(need)}, so it could freeze the picture. Close "
            "something that uses the graphics card, or switch the Output off first")
