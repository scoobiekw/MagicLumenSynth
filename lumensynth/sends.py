"""Video sends: the host's senders for its Output modules, over Spout (Windows), Syphon (macOS),
NDI and OMT.

A sender is opened by system ("spout", "syphon", "ndi" or "omt") and name, and is sent a moderngl RGBA8
texture (sRGB, straight alpha, GL's bottom-up rows) once a frame; the frame is turned the right
way up for the receiver here. No library is needed to import this module or to run the host:
each is imported when a sender of its system is first opened, and where it is missing the Output
reports why and sends nothing.

Video Out sends over the host's video system (Sends.system): Spout on Windows, Syphon on macOS,
chosen by platform at run time and never stored in a patch, so a patch made on one sends on
the other. NDI Out sends over NDI on either (cyndilib, over the NDI runtime installed on the
computer: ndi_runtime.py), at the canvas size, declaring the host's frame rate (Sends.frame_rate).
OMT Out sends over Open Media Transport the same way (libomt, which the builds carry:
omt_runtime.py; #610).

Senders belong to the Host, not to a patch, so loading a patch that sends under the same name
keeps the same sender (receivers stay connected) instead of opening a second one beside it.

Adapted from Magic Moire Studio's live_output.py and the host prototype's Spout Out (copied, not
imported).
"""
import ctypes
import math
import sys
import threading
import time
from fractions import Fraction
from socket import gethostname

import numpy as np

from . import ndi_runtime
from . import omt_runtime
from .live import FPS
from .projectors import Projectors
from .screens import Screens

GL_TEXTURE_2D = 0x0DE1
GL_COPY_READ_BUFFER, GL_MAP_READ_BIT = 0x8F36, 0x0001
# The widest and tallest frame a system carries, px, and why (scoobiekw/MagicLumenSynth#970). NDI's
# documentation gives no limit, and Syphon shares an OpenGL texture, so neither is listed. OMT's is
# its codec's (libvmx: VMX_MAX_WIDTH, VMX_MAX_HEIGHT), which makes no encoder for a larger frame.
FRAME_LIMITS = {
    "spout": ((16384, 16384), "a Direct3D 11 texture, which it shares, is at most 16384 px a side"),
    "omt": ((7680, 4320), "its codec takes at most 7680 × 4320 px"),
}

SYSTEMS = {"spout": "Spout", "syphon": "Syphon", "ndi": "NDI", "omt": "OMT"}
# What a Viewport Out can send over (#976): the choices of its `send_over` (manifest.py's
# "choices_from"). "host" is this computer's own system, Spout or Syphon, so a patch made on one
# sends on the other. A choice is kept by its place over OSC and MIDI: a system added here (SDI,
# #983) goes on the end, and in SYSTEMS.
FEEDS = ("nothing", "host", "ndi", "omt")


def feed_labels(system):
    """{a choice of FEEDS: its name on the page}, on a host whose own system is `system`."""
    return {**{choice: SYSTEMS.get(choice) for choice in FEEDS}, "nothing": "Nothing", "host": SYSTEMS[system]}


def video_system(platform=None):
    """The system Video Out sends over on `platform` (sys.platform by default): Syphon on
    macOS, Spout elsewhere (off Windows, opening a Spout sender says why it can't)."""
    return "syphon" if (platform or sys.platform) == "darwin" else "spout"


class Unavailable(RuntimeError):
    """A send system this computer can't use (wrong platform, or its library isn't installed)."""


class SpoutSender:
    """Shares the texture on the GPU (no copy back to the CPU). Needs the GL context current."""

    def __init__(self, name):
        try:
            import SpoutGL
        except ImportError as e:
            raise Unavailable(f"Spout needs Windows and SpoutGL ({e})") from e
        self.name = name
        self.sender = SpoutGL.SpoutSender()
        self.sender.setSenderName(name)

    def send(self, texture):
        w, h = texture.size
        # GL rows are bottom-up and Spout's shared textures top-down: Spout inverts it
        self.sender.sendTexture(texture.glo, GL_TEXTURE_2D, w, h, True, 0)
        self.sender.setFrameSync(self.name)         # receivers waiting on our frames go on

    def release(self):
        self.sender.releaseSender()

    def reuse(self, name):
        """Send as `name` from now on, after release(). A released sender keeps its DirectX device
        and GL interop, which its first send sets up (50-500 ms here), so its next first send,
        under any name, takes about a millisecond (Sends' spares, #701)."""
        self.name = name
        self.sender.setSenderName(name)


