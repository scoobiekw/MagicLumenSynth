"""HAP clips handed to the card as the compressed textures they are (lumensynth/hap.py,
pixel_upload.Blocks): the same picture FFmpeg decodes, for each kind of HAP and each way its frames
are packed, at any size; played in any direction; and FFmpeg's decode wherever they can't be.

The clips are written by tests/hap_clips.py. The picture tests go through the headless Host and
skip without an OpenGL 3.3 context, or where the card takes no compressed textures."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hap_clips  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import hap  # noqa: E402
from lumensynth import media  # noqa: E402
from lumensynth import pixel_upload  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402

CARD_KINDS = ("hap", "hap_alpha", "hap_q")
PACKINGS = [dict(packing="snappy", chunks=4), dict(packing="snappy", chunks=0), dict(packing="none", chunks=0),
            dict(packing="none", chunks=3), dict(packing="mixed", chunks=5), dict(packing="snappy", chunks=4, offsets=True),
            dict(packing="snappy", chunks=1, long=True)]
# How far, of 255, a card's picture of random bits may lie from FFmpeg's. A card makes a block's in-between
# colours from its two ends with weights of its own, a fiftieth of the way between them off on NVIDIA's (6 at most
# here, where the ends are as far apart as they go; HAP Q adds up three such). In a real clip they lie close.
LEVELS = {"hap": 8, "hap_alpha": 8, "hap_q": 14}


# ---------------------------------------------------------------- reading a frame

@pytest.mark.parametrize("kind", CARD_KINDS)
@pytest.mark.parametrize("how", PACKINGS, ids=lambda how: "-".join(map(str, how.values())))
def test_a_frames_blocks_come_out_as_they_went_in(kind, how):
    size = (64, 36)
    blocks = hap_clips.noise(size, kind)
    packet = hap_clips.packet(blocks, kind, **how)
    assert hap.readable(packet)
    got = hap.blocks(packet, size)
    assert got.data.tobytes() == blocks and got.size == size
    assert got.format == (pixel_upload.BC1 if kind == "hap" else pixel_upload.BC3) and got.ycocg == (kind == "hap_q")


def test_a_damaged_frame_is_damaged_and_nothing_worse():
    """Cut short anywhere, or with any byte of its tables or its data changed, a frame either reads (its
    colours wrong) or is Damaged."""
    size, rng = (32, 16), np.random.default_rng(1)
    for how in PACKINGS:
        packet = hap_clips.packet(hap_clips.solid(size, "hap_alpha", 9), "hap_alpha", **how)
        for cut in range(len(packet)):
            with pytest.raises(hap.Damaged):
                hap.blocks(packet[:cut], size)
        for at in range(min(len(packet), 120)):
            bad = bytearray(packet)
            bad[at] ^= int(rng.integers(1, 256))
            try:
                assert len(hap.blocks(bytes(bad), size).data) == 32 * 16
            except hap.Damaged:
                pass
        with pytest.raises(hap.Damaged):
            hap.blocks(packet, (64, 16))            # a frame of another size


def q_alpha():
    """A HAP Q Alpha frame, 16 x 8 px: a HAP Q texture, and its alpha (99) in a second."""
    color = hap_clips.packet(hap_clips.solid((16, 8), "hap_q", 3, 128), "hap_q", chunks=0)
    return hap_clips.section(0x0D, color + hap_clips.section(0xA1, (bytes([99, 99]) + bytes(6)) * 8))


def test_kinds_it_cant_hand_over_arent_readable(monkeypatch):
    blocks = hap_clips.solid((16, 8), "hap_alpha", 3)
    assert not hap.readable(hap_clips.packet(blocks, "hap_r")) and not hap.readable(q_alpha())
    assert not hap.readable(b"") and not hap.readable(b"not a HAP frame")
    monkeypatch.setattr(hap, "snappy", None)                                                # no cramjam here
    assert not hap.readable(hap_clips.packet(blocks)) and not hap.readable(hap_clips.packet(blocks, packing="mixed"))
    assert hap.readable(hap_clips.packet(blocks, packing="none"))


# ---------------------------------------------------------------- a clip's frames

SIZE, FRAMES, FPS = (16, 8), 20, 10


def reds(path, kind="hap_alpha", damaged=()):
    """A clip whose frame n is red n + 1 (of 31); the frames in `damaged` are cut short."""
    packets = [hap_clips.packet(hap_clips.solid(SIZE, kind, n + 1), kind) for n in range(FRAMES)]
    for n in damaged:
        packets[n] = packets[n][:-9]
    return hap_clips.write(path, packets, SIZE, kind, FPS)


def number(frame):
    """Which frame of reds() it is, from its Blocks or its RGBA."""
    if isinstance(frame, pixel_upload.Blocks):
        return (int(frame.data[9 if frame.format == pixel_upload.BC3 else 1]) >> 3) - 1
    return (int(frame[0, 0, 0]) >> 3) - 1


def test_any_frame_reads_in_any_order_as_the_blocks_in_the_file(tmp_path):
    m = media.open_media(reds(tmp_path / "clip.mov"), wait=True, blocks=True)
    assert m.error is None and m.blocks and m.intra and (m.codec, m.size, m.frames) == ("HAP", SIZE, FRAMES)
    order = [0, 1, 2, 19, 18, 17, 3, 11, 12, 0, 19]
    got = [m.frame(n) for n in order]
    assert all(isinstance(f, pixel_upload.Blocks) for f in got) and [number(f) for f in got] == order
    m.close()


def test_without_blocks_asked_for_a_clip_reads_as_rgba(tmp_path):
    m = media.open_media(reds(tmp_path / "clip.mov"), wait=True)
    assert not m.blocks and m.frame(4).shape == (8, 16, 4) and number(m.frame(4)) == 4
    m.close()


def test_a_frame_that_doesnt_read_is_left_to_ffmpeg_and_the_ones_after_it_arent(tmp_path, monkeypatch):
    m = media.open_media(reds(tmp_path / "clip.mov"), wait=True, blocks=True)
    blocks = hap.blocks

    def choosy(packet, size):
        got = blocks(packet, size)
        if number(got) in (5, 6, 9):
            raise hap.Damaged("as if")
        return got
    monkeypatch.setattr(hap, "blocks", choosy)
    order = [4, 5, 6, 7, 8, 9, 8, 7, 6, 5, 4, 5, 7]
    got = [m.frame(n) for n in order]
    assert [number(f) for f in got] == order
    assert [n for n, f in zip(order, got) if not isinstance(f, pixel_upload.Blocks)] == [5, 6, 9, 6, 5, 5]
    m.close()


def test_a_clip_of_a_kind_it_cant_hand_over_is_ffmpegs(tmp_path):
    path = hap_clips.write(tmp_path / "qa.mov", [q_alpha()] * 3, SIZE, "hap_q_alpha")
    m = media.open_media(path, wait=True, blocks=True)
    assert m.error is None and not m.blocks and m.frame(1).shape == (8, 16, 4) and (m.frame(2)[..., 3] == 99).all()
    m.close()


def test_only_a_hap_clip_counts_as_blocks(tmp_path):
    """A folder of images stays RGBA on a card that takes blocks, and its cache counts it so."""
    image = pytest.importorskip("PIL.Image")
    for n in range(3):
        image.new("RGB", SIZE, (40 * n, 0, 0)).save(tmp_path / f"{n}.png")
    m = media.open_media(str(tmp_path), wait=True, blocks=True)
    assert m.kind == "sequence" and not m.blocks and m.frame_bytes == m.frame(1).nbytes
    m.close()


def test_more_of_a_clips_frames_are_kept_as_blocks_than_as_rgba():
    m = media.Media("4K")
    m.size = (3840, 2160)
    m.ready.set()
    m.error = "not a file"                          # the Player ends at once: only its sums are wanted
    player = media.Player(m)
    assert player._capacity() == 8
    m.blocks = True
    assert player._capacity() == 32
    player.stop()


# ---------------------------------------------------------------- its picture, through the Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def card(ctx):
    if not pixel_upload.takes_blocks(ctx):
        pytest.skip("no compressed textures here")
    return ctx


def load(host, path, **params):
    host.load_patch({"format": 3, "instances": [{"id": "m1", "name": "Media 1", "module": "media",
                                                 "params": {"file": str(path), **params}}], "wires": []})
    host.watch(["m1"])
    run(host, 0.0)
    s = service(host)
    s.media.ready.wait(5)
    return s


def service(host):
    return next(s for s in host.graph.instances["m1"].services if isinstance(s, MediaService))


def run(host, t):
    host.set_time(t)
    host.run_frame()


def until(host, t, done, seconds=5.0):
    """Run frames at time t until done(the output)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run(host, t)
        out = host.read_output("m1")
        if done(out):
            return out
        time.sleep(0.003)
    raise AssertionError("it never showed")


