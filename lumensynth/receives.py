"""Video receives: the host's receivers for its source modules (Texture In, NDI In, OMT In,
Camera In).

A receiver is opened by system and source name (plus the options its module picks, such as a
camera's resolution) and asked once a frame for its picture as a moderngl texture: the latest
frame it has, kept and shown again until a newer one comes (a source that stalls holds its last
frame). Every receiver hands over sRGB 8-bit colour with straight alpha; `top_first` says whether
the texture's first row is the picture's top (pictures read from the CPU) or its bottom (GL's way,
a texture shared on the GPU), and `swizzle` maps its channels to RGBA.

  spout    Texture In on Windows: SpoutGL, shared on the GPU (no copy through the CPU)
  syphon   Texture In on macOS: syphon-python, read back through the CPU
  ndi      NDI In: the NDI runtime installed on the computer (ndi_runtime.py; the app doesn't
           ship one), called through ctypes (ndi_receive.py). Full NDI and NDI|HX alike: the
           NDI SDK decodes HX (H.264 and H.265) when it receives. The SDK converts to RGBA
           (picking the YUV matrix), and its frame sync gives the newest frame on demand, so
           receiving never waits on the network
  omt      OMT In: libomt (omt_runtime.py; the builds carry it, #610), decoding to BGRA on a
           thread of its own (OmtReceiver), so receiving never waits on the network
  camera   Camera In: OpenCV (DirectShow on Windows, which also lists virtual cameras such as NDI
           Webcam and OBS; AVFoundation on macOS; V4L2 on Linux), names from
           cv2_enumerate_cameras. A thread reads the camera and keeps only its newest frame:
           nothing queues, for the least latency. On Windows, a camera asked for an HD size
           (MJPG_SIZES) is read with PyAV instead, where PyAV is installed and the camera sends
           MJPG at that size (docs/camera-capture.md): a thread reads its MJPG packets, a pool of
           decoders (DECODERS) decodes them to YUV, and the newest frame is converted to RGB on
           the GPU (YuvUpload). Otherwise, OpenCV, which says why in the status. Its `format`
           (FORMATS) can ask for MJPG at any size, or for uncompressed YUY2/UYVY, which a
           camera-mapping scan wants (#344, #309: MJPG smears Gray code's finest stripes); then
           OpenCV reads it, and the status says what the camera gave. A camera unplugged
           while it runs (Receiver.lost) is let go, its module shows nothing and says why,
           and it is opened again every RETRY_AFTER until it is back (#716)

Texture In receives over the host's video system, the same as Video Out sends (sends.py): Spout
on Windows and Syphon on macOS, chosen at run time and never stored in a patch.

None of the libraries is needed to import this module or to run the host: each is imported when
a receiver of its system first opens, and where it is missing the module says why and shows
transparent black.

A source name of "any" takes the first source there is (for Spout, the active sender). Otherwise
an exact name wins, then one that contains it, ignoring case: "Camera" finds the NDI source
"STAGE-PC (Camera)". Camera In picks a real camera before a virtual one (virtual_camera), for
"any" and for a name that several contain; a virtual camera named exactly is still picked.

No frame waits for a source: it opens, and closes where that is slow, on a thread of its own, and is
tried again there (Opening, Receives.grace); a camera's and OMT's pictures are copied for the card on
theirs (ThreadReceiver, source_upload.py).

Receivers belong to the Host, not to a patch, so loading a patch that receives the same source
keeps the same receiver. Two modules receiving the same source share one receiver. A module that
is idle keeps its receiver open (keep), so cutting to it is instant.
"""
import ctypes
import logging
import sys
import threading
import time
from collections import deque

import numpy as np

from . import ndi_receive
from . import ndi_runtime
from . import omt_runtime
from . import thread_start
from .pixel_upload import PixelUpload
from .sends import video_system
from .source_upload import HandOver

log = logging.getLogger(__name__)

GL_TEXTURE_2D = 0x0DE1
ANY = "any"
SYSTEMS = {"spout": "Spout", "syphon": "Syphon", "ndi": "NDI", "omt": "OMT", "camera": "Camera"}
LIVE_FOR = 1.0          # s: a receiver is "receiving" while frames came this recently
RATE_OVER = 1.0         # s: a receiver's rate counts the new frames in this long
HUNG_AFTER = 30.0       # s: a source still opening after this isn't answering, and its status says so: longer than a
                        # camera waits for one that closes and for its turn (CLOSE_WAIT, WAIT and OPEN_WAIT), not its own fault
RETRY_AFTER = 2.0       # s: a receiver that failed to open is tried again after this
LIST_EVERY = 2.0        # s: how long a list of sources is kept before it is asked for again
OPEN_GRACE = 0.05       # s: a frame made on its own (--out, a test's) waits this long at most for a source's
                        # first open, so one that opens at once shows on it (Receives.grace). A show's never wait
RETRY_SHOWN = 0.5       # s: a retry still opening after this says so; until then the status keeps why the last failed


class Unavailable(RuntimeError):
    """A receive system this computer can't use (wrong platform, or its library isn't installed)."""


def pick(names, wanted, virtual=None):
    """The name in `names` that `wanted` picks: the first for "any", else an exact match, else
    the first that contains it, ignoring case; None if none does. Given `virtual` (a name ->
    bool), "any" and a name that contains `wanted` pick the first that isn't virtual where there
    is one: an exact name picks itself, virtual or not."""
    names = list(names)
    if not names:
        return None
    w = wanted.strip().lower()
    if w not in ("", ANY):
        if wanted in names:
            return wanted
        exact = next((n for n in names if n.lower() == w), None)
        if exact is not None:
            return exact
        names = [n for n in names if w in n.lower()]
    if virtual is not None:
        names = sorted(names, key=lambda n: bool(virtual(n)))      # stable: real ones first, in order
    return names[0] if names else None


VIRTUAL_CAMERAS = ("virtual", "ndi webcam", "snap camera", "xsplit", "manycam", "nvidia broadcast")


def virtual_camera(name):
    """Whether a camera is a virtual one (by name: VIRTUAL_CAMERAS), not a device: NDI Webcam
    Video, OBS Virtual Camera and the like. "any" picks a real camera before them."""
    n = name.lower()
    return any(v in n for v in VIRTUAL_CAMERAS)


class Receiver:
    """The base: `texture(ctx)` gives the latest frame as a texture, or None before the first.
    `rate` is the new frames it gave in the last RATE_OVER seconds, a second; `dropped` the frames
    the source sent that never showed (None where the receiver can't tell); `via` how it
    receives, where there is more than one way. `lost` says why its source went away for good
    (a camera unplugged, #716), else None: Receives then closes it and opens it again later.
    `closes_slowly`: its close() waits on a device (a camera's reader), so Receives closes it on a
    thread of its own, after letting go of its textures on the frame thread (#701)."""
    top_first = True
    swizzle = "RGBA"
    via = None
    lost = None
    closes_slowly = False

    def __init__(self):
        self.source = None              # the source it receives from, once found
        self.last_frame = None          # time.monotonic() of the last new frame
        self.frames = 0                 # new frames received
        self._texture = None
        self._times = deque(maxlen=256)

    @property
    def size(self):
        return None if self._texture is None else self._texture.size

    @property
    def rate(self):
        now = time.monotonic()
        return sum(1 for t in self._times if now - t <= RATE_OVER) / RATE_OVER

    @property
    def dropped(self):
        return None

    def _new_frame(self):
        self.frames += 1
        self.last_frame = time.monotonic()
        self._times.append(self.last_frame)

    def texture(self, ctx):
        raise NotImplementedError

    def poll(self):
        """While its module is idle: find and connect to the source, without taking a frame."""

    def waiting(self):
        """Why there is no picture yet, for the status."""
        return "waiting for a source" if self.source is None else f"waiting for {self.source!r}"

    def release(self):
        """Let go of its textures, on the frame thread. False where a thread of its own still holds
        something of the GL context's: Receives calls this again later."""
        if self._texture is not None:
            self._texture.release()
            self._texture = None


