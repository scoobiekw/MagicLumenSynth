"""Writes shaders/FlareLenses.glsl, the Flare module's ghost tables (scoobiekw/MagicLumenSynth#800, for #804).

The tables are worked out by reference/flare_ghosts.py from four published lens designs: each
design's brightest two-reflection ghosts, where they sit, how big and what colour.

    python tools/flare_lenses.py                    write shaders/FlareLenses.glsl
    python tools/flare_lenses.py --check            exit 1 if the file isn't what this would write
    python tools/flare_lenses.py --report           docs/research/flare-ghosts.md's tables, as Markdown:
                                                    the designs, their ghosts, and first order against
                                                    the exact trace (takes a minute)
    python tools/flare_lenses.py --pictures DIR     the write-up's pictures, DIR/flare-<design>.png:
                                                    each design's flare from its table (top) and from
                                                    the exact trace (bottom) (takes some minutes)

tests/test_flare_ghosts.py checks the file is current. A figure may differ in its last digit from
one machine to the next, so "current" (same()) is the same text with every number within two
thousandths of itself (and of 0.0002, for those not written with an exponent).
"""
import argparse
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
for _folder in (ROOT, ROOT / "reference"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import flare_ghosts  # noqa: E402

OUT = ROOT / "shaders" / "FlareLenses.glsl"
NUMBER = re.compile(r"-?\d+\.\d+(?:e[-+]\d+)?")
FIELDS = (0.2, 0.5)             # --report: the light this far to the corner of the field
PICTURE_LIGHTS = ((-0.26, -0.15), (-0.52, -0.3))     # --pictures: the light's places, in half diagonals
PANEL = (480, 270)
PICTURE_RAYS = 448              # a side of the grid of rays a traced ghost starts as

HEADER = """\
// The Flare module's ghosts: the brightest two-reflection ghosts of FLARE_LENSES published lens
// designs, to first order (Lee and Eisemann 2013), one colour each from single-layer coatings.
// Written by tools/flare_lenses.py from reference/flare_ghosts.py: change those and run it again
// (tests/test_flare_ghosts.py checks this file is current). docs/research/flare-ghosts.md says
// where each figure comes from and what it leaves out.
//
// Lengths are over the frame's half diagonal, from the frame's centre. For a light at L, ghost g
// of lens n is row r = n * FLARE_GHOSTS + g, g < FLARE_COUNT[n], brightest first:
//   FLARE_CUTS[r]    (place, size, place2, size2): the ghost is where two shapes overlap. The first
//                    is the iris's image, centre place * L, radius |size| * stop (stop 1: the
//                    design's full aperture), turned half a turn where size < 0. The second is
//                    centred place2 * L with radius |size2|: FLARE_FRINGE[r].z says which it is
//   FLARE_TINT[r]    rgb: its brightness wherever it is lit, linear Rec.709, against the light's own
//                    image as 1 over a disc of radius FLARE_LIGHT; times 1 / stop^2 stopped down.
//                    a: swell. The real ghost reaches swell times its first-order radius (the
//                    exact trace of a light on the axis), so scale both shapes by it and divide
//                    the brightness by swell^2; above 1 it is aberration's blur: fade the edge
//                    from the first-order radius out to swell times it
//   FLARE_FRINGE[r]  (place, size) of the first shape at 650 nm less those at 450 nm, for a colour
//                    fringe; z: 1 where the second shape is the image of an element's rim, a circle
//                    that stays as the iris closes, 0 where it is another image of the iris, which
//                    scales with stop and is turned where size2 < 0
"""


def _row(values, formats):
    return ", ".join(f % v for f, v in zip(formats, values))


def text():
    """The whole of shaders/FlareLenses.glsl."""
    lenses, rows = flare_ghosts.LENSES, flare_ghosts.GHOSTS
    tables = [flare_ghosts.table(d) for d in lenses]
    out = [HEADER]
    out += [f"// Lens {n}, {d.key}: {d.name}. {d.source}. {len(t)} ghosts of {_pairs(d)}."
            for n, (d, t) in enumerate(zip(lenses, tables))]
    out += ["", f"const int FLARE_LENSES = {len(lenses)};", f"const int FLARE_GHOSTS = {rows};",
            f"const float FLARE_LIGHT = {flare_ghosts.SIZE_FLOOR:.4f};",
            f"const int FLARE_COUNT[{len(lenses)}] = int[{len(lenses)}]({', '.join(str(len(t)) for t in tables)});"]
    arrays = (("FLARE_CUTS", "vec4", lambda g: _row((g.place, g.size, g.place2, g.size2), ["%.4f"] * 4)),
              ("FLARE_TINT", "vec4", lambda g: _row((*g.tint, g.swell), ["%.3e"] * 3 + ["%.2f"])),
              ("FLARE_FRINGE", "vec3", lambda g: _row((*g.fringe, float(g.by_rim)), ["%.4f", "%.4f", "%.1f"])))
    for name, kind, values in arrays:
        size = len(lenses) * rows
        out += ["", f"const {kind} {name}[{size}] = {kind}[{size}]("]
        for n, (d, t) in enumerate(zip(lenses, tables)):
            for g in range(rows):
                last = n == len(lenses) - 1 and g == rows - 1
                if g < len(t):
                    i, j = t[g].pair
                    out.append(f"    {kind}({values(t[g])}){'' if last else ','}     // {d.key} {g}: surfaces {j + 1}, {i + 1}")
                else:
                    out.append(f"    {kind}(0.0){'' if last else ','}")
        out.append(");")
    return "\n".join(out) + "\n"


def _pairs(design):
    k = len(flare_ghosts.layout(design).z)
    return k * (k - 1) // 2


def same(a, b):
    """Whether two texts of the file are the same but for their numbers' last digits."""
    if NUMBER.sub("#", a) != NUMBER.sub("#", b):
        return False
    return all(abs(float(x) - float(y)) <= (0.0 if "e" in y else 2e-4) + 2e-3 * abs(float(y))      # a tint (1.234e-07) has no absolute scale
               for x, y in zip(NUMBER.findall(a), NUMBER.findall(b)))


def current():
    return OUT.exists() and same(OUT.read_text(encoding="utf-8"), text())


# ---- the write-up's tables ---------------------------------------------------------------------

def report():
    """docs/research/flare-ghosts.md's tables."""
    fg = flare_ghosts
    out = ["| Design | Surfaces | Ghosts | Three passes | Kept | f, patent | f, rows | Back focus, patent | rows |"
           " Iris after surface | Entrance pupil | Front rim |", "|" + "---|" * 12]
    for d in fg.LENSES:
        lay, s = fg.layout(d), fg.system(d)
        every = fg.ghosts(d)
        out.append(f"| {d.key} | {len(lay.z)} | {len(every)} | {sum(g.passes == 3 for g in every)} | {len(fg.table(d))} | "
                   f"{d.focal:g} | {s.focal:.2f} | {d.back_focus or '-'} | {s.back_focus:.2f} | {lay.iris_at} of {len(lay.z)} | "
                   f"{2 * s.pupil:.1f} mm, {s.pupil_z:.0f} mm in | {2 * fg.clear_radii(d, lay, s)[0]:.1f} mm |")
    for d in fg.LENSES:
        s = fg.system(d)
        angles = [np.arctan(f * s.half_diagonal / s.image) for f in FIELDS]
        lights = [fg.measured(d, None, a, 96) for a in angles]
        kept = ["", f"### {d.key}", "", "| Surfaces | Passes | Place | Size | Second cut | Swell | Level | Colour |",
                "|" + "---|" * 8]
        traced = ["", "| Surfaces | Radius on axis: first order | traced |"
                  + "".join(f" Middle at {f:g}: first order | traced | traced radius |" for f in FIELDS),
                  "|" + "---|" * (3 + 3 * len(FIELDS))]
        for g in fg.table(d):
            i, j = g.pair
            on = fg.measured(d, g.pair, 0.0, 96)
            colour = np.array(g.tint) / max(g.tint)
            kept.append(f"| {j + 1}, {i + 1} | {g.passes} | {g.place:+.3f} | {g.size:+.3f} | {g.place2:+.3f}, {g.size2:+.3f}"
                        f"{' rim' if g.by_rim else ''} | {g.swell:.2f} | {g.level:.1e} | {colour[0]:.2f} {colour[1]:.2f} {colour[2]:.2f} |")
            row = f"| {j + 1}, {i + 1} | {g.lit():.3f} | {'-' if on is None else f'{on[1]:.3f} to {on[2]:.3f}'} |"
            for field, angle, light in zip(FIELDS, angles, lights):
                m = fg.measured(d, g.pair, angle, 96)
                middle = g.middle(field)
                row += (" gone |" if middle is None else f" {middle:+.3f} |") + (
                    " none | - |" if m is None else f" {m[0] + field - light[0]:+.3f} | {m[1]:.3f} to {m[2]:.3f} |")
            traced.append(row)
        out += kept + traced
    return "\n".join(out) + "\n"


def pictures(folder):
    """Writes folder/flare-<design>.png for each design: its flare from the table over its flare
    from the exact trace, for each of PICTURE_LIGHTS, at one exposure a design."""
    from PIL import Image  # noqa: PLC0415  (Pillow is the app's, but only this option needs it)
    fg = flare_ghosts
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for d in fg.LENSES:
        found = fg.table(d)
        exposure = 0.5 / np.sqrt(found[0].level * found[1].level)       # the two brightest show plainly
        rows = [[fg.render(d, light, *PANEL, found=found) for light in PICTURE_LIGHTS],
                [fg.render_traced(d, light, *PANEL, rays=PICTURE_RAYS, found=found) for light in PICTURE_LIGHTS]]
        sheet = np.concatenate([np.concatenate(row, axis=1) for row in rows], axis=0)
        Image.fromarray(fg.to_srgb(sheet, exposure)).save(folder / f"flare-{d.key}.png", optimize=True)
        print(f"{d.key}: exposure {exposure:.3g}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if shaders/FlareLenses.glsl isn't current")
    parser.add_argument("--report", action="store_true", help="print the write-up's tables")
    parser.add_argument("--pictures", metavar="DIR", help="write the write-up's pictures there")
    args = parser.parse_args(argv)
    if args.check:
        if not current():
            print(f"{OUT.relative_to(ROOT)} is not current: run python tools/flare_lenses.py")
            return 1
        return 0
    if args.report:
        sys.stdout.write(report())
    elif args.pictures:
        pictures(args.pictures)
    else:
        OUT.write_text(text(), encoding="utf-8", newline="\n")
        print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