def levels(out):
    """An output (linear, premultiplied) as the sRGB levels and straight alpha it came from."""
    a = out[..., 3:]
    v = np.divide(out[..., :3], a, out=np.zeros_like(out[..., :3]), where=a > 0)
    rgb = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)
    return np.concatenate([rgb, a], axis=2) * 255


def shown(ctx, path, size, blocks, monkeypatch, **params):
    """A clip's first frame on a canvas `size`, its upload compressed or (not blocks) RGBA."""
    with monkeypatch.context() as patch, Host(size, ctx=ctx) as host:
        if not blocks:
            patch.setattr(pixel_upload, "takes_blocks", lambda ctx: False)
        s = load(host, path, playing=False, **params)
        out = until(host, 0.0, lambda out: s.uploaded is not None).copy()
        assert s.media.blocks == blocks and s.pixels._format == (None if not blocks else s.player.latest()[1].format)
        return out


def apart(a, b):
    """How far two outputs are apart where they show, in levels of 255: (mean, largest)."""
    a, b = levels(a), levels(b)
    d = np.abs(a - b)[(a[..., 3] > 64) & (b[..., 3] > 64)]
    return d.mean(), d.max()


@pytest.mark.parametrize("kind", CARD_KINDS)
@pytest.mark.parametrize("size", [(64, 36), (62, 35), (61, 46)])        # the last two: blocks that hang over the edges
def test_the_card_shows_what_ffmpeg_decodes(card, tmp_path, monkeypatch, kind, size):
    path = hap_clips.write(tmp_path / "clip.mov", [hap_clips.packet(hap_clips.noise(size, kind), kind)] * 2, size, kind)
    mean, largest = apart(*(shown(card, path, size, blocks, monkeypatch) for blocks in (True, False)))
    assert mean <= 1.5 and largest <= LEVELS[kind]


