"""Writes lumensynth/touchosc/MagicLumenSynth.tosc, the TouchOSC layout for the starter rig (#79).

    python tools/touchosc_layout.py

The layout is made here rather than in TouchOSC's editor so it stays in step with the rig: the
Routers' and the Mixer's choices are read from their manifests. It may be edited in TouchOSC and
saved over this file afterwards; tests/test_lumensynth_touchosc.py checks whatever is shipped.

A .tosc file is zlib-compressed XML. Faders and buttons send their own OSC message (buttons on
the press only, as Triggers fire on any message). A row of choices is a RADIO whose Lua script
(CHOICE_SCRIPT) does the OSC: its tag is "<names|numbers> <address> <choice> ...", one choice
per step; picking a step sends its choice, as a name or a number, and the host's feedback for
that address (a choice's name, a Router input's number) selects the step that matches it.
"""
import json
import os
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lumensynth.touchosc_export import COLOURS  # noqa: E402
from lumensynth.touchosc_export import ROOT_SCRIPT  # noqa: E402
from lumensynth.touchosc_export import SIZE  # noqa: E402
from lumensynth.touchosc_export import button  # noqa: E402
from lumensynth.touchosc_export import fader  # noqa: E402
from lumensynth.touchosc_export import label  # noqa: E402
from lumensynth.touchosc_export import node  # noqa: E402
from lumensynth.touchosc_export import prop  # noqa: E402
from lumensynth.touchosc_export import readout  # noqa: E402
from lumensynth.touchosc_export import row  # noqa: E402

MODULES = os.path.join(ROOT, "lumensynth", "modules")
OUT = os.path.join(ROOT, "lumensynth", "touchosc", "MagicLumenSynth.tosc")
FRAME_RATES = [("60", "60"), ("50", "50"), ("30", "30"), ("25", "25"), ("auto", "Auto")]   # live.RATES, live.AUTO
CLOCK_SOURCES = [("link", "Link"), ("pulse", "Pulse"), ("resolume", "Resolume"), ("rtpmidi", "rtpMIDI"), ("usb_midi", "USB MIDI")]

def manifest(module):
    with open(os.path.join(MODULES, module, "manifest.json")) as f:
        return json.load(f)


def choices(module, param):
    return next(p["choices"] for p in manifest(module)["parameters"] if p["id"] == param)


def router(rid, title, top, colour):
    names = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar"}
    inputs = [("1", "1"), ("2", "2")]   # the rig's Groups, to start; the rows follow the Router's inputs
    return [label(rid + "_title", title, (10, top, 300, 36), 24),
            label(rid + "_program_label", "Program", (10, top + 44, 110, 64)),
            *row(rid + "_program", "numbers", f"/lumensynth/{rid}/program", inputs, (120, top + 44, 250, 64), colour,
                 count=f"/lumensynth/{rid}/inputs"),
            label(rid + "_preview_label", "Preview", (10, top + 116, 110, 64)),
            *row(rid + "_preview", "numbers", f"/lumensynth/{rid}/preview", inputs, (120, top + 116, 250, 64), colour,
                 count=f"/lumensynth/{rid}/inputs"),
            *button(rid + "_take", "Take", f"/lumensynth/{rid}/take", (390, top + 44, 150, 136), colour,
                    pending=f"/lumensynth/{rid}/take/pending"),
            label(rid + "_quantize_label", "Quantize", (560, top + 44, 454, 36)),
            *row(rid + "_quantize", "names", f"/lumensynth/{rid}/quantize",
                 [(c, names.get(c, c)) for c in choices("router", "quantize")], (560, top + 84, 454, 96), colour)]


def mixer(top):
    c = COLOURS["mixer"]
    modes = {"difference_inverted": "Diff inv", "xor": "XOR"}
    return [label("mixer_title", "Mixer", (10, top, 300, 36), 24),
            label("mixer_a", "A", (10, top + 44, 30, 80), 24),
            fader("mixer_crossfade", "/lumensynth/mixer/crossfade", (40, top + 44, 520, 80), c),
            label("mixer_b", "B", (560, top + 44, 30, 80), 24),
            *button("mixer_auto", "Auto", "/lumensynth/mixer/auto", (600, top + 44, 130, 80), c),
            *row("mixer_auto_length", "names", "/lumensynth/mixer/auto_length",
                 [(n, n) for n in choices("mixer", "auto_length")], (740, top + 44, 274, 80), c),
            *row("mixer_mode", "names", "/lumensynth/mixer/mode",
                 [(m, modes.get(m, m.capitalize())) for m in choices("mixer", "mode")], (10, top + 132, 1004, 64), c)]


def clock(top):
    c = COLOURS["clock"]
    return [*button("clock_tap", "Tap", "/lumensynth/tap", (10, top, 200, 56), c),
            label("clock_source_label", "Clock", (220, top, 90, 56)),
            *row("clock_source", "names", "/lumensynth/clock_priority", CLOCK_SOURCES, (310, top, 704, 56), c)]


def frame_rate(top):
    """The frame rate (File > Settings), what the host says it runs at, and the Blackout (#433):
    each press toggles it, and it is red while on."""
    c = COLOURS["clock"]
    return [label("frame_rate_label", "FPS", (10, top, 90, 56)),
            *row("frame_rate", "names", "/lumensynth/frame_rate", FRAME_RATES, (100, top, 500, 56), c),
            readout("fps_readout", "/lumensynth/fps", (610, top, 214, 56), "fps"),
            *button("blackout", "Blackout", "/lumensynth/blackout", (834, top, 180, 56), c, lit=True)]


def layout():
    children = [*router("routera", "Router A", 4, COLOURS["a"]), *router("routerb", "Router B", 196, COLOURS["b"]),
                *mixer(392), *clock(640), *frame_rate(704)]
    root = node("GROUP", "MagicLumenSynth", (0, 0, *SIZE), [prop("color", "c", (0.08, 0.08, 0.09)),
                                                              prop("background", "b", True),
                                                              prop("script", "s", ROOT_SCRIPT)], children=children)
    return "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        f.write(zlib.compress(layout().encode("utf-8"), 9))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
