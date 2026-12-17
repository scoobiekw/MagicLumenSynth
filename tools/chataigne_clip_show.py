"""Writes the clip show (scoobiekw/MagicLumenSynth#612): a 90-second Chataigne demo, chased by
LTC, that plays four short clips through a few Effects on a timeline. docs/chataigne.md, "The
clip show", says how to run it.

    python tools/chataigne_clip_show.py            the patch, the Chataigne project, the LTC file
    python tools/chataigne_clip_show.py --clips    the clips too (needs ffmpeg on the PATH)

It writes:
- patches/clip_show.json, the bundled patch "Clip show": four Media clips, two to each of two
  Bus Routers (Deck A, Deck B), into a Mixer, then Geometry, Kaleidoscope, Twirl, RGB Shift,
  Blur and Color, into a Viewer (Show). The Effects other than Geometry and Color start at
  Mix 0 (Blur at Amount 0), where they cost nothing (graph.py, "An Effect at rest"); the
  timeline brings each in for its turn, so at most two run at once and the patch stays cheap;
- patches/media/clip_show_*.mp4, the clips: 6 s loops at 640 x 360, 25 fps, made by ffmpeg's
  geq filter from formulas periodic in 6 s (so they loop without a seam), H.264 with a keyframe
  each second (a locate seeks fast). Made here, so they carry no licence but the project's. Only
  with --clips: ffmpeg's encoder can change their bytes from version to version, so the test
  checks what they are, not their bytes;
- docs/chataigne/clip-show-ltc-25fps.wav, LTC at 25 fps from 00:00:00:00 for LTC_LENGTH s (the
  show and a tail), 16 kHz, 8-bit mono (small: LTC needs no more), 6 dB under full scale;
- docs/chataigne/MagicLumenSynth-clip-show.noisette, the Chataigne project: an OSC module
  sending to the app on this computer (as tools/chataigne_show.py's), a Sound Card module
  decoding LTC at 25 fps, and one sequence, "Clip show", LENGTH s at 50 fps, chasing the Sound
  Card's LTC (Receive, tolerance 0.05 s). Its Cues layer (Trigger) fires Takes, Preset recalls
  and the Transport, each cue first locating the app's Transport to its time, playing it and
  having the clips follow it, so a jump of the LTC (which skips the cues it passes) brings the
  clips along at the next cue, at most 12 s on; the End cue lets the clips loop on their own
  again. Its Mapping layers move the Effects
  at their /now addresses, so each value lands as drawn (no glide).

The show starts at LEAD_IN s, not 0: LTC takes a moment to lock, and a cue at 0 s could pass
before the sequence starts. tests/test_lumensynth_chataigne_clip_show.py checks that every
message the project sends is one the patch answers, and that the files are what this writes.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chataigne_show as base  # noqa: E402
from chataigne_show import p  # noqa: E402
from chataigne_show import view  # noqa: E402

ROOT = base.ROOT
PATCH = os.path.join(ROOT, "patches", "clip_show.json")
MEDIA = "media"                         # the clips' folder, beside the bundled patches
PROJECT = os.path.join(ROOT, "docs", "chataigne", "MagicLumenSynth-clip-show.noisette")
LTC_FILE = os.path.join(ROOT, "docs", "chataigne", "clip-show-ltc-25fps.wav")

LENGTH = 90.0                           # the sequence, in seconds
LEAD_IN = 2.0                           # black, while the LTC locks
LTC_LENGTH = 95.0                       # the LTC file: the show and a tail
LTC_FPS = 25
LTC_RATE = 16000                        # samples a second: 8 a bit at 25 fps (80 bits a frame)
FPS = 50                                # the sequence's frames a second: the Mappings' send rate

# ---------------------------------------------------------------- the clips
CLIP_SIZE, CLIP_FPS, CLIP_SECONDS = (640, 360), 25, 6.0
_W = f"(2*PI*T/{CLIP_SECONDS:g})"       # a turn every CLIP_SECONDS: periodic, so the loop has no seam
_D = "hypot(X-320,Y-180)"
CLIPS = {   # id: (file, the geq formulas for r, g, b; 0..255)
    "clip1": ("clip_show_plasma.mp4", (
        f"128+127*sin(X/37+2*sin(Y/53+{_W})+{_W})",
        f"128+127*sin(Y/29-{_W}+2*cos(X/61))",
        f"128+127*sin((X+Y)/45+2*{_W})")),
    "clip2": ("clip_show_rings.mp4", (
        f"128+127*sin({_D}/9-2*{_W})",
        f"70+60*sin({_D}/23-{_W})",
        f"40+30*cos({_D}/31+{_W})")),
    "clip3": ("clip_show_moire.mp4", (
        f"20+100*(1+sin((X*0.94+Y*0.34)/6-3*{_W}))*(0.5+0.5*sin((X*0.94-Y*0.34)/6+3*{_W}))",
        f"20+40*(1+sin(Y/40+{_W}))",
        f"40+100*(1+sin((X*0.94-Y*0.34)/6+3*{_W}))*(0.5+0.5*sin((X*0.94+Y*0.34)/6-3*{_W}))")),
    "clip4": ("clip_show_cells.mp4", (
        f"30+50*(1+sin(X/21+{_W})*sin(Y/21-{_W}))",
        f"60+90*(1+sin(X/21+{_W})*sin(Y/21-{_W}))*(0.5+0.5*sin({_D}/40-{_W}))",
        f"90+80*(1+cos(X/33-2*{_W})*cos(Y/33+{_W}))")),
}
CLIP_BUDGET = 400_000                   # bytes a clip, at most (the test checks)


def clip_path(cid):
    return os.path.join(ROOT, "patches", MEDIA, CLIPS[cid][0])


def make_clip(cid, ffmpeg="ffmpeg"):
    name, (r, g, b) = CLIPS[cid]
    w, h = CLIP_SIZE
    src = (f"color=c=black:s={w}x{h}:r={CLIP_FPS}:d={CLIP_SECONDS:g},format=rgb24,"
           f"geq=r='{r}':g='{g}':b='{b}',format=yuv420p")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", src, "-c:v", "libx264", "-preset", "slow",
                    "-crf", "26", "-g", str(CLIP_FPS), "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an",
                    "-map_metadata", "-1", clip_path(cid)], check=True)


# ---------------------------------------------------------------- the patch
NAME = "Clip show: four clips on a Chataigne timeline"
DESCRIPTION = ("Four short clips on two Bus Routers into a Mixer, then Geometry, Kaleidoscope, Twirl, RGB Shift, "
               "Blur and Color: the demo docs/chataigne.md's clip show drives from a Chataigne timeline chasing "
               "LTC. On its own, the clips loop: raise an Effect's Mix to see it.")


def _inst(iid, module, name, **params):
    return {"id": iid, "module": module, "name": name, **({"params": params} if params else {})}


def patch():
    clips = [_inst(cid, "media", f"Clip {i + 1}", file=f"{MEDIA}/{CLIPS[cid][0]}", fit="fill")
             for i, cid in enumerate(CLIPS)]
    chain = [("mixer", "mixer", "Mixer", {"crossfade": 0.0}),
             ("geometry", "geometry", "Geometry", {"edge": "mirror"}),
             ("kaleidoscope", "kaleidoscope", "Kaleidoscope", {"segments": 8, "mix": 0.0}),
             ("twirl", "twirl", "Twirl", {"radius": 0.8, "mix": 0.0}),
             ("rgb_shift", "rgb_shift", "RGB Shift", {"distance_r": 0.02, "distance_g": 0.02, "distance_b": 0.02,
                                                       "mix": 0.0}),
             ("blur", "blur", "Blur", {"amount": 0.0}),
             ("colour", "color", "Colour", {})]
    instances = clips + [
        _inst("deck_a", "router", "Deck A", program=1, preview=2, quantize="immediate"),
        _inst("deck_b", "router", "Deck B", program=1, preview=2, quantize="immediate"),
        *[_inst(i, m, n, **ps) for i, m, n, ps in chain],
        _inst("view_a", "viewer", "Deck A"), _inst("show", "viewer", "Show"), _inst("view_b", "viewer", "Deck B")]
    wires = [{"from": ["clip1", "picture"], "to": ["deck_a", "input1"]},
             {"from": ["clip2", "picture"], "to": ["deck_a", "input2"]},
             {"from": ["clip3", "picture"], "to": ["deck_b", "input1"]},
             {"from": ["clip4", "picture"], "to": ["deck_b", "input2"]},
             {"from": ["deck_a", "program"], "to": ["mixer", "a"]},
             {"from": ["deck_b", "program"], "to": ["mixer", "b"]},
             {"from": ["deck_a", "program"], "to": ["view_a", "picture"]},
             {"from": ["deck_b", "program"], "to": ["view_b", "picture"]}]
    previous = "mixer"
    for iid, *_ in chain[1:]:
        wires.append({"from": [previous, "picture"], "to": [iid, "picture"]})
        previous = iid
    wires.append({"from": [previous, "picture"], "to": ["show", "picture"]})
    viewers = {"split": "row", "sizes": [0.22, 0.56, 0.22],
               "children": [{"pane": "viewer:view_a"}, {"pane": "viewer:show"}, {"pane": "viewer:view_b"}]}
    below = {"split": "row", "sizes": [0.8, 0.2], "children": [   # as the other patches': graph, parameters, clock
        {"split": "row", "sizes": [0.55, 0.45], "children": [{"pane": "graph"}, {"pane": "parameters"}]},
        {"split": "column", "sizes": [0.4, 0.6], "children": [{"pane": "clock"}, {"pane": "groups"}]}]}
    return {"format": 5, "name": NAME, "description": DESCRIPTION, "category": "Control and timing",
            "canvas": [1280, 720],
            "layout": {"windows": [{"id": "main", "root": {"split": "column", "sizes": [0.5, 0.5],
                                                           "children": [viewers, below]}}]},
            "instances": instances, "wires": wires}


# ---------------------------------------------------------------- the show
def _go(t):
    """What every cue but the last sends first: the Transport to the cue's time, playing, and every
    clip following it. A jump of the LTC skips the cues it passes, so each cue does all this: the
    next one after a jump puts the clips where the show is."""
    return ([("/lumensynth/transport/locate", [float(t)]), ("/lumensynth/transport/play", [])]
            + [(f"/lumensynth/{cid}/follow", [1]) for cid in CLIPS])


# The Mapping layers: (name, address, value range, [(time, value), ...]), linear between keys,
# the first key's value before it and the last's after it.
MAPPINGS = [
    ("Fade", "/lumensynth/colour/value/now", (0.0, 1.0), [(LEAD_IN, 0.0), (5.0, 1.0), (85.0, 1.0), (88.5, 0.0)]),
    ("Crossfade", "/lumensynth/mixer/crossfade/now", (0.0, 1.0),
     [(20.0, 0.0), (26.0, 1.0), (46.0, 1.0), (52.0, 0.0), (68.0, 0.0), (74.0, 1.0)]),
    ("Zoom", "/lumensynth/geometry/scale/now", (0.5, 2.5), [(LEAD_IN, 1.0), (20.0, 1.5), (30.0, 1.2), (50.0, 2.0),
                                                            (60.0, 1.6)]),
    ("Rotate", "/lumensynth/geometry/rotate/now", (-30.0, 150.0), [(LEAD_IN, 0.0), (60.0, 120.0)]),
    ("Hue", "/lumensynth/colour/hue_shift/now", (-90.0, 90.0), [(30.0, 0.0), (40.0, 90.0), (62.0, -60.0)]),
    ("Kaleidoscope", "/lumensynth/kaleidoscope/mix/now", (0.0, 1.0), [(24.0, 0.0), (28.0, 1.0), (40.0, 1.0),
                                                                      (44.0, 0.0)]),
    ("Kaleidoscope turn", "/lumensynth/kaleidoscope/rotate/now", (0.0, 180.0), [(24.0, 0.0), (44.0, 180.0)]),
    ("Twirl", "/lumensynth/twirl/mix/now", (0.0, 1.0), [(44.0, 0.0), (46.0, 1.0), (58.0, 1.0), (60.0, 0.0)]),
    ("Twirl angle", "/lumensynth/twirl/angle/now", (-360.0, 360.0), [(44.0, 0.0), (50.0, 300.0), (56.0, -300.0),
                                                                    (60.0, 0.0)]),
    ("RGB shift", "/lumensynth/rgb_shift/mix/now", (0.0, 1.0), [(58.0, 0.0), (60.0, 1.0), (70.0, 1.0), (72.0, 0.0)]),
    ("RGB shift turn", "/lumensynth/rgb_shift/rotate/now", (0.0, 360.0), [(58.0, 0.0), (72.0, 360.0)]),
    ("Blur", "/lumensynth/blur/amount/now", (0.0, 1.0), [(76.0, 0.0), (80.0, 0.5), (83.0, 0.15), (88.5, 0.8)]),
]


def at(keys, t):
    """A Mapping's value at t: linear between its keys, the first's before them, the last's after."""
    return float(np.interp(t, [k for k, _ in keys], [v for _, v in keys]))


