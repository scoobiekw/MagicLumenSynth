"""Video receives: the host's receivers for its source modules (Texture In, NDI In, Camera In).

A receiver is opened by system and source name (plus the options its module picks, such as a
camera's resolution) and asked once a frame for its picture as a moderngl texture: the latest
frame it has, kept and shown again until a newer one comes (a source that stalls holds its last
frame). Every receiver hands over sRGB 8-bit colour with straight alpha; `top_first` says whether
the texture's first row is the picture's top (pictures read from the CPU) or its bottom (GL's way,
a texture shared on the GPU), and `swizzle` maps its channels to RGBA.

  spout    Texture In on Windows: SpoutGL, shared on the GPU (no copy through the CPU)
  syphon   Texture In on macOS: syphon-python, read back through the CPU
  ndi      NDI In: cyndilib, over the NDI runtime installed on the computer (ndi_runtime.py;
           the app doesn't ship one). Full NDI and NDI|HX alike: the
           NDI SDK decodes HX (H.264 and H.265) when it receives. The SDK converts to RGBA
           (picking the YUV matrix), and its frame sync gives the newest frame on demand, so
           receiving never waits on the network
  camera   Camera In: OpenCV (DirectShow on Windows, which also lists virtual cameras such as NDI
           Webcam and OBS; AVFoundation on macOS; V4L2 on Linux), names from
           cv2_enumerate_cameras. A thread reads the camera and keeps only its newest frame:
           nothing queues, for the least latency

Texture In receives over the host's video system, the same as Video Out sends (sends.py): Spout
on Windows and Syphon on macOS, chosen at run time and never stored in a patch.

None of the libraries is needed to import this module or to run the host: each is imported when
a receiver of its system first opens, and where it is missing the module says why and shows
transparent black.

A source name of "any" takes the first source there is (for Spout, the active sender). Otherwise
an exact name wins, then one that contains it, ignoring case: "Camera" finds the NDI source
"STAGE-PC (Camera)".

Receivers belong to the Host, not to a patch, so loading a patch that receives the same source
keeps the same receiver. Two modules receiving the same source share one receiver. A module that
is idle keeps its receiver open (keep), so cutting to it is instant.
"""
import sys
import threading
import time

import numpy as np

from . import ndi_runtime
from .sends import video_system

GL_TEXTURE_2D = 0x0DE1
ANY = "any"
SYSTEMS = {"spout": "Spout", "syphon": "Syphon", "ndi": "NDI", "camera": "Camera"}
LIVE_FOR = 1.0          # s: a receiver is "receiving" while frames came this recently
RETRY_AFTER = 2.0       # s: a receiver that failed to open is tried again after this
LIST_EVERY = 2.0        # s: how long a list of sources is kept before it is asked for again


class Unavailable(RuntimeError):
    """A receive system this computer can't use (wrong platform, or its library isn't installed)."""


def pick(names, wanted):
    """The name in `names` that `wanted` picks: the first for "any", else an exact match, else
    the first that contains it, ignoring case; None if none does."""
    names = list(names)
    if not names:
        return None
    if wanted.strip().lower() in ("", ANY):
        return names[0]
    if wanted in names:
        return wanted
    w = wanted.strip().lower()
    return next((n for n in names if n.lower() == w), None) or next((n for n in names if w in n.lower()), None)


class Receiver:
    """The base: `texture(ctx)` gives the latest frame as a texture, or None before the first."""
    top_first = True
    swizzle = "RGBA"

    def __init__(self):
        self.source = None              # the source it receives from, once found
        self.last_frame = None          # time.monotonic() of the last new frame
        self.frames = 0                 # new frames received
        self._texture = None

    @property
    def size(self):
        return None if self._texture is None else self._texture.size

    def _new_frame(self):
        self.frames += 1
        self.last_frame = time.monotonic()

    def texture(self, ctx):
        raise NotImplementedError

    def poll(self):
        """While its module is idle: find and connect to the source, without taking a frame."""

    def waiting(self):
        """Why there is no picture yet, for the status."""
        return "waiting for a source" if self.source is None else f"waiting for {self.source!r}"

    def release(self):
        if self._texture is not None:
            self._texture.release()
            self._texture = None


