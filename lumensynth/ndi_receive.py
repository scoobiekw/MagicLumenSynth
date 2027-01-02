"""NDI In's receive: the NDI runtime's receiver, its frame sync and its PTZ, called through ctypes.

cyndilib has a receiver too, but destroys it holding the interpreter, whenever the garbage collector
comes to it: that takes about 0.45 s, and every thread of the app stood still meanwhile, the
frame thread too, some time after an NDI In went or changed its source. A call through ctypes lets go of
the interpreter, so destroying and connecting one on a thread of its own holds up nothing.

The library is the one cyndilib loaded (ndi_runtime.library). Calls and structures: the NDI SDK's
Processing.NDI.Recv.h, Recv.ex.h, FrameSync.h and structs.h.
"""
import ctypes
import threading

import numpy as np

from . import ndi_runtime

RGBA = 2                # NDIlib_recv_color_format_RGBX_RGBA
PROGRESSIVE = 1         # NDIlib_frame_format_type_progressive
BANDWIDTHS = {"lowest": 0, "highest": 100}


class _Create(ctypes.Structure):            # NDIlib_recv_create_v3_t
    _fields_ = [("source", ndi_runtime.Source), ("color_format", ctypes.c_int), ("bandwidth", ctypes.c_int),
                ("allow_video_fields", ctypes.c_bool), ("name", ctypes.c_char_p)]


class _Video(ctypes.Structure):             # NDIlib_video_frame_v2_t
    _fields_ = [("xres", ctypes.c_int), ("yres", ctypes.c_int), ("fourcc", ctypes.c_int),
                ("frame_rate_n", ctypes.c_int), ("frame_rate_d", ctypes.c_int), ("aspect", ctypes.c_float),
                ("frame_format", ctypes.c_int), ("timecode", ctypes.c_int64), ("data", ctypes.c_void_p),
                ("stride", ctypes.c_int), ("metadata", ctypes.c_char_p), ("timestamp", ctypes.c_int64)]


_HANDLE, _FLOAT, _INT = ctypes.c_void_p, ctypes.c_float, ctypes.c_int
CALLS = {"recv_create_v3": (_HANDLE, ctypes.POINTER(_Create)),
         "recv_destroy": (None, _HANDLE),
         "recv_connect": (None, _HANDLE, ctypes.POINTER(ndi_runtime.Source)),
         "recv_ptz_is_supported": (ctypes.c_bool, _HANDLE),
         "framesync_create": (_HANDLE, _HANDLE),
         "framesync_destroy": (None, _HANDLE),
         "framesync_capture_video": (None, _HANDLE, ctypes.POINTER(_Video), _INT),
         "framesync_free_video": (None, _HANDLE, ctypes.POINTER(_Video))}

# PTZ's methods, as ndi_ptz.py calls them: NDI's call, and each argument's type and range
_UNIT, _SPEED, _PRESET = (_FLOAT, 0, 1), (_FLOAT, -1, 1), (_INT, 0, 99)
PTZ_CALLS = {"pan_and_tilt": ("pan_tilt_speed", _SPEED, _SPEED),
             "set_pan_and_tilt_values": ("pan_tilt", _SPEED, _SPEED),
             "zoom": ("zoom_speed", _SPEED),
             "set_zoom_level": ("zoom", _UNIT),
             "focus": ("focus_speed", _SPEED),
             "set_focus": ("focus", _UNIT),
             "autofocus": ("auto_focus",),
             "exposure_auto": ("exposure_auto",),
             "set_exposure_fine": ("exposure_manual_v2", _UNIT, _UNIT, _UNIT),      # iris, gain, shutter speed
             "white_balance_auto": ("white_balance_auto",),
             "white_balance_indoor": ("white_balance_indoor",),
             "white_balance_outdoor": ("white_balance_outdoor",),
             "white_balance_oneshot": ("white_balance_oneshot",),
             "set_white_balance": ("white_balance_manual", _UNIT, _UNIT),           # red, blue
             "recall_preset": ("recall_preset", _PRESET, _UNIT),                    # the preset, its speed
             "store_preset": ("store_preset", _PRESET)}


