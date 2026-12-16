"""The exported TouchOSC layout's colours (#568, docs/touchosc-style.md) and the performer's own.

A colour per tab, the rig's: a tab, the level under it and its page's controls share it. Perform's
tab row takes the rig's Resolume tabs' in order (1, 2, FX A, Kaleido A, 5, 6, FX B, Kaleido B,
Logo), the Master's Group its Composition's magenta; the master row's slots and Setup's tabs the
rig's outer pager's (Blow, Squish, PTZ, Nest One, Nest Two, SpoutJam), Perform its Resolume teal.

File > Settings > TouchOSC keeps the performer's palette in the settings folder (touchosc.json,
settings.read_touchosc) as `check` gives it: "#rrggbb" for each entry that differs from the rig's;
"layers" and "slots" a list as long as the rig's, null for each colour left the rig's (so a later
rig colour still comes through), a tab past its end starting it again. `colours` makes it what
touchosc_export.for_patch takes. No imports of the app's own: settings reads it too.
"""
import re

LAYER_COLOURS = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.66, 0.68), (1.0, 0.5, 0.0), (0.0, 0.0, 1.0),
                 (1.0, 1.0, 0.0), (0.0, 0.6, 0.29), (0.0, 1.0, 1.0), (0.0, 0.27, 0.44), (0.47, 0.0, 0.91),
                 (0.11, 0.79, 1.0), (0.68, 1.0, 0.56), (0.84, 0.6, 0.0)]
MASTER_COLOUR = (0.9, 0.13, 1.0)
SLOT_COLOURS = [(0.11, 0.79, 1.0), (0.68, 1.0, 0.56), (0.84, 0.6, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                (0.47, 0.0, 0.91), (1.0, 0.5, 0.0), (0.0, 1.0, 1.0), (1.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
PERFORM_COLOUR = (0.0, 0.66, 0.68)
SETUP_COLOUR = (0.45, 0.45, 0.5)
PALETTE = {"layers": LAYER_COLOURS, "master": MASTER_COLOUR, "slots": SLOT_COLOURS, "perform": PERFORM_COLOUR,
           "setup": SETUP_COLOUR}               # for_patch's default palette: any of these replaced by its `palette`
LISTS = ("layers", "slots")                     # a colour per tab in turn; the others one colour each
HEX = re.compile(r"#?([0-9a-fA-F]{6})")


def to_hex(colour):
    """(r, g, b) 0-1 as "#rrggbb"."""
    return "#" + "".join(f"{round(c * 255):02x}" for c in colour[:3])


def from_hex(text):
    """"#rrggbb" as (r, g, b) 0-1."""
    h = HEX.fullmatch(text).group(1)
    return tuple(round(int(h[i:i + 2], 16) / 255, 4) for i in (0, 2, 4))


def rig():
    """The rig's palette as File > Settings shows it: {entry: "#rrggbb" or ["#rrggbb", ...]}."""
    return {k: [to_hex(c) for c in v] if k in LISTS else to_hex(v) for k, v in PALETTE.items()}


def _colour(value, what):
    if not isinstance(value, str) or not HEX.fullmatch(value.strip()):
        raise ValueError(f"the TouchOSC palette's {what} must be a colour as #rrggbb, not {value!r}")
    return "#" + HEX.fullmatch(value.strip()).group(1).lower()


def check(doc):
    """A palette as it will be kept: {entry: "#rrggbb"; for "layers" and "slots" a list as long as
    the rig's of "#rrggbb" or null (the rig's)}, only what differs from the rig's (rig()): an entry,
    or a list's colour, equal to the rig's left out (a list's as null; a list all null, the whole
    list). Left out, the rig's. Raises ValueError saying what's wrong."""
    if not isinstance(doc, dict) or not set(doc) <= set(PALETTE):
        raise ValueError(f"the TouchOSC palette may have {sorted(PALETTE)}")
    out, default = {}, rig()
    for key, value in doc.items():
        if key in LISTS:
            if not isinstance(value, list) or len(value) != len(default[key]):
                raise ValueError(f"the TouchOSC palette's {key} must be a list of {len(default[key])} colours")
            value = [None if v is None or _colour(v, f"{key} {k + 1}") == default[key][k] else _colour(v, f"{key} {k + 1}")
                     for k, v in enumerate(value)]
            if any(value):
                out[key] = value
        elif _colour(value, key) != default[key]:
            out[key] = _colour(value, key)
    return out


def colours(doc):
    """A kept palette (check's) as touchosc_export.for_patch's `palette`: {entry: (r, g, b), or a
    list of them, the rig's where it holds null}."""
    return {k: [from_hex(c) if c else PALETTE[k][n] for n, c in enumerate(v)] if k in LISTS else from_hex(v)
            for k, v in check(doc).items()}