class CpuReceiver(Receiver):
    """A receiver whose frames come through the CPU: `latest()` gives a new frame, an (height,
    width, channels) uint8 array top row first, or None when there is none since the last call.
    It is uploaded into a texture kept across frames. Each of its `taps` (scanner.FrameTap: a
    camera-mapping scan's, #342) is handed every new frame as it goes up. It goes up through
    pixel buffers (pixel_upload.PixelUpload), so the frame thread doesn't wait on the upload.
    `lent`: its frames are a library's own memory, good until the next latest(), so a tap, which
    keeps them, gets copies."""
    taps = ()
    lent = False
    _upload = None          # its PixelUpload, from the first frame

    def latest(self):
        raise NotImplementedError

    def feed_taps(self):
        """While its module is idle: hand its taps the new frame, if there is one (a scan reads
        a camera that nothing shows)."""
        image = self.latest()
        if image is not None:
            self._tap(image)

    def _tap(self, image):
        for tap in self.taps:
            tap.put(image.copy() if self.lent else image, self.swizzle)

    def texture(self, ctx):
        if self._take(ctx):
            self._new_frame()
        return self._texture

    def _take(self, ctx):
        """Upload the new frame, if there is one; whether there was."""
        image = self.latest()
        if image is None:
            return False
        self._tap(image)
        if self._upload is None:
            self._upload = PixelUpload(self._configure)
        self._texture = self._upload.write(ctx, image)
        return True

    def _configure(self, texture):
        texture.swizzle = self.swizzle

    def release(self):
        if self._upload is not None:
            self._upload.release()          # the texture with it
            self._upload = None
        self._texture = None


class ThreadReceiver(CpuReceiver):
    """A CpuReceiver whose frames come on a thread of its own, which also copies each into a buffer
    for the card (`handed`: source_upload.HandOver), so the frame thread copies none. close()
    leaves its textures to release(), as it may run on any thread."""

    def __init__(self):
        super().__init__()
        self.handed = HandOver()

    def latest(self):
        arrays = self.handed.newest()
        return None if arrays is None else arrays[0]

    def _take(self, ctx):
        def upload(picture, buffers):
            image, t = picture.arrays[0], self._texture
            h, w, c = image.shape
            self._tap(image)
            if t is None or t.size != (w, h) or t.components != c:
                if t is not None:
                    t.release()
                t = self._texture = ctx.texture((w, h), c, dtype="f1")
                self._configure(t)
            t.write(buffers[0])
        return self.handed.take(ctx, upload)

    def release(self):
        Receiver.release(self)
        return self.handed.release()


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
        updated = self.receiver.isUpdated()
        if updated:                                     # connected, or the sender's size changed
            w, h = self.receiver.getSenderWidth(), self.receiver.getSenderHeight()
            self.release()
            self._texture = ctx.texture((w, h), 4, dtype="f1")
            self.source = self.wanted if self.wanted.strip().lower() not in ("", ANY) else "the active sender"
            ok = self._receive()
        if ok and self._texture is not None and (updated or self._frame_new()):
            self._new_frame()
        return self._texture

    def _frame_new(self):
        """Whether the sender sent a new frame since the last receive: its frame count says, where
        it keeps one (Spout's default); else every receive counts as new."""
        return not self.receiver.isFrameCountEnabled() or self.receiver.isFrameNew()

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
    """Receives an NDI source (full NDI or NDI|HX) through the NDI SDK's frame sync, as RGBA. Its
    frames are the SDK's own memory, so they are copied once, into the buffer the card reads.

    The frame sync is asked on the frame thread, as its picture is due: it smooths a source's uneven
    frames by when it is asked, and a thread asking it sooner shows older pictures and skips some.
    Asking takes microseconds: the SDK receives and decodes on threads of its own.

    A thread of its own finds the source, connects, which takes some ms, and when it is closed destroys
    the SDK's receiver, which can take 0.1 s; so close() waits for none of it (settle())."""
    lent = True
    LOOK_EVERY = 0.1        # s: how often the thread looks for its source while it hasn't found it
    SETTLE = 1.0            # s: how long the app, closing, waits for its closed receivers in all
    _going = set()          # the threads of receivers closed, until they end

    def __init__(self, name, finder, bandwidth="highest"):
        try:
            ndi_runtime.load()
        except (ImportError, OSError) as e:
            raise Unavailable(ndi_runtime.missing(e)) from e
        super().__init__()
        self.finder, self.wanted = finder, name
        self.receiver = ndi_receive.Receiver(bandwidth)
        self._stamp = None
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"NDI In {name}", daemon=True)
        self._thread.start()

    def _run(self):
        while self.source is None and not self._stopped.is_set():
            there = self.finder.sources()
            found = pick(list(there), self.wanted)
            if found is None:
                self._stopped.wait(self.LOOK_EVERY)
            else:
                self.receiver.connect(found, there[found])      # the SDK reconnects by itself
                self.source = found
        self._stopped.wait()
        self.receiver.destroy()
        self._going.discard(threading.current_thread())

    def ptz_target(self):
        """The receiver's PTZ (ndi_receive.Ptz) while its source takes PTZ commands, else None (NDI
        In's PTZ: ndi_ptz.py)."""
        return self.receiver.ptz if self.source is not None and self.receiver.takes_ptz() else None

    def latest(self):
        taken = self.receiver.capture() if self.source is not None else None
        if taken is None or taken[1] == self._stamp:
            return None
        image, self._stamp = taken
        return image

    def close(self):
        self.release()
        self._going.add(self._thread)
        self._stopped.set()

    @classmethod
    def settle(cls):
        """Wait until every receiver closed is destroyed, SETTLE at most in all: the app is closing."""
        deadline = time.monotonic() + cls.SETTLE
        for thread in list(cls._going):
            thread.join(max(0.0, deadline - time.monotonic()))