@pytest.mark.parametrize("fit", ["fit", "fill", "stretch", "native"])
@pytest.mark.parametrize("canvas", [(96, 54), (40, 70)])
def test_it_lies_on_a_canvas_of_another_size_as_it_did(card, tmp_path, monkeypatch, fit, canvas):
    size = (64, 48)
    rows = [hap_clips.solid((64, 4), "hap_alpha", 2 * y + 4, 255 - 15 * y) for y in range(12)]      # top dark and solid
    path = hap_clips.write(tmp_path / "clip.mov", [hap_clips.packet(b"".join(rows))] * 2, size)
    new, old = (shown(card, path, canvas, blocks, monkeypatch, fit=fit) for blocks in (True, False))
    assert np.abs(new - old).max() <= 0.01
    column = new[:, canvas[0] // 2, 3]
    there = column[column > 0]
    assert there[0] > there[-1] and len(there) > canvas[1] // 4         # its solid end at the top


@pytest.mark.parametrize("canvas", [(96, 54), (45, 30)])
def test_hap_q_scaled_is_the_picture_scaled(card, tmp_path, monkeypatch, canvas):
    """Its blocks' colours have a scale each, so its texels must be RGB before they are blended."""
    size = (64, 36)
    path = hap_clips.write(tmp_path / "q.mov", [hap_clips.packet(hap_clips.noise(size, "hap_q"), "hap_q")] * 2, size, "hap_q")
    mean, largest = apart(*(shown(card, path, canvas, blocks, monkeypatch) for blocks in (True, False)))
    assert mean <= 1.5 and largest <= LEVELS["hap_q"]


def test_a_colour_of_hap_q_is_the_colour_it_was(card, tmp_path, monkeypatch):
    """Worked by hand: Y 128 and, at scale 1, Co 198 - 128 = 70 and Cg 130 - 128 = 2, so red is Y + Co - Cg,
    green Y + Cg and blue Y - Co - Cg."""
    color = ((24 << 11) | (32 << 5)).to_bytes(2, "little") * 2 + bytes(4)      # 198 and 130, in 5 and 6 bits
    path = hap_clips.write(tmp_path / "q.mov", [hap_clips.packet((bytes([128, 128]) + bytes(6) + color) * 8, "hap_q")] * 2, SIZE, "hap_q")
    out = levels(shown(card, path, SIZE, True, monkeypatch))
    assert out[3, 5] == pytest.approx([128 + 70 - 2, 128 + 2, 128 - 70 - 2, 255], abs=1.5)


# ---------------------------------------------------------------- playing it

def red(out):
    """Which frame of reds() an output shows, or None for none."""
    return None if out[4, 8, 3] == 0 else round(levels(out)[4, 8, 0] / 255 * 31) - 1


@pytest.fixture
def host(card):
    with Host(SIZE, ctx=card) as h:
        yield h


def test_it_plays_forwards_and_backwards_at_any_speed_and_scrubs(host, tmp_path):
    s = load(host, reds(tmp_path / "clip.mov"))
    until(host, 0.0, lambda out: red(out) == 0)
    assert s.media.blocks
    until(host, 0.55, lambda out: red(out) == 5)
    host.apply_control_message("/lumensynth/m1/speed", [-2])
    until(host, 0.7, lambda out: red(out) == 2)                 # 0.55 - 0.3 s
    host.apply_control_message("/lumensynth/m1/speed", [0.5])
    until(host, 1.1, lambda out: red(out) == 4)                 # 0.25 + 0.2 s
    host.apply_control_message("/lumensynth/m1/scrub", [0.77])
    until(host, 1.1, lambda out: red(out) == 15)
    host.apply_control_message("/lumensynth/m1/restart", [])
    until(host, 1.1, lambda out: red(out) == 0)
    assert s.report()["error"] is None and not host.graph.errors


@pytest.mark.parametrize("speed", [1, -1])
def test_it_loops_without_a_frame_from_anywhere_else(host, tmp_path, speed):
    s = load(host, reds(tmp_path / "clip.mov"), speed=speed)
    first = 0 if speed > 0 else FRAMES - 1
    until(host, 0.0, lambda out: red(out) == first)
    for n in range(1, 2 * FRAMES + 5):
        t = (n + 0.5) / FPS
        want = service(host).media.index_at((t if speed > 0 else -t) % 2.0)
        deadline = time.monotonic() + 5
        while not s.player.ready(want) and time.monotonic() < deadline:
            time.sleep(0.002)
            s.player.want(want, speed, first)
        run(host, t)
        assert red(host.read_output("m1")) == want              # the first try, round the loop too


def test_following_the_show_it_is_where_the_show_is(host, tmp_path):
    load(host, reds(tmp_path / "clip.mov"), follow=True, start_at=10.0)
    host.apply_control_message("/lumensynth/transport/locate", [11.25])
    until(host, 0.1, lambda out: red(out) == 12)
    host.apply_control_message("/lumensynth/transport/locate", [10.3])
    until(host, 0.1, lambda out: red(out) == 3)


def test_a_live_edit_keeps_its_picture(host, tmp_path):
    """HAP Q's colour needs the shader to know what it is: a new service is told too."""
    path = hap_clips.write(tmp_path / "q.mov", [hap_clips.packet(hap_clips.noise(SIZE, "hap_q"), "hap_q")] * 2, SIZE, "hap_q")
    s = load(host, path, playing=False)
    before = until(host, 0.0, lambda out: s.uploaded is not None).copy()
    host.apply_edits([{"op": "add_instance", "instance": {"id": "new", "module": "solid"}}])
    run(host, 0.1)
    run(host, 0.2)
    assert service(host).ycocg and (host.read_output("m1") == before).all()


def test_a_damaged_frame_says_so_and_the_rest_play(host, tmp_path):
    s = load(host, reds(tmp_path / "clip.mov", damaged=[3]))
    for n in (2, 4, 9):
        until(host, (n + 0.5) / FPS, lambda out, n=n: red(out) == n)
    assert s.media.blocks and s.report()["error"].startswith("frame 3: ")


def test_a_card_that_takes_none_plays_it_all_the_same(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(pixel_upload, "takes_blocks", lambda ctx: False)
    with Host(SIZE, ctx=ctx) as host:
        s = load(host, reds(tmp_path / "clip.mov"))
        until(host, 0.55, lambda out: red(out) == 5)
        assert not s.media.blocks and s.report()["error"] is None


# ---------------------------------------------------------------- whether a card takes them

class Cardless:
    """A context whose card hasn't the formats."""
    extensions = frozenset()


def test_a_card_without_the_formats_takes_none():
    assert not pixel_upload.takes_blocks(Cardless())


def test_a_card_that_shows_a_wrong_colour_takes_none(ctx, monkeypatch):
    if pixel_upload.S3TC not in ctx.extensions:
        pytest.skip("no compressed textures here")
    monkeypatch.setattr(pixel_upload, "_functions", type(pixel_upload._functions)())
    monkeypatch.setattr(pixel_upload.gl_sync, "functions", lambda protos: (lambda *a: None, lambda *a: None))     # a driver that does nothing
    assert not pixel_upload.takes_blocks(ctx)
    monkeypatch.setattr(pixel_upload, "_functions", type(pixel_upload._functions)())
    monkeypatch.setattr(pixel_upload.gl_sync, "functions", lambda protos: None)                                    # or has no such functions
    assert not pixel_upload.takes_blocks(ctx)