class SyphonSender:
    """Reads the frame back and publishes it through a Syphon Metal server."""

    def __init__(self, name):
        try:
            import syphon
            from syphon.utils.numpy import copy_image_to_mtl_texture
            from syphon.utils.raw import create_mtl_texture
        except ImportError as e:
            raise Unavailable(f"Syphon needs macOS and syphon-python ({e})") from e
        self._copy, self._create = copy_image_to_mtl_texture, create_mtl_texture
        self.server = syphon.SyphonMetalServer(name)
        self.texture, self._size = None, None

    @property
    def name(self):
        return self.server.name

    def send(self, texture):
        w, h = texture.size
        self.send_image(np.frombuffer(texture.read(alignment=1), np.uint8).reshape(h, w, 4)[::-1])

    def send_image(self, image):
        """Publish an (height, width, 4) uint8 RGBA image, top row first."""
        h, w = image.shape[:2]
        if self.texture is None or self._size != (w, h):
            self.texture, self._size = self._create(self.server.device, w, h), (w, h)
        self._copy(np.ascontiguousarray(image), self.texture)
        self.server.publish_frame_texture(self.texture)

    def release(self):
        self.server.stop()


# NDI Out's and OMT Out's packing pass: the frame, top row first, as the bytes NDI or OMT is sent
# (PackedSender). A fragment is a texel of an RGBA8 texture read back whole. UYVA (an even width):
# rows 0 to h-1 are UYVY, a texel per two pixels (U Y0 V Y1: BT.709, studio range, the chroma of
# the two averaged; NDI decodes UYVY as BT.709 at every size, SD included, and OMT is told BT.709),
# and the rows after them are the alpha plane, four pixels' alpha a texel, w bytes a row: NDI's
# UYVA and OMT's are the same bytes. RGBA (an odd width, which UYVY can't carry): a texel per
# pixel, as it is, or BGRA with `bgra` (OMT takes no RGBA). Colour stays straight, as the
# texture's is.
NDI_PACK_VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

NDI_PACK_FRAGMENT = """#version 330 core
uniform sampler2D frame;        // RGBA8, sRGB, straight alpha, GL's bottom-up rows
uniform int uyva;               // 1: UYVY then the alpha plane; 0: RGBA
uniform int bgra;               // with uyva 0: BGRA instead
const vec2 k = vec2(0.2126, 0.0722);    // BT.709's Kr, Kb
out vec4 sent;

vec4 at(int i, int w, int h) {  // pixel i of the frame, counted from the top-left, row by row
    return texelFetch(frame, ivec2(i % w, h - 1 - i / w), 0);
}

void main() {
    ivec2 size = textureSize(frame, 0);
    int w = size.x, h = size.y;
    ivec2 p = ivec2(gl_FragCoord.xy);       // readback rows: 0 first
    if (uyva == 0) {
        sent = texelFetch(frame, ivec2(p.x, h - 1 - p.y), 0);
        if (bgra == 1)
            sent = sent.bgra;
        return;
    }
    if (p.y < h) {
        int row = h - 1 - p.y;
        vec3 c0 = texelFetch(frame, ivec2(2 * p.x, row), 0).rgb;
        vec3 c1 = texelFetch(frame, ivec2(2 * p.x + 1, row), 0).rgb;
        vec3 luma = vec3(k.x, 1.0 - k.x - k.y, k.y);
        float y0 = dot(c0, luma), y1 = dot(c1, luma);
        vec3 c = (c0 + c1) * 0.5;
        float yc = dot(c, luma);
        float u = (c.b - yc) / (2.0 * (1.0 - k.y)), v = (c.r - yc) / (2.0 * (1.0 - k.x));
        sent = clamp(floor(vec4(128.0 + 224.0 * u, 16.0 + 219.0 * y0,
                                  128.0 + 224.0 * v, 16.0 + 219.0 * y1) + 0.5), 0.0, 255.0) / 255.0;
        return;
    }
    int first = (p.y - h) * 2 * w + 4 * p.x;     // a row of texels is 2w bytes of the plane
    vec4 a = vec4(0.0);
    for (int j = 0; j < 4; j++)
        if (first + j < w * h)
            a[j] = at(first + j, w, h).a;
    sent = a;
}
"""


