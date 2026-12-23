"""Lens-flare ghosts from published lens designs: the Flare module's reference (#800, for #804).

A ghost is light that reflects twice inside a lens and still reaches the sensor: one per pair of
glass surfaces. This file holds four published lens prescriptions (LENSES, each with its patent),
works out every ghost of each to first order (Lee and Eisemann, "Practical Real-Time Lens-Flare
Rendering", Computer Graphics Forum 32(4), 2013, doi:10.1111/cgf.12145), colours it by the surfaces'
reflectance through the app's spectral colour (lumensynth/spectral.py), and keeps the brightest
(table()). tools/flare_lenses.py writes those as shaders/FlareLenses.glsl. It also traces the same
paths exactly, ray by ray (trace()), to show where first order is wrong, and draws a light's flare
both ways (render(), render_traced()). docs/research/flare-ghosts.md is the write-up.

First order. A ray is (y, u): its height off the axis and its slope dy/dz, z along the axis towards
the sensor, also while it travels backwards. Then, at a surface of curvature c = 1/radius between
the indices n (object side) and n' (image side), and over a gap:

    over dz (negative going back)   y += u dz
    refracted, going forward        u = (n u - c (n' - n) y) / n'
    refracted, going back           u = (n' u + c (n' - n) y) / n
    reflected, either way           u = -u - 2 c y

Each is a 2x2 matrix on (y, u), and a path is their product. The ghost of surfaces i < j goes
forward to j, reflects, back to i, reflects, and forward to the sensor. With (y0, t) the ray at the
first surface's plane, t the light's angle off the axis, A the matrix as far as the iris and S as
far as the sensor, the ray is at A00 y0 + A01 t in the iris and S00 y0 + S01 t on the sensor. So the
rays the iris (radius a) lets through land on

    centre  (S01 - S00 A01 / A00) t        radius  (S00 / A00) a

an image of the iris, turned half a turn where the radius is negative. The light's own image is at
N01 t (N the matrix with no reflection), so the ghost sits at `place` times the light's distance
from the frame's centre, on the line through both: place = centre / (N01 t). The lens being round,
the same holds for x and y alike, and the iris's image keeps its shape.

What else cuts a ghost. A path whose two reflections are either side of the iris passes it three
times (Lee and Eisemann leave these out), and each pass is an image of the iris on the sensor. So
is the rim of each surface the path meets, by the same two formulas with the matrix as far as that
surface for A and the rim's radius for a: a round one. The ghost is where they all overlap. A
Ghost keeps two: the smallest image of the iris (place, size) and the smallest of the rest (place2,
size2). Their overlap is the whole ghost for a light on the axis, and the cat's eye it is cut to
off the axis.

Light. Every ray of the ghost that reaches the sensor lights it alike: an area at the front is
spread over S00^2 times as much sensor, and the two surfaces reflect R_i R_j of it. Against the
light's own image, drawn as 1 over a disc of SIZE_FLOOR, that is `tint`.

Not here: the barrel, and the rims as built (the patents give no clear diameters but one, so the
rims are a rule's, clear_radii()), reflectance off the axis (one colour a ghost, as Lee and
Eisemann), absorption, more than two reflections, and all that first order leaves out. Of that,
table() takes one figure from the trace, `swell`: how many times its first-order radius the ghost
of a light on the axis really reaches, aberration having spread it or drawn it in.
"""
import functools
from dataclasses import dataclass
from dataclasses import replace

import numpy as np

from lumensynth import spectral

COATING_INDEX = 1.38            # magnesium fluoride, the single layer Hullin et al. 2011 assume too
LIGHT_KELVIN = 6504.0           # the light a ghost's colour is worked out for: the display's white
SIZE_FLOOR = 0.01               # of the frame's half diagonal: the light's own image, and the smallest a ghost is drawn
GHOSTS = 16                     # the most a design keeps (the ticket's limit)
SWELL_LEAST = 0.2               # table() stops tracing at ghosts that could not be kept even drawn in this far (0.30 is the least met)
RIM_MARGIN = 1.05               # clear_radii(): a surface is this much wider than the beam of a light on the axis
RIM_FIELD = 0.5                 # clear_radii(): and passes the middle of the beam this far towards the field's corner
FRINGE_NM = (450.0, 650.0)      # Ghost.fringe is between these
LINES = {"d": (587.56, 486.13, 656.27),       # the line an index is given at, and the Abbe number's blue and red
         "D": (589.29, 486.13, 656.27),
         "e": (546.07, 479.99, 643.85)}
STOP = "stop"


