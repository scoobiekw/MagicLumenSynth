"""Uploads of pictures from the CPU (camera, NDI, OMT and Syphon frames: receives.CpuReceiver; a
Media's frames: media_host) through pixel buffers, so the frame thread doesn't wait on them.

A texture written straight from a NumPy array makes the driver copy the whole picture on the
frame thread before the call returns, and convert it there too where the texture's format isn't
the picture's (a camera's 3-channel BGR). Here each picture is copied once into a pixel unpack
buffer, one of a ring of RING, and the texture is written from that buffer: the GPU copies (and
converts) it into the texture when it gets to it, so the frame thread only does that one copy.
The ring means the buffer written to is one the GPU finished with frames ago, so the copy into
it doesn't wait for the GPU. On the Zephyrus (RTX 2070 Super Max-Q) this takes two 1080p camera
frames from 9.2 ms to 3.9 ms of the frame thread, two 640x480 from 1.5 to 0.3, three 1080p RGBA
from 4.5 to 4.0 (that one is the copy alone).

A picture can also be Blocks: already compressed in a format the card reads as it is (a HAP clip's
frames: hap.py). They go up the same way, an eighth or a quarter of RGBA's bytes, into a texture of
that format, and the card decodes them as it samples. takes_blocks(ctx) says whether this context
can: moderngl has no call for them, so two GL functions come through ctypes (gl_sync.functions).
"""
import ctypes
import logging
import struct
import typing
import weakref

import numpy as np

from . import gl_sync

log = logging.getLogger(__name__)

RING = 3        # pixel buffers a texture: written in turn (2 waits on the GPU now and then)

BC1 = 0x83F0    # GL_COMPRESSED_RGB_S3TC_DXT1_EXT: 8 bytes a block of 4 x 4 px, opaque
BC3 = 0x83F3    # GL_COMPRESSED_RGBA_S3TC_DXT5_EXT: 16 bytes a block, with alpha
BLOCK_BYTES = {BC1: 8, BC3: 16}
S3TC = "GL_EXT_texture_compression_s3tc"
GL_TEXTURE_2D = 0x0DE1
GL_PIXEL_UNPACK_BUFFER = 0x88EC


class Blocks(typing.NamedTuple):
    """A picture as the card's compressed blocks, its top row first as given."""
    size: tuple                 # (w, h) px: the last blocks of a row or column may hang over it
    format: int                 # BC1 or BC3
    data: np.ndarray            # uint8, blocks_bytes() of them
    ycocg: bool = False         # its colour is scaled YCoCg (HAP Q), for the shader to turn into RGB


def blocks_bytes(fmt, size):
    """The bytes of a picture `size` (w, h) px in `fmt`."""
    return (size[0] + 3) // 4 * ((size[1] + 3) // 4) * BLOCK_BYTES[fmt]


_PROTOS = {
    "glBindBuffer": (None, ctypes.c_uint, ctypes.c_uint),
    "glCompressedTexSubImage2D": (None, ctypes.c_uint, *[ctypes.c_int] * 5, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p),
}
_functions = weakref.WeakKeyDictionary()        # context -> its _PROTOS' functions, or None: it can't take Blocks


def takes_blocks(ctx):
    """Whether PixelUpload can write Blocks on `ctx` (current on this thread): it has the formats,
    and a block of each, tried once, reads back as the colours in it."""
    if ctx not in _functions:
        _functions[ctx] = None
        try:
            if S3TC in ctx.extensions:
                _functions[ctx] = gl_sync.functions(_PROTOS)
            if _functions[ctx] is not None and not _tried(ctx):
                _functions[ctx] = None
        except Exception as e:                  # a driver's refusal: the same answer
            log.info("compressed textures: %s", e)
            _functions[ctx] = None
        if _functions[ctx] is None:
            log.info("no compressed textures here: HAP clips are decoded on the CPU")
    return _functions[ctx] is not None


def _tried(ctx):
    """Whether a red block goes up and reads back red, in each format."""
    red = struct.pack("<HHI", 0xF800, 0xF800, 0)
    for fmt, block, want in ((BC1, red, (255, 0, 0)), (BC3, struct.pack("<BBHI", 128, 128, 0, 0) + red, (255, 0, 0, 128))):
        up = PixelUpload()
        try:
            got = up.write(ctx, Blocks((4, 4), fmt, np.frombuffer(block, np.uint8))).read()
        finally:
            up.release()
        if np.abs(np.frombuffer(got, np.uint8).reshape(16, -1) - np.int16(want)).max() > 1:
            return False
    return True


class PixelUpload:
    """A texture kept across frames, written from (h, w, channels) or (h, w) uint8 pictures or from
    Blocks, top row first as given. A picture of another size, channel count or format makes a new
    texture (and new buffers); `configure(texture)` is called on each new texture (swizzle, filter)."""

    def __init__(self, configure=None):
        self.configure = configure
        self.texture = None
        self._format = None     # the texture's, when it holds Blocks
        self._buffers = []
        self._next = 0

    def write(self, ctx, image):
        """Upload `image` and return the texture it is in."""
        if isinstance(image, Blocks):
            return self._write_blocks(ctx, image)
        if image.dtype != np.uint8:
            raise TypeError(f"a picture to upload is uint8, not {image.dtype}")
        h, w = image.shape[:2]
        c = image.shape[2] if image.ndim == 3 else 1
        t = self._texture(ctx, (w, h), c)
        t.write(self._fill(ctx, np.ascontiguousarray(image)))       # no copy when it already is
        return t

    def _write_blocks(self, ctx, image):
        bind_buffer, write = _functions[ctx]
        t = self._texture(ctx, image.size, 3 if image.format == BC1 else 4, image.format)
        buffer = self._fill(ctx, image.data)
        t.use(ctx.default_texture_unit)         # as moderngl's own write does: bound there, and left so
        bind_buffer(GL_PIXEL_UNPACK_BUFFER, buffer.glo)
        write(GL_TEXTURE_2D, 0, 0, 0, *image.size, image.format, image.data.nbytes, None)
        bind_buffer(GL_PIXEL_UNPACK_BUFFER, 0)
        return t

    def _texture(self, ctx, size, components, fmt=None):
        """The texture for pictures of this size and kind: the one there is, or a new one."""
        t = self.texture
        if t is None or t.size != size or t.components != components or self._format != fmt:
            self.release()
            t = self.texture = ctx.texture(size, components, dtype="f1", internal_format=fmt)
            self._format = fmt
            if self.configure is not None:
                self.configure(t)
        return t

    def _fill(self, ctx, data):
        """The next of the ring's buffers, with `data` in it."""
        if self._next == len(self._buffers):        # made as the ring reaches them: a still keeps one
            self._buffers.append(ctx.buffer(reserve=data.nbytes, dynamic=True))
        buffer = self._buffers[self._next]
        self._next = (self._next + 1) % RING
        buffer.write(data)
        return buffer

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        for b in self._buffers:
            b.release()
        self._buffers = []
        self._next = 0