class CpuReceiver(Receiver):
    """A receiver whose frames come through the CPU: `latest()` gives a new frame, an (height,
    width, channels) uint8 array top row first, or None when there is none since the last call.
    It is uploaded into a texture kept across frames."""

    def latest(self):
        raise NotImplementedError

    def texture(self, ctx):
        image = self.latest()
        if image is not None:
            h, w, c = image.shape
            t = self._texture
            if t is None or t.size != (w, h) or t.components != c:
                self.release()
                t = self._texture = ctx.texture((w, h), c, dtype="f1")
                t.swizzle = self.swizzle
            t.write(np.ascontiguousarray(image))
            self._new_frame()
        return self._texture


class SpoutReceiver(Receiver):
    """Receives a Spout sender's shared texture on the GPU. Needs the GL context current."""
    top_first = False

    def __init__(self, name):
        try:
            import SpoutGL
        except ImportError as e:
            raise Unavailable(f"Spout needs Windows and SpoutGL ({e})") from e
        super().__init__()
        self.receiver = SpoutGL.SpoutReceiver()
        self.wanted = name
        if name.strip().lower() not in ("", ANY):
            self.receiver.setReceiverName(name)         # else Spout follows the active sender

    def _receive(self):
        glo = self._texture.glo if self._texture is not None else 0
        return self.receiver.receiveTexture(glo, GL_TEXTURE_2D, True, 0)    # True: GL's rows, bottom up

    def texture(self, ctx):
        ok = self._receive()
        if self.receiver.isUpdated():                   # connected, or the sender's size changed
            w, h = self.receiver.getSenderWidth(), self.receiver.getSenderHeight()
            self.release()
            self._texture = ctx.texture((w, h), 4, dtype="f1")
            self.source = self.wanted if self.wanted.strip().lower() not in ("", ANY) else "the active sender"
            ok = self._receive()
        if ok and self._texture is not None:
            self._new_frame()
        return self._texture

    def release(self):
        super().release()

    def close(self):
        self.release()
        self.receiver.releaseReceiver()


class SyphonReceiver(CpuReceiver):
    """Receives a Syphon server's frames, read back through the CPU (BGRA)."""
    swizzle = "BGRA"

    def __init__(self, name):
        try:
            import syphon
            from syphon.server_directory import SyphonServerDirectory
            from syphon.utils.numpy import copy_mtl_texture_to_image
        except ImportError as e:
            raise Unavailable(f"Syphon needs macOS and syphon-python ({e})") from e
        super().__init__()
        self._client_type, self._copy = syphon.SyphonMetalClient, copy_mtl_texture_to_image
        self.directory = SyphonServerDirectory()
        self.wanted, self.client = name, None

    def poll(self):
        if self.client is None:
            servers = {syphon_name(s): s for s in self.directory.servers}
            found = pick(servers, self.wanted)
            if found is not None:
                self.client, self.source = self._client_type(servers[found]), found

    def latest(self):
        self.poll()
        if self.client is None or not self.client.has_new_frame:
            return None
        return self._copy(self.client.new_frame_image)

    def close(self):
        self.release()
        if self.client is not None:
            self.client.stop()


def syphon_name(server):
    """A Syphon server as listed: "App - Name", or the app's name for an unnamed server."""
    return f"{server.app_name} - {server.name}" if server.name else server.app_name