# Chataigne sends a Mapping's value only when it changes, so a freshly opened project never sends
# one that holds still from the start: the Start cue sets every one, whatever the patch was left at.
RESET = [(address, [at(keys, LEAD_IN)]) for _, address, _, keys in MAPPINGS]

# The cues: (time, name, [(address, args), ...]), at most 12 s apart (so a jump is caught up soon).
# The Geometry preset puts the edge back to black, as the module's default; the cue sets mirror again.
CUES = [
    (LEAD_IN, "Start", _go(LEAD_IN) + [(f"/lumensynth/{deck}/{bus}", [n]) for deck in ("deck_a", "deck_b")
                                    for bus, n in (("program", 1), ("preview", 2))]   # a Take swaps them
     + [("/lumensynth/geometry/edge", ["mirror"])] + RESET),
    (14.0, "Take A", _go(14.0) + [("/lumensynth/deck_a/take", [])]),
    (24.0, "Kaleidoscope in", _go(24.0)),
    (34.0, "Take B", _go(34.0) + [("/lumensynth/deck_b/take", [])]),
    (44.0, "Twirl in", _go(44.0)),
    (46.0, "Take A again", _go(46.0) + [("/lumensynth/deck_a/take", [])]),     # off air: the crossfade is on B
    (58.0, "RGB shift in", _go(58.0)),
    (64.0, "Geometry preset", _go(64.0) + [("/lumensynth/geometry/preset/recall", ["Default"]),
                                           ("/lumensynth/geometry/edge", ["mirror"])]),
    (73.0, "Colour preset", _go(73.0) + [("/lumensynth/colour/preset/recall", ["Default"])]),
    (77.0, "Blur in", _go(77.0)),
    (89.0, "End", [("/lumensynth/transport/locate", [89.0]), ("/lumensynth/transport/pause", [])]
     + [(f"/lumensynth/{cid}/follow", [0]) for cid in CLIPS]),
]


