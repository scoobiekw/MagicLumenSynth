"""CPU pictures uploaded through pixel buffers (lumensynth/pixel_upload.py): what reaches the
texture is the picture, frame after frame round the ring, across size and channel changes, as
compressed blocks too, and through a CpuReceiver (its swizzle, its taps, its release). Skips without
an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import pixel_upload  # noqa: E402
from lumensynth.pixel_upload import BC1  # noqa: E402
from lumensynth.pixel_upload import BC3  # noqa: E402
from lumensynth.pixel_upload import Blocks  # noqa: E402
from lumensynth.pixel_upload import PixelUpload  # noqa: E402
from lumensynth.pixel_upload import blocks_bytes  # noqa: E402
from lumensynth.pixel_upload import takes_blocks  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def picture(w, h, c, seed):
    return np.random.default_rng(seed).integers(0, 256, (h, w, c), dtype=np.uint8)


def read(texture):
    w, h = texture.size
    return np.frombuffer(texture.read(), np.uint8).reshape(h, w, texture.components)


def test_each_frame_round_the_ring_reaches_the_texture(ctx):
    up = PixelUpload()
    for n in range(2 * pixel_upload.RING + 1):
        image = picture(7, 5, 3, n)                 # 21-byte rows: unaligned, as BGR can be
        t = up.write(ctx, image)
        assert t.size == (7, 5) and t.components == 3
        assert (read(t) == image).all()
        assert len(up._buffers) == min(n + 1, pixel_upload.RING)     # made as the ring reaches them
    up.release()
    assert up.texture is None and up._buffers == []


def test_a_picture_that_isnt_uint8_is_refused(ctx):
    up = PixelUpload()
    with pytest.raises(TypeError):
        up.write(ctx, np.zeros((2, 2, 4), np.uint16))
    up.release()


def test_a_new_size_or_channel_count_makes_a_new_texture(ctx):
    seen = []
    up = PixelUpload(seen.append)
    first = up.write(ctx, picture(4, 4, 4, 0))
    assert up.write(ctx, picture(4, 4, 4, 1)) is first and seen == [first]
    image = picture(6, 3, 4, 2)
    bigger = up.write(ctx, image)
    assert bigger is not first and bigger.size == (6, 3) and (read(bigger) == image).all()
    image = picture(6, 3, 3, 3)
    bgr = up.write(ctx, image)
    assert bgr.components == 3 and (read(bgr) == image).all() and seen == [first, bigger, bgr]
    up.release()


def test_a_picture_that_isnt_contiguous_goes_up_whole(ctx):
    rows = picture(10, 4, 4, 4)
    image = rows[:, :6]                             # NDI's way: rows wider than the picture
    assert not image.flags["C_CONTIGUOUS"]
    up = PixelUpload()
    assert (read(up.write(ctx, image)) == image).all()
    up.release()


def red_blocks(size, fmt, red):
    """A picture of one red (0..31), at half alpha in BC3, as the card's blocks."""
    block = (bytes([128, 128]) + bytes(6) if fmt == BC3 else b"") + (red << 11).to_bytes(2, "little") * 2 + bytes(4)
    return Blocks(size, fmt, np.frombuffer(block * (blocks_bytes(fmt, size) // len(block)), np.uint8))


def test_blocks_round_the_ring_and_between_pictures_reach_the_texture(ctx):
    if not takes_blocks(ctx):
        pytest.skip("no compressed textures here")
    seen = []
    up = PixelUpload(seen.append)
    for n in range(2 * pixel_upload.RING + 1):
        t = up.write(ctx, red_blocks((10, 7), BC3, 4 * n + 1))              # not a multiple of 4
        assert t.size == (10, 7) and len(seen) == 1 and len(up._buffers) == min(n + 1, pixel_upload.RING)
        red = 255 * (4 * n + 1) / 31
        assert np.abs(read(t) - np.array([red, 0, 0, 128])).max() <= 1
    image = picture(10, 7, 4, 1)
    assert (read(up.write(ctx, image)) == image).all() and len(seen) == 2       # the same size, not compressed
    opaque = up.write(ctx, red_blocks((10, 7), BC1, 31))
    assert opaque.components == 3 and len(seen) == 3 and (read(opaque) == (255, 0, 0)).all()
    up.release()
    assert up.texture is None and up._buffers == []


class Feed(CpuReceiver):
    swizzle = "BGR1"

    def __init__(self, pictures):
        super().__init__()
        self.pictures = list(pictures)

    def latest(self):
        return self.pictures.pop(0) if self.pictures else None


class Tap:
    def __init__(self):
        self.got = []

    def put(self, image, swizzle):
        self.got.append((image, swizzle))


def test_a_cpu_receiver_uploads_each_new_frame_and_holds_the_last(ctx):
    frames = [picture(8, 6, 3, 10), picture(8, 6, 3, 11), picture(12, 9, 3, 12)]
    feed, tap = Feed(frames), Tap()
    feed.taps = (tap,)
    textures = [feed.texture(ctx) for _ in range(4)]          # the last finds no new frame
    assert textures[0] is textures[1] and textures[2] is textures[3] and textures[2] is not textures[0]
    assert feed.size == (12, 9) and feed.frames == 3
    assert textures[2].swizzle == "BGR1"
    assert (read(textures[2]) == frames[2]).all()             # read() gives the stored bytes, unswizzled
    assert [g[0] for g in tap.got] == frames and {g[1] for g in tap.got} == {"BGR1"}
    feed.release()
    assert feed.size is None and feed._upload is None
    assert feed.texture(ctx) is None                          # released, and nothing new
    feed.pictures = [frames[0]]
    assert (read(feed.texture(ctx)) == frames[0]).all()       # and uploads again after
    feed.release()