@dataclass(frozen=True)
class Lens:
    """A published lens prescription, as its patent prints it.

    rows        (radius, gap, index, abbe) per surface, front to back, mm: radius 0 is flat, gap the
                distance along the axis to the next row, index and abbe the glass after the surface
                (1 and 0 for air). The row (STOP, gap) is the iris.
    line        the spectral line the indices are given at (a key of LINES)
    focal, back_focus, f_number, half_field   what the patent states for it: mm, mm, focal length
                over the entrance pupil's diameter, and degrees (tests check focal and back_focus
                against the rows)
    coat        the design wavelengths (nm) of the single-layer coatings, used in turn down the
                glass-to-air surfaces, or () for bare glass. No patent here gives its coating:
                this is the assumption a ghost's colour rests on
    front_rim   the first element's clear radius, mm, where the patent states it (0: it doesn't,
                and clear_radii()'s rule stands in)
    varies      a zoom: the rows whose gaps change as it zooms
    settings    a zoom: its other settings, each (focal length, the gaps of `varies`)
    assumed     what was not in the patent, in words
    """
    key: str
    name: str
    source: str
    rows: tuple
    line: str
    focal: float
    back_focus: float
    f_number: float
    half_field: float
    coat: tuple = (480.0, 550.0, 620.0)
    front_rim: float = 0.0
    varies: tuple = ()
    settings: tuple = ()
    assumed: str = ""


AIR = (1.0, 0.0)

LENSES = (
    Lens(
        key="doublet", name="Two-lens landscape, f/9",
        source="US 1,643,865 (F. Weidert, C. P. Goerz; granted 1927-09-27, expired 1944), Example 3",
        # r1..r4, d1 (barium crown 590/612), d2 (air), d3 (flint 548/459), then the rear diaphragm at b = 13
        rows=((21.50, 3.0, 1.5904, 61.2), (-41.67, 0.1, *AIR), (-38.61, 1.15, 1.5479, 45.9), (28.92, 13.0, *AIR),
              (STOP, 0.0)),
        line="D", focal=100.0, back_focus=0.0, f_number=9.0, half_field=25.0, coat=(), front_rim=7.7,
        assumed="The field: the patent states none (25 degrees, a box camera's). The back focus: not stated. "
                "Bare glass: 1927 is before coatings. The stop (diameter 8.8) and the free diameter (15.4) are stated."),
    Lens(
        key="gauss", name="Double Gauss, f/2",
        source="US 4,123,144 (W. Mandler, G. Edwards, E. Wagner, Ernst Leitz; granted 1978-10-31, expired 1995), Example 1",
        rows=((48.88, 8.89, 1.62286, 60.08), (182.96, 0.38, *AIR), (36.92, 15.11, 1.58565, 46.17),
              (0.0, 2.31, 1.67764, 31.97), (23.06, 9.14, *AIR), (STOP, 13.36),
              (-23.91, 1.92, 1.57046, 42.56), (0.0, 7.77, 1.64128, 55.15), (-36.92, 0.38, *AIR),
              (1063.24, 6.73, 1.62286, 60.08), (-48.88, 0.0, *AIR)),
        line="e", focal=100.0, back_focus=59.21, f_number=2.0, half_field=22.5,
        assumed="The coatings."),
    Lens(
        key="retrofocus", name="Retrofocus wide angle, f/2.5",
        source="US 2,649,022 (P. Angenieux; granted 1953-08-18, expired 1970), Table I",
        rows=((180.48, 6.33, 1.6145, 59.8), (84.06, 93.18, *AIR), (114.40, 9.12, 1.6243, 46.8),
              (-415.25, 0.51, *AIR), (69.18, 17.22, 1.6226, 53.0), (237.45, 3.5, *AIR), (STOP, 5.62),
              (-93.48, 4.30, 1.6141, 37.0), (50.54, 10.13, *AIR), (404.42, 2.28, 1.6287, 35.3),
              (38.74, 16.20, 1.6391, 55.8), (-55.20, 0.0, *AIR)),
        line="D", focal=100.0, back_focus=105.0, f_number=2.5, half_field=32.5,
        assumed="The iris's place in the 9.12 gap after R6: 3.5 behind R6, measured off the patent's Fig. 1, "
                "which draws it but gives no figure. The coatings."),
    Lens(
        key="zoom", name="Tele zoom at its wide end, 72 mm f/2.9",
        source="US 5,537,259 (H. Ogawa, Canon; filed 1995-04-21, granted 1996-07-16, expired 2015), "
               "First Numerical Embodiment at f = 72.10",
        rows=((311.919, 2.80, 1.74950, 35.0), (118.630, 0.42, *AIR), (128.135, 8.68, 1.49700, 81.6),
              (-263.474, 0.10, *AIR), (79.501, 5.72, 1.49700, 81.6), (203.191, 8.78, *AIR),
              (54.391, 2.20, 1.84666, 23.8), (45.859, 1.13, *AIR), (51.927, 8.55, 1.48749, 70.2),
              (5099.296, 1.64, *AIR), (-488.600, 1.40, 1.80400, 46.6), (35.390, 5.88, *AIR),
              (-78.125, 1.40, 1.48749, 70.2), (38.137, 4.97, 1.84666, 23.9), (417.478, 2.65, *AIR),
              (-66.802, 1.40, 1.72916, 54.7), (-3362.971, 30.32, *AIR), (247.120, 3.49, 1.69680, 55.5),
              (-99.902, 0.15, *AIR), (-189.999, 4.77, 1.49700, 81.6), (-40.553, 1.45, 1.83400, 37.2),
              (-76.277, 14.70, *AIR), (58.421, 3.53, 1.80400, 46.6), (133.262, 3.00, *AIR), (STOP, 0.24),
              (34.132, 6.35, 1.49700, 81.6), (2256.763, 3.72, 1.62004, 36.3), (31.519, 28.17, *AIR),
              (132.947, 5.90, 1.51742, 52.4), (-77.546, 13.94, *AIR), (-39.485, 1.80, 1.83400, 37.2),
              (-95.683, 0.15, *AIR), (147.644, 3.62, 1.74320, 49.3), (-205.762, 0.0, *AIR)),
        line="d", focal=72.10, back_focus=0.0, f_number=2.923, half_field=16.7,
        varies=(5, 9, 16, 21),                              # d6, d10, d17, d22
        settings=((135.00, (26.15, 12.89, 15.72, 0.69)), (194.01, (32.85, 17.23, 1.32, 4.05))),
        assumed="That r25 is the iris: the table prints it as '(ABERRATION)', with no radius, where Fig. 2 draws "
                "the stop. The back focus: not stated. The line of the indices (d). The coatings: the real lens "
                "is multi-coated, so its ghosts are fainter than one layer makes them."),
)