def trigger_layer():
    triggers = []
    for t, name, sends in CUES:
        consequences = [{"niceName": f"{name} {i + 1}", "type": "Consequence", **base.custom_message(a, args)}
                        for i, (a, args) in enumerate(sends)]
        triggers.append({"niceName": name, "type": "TimeTrigger", "parameters": [p("/time", t)],
                         "consequences": {"items": consequences, **view()}})
    return {"niceName": "Cues", "type": "Trigger", "parameters": [p("/listSize", 60.0)],
            "triggers": {"items": triggers, **view()}}


def sequence():
    layers = [base.mapping_layer(n, a, keys, rng, length=LENGTH) for n, a, rng, keys in MAPPINGS]
    return {"niceName": "Clip show", "type": "Sequence", "parameters": [
        p("/totalTime", LENGTH), p("/fps", FPS, hexMode=False), p("/playAtLoad", False), p("/loop", False),
        p("/viewEndTime", LENGTH),
        p("/ltcSyncModule", "/soundCard", enabled=True), p("/ltcSyncTolerance", 0.05), p("/ltcMode", "Receive")],
        "layers": {"hideInEditor": True, **view(), "items": [trigger_layer(), *layers]},
        "cues": {"hideInEditor": True, **view()}}


def project():
    doc = base.project()
    doc["modules"]["items"] = [base.osc_module(), base.sound_card_module(fps=str(LTC_FPS))]
    doc["sequences"]["items"] = [sequence()]
    return doc


