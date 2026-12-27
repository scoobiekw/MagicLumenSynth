"""Windows' performance counters (pdh.dll), read by path. On another system, or where Windows has no
such counter, a read is None."""
import ctypes

_LARGE = 0x400          # PDH_FMT_LARGE: a counter's value as a 64-bit integer


class _Item(ctypes.Structure):          # PDH_FMT_COUNTERVALUE_ITEM_W holding a 64-bit integer
    _fields_ = [("name", ctypes.c_wchar_p), ("status", ctypes.c_uint32), ("value", ctypes.c_longlong)]


class Counter:
    """The counter at `path`, English, whose instances may be a wildcard. Opening it takes a fifth of
    a second, so do it on a thread nothing waits for; a read takes a tenth of a millisecond."""

    def __init__(self, path):
        self._query, self._counter = ctypes.c_void_p(), ctypes.c_void_p()
        self._pdh = None
        try:
            pdh = ctypes.WinDLL("pdh")
            if (pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)) == 0
                    and pdh.PdhAddEnglishCounterW(self._query, path, None, ctypes.byref(self._counter)) == 0):
                self._pdh = pdh
        except (OSError, AttributeError):       # (no WinDLL: not Windows)
            pass

    def read(self):
        """[(instance, value)] now, or None."""
        if self._pdh is None or self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
        get = self._pdh.PdhGetFormattedCounterArrayW
        get(self._counter, _LARGE, ctypes.byref(size), ctypes.byref(count), None)
        items = ctypes.create_string_buffer(max(1, size.value))
        if get(self._counter, _LARGE, ctypes.byref(size), ctypes.byref(count), items) != 0:
            return None
        return [(i.name or "", i.value) for i in ctypes.cast(items, ctypes.POINTER(_Item))[:count.value]]

    def close(self):
        if self._pdh is not None:
            self._pdh.PdhCloseQuery(self._query)
            self._pdh = None