def library():
    """The NDI runtime with the calls used here declared. Raises OSError or AttributeError."""
    lib = ndi_runtime.library()
    calls = {**CALLS, **{f"recv_ptz_{name}": (ctypes.c_bool, _HANDLE, *(kind for kind, _, _ in args))
                         for name, *args in PTZ_CALLS.values()}}
    for name, (result, *args) in calls.items():
        call = getattr(lib, "NDIlib_" + name)
        call.restype, call.argtypes = result, args
    return lib


class Receiver:
    """One NDI receiver and its frame sync. capture() and takes_ptz() are the frame thread's; connect()
    and destroy() may run on another, destroy() once the frame thread is done with it."""

    def __init__(self, bandwidth="highest", name="Magic LumenSynth"):
        self._lib = library()
        create = _Create(ndi_runtime.Source(None, None), RGBA, BANDWIDTHS[bandwidth], True, name.encode("utf-8"))
        self._handle = self._lib.NDIlib_recv_create_v3(ctypes.byref(create))
        if not self._handle:
            raise OSError("NDI made no receiver")
        self._sync = self._lib.NDIlib_framesync_create(self._handle)
        if not self._sync:
            self._lib.NDIlib_recv_destroy(self._handle)
            raise OSError("NDI made no frame sync")
        self._frame = _Video()
        self._sending = threading.Lock()        # held over a PTZ call, so destroy() waits for it
        self.ptz = Ptz(self)

    def connect(self, name, address=None):
        """Receive the source called `name`; NDI goes on looking for one that goes away. `address`: where
        it is, as the finder says; without it NDI looks for it first."""
        source = ndi_runtime.Source(name.encode("utf-8"), address.encode("utf-8") if address else None)
        self._lib.NDIlib_recv_connect(self._handle, ctypes.byref(source))

    def capture(self):
        """(picture, its timestamp) due now, the same again while there is no newer, or None before the
        first. The picture, (height, width, 4) RGBA, is NDI's own memory, good until the next capture()."""
        self._free()
        frame = self._frame
        self._lib.NDIlib_framesync_capture_video(self._sync, ctypes.byref(frame), PROGRESSIVE)
        w, h = frame.xres, frame.yres
        if not frame.data or not w or not h:
            return None
        stride = frame.stride or 4 * w
        rows = np.frombuffer((ctypes.c_uint8 * (stride * h)).from_address(frame.data), np.uint8).reshape(h, stride)
        return rows[:, :4 * w].reshape(h, w, 4), frame.timestamp

    def _free(self):
        if self._frame.data:
            self._lib.NDIlib_framesync_free_video(self._sync, ctypes.byref(self._frame))
            self._frame.data = None

    def takes_ptz(self):
        """Whether its source takes PTZ commands."""
        return self._lib.NDIlib_recv_ptz_is_supported(self._handle)

    def send_ptz(self, call, *args):
        """Send a PTZ command; False where the source doesn't take it, or the receiver is gone."""
        with self._sending:
            return bool(self._handle) and getattr(self._lib, "NDIlib_recv_ptz_" + call)(self._handle, *args)

    def destroy(self):
        """Let go of it all, which waits for NDI: 10 to 120 ms, measured."""
        with self._sending:
            handle, self._handle = self._handle, None
        if handle:
            self._free()
            self._lib.NDIlib_framesync_destroy(self._sync)
            self._lib.NDIlib_recv_destroy(handle)


class Ptz:
    """The PTZ of a Receiver's source: a method for each of PTZ_CALLS, callable from any thread. Each is
    False where the source doesn't take it, and raises ValueError for an argument out of its range."""

    def __init__(self, receiver):
        self._receiver = receiver


def _ptz_method(name, call, limits):
    def method(self, *args):
        for value, (_, low, high) in zip(args, limits, strict=True):
            if not low <= value <= high:
                raise ValueError(f"{value} isn't from {low} to {high}")
        return self._receiver.send_ptz(call, *args)
    method.__name__ = name
    return method


for _name, (_call, *_limits) in PTZ_CALLS.items():
    setattr(Ptz, _name, _ptz_method(_name, _call, _limits))
