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
"""
import numpy as np

RING = 3        # pixel buffers a texture: written in turn (2 waits on the GPU now and then)


class PixelUpload:
    """A texture kept across frames, written from (h, w, channels) or (h, w) uint8 pictures, top
    row first as given. A picture of another size or channel count makes a new texture (and new
    buffers); `configure(texture)` is called on each new texture (swizzle, filter)."""

    def __init__(self, configure=None):
        self.configure = configure
        self.texture = None
        self._buffers = []
        self._next = 0

    def write(self, ctx, image):
        """Upload `image` and return the texture it is in."""
        if image.dtype != np.uint8:
            raise TypeError(f"a picture to upload is uint8, not {image.dtype}")
        h, w = image.shape[:2]
        c = image.shape[2] if image.ndim == 3 else 1
        t = self.texture
        if t is None or t.size != (w, h) or t.components != c:
            self.release()
            t = self.texture = ctx.texture((w, h), c, dtype="f1")
            if self.configure is not None:
                self.configure(t)
        if self._next == len(self._buffers):        # made as the ring reaches them: a still keeps one
            self._buffers.append(ctx.buffer(reserve=w * h * c, dynamic=True))
        buffer = self._buffers[self._next]
        self._next = (self._next + 1) % RING
        buffer.write(np.ascontiguousarray(image))   # no copy when it already is
        t.write(buffer)
        return t

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        for b in self._buffers:
            b.release()
        self._buffers = []
        self._next = 0