def lens(key):
    return next(d for d in LENSES if d.key == key)


def zoomed(design, focal):
    """A zoom at another of its patent's focal lengths (one of design.settings), its field narrowed
    to the same frame."""
    gaps = dict(design.settings)[focal]
    rows = list(design.rows)
    for row, gap in zip(design.varies, gaps):
        rows[row] = (rows[row][0], gap, *rows[row][2:])
    field = np.degrees(np.arctan(np.tan(np.radians(design.half_field)) * design.focal / focal))
    return replace(design, rows=tuple(rows), focal=focal, half_field=float(field), settings=())


@dataclass(frozen=True)
class Layout:
    """A Lens as the maths wants it: surfaces 0..k-1 in order, the iris among them by place.

    z           each surface's vertex along the axis, mm, the first at 0
    c           curvatures, 1/mm (0: flat)
    n           (k + 1,): the index before surface 0 (air), then after each surface
    abbe        (k + 1,): the same for the Abbe number (0: air)
    iris_z      where the iris is
    iris_at     how many surfaces are in front of it
    """
    z: np.ndarray
    c: np.ndarray
    n: np.ndarray
    abbe: np.ndarray
    iris_z: float
    iris_at: int


def layout(design, wavelength=None):
    """The Layout of `design`, its indices at `wavelength` nm (None: at the patent's own line)."""
    z, c, n, abbe, at, iris_z, iris_at = [], [], [1.0], [0.0], 0.0, None, None
    for row in design.rows:
        if row[0] == STOP:
            iris_z, iris_at = at, len(z)
        else:
            z.append(at); c.append(1.0 / row[0] if row[0] else 0.0); n.append(row[2]); abbe.append(row[3])
        at += row[1]
    n, abbe = np.array(n), np.array(abbe)
    if wavelength is not None:
        n = index_at(n, abbe, design.line, wavelength)
    return Layout(np.array(z), np.array(c), n, abbe, iris_z, iris_at)


def index_at(n, abbe, line, wavelength):
    """Indices at `wavelength` nm from each glass's index `n` at `line` and its Abbe number, by
    Cauchy's two terms n = A + B / wavelength^2 (the patents give no more than these two figures a
    glass). Air (abbe 0) stays 1."""
    lam, blue, red = LINES[line]
    n, abbe = np.asarray(n, dtype=float), np.asarray(abbe, dtype=float)
    glass = abbe > 0
    b = np.where(glass, (n - 1.0) / np.where(glass, abbe, 1.0) / (blue ** -2.0 - red ** -2.0), 0.0)
    return n + b * (np.asarray(wavelength, dtype=float) ** -2.0 - lam ** -2.0)


# ---- first order -------------------------------------------------------------------------------

def _over(dz):
    return np.array([[1.0, dz], [0.0, 1.0]])


def _forward(c, n, n2):
    return np.array([[1.0, 0.0], [-c * (n2 - n) / n2, n / n2]])


def _back(c, n, n2):
    return np.array([[1.0, 0.0], [c * (n2 - n) / n, n2 / n]])


def _mirror(c):
    return np.array([[1.0, 0.0], [-2.0 * c, -1.0]])