def ndi_layout(w, h, odd="RGBA"):
    """How a PackedSender sends a w x h frame: (fourcc name, bytes a frame, packed texture size).
    `odd`: what an odd width is sent as (RGBA for NDI, BGRA for OMT)."""
    if w % 2:
        return odd, w * h * 4, (w, h)
    return "UYVA", w * h * 3, (w // 2, h + -(-h // 2))


class _MapBuffer:
    """glMapBufferRange and glUnmapBuffer for moderngl buffers, from the context current when
    made (glcontext finds them, as moderngl does): moderngl has no map of its own that leaves a
    buffer mapped. Calls through ctypes let the GIL go."""

    def __init__(self):
        import glcontext
        gl = glcontext.default_backend()(mode="detect", glversion=330)
        kind = ctypes.WINFUNCTYPE if sys.platform == "win32" else ctypes.CFUNCTYPE
        self._bind = kind(None, ctypes.c_uint, ctypes.c_uint)(gl.load("glBindBuffer"))
        self._map = kind(ctypes.c_void_p, ctypes.c_uint, ctypes.c_ssize_t, ctypes.c_ssize_t,
                         ctypes.c_uint)(gl.load("glMapBufferRange"))
        self._unmap = kind(ctypes.c_ubyte, ctypes.c_uint)(gl.load("glUnmapBuffer"))

    def map(self, buffer, size):
        """The first `size` bytes of `buffer`, mapped to read: a uint8 array over them, good
        until unmap(buffer). Waits for the GPU to finish writing it."""
        self._bind(GL_COPY_READ_BUFFER, buffer.glo)
        try:
            address = self._map(GL_COPY_READ_BUFFER, 0, size, GL_MAP_READ_BIT)
        finally:
            self._bind(GL_COPY_READ_BUFFER, 0)
        if not address:
            raise RuntimeError("couldn't map the pixel buffer")
        return np.frombuffer((ctypes.c_ubyte * size).from_address(address), np.uint8)

    def unmap(self, buffer):
        self._bind(GL_COPY_READ_BUFFER, buffer.glo)
        self._unmap(GL_COPY_READ_BUFFER)
        self._bind(GL_COPY_READ_BUFFER, 0)


class PackedSender:
    """Sends the frame over a network video system (NDI: NdiSender; OMT: OmtSender), a frame late:
    send() packs the texture on the GPU, the right way up, into the bytes the system is sent
    (NDI_PACK_FRAGMENT: UYVA, keeping the alpha; RGBA or BGRA at an odd width) and reads them into
    a pixel buffer without waiting for the GPU. The next send() maps that buffer (the GPU is done
    with it by then) and leaves it to a thread of its own, which hands the system the mapped
    bytes, so the frame thread never copies the frame and never waits on the GPU or on the
    network (#517). While that thread is still busy, a newer frame replaces the one waiting.
    Three pixel buffers: one the thread may be reading, one waiting for it, one the GPU reads
    into. Only the frame thread, whose GL context it is, maps and unmaps them: it unmaps a buffer
    once the thread has sent it, or once a newer frame has replaced it, before reading into it
    again, and never one the thread is reading.
    A stream fixed to its size and frame rate when it opens (NDI's: _stream) is opened again under
    the same name for a frame of another size, or a new `frame_rate` (receivers reconnect by
    themselves). Unclocked: the host paces its frames.
    While the open stream has no receiver, send() packs and reads nothing back and passes nothing
    on (#510): the stream stays announced, so receivers still find it, and `waiting` says so.
    Asked every frame, a receiver that connects is passed its first frame on the frame after.
    A system's sender gives _open, _write and _close (called on the thread), _connections (on the
    frame thread), and ODD, what an odd width is sent as."""
    label = "Video"
    ODD = "RGBA"

    def __init__(self, name, frame_rate=FPS):
        self.name, self.frame_rate = name, frame_rate
        self.sender, self._shape = None, None           # the open stream and its _stream(w, h, rate)
        self.error = None                               # why the last frame failed (the thread's)
        self._pack = None                               # (program, vao, texture, fbo): the packing pass
        self._buffers, self._size, self._bytes = [], None, 0    # bytes: a frame's, of what is read back
        self._pending = None                            # the buffer read into last frame
        self._mapped = set()                            # the buffers mapped (indices)
        self._gl = None                                 # _MapBuffer, made when first needed
        self._cond = threading.Condition()
        # the frame waiting for the thread (buffer, data, w, h, rate), the buffer the thread is reading
        self._job, self._reading, self._stopped = None, None, False
        self.waiting = False                            # True: the stream is open and nobody receives it
        self._thread = threading.Thread(target=self._run, name=f"{self.label} {name}", daemon=True)
        self._thread.start()

    def _stream(self, w, h, rate):
        """What the open stream is fixed to: another value opens it again."""
        return (w, h, rate)

    def send(self, texture):
        w, h = texture.size
        if self._size != (w, h):
            self._release_buffers()
            self._make(texture.ctx, w, h)
        self.waiting = self._unreceived(w, h)
        if self.waiting:                                # nothing to read back, nobody to pass it to
            self._pending = None                        # (stale by the time someone connects)
            self._unmap_sent()
            return                                      # (and no send to fail: an old error is past)
        if self._pending is not None:                   # read last frame: done on the GPU by now
            pending, self._pending = self._pending, None        # if it won't map, the next frame goes on
            self._pass_on(pending, w, h)
        self._unmap_sent()              # after: mapped now are at most the one read and the one waiting
        free = next(i for i in range(len(self._buffers)) if i not in self._mapped)
        self._draw_packed(texture)
        self._pack[2].read_into(self._buffers[free], alignment=1)     # no wait
        self._pending = free
        if self.error is not None:
            raise RuntimeError(self.error)

    def _make(self, ctx, w, h):
        """The packing pass and pixel buffers for frames of w x h."""
        if self._gl is None:
            self._gl = _MapBuffer()
        fourcc, self._bytes, packed = ndi_layout(w, h, self.ODD)
        program = ctx.program(vertex_shader=NDI_PACK_VERTEX, fragment_shader=NDI_PACK_FRAGMENT)
        program["uyva"].value = int(fourcc == "UYVA")
        program["bgra"].value = int(fourcc == "BGRA")
        target = ctx.texture(packed, 4)
        self._pack = (program, ctx.vertex_array(program, []), target, ctx.framebuffer([target]))
        self._buffers = [ctx.buffer(reserve=packed[0] * packed[1] * 4) for _ in range(3)]
        self._size = (w, h)

    def _unreceived(self, w, h):
        """Whether the stream frames of (w, h) at frame_rate go out on is open and nobody
        receives it. A stream not yet open (or to be opened again for another size or rate) is
        sent frames, so the NDI thread opens it."""
        if self.sender is None or self._shape != self._stream(w, h, self.frame_rate):
            return False
        try:
            return self._connections() == 0             # no wait: what the system knows now
        except Exception:
            return False                                # can't tell: send, as before

    def _draw_packed(self, texture):
        program, vao, _, fbo = self._pack
        texture.use(0)
        program["frame"].value = 0
        fbo.use()
        vao.render(vertices=3)

    def _unmap_sent(self):
        """Unmap the buffers the thread has sent: mapped, and neither waiting nor being read."""
        with self._cond:
            busy = {self._reading, None if self._job is None else self._job[0]}
        for i in self._mapped - busy:
            self._unmap(i)

    def _pass_on(self, i, w, h):
        """Map buffer i and leave it for the thread; unmap the frame it replaces, if one waits."""
        data = self._gl.map(self._buffers[i], self._bytes)
        self._mapped.add(i)
        with self._cond:
            replaced, self._job = self._job, (i, data, w, h, self.frame_rate)
            self._cond.notify_all()
        if replaced is not None:            # the thread never took it: it's the frame thread's
            self._unmap(replaced[0])

    def _unmap(self, i):
        self._mapped.discard(i)
        self._gl.unmap(self._buffers[i])

    def flush(self):
        """Wait until the frames passed on have gone to the system (tests)."""
        with self._cond:
            self._cond.wait_for(lambda: (self._job is None and self._reading is None) or self._stopped)

    def _run(self):
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._job is not None or self._stopped)
                if self._stopped:
                    return
                (i, data, w, h, rate), self._job = self._job, None
                self._reading = i
            try:
                if self._shape != self._stream(w, h, rate):
                    self._close()
                    self._open(w, h, rate)
                    self._shape = self._stream(w, h, rate)
                self._write(data, w, h, rate)
                self.error = None
            except Exception as e:
                self.error = str(e)
            finally:
                with self._cond:
                    self._reading = None
                    self._cond.notify_all()

    def _release_buffers(self, timeout=5):
        """Release the pixel buffers and packing pass, once the thread has let go of them: a frame
        waiting is dropped, one being read is waited for (a send's copy), `timeout` s at most."""
        with self._cond:
            self._job = None
            if not self._cond.wait_for(lambda: self._reading is None, timeout):
                self._buffers, self._mapped = [], set()     # the system hangs in a send: leave them to it
        for i in list(self._mapped):
            self._unmap(i)
        for obj in (*self._buffers, *(self._pack or ())):
            obj.release()
        self._buffers, self._size, self._pending, self._pack = [], None, None, None

    def release(self):
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        self._thread.join(timeout=5)
        if not self._thread.is_alive():         # else the system hangs in a send: leave the stream to it
            self._close()
        self._release_buffers(timeout=0)        # joined, or waited for already

    def _open(self, w, h, rate):
        raise NotImplementedError

    def _write(self, data, w, h, rate):
        raise NotImplementedError

    def _connections(self):
        raise NotImplementedError

    def _close(self):
        raise NotImplementedError