class OmtReceiver(ThreadReceiver):
    """Receives an OMT source through libomt (omt_runtime.py) as BGRA, which libomt decodes it to
    (VMX, its codec, carries the alpha; BGRX from a source without one, whose alpha is made opaque
    here). A thread of its own finds the source (pick, over omt_runtime.sources), connects and
    waits for frames, copying each out of libomt (whose frame lasts only until its next receive)
    and handing over only the newest, so the frame thread never waits on the network or the decode.
    bandwidth lowest asks for OMT's preview: an eighth of the size. libomt reconnects by itself
    when the source goes and comes back. A call into libomt that fails is shown in the status
    (waiting) and tried again, never ending the thread. close() only tells the thread to stop:
    it destroys libomt's receiver itself, so the frame thread never waits for a receive."""
    swizzle = "BGRA"
    LOOK_EVERY = 0.5        # s: how often the thread looks for its source while it hasn't found it
    WAIT_MS = 100           # how long one omt_receive waits for a frame (and how soon close() is heard)

    def __init__(self, name, bandwidth="highest"):
        try:
            self._lib = omt_runtime.ensure("OMT In")      # Pending while it downloads
        except OSError as e:
            raise Unavailable(omt_runtime.missing(e)) from e
        super().__init__()
        self.wanted = name
        self._flags = omt_runtime.RECEIVE_PREVIEW if bandwidth == "lowest" else omt_runtime.RECEIVE_NONE
        self.error = None           # why the thread's last call into libomt failed, until one works
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"OMT In {name}", daemon=True)
        self._thread.start()

    @property
    def dropped(self):
        return self.handed.dropped

    def _run(self):
        lib, receiver = self._lib, None
        try:
            while not self._stopped.is_set():
                try:
                    if receiver is None:
                        found = pick(omt_runtime.sources(lib), self.wanted)
                        receiver = found and lib.omt_receive_create(found.encode("utf-8"), omt_runtime.FRAME_VIDEO,
                                                                    omt_runtime.FORMAT_BGRA, self._flags)
                        if not receiver:
                            receiver = None
                            self._stopped.wait(self.LOOK_EVERY)
                            continue
                        self.source = found
                    frame = lib.omt_receive(receiver, omt_runtime.FRAME_VIDEO, self.WAIT_MS)
                    image = omt_image(frame.contents) if frame else None
                    if image is not None:
                        self.error = None
                        self.handed.give([image])
                except Exception as e:      # libomt's trouble mustn't end the thread: shown, tried again
                    self.error = f"OMT receive failed: {e}"
                    self._stopped.wait(self.LOOK_EVERY)
        finally:
            if receiver is not None:
                lib.omt_receive_destroy(receiver)

    def waiting(self):
        return self.error or super().waiting()

    def close(self):
        self._stopped.set()                 # the thread destroys libomt's receiver: not waited for