def steps(lay, pair=None):
    """The path of the ghost of surfaces `pair` (i < j), or of the picture itself (None), as steps
    ("refract" | "reflect" | "iris" | "sensor", surface or None, heading +1 | -1), in order from
    the first surface. The first-order matrices and the exact trace both walk this list."""
    k = len(lay.z)
    if pair is None:
        visits = [("refract", s, 1) for s in range(k)]
    else:
        i, j = pair
        visits = ([("refract", s, 1) for s in range(j)] + [("reflect", j, 1)]
                  + [("refract", s, -1) for s in range(j - 1, i, -1)] + [("reflect", i, -1)]
                  + [("refract", s, 1) for s in range(i + 1, k)])
    out, was = [], -1
    for kind, s, heading in visits + [("sensor", k, 1)]:
        if min(was, s) < lay.iris_at <= max(was, s):        # the iris is between surfaces iris_at - 1 and iris_at
            out.append(("iris", None, heading))
        out.append((kind, s if kind != "sensor" else None, heading))
        was = s
    return out


def matrices(lay, sensor_z, pair=None):
    """(the matrix from the first surface's plane to the iris, for each time the path passes it;
    (surface, the matrix to it) for each surface the path meets, in order; the matrix to the
    sensor at `sensor_z`), by the rules in the module docstring."""
    m, z, at_iris, at_surfaces = np.eye(2), 0.0, [], []
    for kind, s, heading in steps(lay, pair):
        to = lay.iris_z if kind == "iris" else sensor_z if kind == "sensor" else lay.z[s]
        m, z = _over(to - z) @ m, to
        if kind == "iris":
            at_iris.append(m)
        elif kind != "sensor":
            at_surfaces.append((s, m))
            if kind == "reflect":
                m = _mirror(lay.c[s]) @ m
            else:
                m = (_forward if heading > 0 else _back)(lay.c[s], lay.n[s], lay.n[s + 1]) @ m
    return at_iris, at_surfaces, m


@dataclass(frozen=True)
class System:
    """What first order says of a Lens's own picture, lengths in mm.

    focal           its focal length
    back_focus      from the last surface to the sensor, focused at infinity
    sensor_z        where the sensor is
    pupil           the entrance pupil's radius at the patent's f-number
    pupil_z         where the entrance pupil is, from the first surface (positive: behind it)
    iris            the iris's radius then
    half_diagonal   the frame's: the image height at the stated half field
    image           the light's image is at image * its angle
    """
    focal: float
    back_focus: float
    sensor_z: float
    pupil: float
    pupil_z: float
    iris: float
    half_diagonal: float
    image: float


def system(design, lay=None):
    lay = lay or layout(design)
    at_iris, _, m = matrices(lay, lay.z[-1])
    back_focus = -m[0, 0] / m[1, 0]                         # a ray along the axis crosses it here
    focal = -1.0 / m[1, 0]
    pupil = focal / (2.0 * design.f_number)
    a = at_iris[0]
    pupil_z = a[0, 1] / a[0, 0]                             # a ray through its middle goes through the iris's
    return System(focal, back_focus, lay.z[-1] + back_focus, pupil, pupil_z, abs(a[0, 0]) * pupil,
                  focal * np.tan(np.radians(design.half_field)), float(_over(back_focus)[0] @ m[:, 1]))


def clear_radii(design, lay=None, sys_=None):
    """Each surface's clear radius, mm. The patents give none (but the doublet's first), so this
    is a rule, the same for every design: a surface passes the whole beam of a light on the axis
    at the patent's f-number, with RIM_MARGIN to spare, and the middle of the beam of a light
    RIM_FIELD of the way to the corner of the field. So the picture is unvignetted that far out
    and its corners are darker, as a fast lens's are. A zoom's surfaces are as wide as the widest
    of its settings needs. The first surface takes the design's `front_rim` where the patent
    states it."""
    lay = lay or layout(design)
    sys_ = sys_ or system(design, lay)
    chief = np.radians(design.half_field) * np.array([-sys_.pupil_z, 1.0])     # through the middle of the entrance pupil
    marginal = np.array([sys_.pupil, 0.0])
    out = np.array([RIM_MARGIN * abs((m @ marginal)[0]) + RIM_FIELD * abs((m @ chief)[0])
                    for _, m in matrices(lay, sys_.sensor_z)[1]])
    for focal, _ in design.settings:
        out = np.maximum(out, clear_radii(zoomed(design, focal)))
    if design.front_rim:
        out[0] = design.front_rim
    return out


# ---- colour ------------------------------------------------------------------------------------

def coat_of(design, lay=None):
    """The coating's design wavelength for each surface (nm; 0: none): the design's `coat` in turn
    down its glass-to-air surfaces. A cemented surface, glass both sides, has none."""
    lay = lay or layout(design)
    out, used = [], 0
    for s in range(len(lay.z)):
        to_air = min(lay.n[s], lay.n[s + 1]) == 1.0
        out.append(design.coat[used % len(design.coat)] if design.coat and to_air else 0.0)
        used += bool(to_air)
    return np.array(out)