class NdiSender(PackedSender):
    """Sends the frame as an NDI source named `name` (receivers list it as "COMPUTER (name)"),
    full NDI (PackedSender: UYVA, the colour form NDI prefers, keeping the alpha). The stream says
    its size, colour form and frame rate, which can't change while it is open. NDI gives a name to
    one sender a computer: while another program has it, `error` says so and the stream is tried
    again every RETRY seconds, so it opens once the name is free."""
    label = "NDI Out"
    RETRY = 1.0             # seconds between tries at a name that is taken
    LONGEST = 253           # bytes in "COMPUTER (name)": NDI opens no longer one (6.3 crashes on it)

    def __init__(self, name, frame_rate=FPS):
        try:
            ndi_runtime.load()
            from cyndilib.audio_frame import AudioSendFrame
            from cyndilib.sender import Sender
            from cyndilib.video_frame import VideoSendFrame
            from cyndilib.wrapper.ndi_structs import FourCC
        except (ImportError, OSError) as e:
            raise Unavailable(ndi_runtime.missing(e, "NDI Out")) from e
        self._sender_class, self._frame_class, self._fourcc = Sender, VideoSendFrame, FourCC
        self._audio_class = AudioSendFrame
        self._retry_at = 0.0            # time.monotonic() before which a taken name isn't tried again
        super().__init__(name, frame_rate)

    def _open(self, w, h, rate):
        if len(f"{gethostname().partition('.')[0]} ({self.name})".encode()) > self.LONGEST:
            raise ValueError("the sender name is too long for NDI: give this Output a shorter one")
        taken = (f"another program on this computer already sends as NDI {self.name!r}: "
                 "give this Output another sender name")
        if time.monotonic() < self._retry_at:
            raise RuntimeError(taken)
        frame = self._frame_class()
        frame.set_resolution(w, h)
        frame.set_frame_rate(Fraction(rate))
        frame.set_fourcc(getattr(self._fourcc, ndi_layout(w, h)[0]))
        sender = self._sender_class(self.name, clock_video=False)
        sender.set_video_frame(frame)
        # Never sent. When NDI makes no sender, cyndilib 0.1.4 clears up both frames without looking
        # whether there is an audio one, and with none that is an access violation: the app is gone.
        sender.set_audio_frame(self._audio_class())
        try:
            sender.open()
        except MemoryError as e:        # how cyndilib says NDI made no sender: the name is taken
            self._retry_at = time.monotonic() + self.RETRY
            raise RuntimeError(taken) from e
        self.sender = sender

    def _write(self, data, w, h, rate):
        self.sender.write_video_async(data)         # copied, without the GIL: returns at once

    def _connections(self):
        return self.sender.get_num_connections(0)

    def _close(self):
        if self.sender is not None:
            self.sender, self._shape, sender = None, None, self.sender
            sender.close()