sent = base.sent


# ---------------------------------------------------------------- LTC
SYNC = (0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1)    # bits 64..79


def ltc_bits(frame, fps=LTC_FPS):
    """The 80 bits (SMPTE 12M) of the frame'th frame from 00:00:00:00, non-drop. At 25 fps the
    polarity correction bit is bit 59; it makes the frame's ones even, so every frame starts on
    the same level."""
    ff, s = frame % fps, frame // fps
    ss, mm, hh = s % 60, (s // 60) % 60, (s // 3600) % 24
    bits = [0] * 80

    def put(at, n, value):
        for i in range(n):
            bits[at + i] = (value >> i) & 1
    put(0, 4, ff % 10), put(8, 2, ff // 10), put(16, 4, ss % 10), put(24, 3, ss // 10)
    put(32, 4, mm % 10), put(40, 3, mm // 10), put(48, 4, hh % 10), put(56, 2, hh // 10)
    bits[64:80] = SYNC
    bits[59] = sum(bits) % 2
    return bits


def ltc_samples(seconds=LTC_LENGTH, fps=LTC_FPS, rate=LTC_RATE):
    """LTC as 8-bit unsigned samples: biphase mark, a level change at every bit's start and one
    more mid-bit for a 1, at 128 +- 64."""
    per_bit = rate // (fps * 80)
    assert per_bit * fps * 80 == rate and per_bit % 2 == 0
    bits = np.array([b for f in range(int(round(seconds * fps))) for b in ltc_bits(f, fps)], np.uint8)
    halves = np.empty(bits.size * 2, np.uint8)  # a change before each half: always before the first,
    halves[0::2] = 1                            # before the second only for a 1
    halves[1::2] = bits
    level = np.cumsum(halves) % 2
    return np.repeat(np.where(level == 1, 192, 64).astype(np.uint8), per_bit // 2)


def write_ltc(path=LTC_FILE):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(LTC_RATE)
        w.writeframes(ltc_samples().tobytes())


# ---------------------------------------------------------------- writing
def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--clips", action="store_true", help="make the clips too, with ffmpeg")
    ap.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "ffmpeg", help="the ffmpeg to use")
    args = ap.parse_args(argv)
    write_json(PATCH, patch())
    write_json(PROJECT, project())
    write_ltc()
    written = [PATCH, PROJECT, LTC_FILE]
    if args.clips:
        os.makedirs(os.path.dirname(clip_path("clip1")), exist_ok=True)
        for cid in CLIPS:
            make_clip(cid, args.ffmpeg)
            written.append(clip_path(cid))
    for path in written:
        print(f"{os.path.getsize(path):>9,}  {os.path.relpath(path, ROOT)}")


if __name__ == "__main__":
    main()