def reflectance(n_a, n_b, wavelength, coated_for=0.0):
    """What a surface between the indices `n_a` and `n_b` reflects of light at `wavelength` nm
    (array), head on: Fresnel's for bare glass, or with a layer of COATING_INDEX on the glass, a
    quarter of `coated_for` nm thick optically, the two reflections' interference (Hecht, Optics,
    "Antireflection coatings"; the layer reflects the same from either side)."""
    lam = np.asarray(wavelength, dtype=float)
    if not coated_for:
        return ((n_a - n_b) / (n_a + n_b)) ** 2 + 0.0 * lam
    air, glass = np.minimum(n_a, n_b), np.maximum(n_a, n_b)
    r1, r2 = (air - COATING_INDEX) / (air + COATING_INDEX), (COATING_INDEX - glass) / (COATING_INDEX + glass)
    cos = np.cos(np.pi * coated_for / lam)                  # the round trip through the layer: 2 pi (coated_for / 2) / lam
    return (r1 * r1 + r2 * r2 + 2.0 * r1 * r2 * cos) / (1.0 + r1 * r1 * r2 * r2 + 2.0 * r1 * r2 * cos)


def surface_colours(design, lay=None):
    """(wavelengths nm, the light's colour per wavelength (n, 3) linear Rec.709 summing to the
    light's white, each surface's reflectance per wavelength (k, n))."""
    lay = lay or layout(design)
    sigma, rgb = spectral.spectrum("white", temperature=LIGHT_KELVIN)
    lam = 1.0 / sigma
    coats = coat_of(design, lay)
    n = index_at(lay.n[:, None], lay.abbe[:, None], design.line, lam[None, :])          # (k + 1, n): the glass's colour too
    refl = np.array([reflectance(n[s], n[s + 1], lam, coats[s]) for s in range(len(lay.z))])
    return lam, rgb, refl


# ---- the ghosts --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ghost:
    """One ghost of a Lens, to first order, at the patent's f-number. Lengths are over the frame's
    half diagonal; a place is a multiple of the light's own place, both from the frame's centre.

    pair            the two surfaces (i < j, counted from 0): light reflects off j, then off i
    place, size     the smallest image of the iris: its centre and radius (negative: the iris
                    turned half a turn). It scales with the iris as the lens is stopped down
    place2, size2   what else cuts the ghost most: another image of the iris (`passes` 3), or the
                    image of a surface's rim on its path, which is round, positive and does not
                    scale (`by_rim`)
    by_rim          True: place2 and size2 are a rim's
    tint            linear Rec.709: the ghost's brightness wherever it is lit, the light's own image
                    being 1 over a disc of SIZE_FLOOR. A ghost smaller than that is spread over it
    reflect         the luminance the two surfaces reflect between them, of the light's 1
    level           its brightness as a luminance: tint's, over swell^2. Ghosts are ranked by it
    passes          how many times its path passes the iris: 1 or 3
    fringe          (place, size) at FRINGE_NM's red less those at its blue: the glass's colour
    swell           from table() only (1 from ghosts()): the radius the traced ghost of a light on
                    the axis reaches, over its first-order radius. Above 1, aberration has blurred
                    it; below, drawn it in
    """
    pair: tuple
    place: float
    size: float
    place2: float
    size2: float
    by_rim: bool
    tint: tuple
    reflect: float
    level: float
    passes: int
    fringe: tuple
    swell: float = 1.0

    def lit(self):
        """Its radius for a light on the axis, to first order: the smaller of its two cuts."""
        return min(abs(self.size), abs(self.size2))

    def middle(self, off):
        """Where its lit part's middle is for a light `off` from the frame's centre, to first
        order, along the line through both: the middle of the two cuts' overlap. None where
        they don't overlap, and the ghost is gone."""
        near = max(self.place * off - abs(self.size), self.place2 * off - abs(self.size2))
        far = min(self.place * off + abs(self.size), self.place2 * off + abs(self.size2))
        return (near + far) / 2.0 if near < far else None


def _image(s, m, radius):
    """Of an opening of `radius` where the path's matrix is `m`, S the matrix to the sensor: its
    image there as (centre per radian of the light's angle, radius, the radius it takes in at the
    front), by the module docstring's centre and radius."""
    m00 = m[0, 0] if abs(m[0, 0]) > 1e-9 else 1e-9          # the opening where the light comes to a focus: it cuts by angle, not place
    return s[0, 1] - s[0, 0] * m[0, 1] / m00, s[0, 0] / m00 * radius, radius / abs(m00)


def _cuts(lay, sys_, radii, pair):
    """A ghost's two cuts, each an _image(), lengths in mm: the smallest image of the iris, then
    the smallest of its other images and of the rims on its path (`radii`, from clear_radii()).
    Returns (first, second, whether the second is a rim's, which pass the first is, S00, how many
    passes)."""
    at_iris, at_surfaces, s = matrices(lay, sys_.sensor_z, pair)
    images = [_image(s, a, sys_.iris) for a in at_iris]
    pass_ = min(range(len(images)), key=lambda k: abs(images[k][1]))
    first = images.pop(pass_)
    rims = [_image(s, m, radii[surface]) for surface, m in at_surfaces]
    rim = min(rims, key=lambda im: abs(im[1]))
    second = min(images + [rim], key=lambda im: abs(im[1]))
    return first, (second[0], abs(second[1]), second[2]) if second is rim else second, second is rim, pass_, s[0, 0], len(at_iris)