class OmtSender(PackedSender):
    """Sends the frame as an OMT source named `name` (receivers list it as "COMPUTER (name)"),
    through libomt (omt_runtime.py): UYVA with the alpha flag (straight alpha), told BT.709, or
    BGRA at an odd width. libomt encodes it (VMX) inside omt_send, on the thread, so the frame
    thread never pays for the encode. Each frame says its own size and rate, so the stream opens
    once (_ensure): on a thread of its own as soon as the sender is made, so receivers find it
    before its first frame and the frame thread never waits for libomt's socket and DNS-SD
    registration; failing that, on the send thread at the next frame, so a sender libomt
    couldn't make is tried again, and `error` says why meanwhile. Its quality is libomt's
    default, which lets the receivers suggest one (OMTQuality_Default). OMT takes frames of
    16 x 16 px or more: a smaller one isn't sent, and `error` says why."""
    label = "OMT Out"
    ODD = "BGRA"
    CODECS = {"UYVA": omt_runtime.CODEC_UYVA, "BGRA": omt_runtime.CODEC_BGRA}
    SMALLEST = 16

    def __init__(self, name, frame_rate=FPS):
        try:
            self._lib = omt_runtime.ensure("OMT Out")     # Pending while it downloads
        except OSError as e:
            raise Unavailable(omt_runtime.missing(e, "OMT Out")) from e
        self._frame = omt_runtime.MediaFrame()
        self._started = None            # time.monotonic() of the first frame: timestamps count from it
        self._opening = threading.Lock()    # held while libomt's sender is made or destroyed
        super().__init__(name, frame_rate)
        self._shape = self._stream(0, 0, frame_rate)    # fixed to nothing: never opened again
        threading.Thread(target=self._announce, name=f"OMT Out {name} open", daemon=True).start()

    def _stream(self, w, h, rate):
        return ()

    def _announce(self):
        try:
            self._ensure()
        except Exception as e:
            self.error = str(e)

    def _ensure(self):
        """Make libomt's sender, unless it's made or this sender is released."""
        with self._opening:
            if self.sender is not None or self._stopped:
                return
            sender = self._lib.omt_send_create(self.name.encode("utf-8"), omt_runtime.QUALITY_DEFAULT)
            if not sender:      # this sender's trouble (its port, the network): tried again at the next frame
                raise RuntimeError(f"libomt couldn't make the OMT sender {self.name!r} (its log says why)")
            self.sender = sender

    def _open(self, w, h, rate):
        self._ensure()

    def address(self):
        """The name receivers list it as: "COMPUTER (name)"."""
        return omt_runtime.sender_address(self._lib, self.sender)

    def _write(self, data, w, h, rate):
        if w < self.SMALLEST or h < self.SMALLEST:
            raise ValueError(f"OMT sends frames of {self.SMALLEST} x {self.SMALLEST} px or more, not {w} x {h}")
        self._ensure()
        fourcc, size, _ = ndi_layout(w, h, self.ODD)
        f = self._frame
        now = time.monotonic()
        if self._started is None:
            self._started = now
        rate = Fraction(rate).limit_denominator(1001)
        f.Type, f.Codec, f.Width, f.Height = omt_runtime.FRAME_VIDEO, self.CODECS[fourcc], w, h
        f.Timestamp = int((now - self._started) * omt_runtime.TICKS)
        f.Stride = w * 2 if fourcc == "UYVA" else w * 4
        f.Flags, f.ColorSpace = omt_runtime.FLAG_ALPHA, omt_runtime.COLOR_SPACE_BT709
        f.FrameRateN, f.FrameRateD = rate.numerator, rate.denominator
        f.AspectRatio = w / h
        f.Data, f.DataLength = data.ctypes.data, size
        self._lib.omt_send(self.sender, ctypes.byref(f))      # encodes and sends, without the GIL

    def _connections(self):
        return self._lib.omt_send_connections(self.sender)

    def _close(self):
        with self._opening:
            if self.sender is not None:
                sender, self.sender = self.sender, None
                self._lib.omt_send_destroy(sender)


