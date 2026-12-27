"""Whether the graphics card has room for a live edit while an Output is on air.

A live edit builds a whole new Graph beside the running one (ADR 0017), so for a moment the card
holds the patch twice: on NYEE at 1600 x 900, about 750 MB more. Without that room the driver moves
pictures out to the computer's memory and back, and the picture stops meanwhile. So an edit that
rebuilds the patch is refused while an Output is shown or received and the card has less free than
the edit needs. Off air no edit is refused, and neither is one that only places or names boxes.

The driver's figure alone misses a card that is already overfull: it counts the room the driver
made by moving pictures out. So the room is also what is left of the card after everything all
programs asked for, which Windows counts ("committed", room()). Measured 2026-12-27 on an 8 GB card
with NYEE at 1080p: 6.0 GB asked for, and an edit held the picture 0.15 s; with a second program
drawing to 4 GB, 10.2 GB asked for, 1 GB "free", and the same edit held it 2.3 to 2.8 s.

    memory = Memory(ctx)
    memory.look()           # on the frame thread: reads the card at most once every EVERY seconds
    memory.free             # bytes of room on the card, or None where the driver doesn't tell
    needed(pictures, spare, grows)
    refusal(names, free, need) -> why not, or ""

The driver's figure is NVIDIA's GL_NVX_gpu_memory_info, on Windows. Elsewhere nothing is refused."""
import ctypes
import sys
import threading
import time

EVERY = 1.0             # seconds between looks
SHARE = 1.25            # of the pictures an edit makes: what modules make for themselves, and rounding
MARGIN = 256 << 20      # bytes left free beside that, for the other programs
AVAILABLE = 0x9049      # GL_GPU_MEMORY_INFO_CURRENT_AVAILABLE_VIDMEM_NVX, in KB
DEDICATED = 0x9047      # GL_GPU_MEMORY_INFO_DEDICATED_VIDMEM_NVX: the card's own memory, in KB
EXTENSION = "GL_NVX_gpu_memory_info"
DEVICE_LUID = 0x9599    # GL_DEVICE_LUID_EXT: the 8 bytes Windows tells the card by
LUID_EXTENSION = "GL_EXT_memory_object_win32"
COMMITTED = r"\GPU Adapter Memory(*)\Total Committed"      # bytes, for each card
_PDH_LARGE = 0x400      # PDH_FMT_LARGE: a counter's value as a 64-bit integer


def room(free, card, committed):
    """The bytes an edit can take: `free`, the driver's figure, or what is left of the `card`'s
    memory after everything all programs asked for (`committed`, None if not known) if less."""
    return free if committed is None else max(0, min(free, card - committed))


def card_name(ctx):
    """What Windows' counters call the card ctx, the current context, draws on, or None."""
    if sys.platform != "win32" or LUID_EXTENSION not in ctx.extensions:
        return None
    find = ctypes.WinDLL("opengl32").wglGetProcAddress
    find.argtypes, find.restype = [ctypes.c_char_p], ctypes.c_void_p
    at = find(b"glGetUnsignedBytevEXT")
    if not at:
        return None
    luid = (ctypes.c_ubyte * 8)()
    ctypes.WINFUNCTYPE(None, ctypes.c_uint, ctypes.c_void_p)(at)(DEVICE_LUID, luid)
    low, high = int.from_bytes(luid[:4], "little"), int.from_bytes(luid[4:], "little")
    return f"luid_0x{high:08x}_0x{low:08x}_" if low or high else None


class _Item(ctypes.Structure):          # PDH_FMT_COUNTERVALUE_ITEM_W holding a 64-bit integer
    _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_uint32), ("value", ctypes.c_longlong)]


class Committed:
    """The bytes all programs together asked for on `card` (card_name). Opening Windows' counter
    takes a fifth of a second, so a thread does it: read() is None until then, and where there is
    no such counter; after that it takes a tenth of a millisecond."""

    def __init__(self, card):
        self._card, self._query, self._counter = card.lower(), ctypes.c_void_p(), ctypes.c_void_p()
        self._open = False
        threading.Thread(target=self._start, name="card memory", daemon=True).start()

    def _start(self):
        try:
            self._pdh = ctypes.WinDLL("pdh")
            self._open = (self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)) == 0
                          and self._pdh.PdhAddEnglishCounterW(self._query, COMMITTED, None, ctypes.byref(self._counter)) == 0)
        except (OSError, AttributeError):
            pass

    def read(self):
        if not self._open or self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
        get = self._pdh.PdhGetFormattedCounterArrayW
        get(self._counter, _PDH_LARGE, ctypes.byref(size), ctypes.byref(count), None)
        items = ctypes.create_string_buffer(max(1, size.value))
        if get(self._counter, _PDH_LARGE, ctypes.byref(size), ctypes.byref(count), items) != 0:
            return None
        found = [i.value for i in ctypes.cast(items, ctypes.POINTER(_Item))[:count.value]
                 if (i.name or "").lower().startswith(self._card)]
        return max(found) if found else None


_counters = {}          # card: its Committed, one for the whole program


def _reader(ctx):
    """A function reading the bytes of room in ctx, the current context (None where it can't)."""
    if sys.platform != "win32" or EXTENSION not in ctx.extensions:
        return lambda: None
    get = ctypes.WinDLL("opengl32").glGetIntegerv
    value, card = ctypes.c_int(0), card_name(ctx)

    def ask(what):
        get(what, ctypes.byref(value))
        return max(0, value.value) * 1024
    own = ask(DEDICATED)

    def read():
        if card is None:
            return ask(AVAILABLE)
        if card not in _counters:
            _counters[card] = Committed(card)
        return room(ask(AVAILABLE), own, _counters[card].read())
    return read


class Memory:
    def __init__(self, ctx, read=None, now=time.monotonic):
        self._ctx, self._read = ctx, read       # (the driver is first asked as frames run: look)
        self._now, self._due = now, None
        self.free = None

    def look(self):
        """Read it again if EVERY seconds have passed: whether it did. On the frame thread, with no
        edit half built."""
        now = self._now()
        if self._due is not None and now < self._due:
            return False
        self._due = now + EVERY
        if self._read is None:
            self._read = _reader(self._ctx)
        self.free = self._read()
        return True


def needed(pictures, spare, grows=1.0):
    """The bytes an edit takes beside the running graph: `pictures`, that graph's, `grows` times
    as many after the edit, less the `spare` ones the pool has ready."""
    return int(max(0, pictures * grows - spare) * SHARE) + MARGIN


def _gb(n):
    return f"{n / (1 << 30):.1f} GB"


def refusal(names, free, need, exact=False):
    """Why an edit can't go in now, or "": `names` are the Outputs shown or received; exact: the
    pictures are 32-bit (Quality High), so Medium would halve what an edit needs."""
    if not names or free is None or free >= need:
        return ""
    return (f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} on air, and the graphics card has {_gb(free)} free "
            f"and this edit needs about {_gb(need)}, so it could freeze the picture. Close "
            "something that uses the graphics card, or switch the Output off first"
            + (". With Quality at Medium (File > Settings), an edit needs half as much" if exact else ""))