def _iris_image(lay, sys_, pair, pass_):
    """The image of the iris at pass `pass_` of a ghost's path, as _image()."""
    at_iris, _, s = matrices(lay, sys_.sensor_z, pair)
    return _image(s, at_iris[pass_], sys_.iris)


@functools.lru_cache(maxsize=None)
def ghosts(design):
    """Every two-reflection ghost of `design` to first order, brightest first (Ghost.level): a tuple."""
    lay = layout(design)
    sys_ = system(design, lay)
    lam, rgb, refl = surface_colours(design, lay)
    white = rgb.sum(axis=0)
    ends = [layout(design, w) for w in FRINGE_NM]
    radii = clear_radii(design, lay, sys_)
    h = sys_.half_diagonal
    out = []
    for j in range(len(lay.z)):
        for i in range(j):
            first, second, by_rim, pass_, s00, passes = _cuts(lay, sys_, radii, (i, j))
            carried = np.maximum((rgb * (refl[i] * refl[j])[:, None]).sum(axis=0) / white, 0.0)     # a grey mirror would give (R, R, R)
            taken = min(first[2], second[2])                # the radius at the front that reaches the sensor, light on the axis
            tint = carried * (taken / sys_.pupil) ** 2 * SIZE_FLOOR ** 2 / max(abs(s00) * taken / h, SIZE_FLOOR) ** 2
            blue, red = (_iris_image(end, sys_, (i, j), pass_) for end in ends)
            out.append(Ghost(
                pair=(i, j), place=float(first[0] / sys_.image), size=float(first[1] / h),
                place2=float(second[0] / sys_.image), size2=float(second[1] / h), by_rim=by_rim,
                tint=tuple(float(v) for v in tint), reflect=float(carried @ spectral.LUMA),
                level=float(tint @ spectral.LUMA), passes=passes,
                fringe=(float((red[0] - blue[0]) / sys_.image), float((red[1] - blue[1]) / h))))
    return tuple(sorted(out, key=lambda g: -g.level))


@functools.lru_cache(maxsize=None)
def table(design, count=GHOSTS):
    """The `count` brightest ghosts of `design`, a tuple: what shaders/FlareLenses.glsl holds for it.
    Ghosts are traced for a light on the axis (on_axis()), brightest by first order first, which
    gives each its `swell` and so its `level`. The tracing stops at the first that could not be
    among the `count` brightest so far even with a swell of SWELL_LEAST."""
    lay = layout(design)
    sys_ = system(design, lay)
    radii = clear_radii(design, lay, sys_)
    out = []
    for g in ghosts(design):
        if len(out) >= count and g.level / SWELL_LEAST ** 2 < out[count - 1].level:
            break
        reach = on_axis(lay, sys_, radii, g.pair)
        swell = max(reach, SIZE_FLOOR) / max(g.lit(), SIZE_FLOOR) if reach else 1.0
        out.append(replace(g, swell=float(swell), level=g.level / swell ** 2))
        out.sort(key=lambda kept: -kept.level)
    return tuple(out[:count])


# ---- the exact trace ---------------------------------------------------------------------------

def _hit(p, d, z, c):
    """Where rays (p, d: (n, 3), d unit) meet the surface of curvature c with its vertex at z: the
    distance along each ray (nan: it misses). Of a sphere's two crossings it takes the one on the
    cap that faces along the axis, where the lens's surface is, wherever the ray starts."""
    q = p - np.array([0.0, 0.0, z])
    if c == 0.0:
        return -q[:, 2] / d[:, 2]
    b = c * np.einsum("ij,ij->i", q, d) - d[:, 2]           # the sphere is c q.q - 2 q_z = 0: along the ray, c t^2 + 2 b t + e = 0
    e = c * np.einsum("ij,ij->i", q, q) - 2.0 * q[:, 2]
    with np.errstate(invalid="ignore", divide="ignore"):
        return e / (-b + np.sign(d[:, 2]) * np.sqrt(b * b - c * e))


