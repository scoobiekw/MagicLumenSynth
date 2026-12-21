"""NestDrop's deck controls on a MilkDrop preset (scoobiekw/MagicLumenSynth#535; docs/adr/0006,
docs/performance-instrument.md 4.8): what each does to the frame the preset draws. Every preset's
module has them (milkdrop_sources.py makes them parameters); milkdrop_host.py applies them each
frame. At their defaults (speeds and gains 1, the strobe off, the preset's own wave mode) they
change nothing, so a patch from before them draws as it did.

  speeds      how fast the preset's own motion runs, as NestDrop's speed faders: zoom, rotation,
              warp, horizontal and vertical motion, stretch (respeed). Applied to the per-frame
              variables after the preset's per-frame code, and to what its per-pixel code changes
              of them (milkdrop_host.RESPEED_PIXEL)
  strobe      on, its speed in beats of the master clock and its pulse width: the shown picture
              goes black for the rest of each flash (strobe_lit); the feedback runs on
  gains       on the bass, mid and treble the preset hears (gained)
  wave mode   MilkDrop's default wave's mode over the one the preset's code sets (wave_override)

No imports: milkdrop_sources and milkdrop_host both read it.
"""

# (parameter id, label, the per-frame variables it speeds up, what that motion is)
SPEEDS = (
    ("zoom_speed", "Zoom speed", ("zoom",), "zoom"),
    ("rot_speed", "Rotation speed", ("rot",), "rotation"),
    ("warp_speed", "Warp speed", ("warp",), "warp"),
    ("dx_speed", "Horizontal speed", ("dx",), "horizontal motion"),
    ("dy_speed", "Vertical speed", ("dy",), "vertical motion"),
    ("stretch_speed", "Stretch speed", ("sx", "sy"), "stretch"),
)
POWERED = ("zoom", "sx", "sy")      # motions a frame applies as a factor (1: none); the rest add (0: none)
STROBE, STROBE_BEATS, STROBE_WIDTH = "strobe", "strobe_beats", "strobe_width"
# (parameter id, label, the band's variable)
GAINS = (("bass_gain", "Bass gain", "bass"), ("mid_gain", "Mid gain", "mid"), ("treb_gain", "Treble gain", "treb"))
WAVE_MODE = "wave_override"
WAVE_MODES = ("preset", "circle", "spiral", "blob", "blob_treble", "derivative_line", "explosive_hash", "line",
              "double_line")    # ids (shown readable): the preset's own, then MilkDrop's wave modes 0..7


def speeds(params):
    """The speeds of the motions (SPEEDS): ((zoom, rot, warp), (dx, dy, stretch))."""
    s = [float(params.get(pid, 1.0)) for pid, *_ in SPEEDS]
    return tuple(s[:3]), tuple(s[3:])


def respeed(values, params):
    """The per-frame variables `values` (after the preset's per-frame code) with its motion run at
    the speeds `params` sets, in place: a frame's zoom and stretch (factors) to the speed's power,
    its rotation, warp and motion (amounts) times it. So 2 moves as two frames would, 0 holds
    still and -1 runs it back; 1 changes nothing. Returns `values`."""
    for pid, _, names, _ in SPEEDS:
        s = float(params.get(pid, 1.0))
        if s == 1.0:
            continue
        for n in names:
            v = values.get(n)
            if v is None:
                continue
            if n in POWERED:
                values[n] = v ** s if v > 0 else v
            else:
                values[n] = v * s
    return values


def wave_override(values, params):
    """The default wave's mode the Wave mode parameter picks, over what the preset's code set, in
    place. Returns `values`."""
    choice = params.get(WAVE_MODE, WAVE_MODES[0])
    if choice in WAVE_MODES[1:]:
        values["wave_mode"] = float(WAVE_MODES.index(choice) - 1)
    return values


def gained(sound, params):
    """The audio's variables (milkdrop_host.Audio.update) with the band gains `params` sets: each
    band (and its _att) times its gain, vol and vol_att their average again."""
    out = dict(sound)
    changed = False
    for pid, _, band in GAINS:
        g = float(params.get(pid, 1.0))
        if g != 1.0:
            out[band] *= g
            out[band + "_att"] *= g
            changed = True
    if changed:
        out["vol"] = (out["bass"] + out["mid"] + out["treb"]) / 3
        out["vol_att"] = (out["bass_att"] + out["mid_att"] + out["treb_att"]) / 3
    return out


def strobe_lit(params, beat):
    """Whether the strobe shows the preset at the master clock's `beat`: always while it is off;
    on, for the first `strobe_width` of each `strobe_beats` beats, counted from beat 0."""
    if not params.get(STROBE):
        return True
    beats = max(float(params.get(STROBE_BEATS, 1.0)), 1e-3)
    return (beat / beats) % 1.0 < float(params.get(STROBE_WIDTH, 0.5))
