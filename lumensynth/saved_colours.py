"""A patch's saved colours (GLOSSARY.md, scoobiekw/MagicLumenSynth#867): the eight a controller's
colour picker offers, kept in the patch, so each look has its own set.

In the patch file: "saved_colours": ["#rrggbb", ...], left out while they are DEFAULTS. On OSC
each has an address, /lumensynth/saved_color/<1-8>, which takes a colour as a parameter does
("#rrggbb", or red, green and blue, 0 to 1) and which feedback sends as "#rrggbb"; the address of
0.3 and earlier, /lumensynth/saved_colour/<1-8>, is taken too."""
from .messages import PREFIX
from .params import colour_of

FIELD = "saved_colours"
ID = "saved_color"                      # what stands in an instance's place in their addresses
OLD_ID = "saved_colour"                 # and did up to 0.3: still taken
ADDRESS = f"{PREFIX}/{ID}/{{number}}"   # 1 to COUNT
DEFAULTS = ("#ffffff", "#ff2020", "#ff8a00", "#ffd800", "#20d050", "#00c8e0", "#2050ff", "#d020c0")
COUNT = len(DEFAULTS)


def read(value):
    """The colours a patch's field says, COUNT of them: DEFAULTS for those it hasn't, or that are none."""
    given = value if isinstance(value, list) else []
    return [(colour_of([given[k]]) if k < len(given) else None) or default for k, default in enumerate(DEFAULTS)]


def written(colours):
    """The patch's fields for `colours`: none while they are DEFAULTS."""
    return {} if tuple(colours) == DEFAULTS else {FIELD: list(colours)}


def number_at(address):
    """Which saved colour `address` is, 0 on, or None: not one's, or past the last."""
    front, _, number = str(address).rpartition("/")
    if front not in (f"{PREFIX}/{ID}", f"{PREFIX}/{OLD_ID}") or not number.isdecimal() or not 1 <= int(number) <= COUNT:
        return None
    return int(number) - 1


def feedback(colours):
    """Their (address, args), as Host.controls lists values."""
    return [(ADDRESS.format(number=k), [c]) for k, c in enumerate(colours, 1)]