def trace_rays(lay, sys_, pair, p, d, radii=None, stop=1.0):
    """Rays (p: (n, 3) points mm, d: (n, 3) unit directions, in front of the first surface) through
    the path of the ghost `pair` (None: the picture's own) exactly: Snell's law at every refraction
    and the mirror's at both reflections, on the real spheres. Returns (where each lands on the
    sensor (n, 2), whether it arrives (n,)): a ray is lost outside the iris (its radius times
    `stop`) at any pass, outside a surface's clear radius (`radii`, from clear_radii(); None: no
    rims), where it misses a sphere, and where it is totally reflected."""
    p, d = np.array(p, dtype=float), np.array(d, dtype=float)
    alive = np.ones(len(p), dtype=bool)
    with np.errstate(invalid="ignore"):
        for kind, s, heading in steps(lay, pair):
            if kind in ("iris", "sensor"):
                z = lay.iris_z if kind == "iris" else sys_.sensor_z
                p = p + d * ((z - p[:, 2]) / d[:, 2])[:, None]
                if kind == "iris":
                    alive &= p[:, 0] ** 2 + p[:, 1] ** 2 <= (sys_.iris * stop) ** 2
                continue
            c = lay.c[s]
            t = _hit(p, d, lay.z[s], c)
            p = p + d * t[:, None]
            q = p - np.array([0.0, 0.0, lay.z[s]])
            normal = np.stack([-c * q[:, 0], -c * q[:, 1], 1.0 - c * q[:, 2]], axis=1)
            cos = -np.einsum("ij,ij->i", d, normal)
            if kind == "reflect":
                d = d + 2.0 * cos[:, None] * normal
            else:
                eta = lay.n[s] / lay.n[s + 1] if heading > 0 else lay.n[s + 1] / lay.n[s]
                normal, cos = normal * np.sign(cos)[:, None], np.abs(cos)
                d = eta * d + (eta * cos - np.sqrt(1.0 - eta * eta * (1.0 - cos * cos)))[:, None] * normal
            alive &= np.isfinite(t) & np.isfinite(d).all(axis=1)
            if radii is not None:
                alive &= q[:, 0] ** 2 + q[:, 1] ** 2 <= radii[s] ** 2
    return p[:, :2], alive


def trace(design, pair, angle, rays=64, rims=True, stop=1.0):
    """The ghost `pair` of `design` traced exactly from a light `angle` radians off the axis
    (towards +y): a square grid of `rays` x `rays` parallel rays over the first surface's clear
    radius. Returns (xy, share): where the rays that arrive land on the sensor, (m, 2) mm, and
    the light they carry between them as a share of what the entrance pupil takes in from a light
    on the axis at the patent's f-number (reflectances left out). `rims` False: no rims but the
    first. `stop` scales the iris."""
    lay = layout(design)
    sys_ = system(design, lay)
    radii = clear_radii(design, lay, sys_)
    g = (np.arange(rays) + 0.5) / rays * 2.0 - 1.0
    x, y = (v.ravel() * radii[0] for v in np.meshgrid(g, g))
    keep = x * x + y * y <= radii[0] ** 2
    d = np.tile([0.0, np.sin(angle), np.cos(angle)], (int(keep.sum()), 1))
    p = np.stack([x, y, np.zeros_like(x)], axis=1)[keep] - d        # the grid is in the first surface's plane
    xy, alive = trace_rays(lay, sys_, pair, p, d, radii if rims else None, stop)
    cell = (2.0 * radii[0] / rays) ** 2
    return xy[alive], float(alive.sum() * cell * np.cos(angle) / (np.pi * sys_.pupil ** 2))


def _disc_radius(r, weight, share):
    """The radius that holds `share` of the weight of points at radii `r`, scaled to equal the
    radius of an evenly lit disc when the points are one."""
    order = np.argsort(r)
    total = np.cumsum(weight[order])
    return float(r[order][np.searchsorted(total, share * total[-1])] / np.sqrt(share))


def on_axis(lay, sys_, radii, pair, rays=96):
    """How far the traced ghost `pair` of a light on the axis reaches, over the frame's half
    diagonal: the radius that holds 95% of its light, as an evenly lit disc's. A fan of `rays`
    rays along one radius of the first surface stands for the whole beam, each weighing as its
    ring. None where none arrives."""
    y = (np.arange(rays) + 0.5) / rays * radii[0]
    p = np.stack([np.zeros(rays), y, np.full(rays, -1.0)], axis=1)
    xy, alive = trace_rays(lay, sys_, pair, p, np.tile([0.0, 0.0, 1.0], (rays, 1)), radii)
    if not alive.any():
        return None
    return _disc_radius(np.abs(xy[alive, 1]), y[alive], 0.95) / sys_.half_diagonal


def measured(design, pair, angle, rays=64, rims=True, stop=1.0):
    """The traced ghost in the table's terms, lengths over the frame's half diagonal: (centre along
    the light's direction, core, reach, share of the pupil's light), or None where too few rays
    arrive to say. Core and reach are the radii that hold half and 95% of its light about its
    middle, each as an evenly lit disc's: a ghost that is one has core = reach = its radius, and
    one that aberration has smeared has a reach well past its core."""
    xy, share = trace(design, pair, angle, rays, rims, stop)
    if len(xy) < 16:
        return None
    h = system(design).half_diagonal
    centre = np.median(xy, axis=0)
    r, even = np.hypot(*(xy - centre).T), np.ones(len(xy))
    return float(centre[1] / h), _disc_radius(r, even, 0.5) / h, _disc_radius(r, even, 0.95) / h, share


# ---- pictures ----------------------------------------------------------------------------------