class NdiReceiver(CpuReceiver):
    """Receives an NDI source (full NDI or NDI|HX) through the NDI SDK's frame sync, as RGBA."""

    def __init__(self, name, finder, bandwidth="highest"):
        try:
            ndi_runtime.prepare()
            from cyndilib.receiver import Receiver as NdiRecv
            from cyndilib.video_frame import VideoFrameSync
            from cyndilib.wrapper.ndi_recv import RecvBandwidth, RecvColorFormat
        except (ImportError, OSError) as e:
            raise Unavailable(ndi_runtime.missing(e)) from e
        super().__init__()
        self.finder, self.wanted = finder, name
        self.receiver = NdiRecv(color_format=RecvColorFormat.RGBX_RGBA,
                                bandwidth=getattr(RecvBandwidth, bandwidth), recv_name="Magic LumenSynth")
        self.frame = VideoFrameSync()
        self.receiver.frame_sync.set_video_frame(self.frame)
        self._stamp = None
        self._looked = 0.0

    def poll(self):
        if self.source is None:
            now = time.monotonic()
            if now - self._looked > 0.5:            # the finder's list is only as new as its last update
                self.finder.update_sources()
                self._looked = now
            found = pick(self.finder.get_source_names(), self.wanted)
            if found is not None:
                self.receiver.set_source(self.finder.get_source(found))     # the SDK reconnects by itself
                self.source = found

    def latest(self):
        self.poll()
        if self.source is None:
            return None
        self.receiver.frame_sync.capture_video()
        w, h = self.frame.xres, self.frame.yres
        stamp = self.frame.get_timestamp_posix()
        if not w or stamp == self._stamp:
            return None
        self._stamp = stamp
        rows = self.frame.get_array().reshape(h, -1)
        return rows[:, :w * 4].reshape(h, w, 4)

    def close(self):
        self.release()
        self.receiver.disconnect()


def camera_api(platform=None):
    """The OpenCV capture API Camera In uses on `platform`."""
    import cv2
    platform = platform or sys.platform
    return cv2.CAP_DSHOW if platform == "win32" else cv2.CAP_AVFOUNDATION if platform == "darwin" else cv2.CAP_V4L2


def camera_names():
    """The cameras there are, by name, in OpenCV's order."""
    try:
        import cv2  # noqa: F401
        from cv2_enumerate_cameras import enumerate_cameras
    except ImportError as e:
        raise Unavailable(f"Camera In needs opencv-python and cv2-enumerate-cameras ({e})") from e
    return [c.name for c in enumerate_cameras(camera_api())]


RESOLUTIONS = {"auto": None, "720p": (1280, 720), "1080p": (1920, 1080), "2160p": (3840, 2160)}


def fourcc_of(cap):
    """The four characters of the format `cap` is set to ("YUY2", "UYVY", "MJPG"...)."""
    import cv2
    return (int(cap.get(cv2.CAP_PROP_FOURCC)) & 0xFFFFFFFF).to_bytes(4, "little").decode("latin-1")


def choose_format(cap, size, fps="auto", platform=None):
    """Set `cap` to `size` (a RESOLUTIONS key) and `fps` ("auto" or a number) in a format the
    camera sends itself.

    HD sizes ask for MJPG (HD over USB 2). Otherwise, on Windows, UYVY: some cameras only send
    that (NDI Webcam, many capture cards), and asked for the YUY2 OpenCV picks they hand every
    app a black placeholder, about once a second, for as long as it reads them. A camera without
    UYVY keeps the format it had.

    The size and frame rate go first and the format last: DirectShow renegotiates on each, and
    some cameras (USB HDMI capture dongles) drop back to their default YUY2 when the size or
    frame rate is set after the format, uncompressed: 1080p at about 10 fps, UHD at 2.5."""
    import cv2
    if RESOLUTIONS[size]:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, RESOLUTIONS[size][0])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, RESOLUTIONS[size][1])
    if fps != "auto":
        cap.set(cv2.CAP_PROP_FPS, int(fps))
    if RESOLUTIONS[size]:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    if (platform or sys.platform) == "win32" and fourcc_of(cap) not in ("MJPG", "UYVY"):
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"UYVY"))