def omt_image(frame):
    """An OMT video frame (omt_runtime.MediaFrame, as omt_receive gives it) as an (h, w, 4) BGRA
    uint8 array of its own, top row first, with straight alpha (LumenSynth's sources are): opaque
    where it has none, and unpremultiplied where the source sends it premultiplied
    (OMTVideoFlags_PreMultiplied). None for a frame that isn't BGRA or BGRX (OmtReceiver asks for
    nothing else), or whose data is shorter than its rows."""
    w, h, stride = frame.Width, frame.Height, frame.Stride
    if frame.Codec != omt_runtime.CODEC_BGRA or not frame.Data or w <= 0 or h <= 0 or stride < w * 4 \
            or frame.DataLength < stride * h:
        return None
    rows = np.frombuffer((ctypes.c_ubyte * (stride * h)).from_address(frame.Data), np.uint8).reshape(h, stride)
    image = rows[:, :w * 4].reshape(h, w, 4).copy()
    if not frame.Flags & omt_runtime.FLAG_ALPHA:
        image[..., 3] = 255
    elif frame.Flags & omt_runtime.FLAG_PREMULTIPLIED:
        a = image[..., 3:].astype(np.uint16)
        c = image[..., :3].astype(np.uint16) * 255 + a // 2     # at most 65152: fits
        image[..., :3] = np.where(a > 0, np.minimum(c // np.maximum(a, 1), 255), 0)
    return image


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


FORMATS = ("auto", "mjpg", "uncompressed")      # Camera In's format choice
UNCOMPRESSED = ("UYVY", "YUY2")                 # what "uncompressed" asks for, in turn


def choose_format(cap, size, fps="auto", platform=None, format="auto"):
    """Set `cap` to `size` (a RESOLUTIONS key) and `fps` ("auto" or a number) in a format the
    camera sends itself, as `format` (FORMATS) asks.

    "uncompressed" asks for UYVY, then YUY2 (the order on Windows, below; on Linux YUY2 first,
    V4L2's usual; on macOS nothing, as AVFoundation picks for itself), and never MJPG: 1080p uncompressed needs USB 3, and a camera may drop its frame
    rate for it, or refuse and keep what it had (fourcc_of() says what it got). "mjpg" asks for
    MJPG at any size, "auto" at HD sizes only.

    With "auto", HD sizes ask for MJPG (HD over USB 2). Otherwise, on Windows, UYVY: some cameras only send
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
    platform = platform or sys.platform
    windows = platform == "win32"
    if format == "uncompressed":
        if platform == "darwin":
            return                  # AVFoundation picks for itself, uncompressed as a rule
        for fourcc in UNCOMPRESSED if windows else UNCOMPRESSED[::-1]:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
            if fourcc_of(cap) == fourcc:
                return
        return
    if RESOLUTIONS[size] or format == "mjpg":
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    if windows and fourcc_of(cap) not in ("MJPG", "UYVY"):
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"UYVY"))


def describe_format(fourcc, format="auto"):
    """Camera In's `via` when OpenCV reads it: "OpenCV, <format it got>", and, where the camera
    refused the format asked for, that it did."""
    got = fourcc.strip("\x00 ") or "?"
    refused = ((format == "uncompressed" and got not in UNCOMPRESSED)
               or (format == "mjpg" and got != "MJPG"))
    return f"OpenCV, {got}" + (f" (asked for {format}: the camera refused)" if refused else "")


# Held while OpenCV opens, sets up or releases a camera: its DirectShow captures share one object with
# no lock of its own, and two opened at once (one camera twice, above all) crash the process (#891).
CAPTURES = threading.Lock()


class CameraInUse(LookupError):
    """The camera is open for another Camera In: one opens a camera once, and a Matrix copies it."""


class CamerasOpen:
    """The cameras this process has open, each once (#891). A receiver takes its camera before it opens
    it and gives it back once it has let it go. One that is open already is refused at once; one still
    opening or closing (another patch's, another size's) is waited for."""
    WAIT = 5.0              # s: how long, at most

    def __init__(self):
        self._changed = threading.Condition()
        self._holders = {}      # camera's name -> [its receiver, whether it is open and staying so]

    def take(self, camera, receiver):
        with self._changed:
            self._changed.wait_for(lambda: camera not in self._holders or self._holders[camera][1], self.WAIT)
            if camera in self._holders:
                raise CameraInUse(in_use(camera) if self._holders[camera][1] else
                                  f"camera {camera!r} is still opening or closing: trying again")
            self._holders[camera] = [receiver, False]

    def settle(self, camera, receiver, stays):
        """`receiver` has opened its camera (`stays`), or is about to close it."""
        with self._changed:
            if self._holders.get(camera, (None,))[0] is receiver:
                self._holders[camera][1] = stays
                self._changed.notify_all()

    def give_back(self, camera, receiver):
        with self._changed:
            if self._holders.get(camera, (None,))[0] is receiver:
                del self._holders[camera]
                self._changed.notify_all()


def in_use(camera, owner=None):
    """What a second Camera In on `camera` says; `owner`: the first's instance id, where known."""
    return (f"camera {camera!r} is already used by {owner or 'another Camera In'}: "
            "one Camera In a camera; send its picture further with a Matrix")


CAMERAS = CamerasOpen()


class CameraReceiver(ThreadReceiver):
    """Reads a camera on a thread of its own, handing over only the newest frame (BGR, opaque). One is
    opened or released at a time (CAPTURES); reading goes on meanwhile."""
    swizzle = "BGR1"
    via = "OpenCV"
    closes_slowly = True        # close() joins its reader: about 230 ms (#701)
    LOOK_EVERY = 0.5        # s: reads failing this long, it looks whether the camera is still listed
    STALE_AFTER = 5.0       # s: reads failing this long, it is lost though the camera is listed (its
                            # capture is stale: unplugged and plugged back in between two looks)
    CLOSE_WAIT = 2.0        # s: how long close() waits for a read in progress to end
    OPEN_WAIT = 20.0        # s: how long it waits its turn to open (a camera takes about 2); then it
                            # is refused, and tried again later, as another camera's driver has hung

    def __init__(self, name, size="auto", fps="auto", decoder="auto", format="auto"):     # decoder: PyAV's only
        names = camera_names()
        found = pick(names, name, virtual_camera)
        if found is None:
            raise LookupError(f"no camera called {name!r}" if names and name.lower() != ANY else "no camera found")
        import cv2
        super().__init__()
        CAMERAS.take(found, self)
        try:
            if not CAPTURES.acquire(timeout=self.OPEN_WAIT):
                raise RuntimeError(f"couldn't open camera {found!r}: another camera is still opening")
            try:
                self.cap = cv2.VideoCapture(names.index(found), camera_api())
                if not self.cap.isOpened():
                    raise RuntimeError(f"couldn't open camera {found!r} (in use by another app?)")
                choose_format(self.cap, size, fps, format=format)
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                self.via = describe_format(fourcc_of(self.cap), format)
            finally:
                CAPTURES.release()
        except BaseException:
            CAMERAS.give_back(found, self)
            raise
        CAMERAS.settle(found, self, True)
        self.source = found
        self._same = names.count(found)         # cameras listed by its name: one fewer, it was unplugged
        self._running = True
        self._thread = threading.Thread(target=self._read, name=f"camera {found}", daemon=True)
        self._thread.start()

    def _read(self):
        """Read frames until closed, or until the camera is unplugged (`lost`): reads failing for
        LOOK_EVERY, it looks whether the camera is still listed; failing for STALE_AFTER, it is
        lost anyway, and reopened, as a capture that outlived its device never reads again. The capture is released here,
        never by another thread under a read in progress: OpenCV's capture isn't safe across
        threads, and freeing it under a read corrupts the heap (#716)."""
        failing = looked = None     # time.monotonic() reads began failing, and it last looked
        try:
            while self._running:
                try:
                    ok, frame = self.cap.read()
                except Exception:   # cv2.error: as a read that failed
                    ok, frame = False, None
                if ok:
                    failing = None
                    self.handed.give([frame])       # OpenCV gives each read an array of its own
                    continue
                now = time.monotonic()
                if failing is None:
                    failing = looked = now
                elif now - failing >= self.STALE_AFTER:
                    self.lost = f"camera {self.source!r} stopped sending: opening it again"
                    break
                elif now - looked >= self.LOOK_EVERY:
                    if self._unplugged():
                        self.lost = f"camera {self.source!r} was unplugged"
                        break
                    looked = now
                time.sleep(0.01)
        finally:
            try:
                with CAPTURES:              # on this thread, so close() waits CLOSE_WAIT at most
                    self.cap.release()
            except Exception:               # cv2.error: the driver let go badly, and that's all there
                pass                        # is to do; the camera is given back, or it never reopens
            finally:
                CAMERAS.give_back(self.source, self)

    def _unplugged(self):
        """Whether the camera has gone from the list (fewer cameras of its name than it opened with)."""
        try:
            return camera_names().count(self.source) < self._same
        except Exception:
            return False

    def close(self):
        """Stop reading; the reader releases the capture as it stops (_read), waited for up to
        CLOSE_WAIT: a driver hung in a read is never waited on for ever."""
        CAMERAS.settle(self.source, self, False)
        self._running = False
        self._thread.join(timeout=self.CLOSE_WAIT)


MJPG_SIZES = ("720p", "1080p", "2160p")     # the sizes Camera In reads with PyAV, on Windows
DECODERS = 2            # PyAV's decoders a camera: 73 UHD frames a second on one, 118 on two
PLANE_UNITS = (40, 41, 42)      # texture units YuvUpload binds its planes to: clear of every pass's


class DecodePool:
    """Packets from `packets` (an iterable, read on a thread of its own) decoded on `workers`
    threads, each with its own decoder from `decoder()` (a callable: packet -> frames).

    Only the newest frame counts. A packet waits only while every decoder is busy, and when
    `workers` packets are already waiting the oldest of them is dropped, so a slow computer shows
    fewer frames, never late ones. `latest()` gives a frame newer than the last it gave, or None:
    frames never go backwards, though decoders can finish out of order. `received` counts the
    packets read; `dropped` those that never became the frame `latest()` gave. With `give`, each
    frame goes to give(number, frame) instead, on the thread that decoded it; the numbers are in
    the packets' order."""

    def __init__(self, packets, decoder, workers=DECODERS, name="decode", give=None):
        self._decoder, self._workers, self._give = decoder, workers, give
        self._cond = threading.Condition()
        self._pending = deque()
        self._ready, self._ready_seq, self._given_seq = None, 0, 0
        self.received = self.dropped = 0
        self.error = None
        self._running, self._done = True, False
        self._threads = [threading.Thread(target=self._work, name=f"{name} {n + 1}", daemon=True)
                         for n in range(workers)]
        self._reader = threading.Thread(target=self._read, args=(packets,), name=f"{name} reader", daemon=True)
        for t in self._threads + [self._reader]:
            t.start()

    def _read(self, packets):
        try:
            for packet in packets:
                if not self._running:
                    break
                with self._cond:
                    self.received += 1
                    if len(self._pending) >= self._workers:
                        self._pending.popleft()
                        self.dropped += 1
                    self._pending.append((self.received, packet))
                    self._cond.notify()
        except Exception as e:          # the source went away: the status says so
            self.error = str(e) or type(e).__name__
        finally:
            with self._cond:
                self._done = True
                self._cond.notify_all()

    def _work(self):
        decode = self._decoder()
        while True:
            with self._cond:
                while self._running and not self._pending and not self._done:
                    self._cond.wait()
                if not self._running or not self._pending:
                    return
                seq, packet = self._pending.popleft()
            try:
                frames = list(decode(packet))
            except Exception:
                frames = []
            if frames and self._give is not None:
                try:
                    self._give(seq, frames[-1])
                    continue
                except Exception as e:          # this frame is lost; the decoder goes on
                    log.warning("a decoded frame couldn't be handed over: %s", e)
                    frames = []
            with self._cond:
                if not frames or seq < self._ready_seq:
                    self.dropped += 1
                    continue
                if self._ready is not None and self._ready_seq > self._given_seq:
                    self.dropped += 1           # a newer one came before the last was taken
                self._ready, self._ready_seq = frames[-1], seq

    def latest(self):
        with self._cond:
            if self._ready_seq <= self._given_seq:
                return None
            self._given_seq = self._ready_seq
            frame, self._ready = self._ready, None
            return frame

    def close(self, timeout=2.0):
        """Stop; True once the reader has stopped too (it waits for its next packet)."""
        with self._cond:
            self._running = False
            self._cond.notify_all()
        for t in self._threads:
            t.join(timeout)
        self._reader.join(timeout)
        return not self._reader.is_alive()

    def ended(self):
        """Wait until the reader has stopped, however long that takes."""
        self._reader.join()


YUV_FRAGMENT = """#version 330 core
uniform sampler2D y_plane;
uniform sampler2D u_plane;
uniform sampler2D v_plane;
uniform vec2 luma_size;         // the picture's width, height
uniform vec2 chroma_size;       // a chroma plane's
uniform vec2 y_texture;         // each plane's texture size (a row is its line size, padding and all)
uniform vec2 c_texture;
uniform int full_range;         // 1: 0..255 (JPEG); 0: 16..235 / 16..240 (video)
uniform int bt709;              // 1: BT.709's matrix; 0: BT.601's (JPEG)
uniform int nv12;               // 1: U and V interleaved in u_plane (NVIDIA's decoder)
out vec4 rgb;
void main() {
    vec2 p = gl_FragCoord.xy;                               // row 0 is the picture's top row
    float y = texture(y_plane, p / y_texture).r;
    vec2 c = clamp(p * chroma_size / luma_size, vec2(0.5), chroma_size - 0.5);
    vec2 uv = nv12 == 1 ? texture(u_plane, c / c_texture).rg       // bilinear: JPEG's fancy upsampling
                        : vec2(texture(u_plane, c / c_texture).r, texture(v_plane, c / c_texture).r);
    float u = uv.x - 0.5;
    float v = uv.y - 0.5;
    if (full_range == 0) {
        y = (y - 16.0 / 255.0) * 255.0 / 219.0;
        u *= 255.0 / 224.0;
        v *= 255.0 / 224.0;
    }
    vec3 o = bt709 == 1 ? vec3(y + 1.5748 * v, y - 0.18732 * u - 0.46812 * v, y + 1.8556 * u)
                        : vec3(y + 1.402 * v, y - 0.344136 * u - 0.714136 * v, y + 1.772 * u);
    rgb = vec4(clamp(o, 0.0, 1.0), 1.0);
}
"""
YUV_FORMATS = {"yuvj420p", "yuv420p", "yuvj422p", "yuv422p", "yuvj444p", "yuv444p", "nv12"}


class YuvUpload:
    """A decoded YUV frame (a PyAV VideoFrame: Y, U and V planes, or NVIDIA's NV12: Y, then U and V
    interleaved) uploaded as it is, plane by plane, and converted to RGB in one pass on the GPU, into an RGBA texture (sRGB-encoded, top row
    first). A UHD frame is 12.4 MB this way against 24.9 MB as BGR, and the GPU takes it in a
    fifth of the time (1.0 ms against 5.3, docs/camera-capture.md); no conversion on the CPU."""

    def __init__(self, ctx):
        from .services import VERTEX
        self.ctx = ctx
        self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=YUV_FRAGMENT)
        self.vao = ctx.vertex_array(self.program, [])
        for name, unit in zip(("y_plane", "u_plane", "v_plane"), PLANE_UNITS):
            self.program[name] = unit
        self.planes = [None, None, None]
        self.texture = self.fbo = None

    def convert(self, frame, buffers=None):
        """The frame's picture, as this upload's RGBA texture. `buffers`: its planes, where they are
        in pixel buffers already."""
        if frame.format.name not in YUV_FORMATS:
            frame = frame.reformat(format="yuvj420p")
        w, h = frame.width, frame.height
        if self.texture is None or self.texture.size != (w, h):
            self._release_output()
            self.texture = self.ctx.texture((w, h), 4, dtype="f1")
            self.fbo = self.ctx.framebuffer(color_attachments=[self.texture])
        nv12 = frame.format.name == "nv12"
        for i, plane in enumerate(frame.planes[:3]):
            channels = 2 if nv12 and i == 1 else 1
            size = (plane.line_size // channels, plane.height)
            t = self.planes[i]
            if t is None or t.size != size or t.components != channels:
                if t is not None:
                    t.release()
                t = self.planes[i] = self.ctx.texture(size, channels, dtype="f1", alignment=1)
            t.write(memoryview(plane) if buffers is None else buffers[i])
            t.use(PLANE_UNITS[i])
        y, c = frame.planes[0], frame.planes[1]
        chroma_w = w // 2 if nv12 else c.width        # an NV12 plane's width counts bytes: U and V
        self.program["luma_size"] = (float(w), float(h))
        self.program["chroma_size"] = (float(chroma_w), float(c.height))
        self.program["y_texture"] = (float(y.line_size), float(y.height))
        self.program["c_texture"] = (float(c.line_size // (2 if nv12 else 1)), float(c.height))
        self.program["nv12"] = int(nv12)
        self.program["full_range"] = int(frame.format.name.startswith("yuvj") or frame.color_range == 2)
        self.program["bt709"] = int(frame.colorspace == 1)
        self.fbo.use()
        self.vao.render(vertices=3)
        return self.texture

    def _release_output(self):
        for o in (self.fbo, self.texture):
            if o is not None:
                o.release()
        self.texture = self.fbo = None

    def release(self):
        self._release_output()
        for t in self.planes:
            if t is not None:
                t.release()
        self.planes = [None, None, None]
        self.vao.release()
        self.program.release()


def pyav_wanted(options, platform=None):
    """Whether Camera In tries PyAV for these options: on Windows, at an HD size, unless it asks
    for uncompressed (OpenCV reads that)."""
    return ((platform or sys.platform) == "win32" and options.get("size") in MJPG_SIZES
            and options.get("format", "auto") != "uncompressed")


DECODER_CHOICES = ("auto", "software")      # Camera In's decoder: auto is NVIDIA's where there is one


class Decoders:
    """Makes a camera's MJPG decoders (each a callable: packet -> frames). With "auto", each tries
    NVIDIA's hardware decoder (PyAV's "cuda": half the CPU of software at UHD,
    docs/camera-capture.md section 9) and goes over to software for good, for every decoder, the
    first time one can't be made or fails, or decodes in software anyway (frames not NV12: PyAV's
    other devices do that for MJPG). `hardware` is True once a frame came from NVIDIA's, False once
    software took over, None before; `why` says why not."""

    def __init__(self, av, choice="auto"):
        self.av = av
        self.hardware = None if choice == "auto" else False
        self.why = None
        self._lock = threading.Lock()

    def _software(self, why):
        with self._lock:
            if self.hardware is not False:
                self.hardware, self.why = False, why

    def _hwaccel(self):
        from av.codec.hwaccel import HWAccel
        return HWAccel("cuda", allow_software_fallback=False)

    def make(self):
        software = self.av.CodecContext.create("mjpeg", "r")
        hardware = None
        if self.hardware is not False:
            try:
                hardware = self.av.CodecContext.create("mjpeg", "r", hwaccel=self._hwaccel())
            except Exception as e:
                self._software(f"no NVIDIA decoder: {e}")

        def decode(packet):
            if hardware is not None and self.hardware is not False:
                try:
                    frames = hardware.decode(packet)
                except Exception as e:
                    self._software(f"NVIDIA decoder failed: {e}")
                else:
                    if frames and frames[-1].format.name == "nv12":
                        with self._lock:
                            if self.hardware is None:
                                self.hardware = True
                        return frames
                    if frames:
                        self._software(f"decoded in software ({frames[-1].format.name})")
                        return frames
            return software.decode(packet)
        return decode

    def describe(self):
        if self.hardware:
            return "NVIDIA"
        if self.hardware is None:
            return "trying NVIDIA"
        return f"software ({self.why})" if self.why else "software"


class PyavCameraReceiver(Receiver):
    """Reads a camera's MJPG with PyAV over DirectShow and decodes it on a DecodePool, whose threads
    copy each frame's planes into buffers for the card (source_upload.HandOver); the newest goes up
    as YUV and becomes RGB on the GPU (YuvUpload). Raises where PyAV is missing or
    the camera doesn't send MJPG at `size`; Camera In then reads it with OpenCV."""
    top_first = True
    closes_slowly = True        # close() joins its decoders

    def __init__(self, name, size, fps="auto", decoder="auto", format="auto", workers=DECODERS):
        try:
            import av
        except ImportError as e:
            raise Unavailable(f"PyAV isn't installed ({e})") from e
        names = camera_names()
        found = pick(names, name, virtual_camera)
        if found is None:
            raise LookupError(f"no camera called {name!r}" if names and name.lower() != ANY else "no camera found")
        super().__init__()
        w, h = RESOLUTIONS[size]
        options = {"video_size": f"{w}x{h}", "vcodec": "mjpeg", "rtbufsize": "64M"}
        if fps != "auto":
            options["framerate"] = str(fps)
        same = names[:names.index(found)].count(found)          # cameras with this name before it
        if same:
            options["video_device_number"] = str(same)
        CAMERAS.take(found, self)
        try:
            self.container = av.open(f"video={found}", format="dshow", options=options)
            stream = self.container.streams.video[0]
            if stream.codec_context.name != "mjpeg":
                self.container.close()
                raise RuntimeError(f"the camera sends {stream.codec_context.name}, not MJPG, at {size}")
            self.source = found
            self.workers = workers
            self.decoders = Decoders(av, decoder)
            self.handed = HandOver()
            self.pool = DecodePool((p for p in self.container.demux(stream) if p.size), self.decoders.make,
                                   workers, name=f"camera {found}", give=self._give)
        except BaseException:
            CAMERAS.give_back(found, self)
            raise
        self._yuv = None
        CAMERAS.settle(found, self, True)

    @property
    def dropped(self):
        return self.pool.dropped + self.handed.dropped

    @property
    def via(self):
        return f"PyAV, MJPG, {self.decoders.describe()}, {self.workers} decoders"

    @property
    def lost(self):
        """Why the camera stopped (its packets ended: unplugged, #716), else None."""
        return f"camera {self.source!r} stopped: {self.pool.error}" if self.pool.error else None

    def waiting(self):
        return self.lost or super().waiting()

    def _give(self, number, frame):
        """A decoder's frame, on its thread."""
        if frame.format.name not in YUV_FORMATS:
            frame = frame.reformat(format="yuvj420p")
        self.handed.give([np.frombuffer(p, np.uint8) for p in frame.planes[:3]], number, frame)

    def texture(self, ctx):
        def upload(picture, buffers):
            if self._yuv is None:
                self._yuv = YuvUpload(ctx)
            self._texture = self._yuv.convert(picture.about, buffers)
        if self.handed.take(ctx, upload):
            self._new_frame()
        return self._texture

    def release(self):
        if self._yuv is not None:
            self._yuv.release()
            self._yuv = None
        self._texture = None
        return self.handed.release()

    def close(self):
        """Let go of the camera. One still hung in a read is waited for on a thread of its own, which lets
        go of it then: left to the garbage collector, it could stay in use until the Outputs are off air."""
        CAMERAS.settle(self.source, self, False)
        if self.pool.close():
            self._let_go()
        else:
            log.warning("camera %r hasn't stopped yet: it is closed once it does", self.source)
            threading.Thread(target=self._let_go_late, name=f"camera {self.source} closing", daemon=True).start()

    def _let_go(self):
        try:
            self.container.close()
        finally:
            CAMERAS.give_back(self.source, self)

    def _let_go_late(self):
        self.pool.ended()
        self._let_go()


def open_camera(name, options, platform=None):
    """Camera In's receiver: PyAV where it's wanted and works (pyav_wanted), else OpenCV, whose
    `via` then says why not PyAV."""
    why = None
    if pyav_wanted(options, platform):
        try:
            return PyavCameraReceiver(name, **options)
        except LookupError:
            raise
        except Exception as e:
            why = str(e) or type(e).__name__
    receiver = CameraReceiver(name, **options)
    if why:
        receiver.via = f"{receiver.via} (not PyAV: {why})"
    return receiver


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
    if system == "omt":
        return OmtReceiver(name, **options)
    if system == "camera":
        return open_camera(name, options)
    raise Unavailable(f"unknown receive system {system!r}")


def list_sources(system, receives):
    """The names of the sources `system` can receive from now. Raises Unavailable."""
    if system == "spout":
        return list(receives.spout_lister().getSenderList())
    if system == "syphon":
        try:
            from syphon.server_directory import SyphonServerDirectory
        except ImportError as e:
            raise Unavailable(f"Syphon needs macOS and syphon-python ({e})") from e
        return [syphon_name(s) for s in SyphonServerDirectory().servers]
    if system == "ndi":
        return list(receives.ndi_finder().sources())
    if system == "omt":
        try:
            lib = omt_runtime.ensure("OMT In")
        except OSError as e:
            raise Unavailable(omt_runtime.missing(e)) from e
        return omt_runtime.sources(lib)
    if system == "camera":
        return camera_names()
    raise Unavailable(f"unknown receive system {system!r}")


def close_receiver(receiver):
    """Close a receiver, ignoring its errors: it is going anyway."""
    try:
        (getattr(receiver, "close", None) or receiver.release)()
    except Exception:
        pass


def let_go(receiver):
    """Release a receiver's textures, on the frame thread. False while a thread of its own still fills
    one: call again. Its errors are ignored, as close_receiver's are: the others still have to go."""
    try:
        return receiver.release() is not False
    except Exception as e:
        log.warning("a source's textures couldn't be released: %s", e)
        return True


class Opening:
    """A receiver being opened (`open_receiver(system, name, options, receives)`) on a thread of
    its own, so a source that is slow to open, or never opens (a camera's driver that hangs),
    stops nothing else. Once `done` is set, `receiver` is the receiver or `error` why not. A
    receiver nothing wants any more is abandoned: closed now if it has opened, else as soon as it
    does, on its own thread (it has given no texture, so it holds nothing of the GL context's). A
    hung open is never waited for: its thread is a daemon and goes with the app. `after`: threads
    closing a receiver of the same source (Receives._close), waited for first, up to CLOSE_WAIT,
    so the device is free before it opens again."""

    CLOSE_WAIT = 2.0

    def __init__(self, open_receiver, system, name, options, receives, after=()):
        self.receiver = self.error = None
        self.done = threading.Event()
        self.since, self.said = time.monotonic(), False     # when it began; the log says once that it hangs
        self._lock, self._abandoned = threading.Lock(), False
        thread_start.start_soon(threading.Thread(target=self._open, args=(open_receiver, system, name, options, receives, after),
                                                 name=f"open {system} {name}", daemon=True))

    def _open(self, open_receiver, system, name, options, receives, after=()):
        receiver = None
        for closing in after:
            closing.join(self.CLOSE_WAIT)
        try:
            receiver = open_receiver(system, name, options, receives)
        except Exception as e:
            self.error = e
        with self._lock:
            abandoned = self._abandoned
            self.receiver = None if abandoned else receiver
            self.done.set()
        if abandoned and receiver is not None:
            close_receiver(receiver)

    def abandon(self):
        with self._lock:
            self._abandoned = True
            receiver, self.receiver = self.receiver, None
        if receiver is not None:
            close_receiver(receiver)

    def revive(self):
        """Want it again, if it is still opening: True, else False (it has been closed)."""
        with self._lock:
            if self.done.is_set():
                return False
            self._abandoned = False
            return True


class Receives:
    """The host's receivers, by (system, name, options), opened with `open_receiver` when a
    source module first asks for one, on a thread of its own (Opening): until it has opened, the
    module gets no picture and its status says it is opening. `texture_system` is what Texture
    In receives over, for `platform` (video_system: Spout on Windows, Syphon on macOS).
    end_frame() releases the receivers no module used or kept that frame. `grace`: how long a frame
    waits for a source's first open (OPEN_GRACE); 0 in a show, where no frame waits for a device."""
    grace = 0.0

    def __init__(self, open_receiver=open_receiver, list_sources=list_sources, platform=None):
        thread_start.ready()
        self.open_receiver, self.list_sources = open_receiver, list_sources
        self.texture_system = video_system(platform)
        self.receivers = {}         # (system, name, options) -> receiver
        self.opening = {}           # key -> Opening: a receiver opening on a thread of its own
        self._abandoned = {}        # key -> Opening let go while it opened: asked for again, it is
                                    # revived, not opened twice (a hung open holds its device)
        self._closing = {}          # key -> the thread closing its receiver (closes_slowly, #701)
        self._leaving = []          # closed receivers whose release() had something left to let go of
        self._released = False
        self.unavailable = {}       # system -> why (asked once)
        self.failed = {}            # key -> (time.monotonic() it failed, why): tried again later
        self._logged = {}           # key -> the last failure logged, till it opens
        self.status = {}            # source module's instance id -> {system, source, receiving, size,
                                    # error, and while it receives rate, dropped, via (Receiver)}
        self.keys = {}              # source module's instance id -> its receiver's key, as last asked
        self.last_frames = {}       # source module's instance id -> time.monotonic() of its receiver's
                                    # last new frame, or None before the first (thumbs.py waits for it)
        self._cameras = {}          # a camera's key -> the instance id of the Camera In that has it
        self._used = set()
        self._rested = {}           # owner -> its receiver's key, let go this frame (rest)
        self._lists = {}            # system -> (time.monotonic(), names)
        self._finder = None
        self._spout = None
        self.ndi_addresses = ndi_runtime.Addresses()
        self._lock = threading.Lock()       # sources() is asked from the page's thread
        self._finder_lock = threading.Lock()    # and receivers open on threads of their own

    def ndi_finder(self):
        """The NDI finder, opened on first use and shared by NDI In's receivers and lists."""
        with self._finder_lock:
            if self._released:
                raise Unavailable("the app is closing")
            if self._finder is None:
                try:
                    ndi_runtime.load()
                except (ImportError, OSError) as e:
                    raise Unavailable(ndi_runtime.missing(e)) from e
                self._finder = ndi_runtime.Finder()
            return self._finder

    def spout_lister(self):
        """The Spout receiver sources() lists senders with, kept: making one takes 9 ms and holds the
        interpreter, so the frame thread too, and the page asks every LIST_EVERY."""
        if self._spout is None:
            try:
                import SpoutGL
            except ImportError as e:
                raise Unavailable(f"Spout needs Windows and SpoutGL ({e})") from e
            self._spout = SpoutGL.SpoutReceiver()
        return self._spout

    def ndi_address(self, owner, wanted):
        """The IP address of the NDI source `owner` (an NDI In set to `wanted`) receives, or None while
        it isn't known: where a PTZ head beside it finds its camera (ptz.AUTO). Before its receiver has
        found it (or while it rests), of the source called just `wanted`; never of the source `owner`
        was set to before, whose receiver may still be the one it has."""
        key = self.keys.get(owner)
        receiver = self.receivers.get(key) if key is not None and key[1] == wanted else None
        return self.ndi_addresses.of(getattr(receiver, "source", None) or wanted)

    def _receiver(self, system, name, options, owner, open=True):
        key = (system, name, tuple(sorted(options.items())))
        if system == "camera" and self._second(key, owner):
            return None
        if getattr(self.receivers.get(key), "lost", None):
            self._lose(key)
        if not open and key not in self.receivers:
            self._resting(system, key, owner)
            return None
        self._used.add(key)
        self.keys[owner] = key
        status = self.status[owner] = {"system": system, "source": None, "receiving": False,
                                       "size": None, "error": None}
        self.last_frames[owner] = None
        if key not in self.receivers:
            if system in self.unavailable:
                status["error"] = self.unavailable[system]
                return None
            when, why = self.failed.get(key, (None, None))
            if when is not None and time.monotonic() - when < RETRY_AFTER:
                status["error"] = why
                return None
            opening = self.opening.get(key)
            if opening is None:
                old = self._abandoned.pop(key, None)
                if old is not None and old.revive():
                    opening = self.opening[key] = old
            if opening is None:
                self._closing = {k: t for k, t in self._closing.items() if t.is_alive()}
                after = [t for k, t in self._closing.items() if k[:2] == key[:2]]    # the same source
                opening = self.opening[key] = Opening(self.open_receiver, system, name, dict(options), self, after)
                if self.grace and key not in self.failed:       # never for a retry
                    opening.done.wait(self.grace)
            if not opening.done.is_set():
                again = why is not None and time.monotonic() - opening.since < RETRY_SHOWN
                status["error"] = why if again else self._still_opening(opening, system, name)
                return None
            del self.opening[key]
            if isinstance(opening.error, Unavailable):
                self.unavailable[system] = status["error"] = str(opening.error)
                return None
            if opening.error is not None:      # a source that won't open mustn't stop the show
                e = opening.error
                why = e.args[0] if isinstance(e, (LookupError, omt_runtime.Pending)) else f"couldn't open {SYSTEMS.get(system, system)} {name!r}: {e}"
                self._fail(key, why)
                status["error"] = why
                return None
            self.receivers[key] = opening.receiver
            self.failed.pop(key, None)
            self._logged.pop(key, None)
            log.info("%s %r opened in %.1f s", SYSTEMS.get(system, system), name, time.monotonic() - opening.since)
        return self.receivers[key]

    def _still_opening(self, opening, system, name):
        """The status of a source still opening. One that hangs can't be opened again beside the open that
        hangs (two of one camera crash the process: #891), by picking it again neither: only the device
        letting go ends it."""
        what, waited = f"{SYSTEMS.get(system, system)} {name!r}", time.monotonic() - opening.since
        if waited < HUNG_AFTER:
            return f"opening {what}…"
        if not opening.said:
            opening.said = True
            log.warning("%s hasn't answered for %.0f s: still opening", what, waited)
        return f"{what} isn't answering" + (": unplug it and plug it in again" if system == "camera" else "")

    def _fail(self, key, why):
        """The receiver of `key` failed or was lost: tried again after RETRY_AFTER, logged when the reason is new."""
        self.failed[key] = (time.monotonic(), why)
        if self._logged.get(key) != why:
            self._logged[key] = why
            log.warning("%s", why)

    def _second(self, key, owner):
        """Whether another Camera In has the camera of `key`, set as `owner` is: one opens a camera once
        (#891), and `owner` says whose it is. (One set otherwise is refused as it opens: CamerasOpen.)"""
        first = self._cameras.get(key)
        if first is None or first == owner or self.keys.get(first) != key or self.status.get(first, {}).get("resting"):
            self._cameras[key] = owner
            return False
        self.keys[owner] = None
        self.status[owner] = {"system": key[0], "source": None, "receiving": False, "size": None,
                              "error": in_use(getattr(self.receivers.get(key), "source", None) or key[1], first)}
        self.last_frames[owner] = None
        return True

    def receive(self, ctx, system, name, owner, options=None, open=True):
        """The latest picture `owner` receives from `name` over `system`, as a texture (sRGB,
        straight alpha; see Receiver), or None while there is none. `open` False: only from a
        receiver that is open already, opening none (an inspection of a module that lets its
        receiver go while idle, rest(): a thumbnail doesn't open one)."""
        receiver = self._receiver(system, name, options or {}, owner, open)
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
        self.last_frames[owner] = receiver.last_frame
        status["rate"], status["dropped"], status["via"] = round(receiver.rate, 1), receiver.dropped, receiver.via
        if texture is None:
            status["error"] = receiver.waiting()
        return texture

    def opened(self, system, name, options=None):
        """The receiver of `name` over `system`, once it has opened, else None."""
        return self.receivers.get((system, name, tuple(sorted((options or {}).items()))))

    def top_first(self, system, name, options=None):
        """Whether the receiver's texture has the picture's top row first (see Receiver)."""
        receiver = self.opened(system, name, options)
        return True if receiver is None else receiver.top_first

    def add_tap(self, owner, tap):
        """Hand `tap` every new frame of `owner`'s receiver (tap.put). Raises ValueError where it
        has none open, or one whose frames don't come through the CPU (PyAV's MJPG goes up as
        YUV: Camera In's format uncompressed reads with OpenCV)."""
        receiver = self.receivers.get(self.keys.get(owner))
        if receiver is None and self.status.get(owner, {}).get("resting"):
            raise ValueError("its camera is closed while idle: put it on air or preview it, or turn Keep Open on")
        if receiver is None:
            raise ValueError("its camera isn't open yet")
        if not isinstance(receiver, CpuReceiver):
            raise ValueError(f"its frames don't come through the CPU ({receiver.via or type(receiver).__name__}): "
                             "set Camera In's format to uncompressed")
        receiver.taps = (*receiver.taps, tap)

    def remove_tap(self, tap):
        """Stop handing `tap` frames, from whichever receiver had it."""
        for receiver in list(self.receivers.values()):
            if tap in getattr(receiver, "taps", ()):
                receiver.taps = tuple(t for t in receiver.taps if t is not tap)

    def keep(self, system, name, owner, options=None):
        """Keep `owner`'s receiver open and connected without taking a frame: the module is idle,
        and cutting to it is instant."""
        receiver = self._receiver(system, name, options or {}, owner)
        if receiver is None:
            return
        status = self.status[owner]
        try:
            if getattr(receiver, "taps", ()):
                receiver.feed_taps()            # a scan reads it: its frames go to the scan
            else:
                receiver.poll()
        except Exception as e:
            status["error"] = f"{SYSTEMS.get(system, system)} receive failed: {e}"
            return
        status["source"] = receiver.source
        status["size"] = list(receiver.size) if receiver.size else None
        self.last_frames[owner] = receiver.last_frame
        if receiver.source is None:
            status["error"] = receiver.waiting()

    def rest(self, system, name, owner, options=None):
        """`owner` is idle and lets its receiver go (its Keep Open is off): it closes at
        end_frame, and its status says it is resting, unless a scan reads it (add_tap), or
        another module uses or keeps it this frame: then it is kept, as keep()."""
        key = (system, name, tuple(sorted((options or {}).items())))
        if getattr(self.receivers.get(key), "taps", ()):
            self.keep(system, name, owner, options)
        else:
            self._resting(system, key, owner)
            self._rested[owner] = key

    def _resting(self, system, key, owner):
        self.keys[owner] = key
        self.status[owner] = {"system": system, "source": None, "receiving": False, "size": None,
                              "error": None, "resting": True}
        self.last_frames.pop(owner, None)       # no frame to wait for (thumbs.py)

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
        for owner, (system, name, options) in self._rested.items():
            if (system, name, options) in self._used and (system, name, options) in self.receivers:
                self.keep(system, name, owner, dict(options))       # open for another: its status says so
        self._rested = {}
        for key in [k for k in self.receivers if k not in self._used]:
            self._close(key)
        for key in [k for k in self.opening if k not in self._used]:
            self._abandon(key)
        self._abandoned = {k: o for k, o in self._abandoned.items() if not o.done.is_set()}
        self._leaving = [r for r in self._leaving if not let_go(r)]
        self._used = set()
        self.status = {k: v for k, v in self.status.items() if k in owners}
        self.keys = {k: v for k, v in self.keys.items() if k in owners}
        self.last_frames = {k: v for k, v in self.last_frames.items() if k in owners}

    def _close(self, key, wait=False):
        """Close the receiver of `key`. One that closes slowly (Receiver.closes_slowly) lets go of
        its textures now, on the frame thread, and closes on a thread of its own, unless `wait`:
        the patch it served is gone, and the frame mustn't wait for its device (#701)."""
        receiver = self.receivers.pop(key)
        if wait or not getattr(receiver, "closes_slowly", False):
            close_receiver(receiver)
            self._let_go(receiver)
            return
        self._let_go(receiver)
        closing = self._closing[key] = threading.Thread(target=close_receiver, args=(receiver,),
                                                        name=f"close {key[0]} {key[1]}", daemon=True)
        closing.start()

    def _lose(self, key):
        """Let go of a receiver whose source went away (Receiver.lost): its textures now, on the
        frame thread, which holds the GL context; the rest on a thread of its own, so a driver
        slow to let go of a vanished device stops nothing. It is opened again after RETRY_AFTER,
        as one that failed to open, until the source is back."""
        receiver = self.receivers.pop(key)
        self._fail(key, receiver.lost)
        self._let_go(receiver)
        thread_start.start_soon(threading.Thread(target=close_receiver, args=(receiver,), name=f"close {key[0]} {key[1]}",
                                                 daemon=True))

    def _let_go(self, receiver):
        """Release a receiver's textures, here on the frame thread; what a thread of its own still
        fills (a copy that takes a millisecond), at a later end_frame."""
        if not let_go(receiver):
            self._leaving.append(receiver)

    def _abandon(self, key):
        opening = self._abandoned[key] = self.opening.pop(key)
        opening.abandon()

    def release(self):
        for key in list(self.receivers):
            self._close(key, wait=True)
        for closing in self._closing.values():      # the app is closing: its devices are let go first
            closing.join(Opening.CLOSE_WAIT)
        self._closing = {}
        deadline = time.monotonic() + Opening.CLOSE_WAIT
        while self._leaving and time.monotonic() < deadline:
            self._leaving = [r for r in self._leaving if not let_go(r)]
            time.sleep(0.001)
        for key in list(self.opening):
            self.opening.pop(key).abandon()
        self._abandoned = {}
        self._used, self.status, self.last_frames = set(), {}, {}
        self._spout = None
        NdiReceiver.settle()
        self.ndi_addresses.close()
        with self._finder_lock:
            self._released = True
            if self._finder is not None:
                self._finder.close()
                self._finder = None