def iris_cover(x, y, inner, outer, blades=0, turn=0.0):
    """How much of each point (x, y from the shape's centre) an iris covers: 1 within the radius
    `inner`, 0 past `outer`, even between. `blades` 0 is round; else a regular polygon of that
    many sides, the radii its corners', turned `turn` radians."""
    r = np.hypot(x, y)
    if blades:
        step = 2.0 * np.pi / blades
        r = r * np.cos((np.arctan2(y, x) - turn) % step - step / 2.0) / np.cos(step / 2.0)
    return np.clip((outer - r) / (outer - inner), 0.0, 1.0)


def _frame(width, height):
    """(x, y) of each pixel's middle from the frame's centre, in half diagonals, and a pixel's width."""
    half = np.hypot(width, height) / 2.0
    ys, xs = np.mgrid[0:height, 0:width]
    return (xs + 0.5 - width / 2.0) / half, (ys + 0.5 - height / 2.0) / half, 1.0 / half


def _light(x, y, px, light):
    return iris_cover(x - light[0], y - light[1], SIZE_FLOOR - px / 2.0, SIZE_FLOOR + px / 2.0)[:, :, None]


def render(design, light, width=640, height=360, stop=1.0, blades=7, found=None):
    """A light's flare in `design` from its table, as #804 is to draw it: float (height, width, 3)
    linear Rec.709, the light at `light` = (x, y) from the frame's centre in half diagonals (+x
    right, +y down), itself 1 over a disc of SIZE_FLOOR. Each ghost is its two cuts' overlap, lit
    by its tint. `stop` closes the iris (0.5: two stops): the iris's images shrink with it, the
    rim's does not, and the ghosts gain 1 / stop^2 on the light, whose own image dims. A ghost's
    `swell` scales it and divides its brightness by swell^2; above 1 it is blur, so the edge
    fades from the first-order radius out to swell times it. `blades`: the iris's (0: round); the
    patents give none. `found`: Ghosts to draw in place of the table."""
    x, y, px = _frame(width, height)
    out = np.zeros((height, width, 3))
    for g in (table(design) if found is None else found):
        cover = 1.0
        for place, size, scales in ((g.place, g.size, True), (g.place2, g.size2, not g.by_rim)):
            radius = max(abs(size) * (stop if scales else 1.0), SIZE_FLOOR)
            cover = cover * iris_cover(x - place * light[0], y - place * light[1],
                                       radius * min(g.swell, 1.0) - px / 2.0, radius * max(g.swell, 1.0) + px / 2.0,
                                       blades if scales else 0, np.pi if size < 0 else 0.0)
        out += cover[:, :, None] * (np.array(g.tint) / (stop * g.swell) ** 2)
    return out + _light(x, y, px, light)


def _smoothed(picture, width):
    """`picture` (rows, columns) averaged over `width` pixels each way, twice: a tent."""
    box = np.ones(width) / width
    for _ in range(2):
        picture = np.apply_along_axis(np.convolve, 0, picture, box, mode="same")
        picture = np.apply_along_axis(np.convolve, 1, picture, box, mode="same")
    return picture


def render_traced(design, light, width=640, height=360, rays=256, smooth=5, found=None):
    """The same picture with each of the table's ghosts traced exactly in place of drawn from its
    cuts (a round iris, the clear_radii() rims), coloured as the table colours it. The rays are
    counted into pixels and the counts averaged over `smooth` pixels, which hides the grid they
    start on."""
    lay = layout(design)
    sys_ = system(design, lay)
    x, y, px = _frame(width, height)
    off = float(np.hypot(*light))
    along = np.array(light) / off if off else np.array([0.0, 1.0])
    across = np.array([-along[1], along[0]])
    angle = np.arctan(off * sys_.half_diagonal / sys_.image)
    white, _ = trace(design, None, angle, rays)
    if len(white):                                          # put the frame's centre where first order has it
        shift = np.median(white, axis=0)[1] - off * sys_.half_diagonal
    else:
        shift = 0.0
    lit_px = np.pi * (SIZE_FLOOR / px) ** 2                 # the pixels the light's own image is spread over
    out = np.zeros((height, width, 3))
    for g in (table(design) if found is None else found):
        xy, share = trace(design, g.pair, angle, rays)
        if not len(xy):
            continue
        at = ((xy[:, 1:2] - shift) * along + xy[:, 0:1] * across) / sys_.half_diagonal / px
        hits, _, _ = np.histogram2d(at[:, 1] + height / 2.0, at[:, 0] + width / 2.0, bins=(height, width),
                                    range=((0, height), (0, width)))
        colour = np.array(g.tint) / max(g.level * g.swell ** 2, 1e-30) * g.reflect     # the two surfaces' share, as a colour
        out += _smoothed(hits, smooth)[:, :, None] * colour * (share / len(xy) * lit_px)
    return out + _light(x, y, px, light)


def to_srgb(linear, exposure=1.0):
    """Linear Rec.709 times `exposure` to 8-bit sRGB, the over-range eased in (Reinhard's x / (1 + x))."""
    v = np.maximum(linear, 0.0) * exposure
    v = v / (1.0 + v)
    v = np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)
    return (np.clip(v, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
