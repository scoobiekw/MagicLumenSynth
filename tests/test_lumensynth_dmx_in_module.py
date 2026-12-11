"""The DMX In module through the headless Host (docs/modulation-sources.md, "DMX in"; #122): a
console's pixel-mapped effect as a Picture. Its service binds the watched universes as one R8
texture, 512 wide and a row each, uploaded only on frames where something changed; its pass maps
channels to pixels: a start channel, 1, 3 or 4 channels a pixel (grey, RGB, RGBW), columns and
rows, in rows or snake order. A map running past channel 512 carries on at channel 1 of the next
universe, never splitting a pixel; an unwatched universe reads black. Levels are display values
(sRGB), read back here the same way, so the numbers are what a performer sees."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

W, H = 8, 4             # the canvas: a 4 x 2 map draws 2 x 2 px blocks


class FakeDmx:
    """What the app's dmx.DmxIn hands the host: take() -> (the watched (protocol, universe)s, a
    (n, 512) uint8 array of their channels in that order, a version that changes with them)."""

    def __init__(self, universes):
        self.keys = list(universes)
        self.rows = np.zeros((len(self.keys), 512), np.uint8)
        self.version = 0
        for key, values in universes.items():
            self.set(key, values)

    def set(self, key, values, start=1):
        self.rows[self.keys.index(key), start - 1:start - 1 + len(values)] = values
        self.version += 1

    def take(self):
        return list(self.keys), self.rows.copy(), self.version


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def srgb(linear):
    c = np.clip(np.asarray(linear, dtype=float), 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def drawn(ctx, dmx, **params):
    """The DMX In's output for `dmx` with `params` (4 columns, 2 rows unless given): (H, W, 3)
    as displayed, 0..255."""
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.dmx = dmx
        host.load_patch({"format": 3, "instances": [{"id": "dmx1", "module": "dmx_in",
                                                     "params": {"columns": 4, "rows": 2, **params}}]})
        host.run_frame()
        out = host.read_output("dmx1")
    assert np.allclose(out[..., 3], 1.0)
    return np.rint(srgb(out[..., :3]) * 255)


def block(img, col, row):
    """The colour of map pixel (col, row): its block's top-left canvas pixel."""
    return img[row * 2, col * 2].tolist()


RGB = [v for i in range(8) for v in (i * 30, 255 - i * 30, 100)]       # pixel i: (30 i, 255 - 30 i, 100)


def test_rgb_pixels_fill_rows_left_to_right_from_the_top(ctx):
    img = drawn(ctx, FakeDmx({("artnet", 0): RGB}))
    assert block(img, 0, 0) == [0, 255, 100]
    assert block(img, 3, 0) == [90, 165, 100]
    assert block(img, 0, 1) == [120, 135, 100]          # pixel 4 starts the second row
    assert block(img, 3, 1) == [210, 45, 100]


def test_snake_runs_every_other_row_right_to_left(ctx):
    img = drawn(ctx, FakeDmx({("artnet", 0): RGB}), order="snake")
    assert block(img, 3, 0) == [90, 165, 100]
    assert block(img, 3, 1) == [120, 135, 100]          # pixel 4 under pixel 3
    assert block(img, 0, 1) == [210, 45, 100]


def test_a_start_channel_and_grey_and_rgbw_pixels(ctx):
    dmx = FakeDmx({("artnet", 0): [0] * 9 + [50, 200]})
    assert block(drawn(ctx, dmx, start=10, channels="mono"), 1, 0) == [200, 200, 200]
    dmx = FakeDmx({("artnet", 0): [10, 20, 30, 40]})
    assert block(drawn(ctx, dmx, channels="rgbw"), 0, 0) == [50, 60, 70]     # white adds to each


def test_a_map_past_channel_512_carries_on_in_the_next_universe_and_an_unwatched_one_is_black(ctx):
    dmx = FakeDmx({("sacn", 1): [0] * 507 + [11, 22, 33, 99, 99], ("sacn", 2): [44, 55, 66, 77, 88, 99]})
    img = drawn(ctx, dmx, protocol="sacn", universe=1, start=508)
    assert block(img, 0, 0) == [11, 22, 33]
    assert block(img, 1, 0) == [44, 55, 66]             # never split: 511-512 are left over
    assert block(img, 2, 0) == [77, 88, 99]
    many = drawn(ctx, dmx, protocol="sacn", universe=1, start=1, channels="mono", columns=64, rows=16)
    assert many[0, 0].tolist() == [0, 0, 0] and many[-1, -1].tolist() == [0, 0, 0]  # 1024 px: universe 2 then 3


def test_another_protocols_universe_isnt_read(ctx):
    img = drawn(ctx, FakeDmx({("sacn", 0): RGB}))          # the module reads Art-Net by default
    assert block(img, 0, 0) == [0, 0, 0]


def test_blocks_are_sharp_unless_smoothing(ctx):
    dmx = FakeDmx({("artnet", 0): RGB})
    sharp = drawn(ctx, dmx)
    assert sharp[0, 0].tolist() == sharp[1, 1].tolist()
    smooth = drawn(ctx, dmx, smoothing=True)
    assert smooth[0, 1].tolist() != smooth[0, 2].tolist() and smooth[0, 1, 0] < smooth[0, 2, 0] < 30


def test_with_no_dmx_it_draws_black(ctx):
    assert drawn(ctx, None).max() == 0


def test_the_texture_is_uploaded_only_when_something_changed(ctx):
    dmx = FakeDmx({("artnet", 0): RGB})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.dmx = dmx
        host.load_patch({"format": 3, "instances": [{"id": "dmx1", "module": "dmx_in", "params": {"columns": 4, "rows": 2}}]})
        host.watch(["dmx1"])                                # it runs every frame
        service = host.service("dmx1", "dmx_in")
        for n in range(3):
            host.set_time(n / 60)
            host.run_frame()
        assert host.status()["ran"] == ["dmx1"]
        assert service.uploads == 1                         # three frames, one upload
        dmx.set(("artnet", 0), [255])
        host.set_time(0.1)
        host.run_frame()
        assert service.uploads == 2
        assert host.read_output("dmx1")[0, 0, 0] == 1.0     # the new level is drawn


def test_a_dmx_in_added_by_a_live_edit_reads_dmx_too(ctx):
    """As the page adds one: a live edit rebuilds the graph, which must still reach the DMX."""
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.dmx = FakeDmx({("artnet", 0): RGB})
        host.load_patch({"format": 3, "instances": []})
        assert host.apply_control_message("/lumensynth/instance/add", ["dmx_in", "dmx1"])
        host.run_frame()
        host.apply_control_message("/lumensynth/dmx1/columns", [4])
        host.apply_control_message("/lumensynth/dmx1/rows", [2])
        host.set_time(10)
        host.run_frame()
        img = np.rint(srgb(host.read_output("dmx1")[..., :3]) * 255)
    assert block(img, 3, 1) == [210, 45, 100]