class CameraReceiver(CpuReceiver):
    """Reads a camera on a thread of its own, keeping only the newest frame (BGR, opaque)."""
    swizzle = "BGR1"

    def __init__(self, name, size="auto", fps="auto"):
        names = camera_names()
        found = pick(names, name)
        if found is None:
            raise LookupError(f"no camera called {name!r}" if names and name.lower() != ANY else "no camera found")
        import cv2
        super().__init__()
        self.cap = cv2.VideoCapture(names.index(found), camera_api())
        if not self.cap.isOpened():
            raise RuntimeError(f"couldn't open camera {found!r} (in use by another app?)")
        choose_format(self.cap, size, fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.source = found
        self._lock, self._frame, self._running = threading.Lock(), None, True
        self._thread = threading.Thread(target=self._read, name=f"camera {found}", daemon=True)
        self._thread.start()

    def _read(self):
        while self._running:
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            with self._lock:
                self._frame = frame

    def latest(self):
        with self._lock:
            frame, self._frame = self._frame, None
        return frame

    def close(self):
        self._running = False
        self._thread.join(timeout=2)
        self.cap.release()
        self.release()


def open_receiver(system, name, options, receives):
    """A receiver of `system` for the source `name` with `options` ({option: value}). Raises
    Unavailable, or another error for a source that can't be opened now (tried again later)."""
    if system == "spout":
        if sys.platform != "win32":
            raise Unavailable("Spout is Windows only")
        return SpoutReceiver(name)
    if system == "syphon":
        if sys.platform != "darwin":
            raise Unavailable("Syphon is macOS only")
        return SyphonReceiver(name)
    if system == "ndi":
        return NdiReceiver(name, receives.ndi_finder(), **options)
    if system == "camera":
        return CameraReceiver(name, **options)
    raise Unavailable(f"unknown receive system {system!r}")


def list_sources(system, receives):
    """The names of the sources `system` can receive from now. Raises Unavailable."""
    if system == "spout":
        try:
            import SpoutGL
        except ImportError as e:
            raise Unavailable(f"Spout needs Windows and SpoutGL ({e})") from e
        return list(SpoutGL.SpoutReceiver().getSenderList())
    if system == "syphon":
        try:
            from syphon.server_directory import SyphonServerDirectory
        except ImportError as e:
            raise Unavailable(f"Syphon needs macOS and syphon-python ({e})") from e
        return [syphon_name(s) for s in SyphonServerDirectory().servers]
    if system == "ndi":
        finder = receives.ndi_finder()
        finder.update_sources()
        return list(finder.get_source_names())
    if system == "camera":
        return camera_names()
    raise Unavailable(f"unknown receive system {system!r}")


class Receives:
    """The host's receivers, by (system, name, options), opened with `open_receiver` when a
    source module first asks for one. `texture_system` is what Texture In receives over, for
    `platform` (video_system: Spout on Windows, Syphon on macOS). end_frame() releases the
    receivers no module used or kept that frame."""

    def __init__(self, open_receiver=open_receiver, list_sources=list_sources, platform=None):
        self.open_receiver, self.list_sources = open_receiver, list_sources
        self.texture_system = video_system(platform)
        self.receivers = {}         # (system, name, options) -> receiver
        self.unavailable = {}       # system -> why (asked once)
        self.failed = {}            # key -> (time.monotonic() it failed, why): tried again later
        self.status = {}            # source module's instance id -> {system, source, receiving, size, error}
        self._used = set()
        self._lists = {}            # system -> (time.monotonic(), names)
        self._finder = None
        self._lock = threading.Lock()       # sources() is asked from the page's thread

    def ndi_finder(self):
        """The NDI finder, opened on first use and shared by NDI In's receivers and lists."""
        if self._finder is None:
            try:
                ndi_runtime.prepare()
                from cyndilib.finder import Finder
            except (ImportError, OSError) as e:
                raise Unavailable(ndi_runtime.missing(e)) from e
            self._finder = Finder()
            self._finder.open()
        return self._finder

    def _receiver(self, system, name, options, owner):
        key = (system, name, tuple(sorted(options.items())))
        self._used.add(key)
        status = self.status[owner] = {"system": system, "source": None, "receiving": False,
                                       "size": None, "error": None}
        if key not in self.receivers:
            if system in self.unavailable:
                status["error"] = self.unavailable[system]
                return None
            when, why = self.failed.get(key, (None, None))
            if when is not None and time.monotonic() - when < RETRY_AFTER:
                status["error"] = why
                return None
            try:
                self.receivers[key] = self.open_receiver(system, name, dict(options), self)
                self.failed.pop(key, None)
            except Unavailable as e:
                self.unavailable[system] = status["error"] = str(e)
                return None
            except Exception as e:      # a source that won't open mustn't stop the show
                why = e.args[0] if isinstance(e, LookupError) else f"couldn't open {SYSTEMS.get(system, system)} {name!r}: {e}"
                self.failed[key] = (time.monotonic(), why)
                status["error"] = self.failed[key][1]
                return None
        return self.receivers[key]

    def receive(self, ctx, system, name, owner, options=None):
        """The latest picture `owner` receives from `name` over `system`, as a texture (sRGB,
        straight alpha; see Receiver), or None while there is none."""
        receiver = self._receiver(system, name, options or {}, owner)
        if receiver is None:
            return None
        status = self.status[owner]
        try:
            texture = receiver.texture(ctx)
        except Exception as e:
            status["error"] = f"{SYSTEMS.get(system, system)} receive failed: {e}"
            return None
        status["source"] = receiver.source
        status["size"] = list(receiver.size) if receiver.size else None
        status["receiving"] = receiver.last_frame is not None and time.monotonic() - receiver.last_frame < LIVE_FOR
        if texture is None:
            status["error"] = receiver.waiting()
        return texture

    def top_first(self, system, name, options=None):
        """Whether the receiver's texture has the picture's top row first (see Receiver)."""
        receiver = self.receivers.get((system, name, tuple(sorted((options or {}).items()))))
        return True if receiver is None else receiver.top_first

    def keep(self, system, name, owner, options=None):
        """Keep `owner`'s receiver open and connected without taking a frame: the module is idle,
        and cutting to it is instant."""
        receiver = self._receiver(system, name, options or {}, owner)
        if receiver is None:
            return
        status = self.status[owner]
        try:
            receiver.poll()
        except Exception as e:
            status["error"] = f"{SYSTEMS.get(system, system)} receive failed: {e}"
            return
        status["source"] = receiver.source
        status["size"] = list(receiver.size) if receiver.size else None
        if receiver.source is None:
            status["error"] = receiver.waiting()

    def sources(self, system):
        """The names of the sources `system` can receive from (asked again every LIST_EVERY
        seconds at most), or [] where it can't."""
        with self._lock:
            when, names = self._lists.get(system, (None, []))
            if when is None or time.monotonic() - when > LIST_EVERY:
                try:
                    names = list(self.list_sources(system, self))
                except Exception:
                    names = []
                self._lists[system] = (time.monotonic(), names)
            return names

    def end_frame(self, owners):
        """Release the receivers nothing used or kept since the last end_frame; forget the
        status of modules not in `owners` (the running patch's)."""
        for key in [k for k in self.receivers if k not in self._used]:
            self._close(key)
        self._used = set()
        self.status = {k: v for k, v in self.status.items() if k in owners}

    def _close(self, key):
        receiver = self.receivers.pop(key)
        try:
            (getattr(receiver, "close", None) or receiver.release)()
        except Exception:
            pass

    def release(self):
        for key in list(self.receivers):
            self._close(key)
        self._used, self.status = set(), {}
        if self._finder is not None:
            self._finder.close()
            self._finder = None
