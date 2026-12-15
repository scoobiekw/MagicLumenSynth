"""The bundled feature tours of scoobiekw/MagicLumenSynth#167, each checked for the technique it
teaches (patches/README.md): a console's Art-Net pixel map as light, a Full Screen and a Video Out
sending different pictures from one Matrix, the TouchOSC layout playing its tour patch (Blackout
included), a show on every division of the master clock with Takes and an Auto on the bar, and
laser speckle. tests/test_lumensynth_patches.py opens every bundled patch with no device. The GL
tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe)."""
import os
import socket
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import dmx_send  # noqa: E402  (tools/dmx_send.py: a lighting console's stand-in)
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import dmx  # noqa: E402
from lumensynth.measurements import Measurements  # noqa: E402
from lumensynth.modulators import DIVISIONS  # noqa: E402
from test_lumensynth_outputs import FakeScreens  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_patches import no_senders  # noqa: E402
from test_lumensynth_patches import shows  # noqa: E402
from test_lumensynth_touchosc import controls  # noqa: E402
from test_lumensynth_touchosc import rows  # noqa: E402
from test_lumensynth_touchosc import sent  # noqa: E402

LUMA = np.array([0.2126, 0.7152, 0.0722])
BEAT = 0.5                  # seconds at the master clock's 120 BPM
BAR = 4 * BEAT


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def srgb(linear):
    c = np.clip(np.asarray(linear, dtype=float), 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def param(host, instance, pid):
    return next(i for i in host.patch()["instances"] if i["id"] == instance)["params"][pid]


def run(host, t):
    host.set_time(t)
    host.run_frame()


# --- DMX In: a console's pixel map as light

@pytest.fixture
def console():
    """A DMX In listening on loopback for Art-Net universe 0, and a socket to send it from."""
    din = dmx.DmxIn(Measurements(), ports={"artnet": 0, "sacn": 0}, bind="127.0.0.1")
    din.configure({"protocol": "artnet", "universes": [0]})
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    yield din, sock
    sock.close()
    din.close()


def sends(din, sock, channels):
    """Send one ArtDmx packet of universe 0 and wait for DMX In to hold it."""
    sock.sendto(dmx_send.artdmx(0, channels), ("127.0.0.1", din.ports["artnet"]))
    end = time.monotonic() + 2.0
    while list(din.take()[1][0, :len(channels)]) != list(channels):
        assert time.monotonic() < end, "the Art-Net packet never arrived"
        time.sleep(0.01)


def test_a_consoles_art_net_pixel_map_colours_the_rings_and_lights_the_disc(ctx, console):
    """tools/dmx_send.py's 8 x 8 RGB hue sweep, sent as Art-Net: each map pixel is an 8 x 8 px
    block of the DMX In's picture with the channels' colour; the rings take its colour where they
    are (the Mixer's intersect), and the strained disc is lit by it: black while the console
    sends black."""
    din, sock = console
    w = h = 64
    with Host((w, h), ctx=ctx, senders=no_senders) as host:
        host.dmx = din
        host.load_patch(bundled.read("DMX In: a console's pixel map as light"))
        sends(din, sock, [255] * 512)           # white first, so the black below is a packet received
        sends(din, sock, [0] * 512)
        run(host, 0.1)
        assert host.read_output("disc")[..., :3].max() < 0.01
        universe = dmx_send.pixel_map(0.0, 8)[0]
        sends(din, sock, universe)
        run(host, 0.2)
        pixels = np.rint(srgb(host.read_output("dmx")[..., :3]) * 255)
        for row in range(8):
            for col in range(8):
                n = 3 * (8 * row + col)
                assert pixels[8 * row + 4, 8 * col + 4].tolist() == universe[n:n + 3], (row, col)
        lit = host.read_output("dmx")
        rings = host.read_output("on_rings")
        on = rings[..., 3] > 0.9
        assert on.mean() > 0.1
        np.testing.assert_allclose(rings[on][:, :3] / rings[on][:, 3:], lit[on][:, :3], atol=0.02)
        assert host.read_output("disc")[..., :3].max() > 0.1


# --- Full Screen and Video Out side by side

SOURCES = ["fringes", "spiral", "wedge"]                # the Matrix's inputs 1-3


def test_one_matrix_sends_a_projector_and_another_app_different_pictures(ctx):
    """Output 1 to the Full Screen, output 2 to the Video Out: two senders, two pictures. A
    crosspoint changed over OSC lands on the next beat, and then both send input 2."""
    senders, screens = Senders(), FakeScreens()
    with Host((64, 36), ctx=ctx, senders=senders) as host:
        host.sends.screens = screens
        host.load_patch(bundled.read("Outputs: Full Screen and Video Out side by side"))
        run(host, 0.1)
        assert shows(host, ("matrix", "output1"), SOURCES) == 1
        assert shows(host, ("matrix", "output2"), SOURCES) == 2
        projector, apps = host.sent_frame("projector"), host.sent_frame("to_apps")
        assert np.abs(projector.astype(int) - apps.astype(int)).mean() > 5
        assert {"Magic LumenSynth", "Magic LumenSynth Full Screen projector"} <= set(senders.live())
        assert host.apply_control_message("/lumensynth/matrix/output1", [2])
        run(host, 0.3)
        assert shows(host, ("matrix", "output1"), SOURCES) == 1          # waits for the beat
        run(host, 0.6)
        assert shows(host, ("matrix", "output1"), SOURCES) == 2
        np.testing.assert_array_equal(host.sent_frame("projector"), host.sent_frame("to_apps"))


# --- MIDI and OSC: the TouchOSC layout's tour

TOUR = "MIDI and OSC: the TouchOSC layout's tour"


@pytest.fixture
def tour(ctx, tmp_path):
    with Host((32, 24), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(bundled.read(TOUR))
        yield h


def test_every_control_of_the_touchosc_layout_plays_the_tour(tour):
    for _, name, msgs, _, _ in controls():
        for m in (m for m in msgs if m["send"]):
            for value in (m["args"][0] if m["args"] else [None]):
                args = [] if value is None else [value]
                assert tour.apply_control_message(m["path"], args), (name, m["path"], args)
    for address, kind, choices in rows():
        for choice in choices:
            assert tour.apply_control_message(address, [sent(kind, choice)]), (address, choice)
    fed = dict(tour.controls())
    for _, name, msgs, _, _ in controls():
        for m in (m for m in msgs if m["receive"]):
            assert m["path"] in fed, (name, m["path"])
    assert fed["/lumensynth/routera/inputs"] == fed["/lumensynth/routerb/inputs"] == [3]    # three Looks each


def test_router_b_takes_on_the_bar_and_blackout_fades_the_output_and_back(tour):
    run(tour, 0.1)
    assert tour.sent_frame("output1")[..., :3].max() > 0
    assert tour.apply_control_message("/lumensynth/routerb/take", [])
    run(tour, BAR - 0.1)
    assert param(tour, "routerb", "program") == 1                         # next_bar: not yet
    run(tour, BAR + 0.1)
    assert (param(tour, "routerb", "program"), param(tour, "routerb", "preview")) == (2, 1)
    assert tour.apply_control_message("/lumensynth/blackout", [1])
    run(tour, BAR + 0.1 + 4 * BEAT)                                      # File > Settings' 4 beats
    assert tour.sent_frame("output1")[..., :3].max() == 0
    assert tour.read_output("mixer")[..., :3].max() > 0                  # the patch plays on
    assert tour.apply_control_message("/lumensynth/blackout", [0])
    run(tour, BAR + 0.1 + 8 * BEAT)
    assert tour.sent_frame("output1")[..., :3].max() > 0


def test_a_mixer_preset_saved_and_recalled_and_a_look_swapped_over_osc(tour):
    assert tour.apply_control_message("/lumensynth/mixer/mode", ["difference"])
    assert tour.apply_control_message("/lumensynth/mixer/preset/save", ["Difference"])
    assert tour.apply_control_message("/lumensynth/mixer/preset/recall", ["Default"])
    assert param(tour, "mixer", "mode") == "alpha"
    assert tour.apply_control_message("/lumensynth/mixer/preset/recall", ["Difference"])
    assert param(tour, "mixer", "mode") == "difference"
    assert tour.apply_control_message("/lumensynth/group1/swap", ["Spirals"])
    assert next(g for g in tour.patch()["groups"] if g["id"] == "group1")["library"]["name"] == "Spirals"


# --- Clock: a show synced to the beat

SHOW = "Clock: a show synced to the beat"
PLAIN = [d for d in DIVISIONS if not d.endswith(("dotted", "triplet"))]


def test_the_show_has_an_lfo_on_every_division_and_loops_every_16_bars(ctx):
    doc = bundled.read(SHOW)
    rates = [m["rate"] for i in doc["instances"] for m in (i.get("mods") or {}).values() if m.get("sync")]
    assert sorted(rates, key=DIVISIONS.index) == PLAIN                   # 1/16 of a beat to 16 bars, once each
    with Host((64, 64), ctx=ctx, senders=no_senders) as host:
        host.load_patch(doc)
        run(host, 1.3)
        first = host.read_output("kaleido")
        run(host, 1.3 + BEAT / 3)
        assert np.abs(host.read_output("kaleido") - first).max() > 0.05
        run(host, 1.3 + 16 * BAR)
        np.testing.assert_allclose(host.read_output("kaleido"), first, atol=1e-3)


def test_takes_and_the_auto_wait_for_the_bar_and_the_auto_fades_over_it(ctx):
    with Host((32, 32), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read(SHOW))
        run(host, 0.3)
        for address in ("/lumensynth/deck_a/take", "/lumensynth/deck_b/take", "/lumensynth/mixer/auto"):
            assert host.apply_control_message(address, [])
        run(host, BAR - 0.1)
        assert [param(host, d, "program") for d in ("deck_a", "deck_b")] == [1, 1]
        assert param(host, "mixer", "crossfade") == 0.0
        run(host, BAR + 0.05)
        assert [param(host, d, "program") for d in ("deck_a", "deck_b")] == [2, 2]
        run(host, BAR + 2 * BEAT)
        assert param(host, "mixer", "crossfade") == pytest.approx(0.5, abs=0.03)
        run(host, 2 * BAR + 0.05)
        assert param(host, "mixer", "crossfade") == 1.0


# --- Laser speckle

SPECKLE = "Laser speckle: a rough surface in a laser's light"


def contrast(picture):
    lum = picture[..., :3] @ LUMA
    return lum.std() / lum.mean()


def test_a_rough_surface_speckles_in_a_lasers_light_and_washes_out_in_white_light(ctx):
    """The surface's random path, 3 to 5 um, gives every grain of the laser's picture its own
    brightness (speckle: contrast near that of a random phase's); white light's coherence is
    far shorter than that, so the same surface shows an even grey."""
    with Host((256, 256), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read(SPECKLE))
        run(host, 0.5)
        assert host.status()["errors"] == {}
        laser, white = host.read_output("laser"), host.read_output("white")
        assert contrast(laser) > 0.35
        assert contrast(white) < 0.05


def surface(host, t):
    run(host, t)
    return host.read_output("surface")


@pytest.mark.parametrize("boil, moves", [(0.3, True), (0.0, False)])
def test_the_surface_boils_so_the_speckle_shimmers_and_holds_still_at_boil_0(ctx, boil, moves):
    """Boil glides a share of each grain's height on to a new random one every second (the
    shader's TIME), with no jump where one second's surface hands over to the next."""
    doc = bundled.read(SPECKLE)
    next(i for i in doc["instances"] if i["id"] == "surface")["params"]["boil"] = boil
    with Host((128, 128), ctx=ctx, senders=no_senders) as host:
        host.load_patch(doc)
        before = surface(host, 0.5)
        changed = np.abs(surface(host, 1.5) - before).mean()
        seam = np.abs(surface(host, 1.999) - surface(host, 2.001)).max()
    assert (changed > 0.01) == moves
    assert seam < 0.01