def open_sender(system, name):
    """A sender of `system` named `name`. Raises Unavailable."""
    if system == "spout":
        if sys.platform != "win32":
            raise Unavailable("Spout is Windows only")
        return SpoutSender(name)
    if system == "syphon":
        if sys.platform != "darwin":
            raise Unavailable("Syphon is macOS only")
        return SyphonSender(name)
    if system == "ndi":
        return NdiSender(name)
    if system == "omt":
        return OmtSender(name)
    raise Unavailable(f"unknown send system {system!r}")


class Sends:
    """The host's senders, by (system, name), opened with `open_sender(system, name)` when an
    Output first asks for one. `system` is the video system the Outputs send over, for
    `platform` (video_system). Within a frame a name is one Output's: another Output asking for
    it sends nothing and says why. An Output's status: {system, sender, sending, error, waiting}:
    waiting, when it sends nothing until there is something to send, is what for ("a receiver",
    "a picture"), else None. end_frame() releases the senders no Output used that frame.
    frame_rate is the rate the host runs at (the app keeps it up to date), which an NDI stream
    declares.

    A sender opens at its Output's first send: open() (the warm-up's) only reserves its name. A
    released sender that can be given a new name (reuse(name): Spout's) is kept as a spare, up to
    SPARES a system, and the next sender that system opens is a spare renamed: a Spout sender's
    first send costs 50-500 ms, a spare's about one (#701). So a patch load releases what the
    patch before it sent and the new patch no longer wants (release_unused) before its first
    frame, and its new senders are those, renamed."""

    SPARES = 4          # two Full Screens' (each has two senders), or one's and two Video Outs'

    def __init__(self, open_sender=open_sender, platform=None, screens=None, projectors=None):
        self.open_sender = open_sender
        self.system = video_system(platform)
        self.frame_rate = FPS
        self.screens = Screens(platform) if screens is None else screens   # the Full Screen windows
        # the Mappings' projector windows (none until the app enables them: headless)
        self.projectors = Projectors(platform) if projectors is None else projectors
        self.senders = {}           # (system, name) -> sender
        self.unavailable = {}       # system -> why (asked once)
        self.status = {}            # Output's instance id -> {system, sender, sending, error}
        self._used = {}             # (system, name) -> instance id, this frame
        self.spares = {}            # system -> released senders kept to be renamed (reuse)

    def _sender(self, system, name, owner, make=True):
        """`owner`'s sender of `system` named `name`, opened if `make` and it isn't (else None:
        its name is only reserved), or None with its status saying why it can't send."""
        key = (system, name)
        self.status[owner] = {"system": system, "sender": name, "sending": False, "error": None,
                              "waiting": None}
        if key in self._used and self._used[key] != owner:
            self.status[owner]["error"] = (f"{self._used[key]} already sends as {SYSTEMS.get(system, system)} "
                                           f"{name!r}: give this Output another sender name")
            return None
        self._used[key] = owner
        if key not in self.senders:
            if system in self.unavailable:
                self.status[owner]["error"] = self.unavailable[system]
                return None
            if not make:
                return None
            try:
                self.senders[key] = self._spare(system, name) or self.open_sender(system, name)
            except Unavailable as e:
                self.unavailable[system] = self.status[owner]["error"] = str(e)
                return None
            except omt_runtime.Pending as e:    # libomt downloading: asked again next frame
                self.status[owner]["error"] = str(e)
                return None
            except Exception as e:          # a sender that won't open mustn't stop the show
                self.status[owner]["error"] = f"couldn't open {SYSTEMS.get(system, system)} sender {name!r}: {e}"
                return None
        return self.senders[key]

    def _spare(self, system, name):
        """A spare sender of `system` renamed `name`, or None if there is none (or it won't take
        the name: it is let go, and the sender opened afresh)."""
        while self.spares.get(system):
            sender = self.spares[system].pop()
            try:
                sender.reuse(name)
                return sender
            except Exception:
                pass
        return None

    def feed(self, choice):
        """The system a Viewport Out's `send_over` choice (FEEDS) sends over here, or None for
        nothing."""
        return None if choice == "nothing" else self.system if choice == "host" else choice

    def open(self, system, name, owner, waiting=None):
        """Keep `owner`'s sender, or reserve its name, without sending: the warm-up, off air, or
        `waiting` for what its status says (an Output with nothing wired in: "a picture"). A
        sender not open yet opens at its first send."""
        self._sender(system, name, owner, make=False)
        if self.status[owner]["error"] is None:
            self.status[owner]["waiting"] = waiting

    def send(self, system, name, texture, owner):
        """Send `texture` (RGBA8, sRGB, straight alpha, bottom-up) as `owner`'s frame. One too big
        for `system` (FRAME_LIMITS) isn't sent, and the status says why."""
        (most_w, most_h), why = FRAME_LIMITS.get(system, ((math.inf, math.inf), ""))
        w, h = texture.size
        fits = w <= most_w and h <= most_h
        sender = self._sender(system, name, owner, make=fits)
        if not fits:
            if sender is not None:
                self._release((system, name))       # not left showing the last frame that fit
            status = self.status[owner]
            status["error"] = status["error"] or f"{SYSTEMS[system]} can't send {w} × {h}: {why}"
            return
        if sender is None:
            return
        if hasattr(sender, "frame_rate"):      # an NDI stream says the host's rate
            sender.frame_rate = self.frame_rate
        try:
            sender.send(texture)
            if getattr(sender, "waiting", False):      # an NDI stream nobody receives: nothing sent
                self.status[owner]["waiting"] = "a receiver"
            else:
                self.status[owner]["sending"] = True
        except Exception as e:
            self.status[owner]["error"] = f"{SYSTEMS.get(system, system)} send failed: {e}"

    def end_frame(self, owners):
        """Release the senders no Output used since the last end_frame; forget the status of
        Outputs not in `owners` (the running patch's)."""
        self.release_unused()
        self._used = {}
        self.status = {k: v for k, v in self.status.items() if k in owners}
        self.screens.end_frame(owners)
        self.projectors.end_frame(owners)       # after every send: the projector windows draw

    def present(self):
        """Swap the projector windows the frame drew: after the frame, with Host.lock free (#506)."""
        self.projectors.present()

    def release_unused(self):
        """Release the senders no Output used or reserved since the last end_frame. A patch load
        calls it as the new patch goes live, after its warm-up reserved what it sends: what only
        the patch before it sent goes now, so the new patch's first frame opens its senders from
        the spares (#701)."""
        for key in [k for k in self.senders if k not in self._used]:
            self._release(key)

    def _release(self, key, spare=True):
        sender = self.senders.pop(key)
        try:
            sender.release()
        except Exception:
            return
        spares = self.spares.setdefault(key[0], [])
        if spare and hasattr(sender, "reuse") and len(spares) < self.SPARES:
            spares.append(sender)

    def release(self):
        self.projectors.release()
        self.screens.release()
        for key in list(self.senders):
            self._release(key, spare=False)
        self._used, self.status, self.spares = {}, {}, {}
