# Flare ghosts from published lens designs

> *Research for #800 (part of #798; #804, the Flare module, builds on it). 2026-12-23. It follows
> section 3 of [dof-and-flare.md](dof-and-flare.md), which chose the method.*

## Summary

- **Four designs, all from expired US patents:** a two-lens landscape doublet of 1927 (4
  surfaces), a double Gauss f/2 of 1978 (10), a retrofocus wide angle f/2.5 of 1953 (11) and a
  tele zoom of 1996 at its wide end (33). Each prescription was read off the patent's own page
  scans and reproduces the focal length the patent states.
- **Ghosts:** 6, 45, 55 and 528 two-reflection paths. The table keeps 6, 16, 16 and 16.
- **The method works as section 3 hoped, with two additions.** Lee and Eisemann's matrices
  give each ghost's place, size and flip, and agree with an exact ray trace to 1 part in
  10,000 close to the axis. A ghost is drawn as the overlap of *two* shapes, not one, which
  gives the cat's-eye cut and makes ghosts leave the frame as real ones do. And the table
  carries one figure a ghost from the exact trace, `swell`, because first order gets the size
  of the fast lenses' near-focus ghosts wrong by up to 7 times.
- **Colour** comes from single-layer coatings through `lumensynth/spectral.py`. No patent
  states its coatings, so the coating recipe is an assumption (below).
- **Deliverables:** `reference/flare_ghosts.py` (the designs, the matrices, the exact trace,
  pictures), `tools/flare_lenses.py` (writes `shaders/FlareLenses.glsl`, `--check`, `--report`,
  `--pictures`), `tests/test_flare_ghosts.py` (32 tests, 9 s).
- **#804 can start.** What it has to decide is in "For #804".

## The designs

| Key | Design | Patent | Filed, granted | Expired | Used here |
|---|---|---|---|---|---|
| `doublet` | Two-lens landscape, f/9 | [US 1,643,865](https://patents.google.com/patent/US1643865A/en), F. Weidert, Optische Anstalt C. P. Goerz | 1924-08-05, 1927-09-27 | 1944-09-27 | Example 3 (air-spaced) |
| `gauss` | Double Gauss, f/2 | [US 4,123,144](https://patents.google.com/patent/US4123144A/en), W. Mandler, G. Edwards, E. Wagner, Ernst Leitz Wetzlar | 1977-05-16, 1978-10-31 | 1995-10-31 | Example 1 |
| `retrofocus` | Retrofocus wide angle, f/2.5 | [US 2,649,022](https://patents.google.com/patent/US2649022A/en), P. Angénieux | 1950-07-29, 1953-08-18 | 1970-08-18 | Table I |
| `zoom` | Tele zoom, 72 to 194 mm f/2.9, at 72 mm | [US 5,537,259](https://patents.google.com/patent/US5537259A/en), H. Ogawa, Canon | 1995-04-21, 1996-07-16 | 2015-04-21 | First numerical embodiment |

The first three ran 17 years from grant. The zoom was filed before 8 June 1995, so its term
is the longer of 17 years from grant and 20 from filing: 2015-04-21. Google Patents lists all
four as expired, and the zoom's maintenance fees as paid through year 12.

**Why they are clear to ship** (my reading, not legal advice):

- An expired patent's claims are free to practise, and the tables hold what the patents
  disclose: radii, gaps, refractive indices and Abbe numbers. Those are numbers, not text or
  drawings, and the repo holds no copy of either.
- Both papers this work follows build their lens systems from patents in the same way. The
  zoom is the patent Hullin et al. name as "the patent describing a lens we have at hand".
- The app should name the presets by type ("Double Gauss", "Retrofocus", "Tele zoom",
  "Landscape doublet") and not by maker or product: the patents are public, the makers'
  names are trade marks.
- No licence notice is needed, so THIRD_PARTY_NOTICES.md is unchanged, and no build bundles
  `shaders/FlareLenses.glsl` yet. When #804 adds it to the builds, a short acknowledgement
  there costs nothing ("Flare's lens designs are from US patents 1,643,865, 2,649,022,
  4,123,144 and 5,537,259, all expired").

**The rows** are `LENSES` in `reference/flare_ghosts.py`, as the patents print them (radius,
gap to the next surface, index, Abbe number), scaled as the patents scale them (f = 100, but
the zoom in millimetres). What the rows give against what the patents state:

| Design | Surfaces | Ghosts | Three passes | Kept | f, patent | f, rows | Back focus, patent | rows | Iris after surface | Entrance pupil | Front rim |
|---|---|---|---|---|---|---|---|---|---|---|---|
| doublet | 4 | 6 | 0 | 6 | 100 | 100.02 | - | 92.39 | 4 of 4 | 11.1 mm, 21 mm in | 15.4 mm |
| gauss | 10 | 45 | 25 | 16 | 100 | 100.00 | 59.21 | 59.22 | 5 of 10 | 50.0 mm, 46 mm in | 70.7 mm |
| retrofocus | 11 | 55 | 30 | 16 | 100 | 101.06 | 105.0 | 106.15 | 6 of 11 | 40.4 mm, 88 mm in | 92.2 mm |
| zoom | 33 | 528 | 216 | 16 | 72.1 | 72.09 | - | 52.50 | 24 of 33 | 24.7 mm, 92 mm in | 95.6 mm |

(Columns: surfaces; two-reflection ghosts; those that pass the iris three times; ghosts kept;
focal length as stated and as the rows give it; back focus likewise; how many surfaces are in
front of the iris; the entrance pupil's diameter at the stated f-number and how far behind the
first surface it is; the first element's clear diameter.)

- **gauss** matches to the last figure the patent prints (f 100.00, back focus 59.22 against
  59.21).
- **zoom** matches at all three of the patent's settings: 72.09, 134.98 and 194.00 against
  72.10, 135.00 and 194.01, with the sensor 52.50 mm behind the last surface at each. Its
  frame's diagonal comes out at 43.3 mm from the stated half field of 16.7°, which is the
  35 mm frame.
- **doublet**: f 100.02, and the stop it needs for f/9 is 8.82 across where the patent says 8.8.
- **retrofocus**: the rows give f 101.06 and back focus 106.15 where the patent states 100 and
  105. Both are 1.1% long and in the stated proportion (1.0504 against 1.05), so I take the
  rows as correct and the patent's "100" as nominal. I checked each figure against the scan
  twice. It is the one design whose stated focal length the rows do not reproduce to better
  than 0.1%.

### The iris's place

| Design | The iris | From |
|---|---|---|
| doublet | Behind the lens, 13.0 after the last surface (4 surfaces in front, none behind) | Stated: "b = 13", diaphragm diameter 8.8 |
| gauss | Between the two halves: 9.14 after surface 5, 13.36 before surface 6 (the patent numbers the stop as its row 6, so its surfaces 7 to 11 are 6 to 10 here) | Stated in the table |
| retrofocus | In the 9.12 gap between surfaces 6 and 7, about 3.5 after surface 6 | **Measured off Fig. 1**, which draws it as a dashed line. The table gives no figure |
| zoom | In the last group, 3.00 after surface 24 and 0.24 before surface 25 (33 surfaces; the patent numbers the stop as r25, so its surfaces 26 to 34 are 25 to 33 here) | The table's row r25, see below |

The zoom's table prints r25 as "(ABERRATION)" with no radius, plainly a misprint for the
stop: Fig. 2 draws the stop at that place, and the row has gaps but no glass. The one
certificate-of-correction page I could read (the last of three) does not mention it.

### What is assumed

Nothing in a prescription's rows is assumed or filled in. Around them:

- **The doublet's field.** The patent states none. I took a half field of 25°, a box camera's.
  It sets only the frame's size, so every place and size in that design's table scales with it.
- **The retrofocus's iris place**, as above.
- **Clear radii.** Only the doublet's patent gives one (the front, 15.4 across). Everywhere
  else `clear_radii()` applies one rule: each surface passes the whole on-axis beam at the
  stated f-number with 5% to spare, and the middle of the beam of a light half way to the
  corner of the field. A zoom's surfaces are as wide as the widest of its three settings
  needs. Real rims are a little wider or narrower. They decide where a ghost is cut off the
  axis.
- **Dispersion.** The patents give an index and an Abbe number a glass. Indices at other
  wavelengths come from a two-term Cauchy fit through those two. The zoom's table does not
  name its spectral line; I took d.
- **Coatings**, next.

## Colour: the coatings

No patent here states a coating, and Hullin et al. found the same: "multi-layer coatings used
for high-end lenses are well-kept secrets". They assumed a single quarter-wave layer of
magnesium fluoride (n = 1.38), and so does this:

- Every glass-to-air surface has one layer, a quarter of its design wavelength thick. The
  design wavelengths go 480, 550, 620 nm in turn down the lens. That spread is the assumption
  the colours rest on: Hullin et al. saw that "different interfaces reflect white light in
  different colors, suggesting that they are all coated differently", and one wavelength
  throughout would make every ghost the same purple.
- Cemented surfaces are bare glass on glass. In the two primes they reflect under 0.1%. In
  the zoom, which cements glasses as far apart as 1.497 and 1.834, up to 1.2%: as much as a
  coated surface.
- The doublet is bare throughout: 1927 is before coatings.
- A ghost's colour is the light's spectrum times the two surfaces' reflectances, summed
  through `spectral.spectrum("white", temperature=6504)`, so a ghost of a grey mirror would
  be the light's own white. Reflectance is taken head on: one colour a ghost, as Lee and
  Eisemann do.

A coated surface reflects 0.7 to 1.1% of white light in the two primes (0.15 to 1.6% in the
zoom, whose glasses run from 1.49 to 1.85), so a coated pair passes on about 0.005 to 0.01%
of the light, in violet, blue, magenta and amber. The bare doublet's surfaces reflect about
5% each and its pairs pass on 0.22 to 0.27%, near white: its ghosts are some 30 times
brighter, the old-lens look. The zoom's real
coatings are multi-layer and reflect several times less than one layer, so its ghosts here
are those of a single-coated copy.

## The method, as built

The module docstring of `reference/flare_ghosts.py` has the formulas. In short:

1. **A path's matrix.** A ray is its height and slope. Each gap, refraction and reflection is
   a 2×2 matrix (Lee and Eisemann's Table 2, here in one fixed set of axes), and the ghost of
   surfaces i < j is their product along forward-to-j, back-to-i, forward-to-sensor.
2. **A ghost is an image of the iris.** With A the matrix as far as the iris and S to the
   sensor, the iris's image is centred at (S01 − S00·A01/A00) × the light's angle, with radius
   (S00/A00) × the iris's. Divided by where the light's own image lands, the centre becomes
   **place**: the ghost sits at place × the light's place, on the line through the frame's
   centre. **Size** is the radius over the frame's half diagonal, negative where the iris is
   turned half a turn.
3. **Two shapes, not one.** Lee and Eisemann drop the paths whose reflections are either
   side of the iris, because those pass it three times. That would drop 25 of the double
   Gauss's 45. Each pass is an image of the iris, and each surface's rim on the path is a
   round image by the same formula. The ghost is where they all overlap. The table keeps the
   smallest image of the iris (place, size) and the smallest of the rest (place2, size2). For
   a light on the axis that is the whole ghost. Off the axis the two slide apart, which cuts
   the ghost to a cat's eye and then removes it.
4. **Brightness.** Every lit point of a ghost is equally bright to first order: the two
   reflectances, over S00², the area the beam is spread across. `tint` is that as a colour,
   against the light's own image taken as 1 over a disc of 0.01 of the half diagonal.
5. **Swell.** One figure a ghost from the exact trace: the radius the traced ghost of a light
   on the axis reaches, over its first-order radius. See the next section.
6. **Ranking.** The ticket says to rank by reflectance product. With one coating recipe every
   coated pair's product is within about 3 times of every other's, so that ranking is close
   to arbitrary and it keeps huge ghosts too dim to see. The table ranks by **level**, the
   ghost's brightness: its reflectance product over the area it covers, with swell counted
   in. Ghosts are traced brightest by first order first, until none left could reach the 16
   even if the trace drew it in to a fifth of its radius (the least met is 0.30).

**Stopping down** follows from the same formulas: the iris's images shrink with the iris, the
rims' images do not, and each ghost gains 1/stop² on the light, whose own image dims while
the ghosts' brightness stays.

## First order against the exact trace

`trace()` sends a grid of rays through the same paths on the real spheres, with Snell's law
at each refraction and the clear radii above. All four designs were traced, not one.

**Where first order is right**

- **Close to the axis, exactly.** For every one of the 634 ghosts, rays within a thousandth of
  the pupil and 0.01° of the axis land where the matrices say to 1 part in 10,000.
- **Place, for the ghosts that matter.** Across the kept ghosts under 0.4 of the half diagonal
  in radius, the middle of the traced ghost is off first order's by a median of at most
  0.007 of the half diagonal in any design with the light a fifth of the way to the corner,
  and at most 0.022 half way there. The worst single ghosts are off by 0.08 and 0.22, both in
  the zoom. It holds for the retrofocus too, whose half-way light is 18° off the axis, past
  the 10° where Lee and Eisemann warn of error.
- **A slow lens.** The f/9 doublet's brightest ghost traces to within 3% of first order's
  place and size, and the design's swells are 0.97 to 1.13.
- **Any lens stopped down.** At a quarter of the aperture the double Gauss's three-pass ghost
  off surfaces 6 and 3 traces to first order's radius within 5%.

**Where it goes wrong**

1. **The size of near-focus ghosts in a fast lens.** A ghost that first order makes small is
   one the lens nearly brings to a focus, and there aberration, not first order, sets its
   size. The double Gauss's ghost off surfaces 8 and 5 is 0.11 by first order and traces to a
   core of 0.28 with light out to 0.47. The retrofocus's off 11 and 3 is 0.07 and traces to
   0.24 with light out to 0.61. Swell runs 0.66 to 4.1 for the double Gauss, 0.41 to 7.4 for
   the retrofocus and 0.30 to 1.35 for the zoom. Brightness goes as 1/swell², so first order
   alone would draw those ghosts up to 50 times too bright or 10 times too dim.
2. **Aberration also draws ghosts in.** Between the paraxial focus and the rim rays' focus a
   blur is smaller than first order says. Five of the zoom's kept ghosts trace to about half
   their first-order radius (0.40 to 0.52), and one (off surfaces 13 and 6) to 0.30 of it,
   11 times as bright. Swell below 1 carries that.
3. **Shape off the axis.** A traced ghost of a fast lens off the axis is a comet, a bow tie
   or a crescent with a bright caustic edge, and its light is uneven. First order draws the
   iris's shape, evenly lit, cut to a cat's eye. The double Gauss's picture below shows the
   difference at its plainest.
4. **Big ghosts' middles.** The double Gauss's kept ghosts are mostly near 1 half diagonal in
   radius, and their traced middles are off by a median of 0.05 (a fifth of the way out) and
   0.09 (half way), 0.3 at worst. Against their size that hardly shows.
5. **Ghosts that leave early.** Half way to the corner the trace finds nothing of 4 of the
   zoom's 16 where the two shapes still overlap, and one of those is gone a fifth of the way
   out: rims further along the path, which the table does not keep, have cut them. Where the
   two shapes have all but parted, the trace finds nothing either (the double Gauss's ghost
   off 9 and 2, half way out), so the two-shape cut errs on the side of showing a ghost.
6. **The light itself.** First order has no distortion or vignetting. The traced light lands
   within 1% of first order's place half way to the corner in all four designs, and within
   4% nine tenths of the way. #804 places ghosts from where the light is seen in the picture,
   which is the right reference. By the clear-radius rule the corners are dark: 13% of the
   light arrives nine tenths of the way out in the retrofocus, 27% in the doublet (whose
   assumed field may simply be too wide), 54% in the double Gauss and 71% in the zoom.

Not modelled by either: reflectance off the axis and polarisation, more than two
reflections, light off the barrel and the rims' edges, absorption, diffraction at the iris
(the starburst, #765), haze and dirt.

## The tables

`python tools/flare_lenses.py --report` prints these. Surfaces are numbered from 1 at the
front, the later reflection first. Lengths are over the frame's half diagonal. "rim" marks a
second cut that is a rim's image (round, fixed) and not another image of the iris. Colour is
linear Rec.709 with its largest part 1. Traced radii are "core to reach": the radii that hold
half and 95% of the ghost's light, each scaled so that an evenly lit disc gives its own
radius twice. In the second table of each pair, "middle" is where the ghost's lit part is
centred along the line through the frame's centre, for a light 0.2 and 0.5 of the way to the
corner; "gone" means the two shapes no longer overlap and "none" that no traced ray arrived.

### doublet

| Surfaces | Passes | Place | Size | Second cut | Swell | Level | Colour |
|---|---|---|---|---|---|---|---|
| 3, 2 | 1 | +1.105 | -0.057 | +1.004, +0.072 rim | 1.02 | 8.6e-05 | 0.92 0.95 1.00 |
| 4, 1 | 1 | -5.092 | +3.861 | +0.893, +0.938 rim | 1.13 | 3.3e-07 | 0.92 0.95 1.00 |
| 4, 2 | 1 | +0.241 | +0.477 | +1.606, +2.740 rim | 0.97 | 6.6e-08 | 0.92 0.95 1.00 |
| 4, 3 | 1 | +0.240 | +0.482 | +1.602, +2.777 rim | 0.98 | 5.6e-08 | 0.91 0.94 1.00 |
| 2, 1 | 1 | -0.313 | +0.713 | +0.434, +3.160 rim | 0.97 | 5.5e-08 | 0.93 0.95 1.00 |
| 3, 1 | 1 | -0.309 | +0.708 | +0.401, +3.175 rim | 0.99 | 4.8e-08 | 0.92 0.95 1.00 |

| Surfaces | Radius on axis: first order | traced | Middle at 0.2: first order | traced | traced radius | Middle at 0.5: first order | traced | traced radius |
|---|---|---|---|---|---|---|---|---|
| 3, 2 | 0.057 | 0.057 to 0.058 | +0.218 | +0.218 | 0.056 to 0.058 | +0.535 | +0.537 | 0.044 to 0.051 |
| 4, 1 | 0.938 | 1.008 to 1.068 | +0.179 | +0.189 | 1.020 to 1.084 | +0.411 | +0.238 | 0.863 to 1.004 |
| 4, 2 | 0.477 | 0.466 to 0.475 | +0.048 | +0.064 | 0.477 to 0.483 | +0.121 | +0.108 | 0.463 to 0.473 |
| 4, 3 | 0.482 | 0.473 to 0.481 | +0.048 | +0.059 | 0.484 to 0.490 | +0.120 | +0.123 | 0.480 to 0.484 |
| 2, 1 | 0.713 | 0.708 to 0.709 | -0.063 | -0.079 | 0.692 to 0.707 | -0.156 | -0.157 | 0.699 to 0.710 |
| 3, 1 | 0.708 | 0.684 to 0.704 | -0.062 | -0.053 | 0.678 to 0.700 | -0.154 | -0.108 | 0.684 to 0.705 |

### gauss

| Surfaces | Passes | Place | Size | Second cut | Swell | Level | Colour |
|---|---|---|---|---|---|---|---|
| 8, 6 | 1 | +1.348 | -0.216 | +1.268, +0.265 rim | 1.07 | 1.5e-07 | 0.19 0.16 1.00 |
| 6, 5 | 3 | -1.038 | -0.148 | -1.046, +0.155 | 2.75 | 4.4e-08 | 1.00 0.36 0.44 |
| 9, 2 | 3 | +0.980 | +0.295 | +2.113, +0.301 | 1.32 | 4.1e-08 | 1.00 0.40 0.77 |
| 5, 3 | 1 | +0.974 | -0.783 | +0.640, +0.703 rim | 0.66 | 2.6e-08 | 1.00 0.50 0.94 |
| 6, 3 | 3 | -0.983 | -0.641 | -0.689, +0.614 rim | 0.98 | 2.6e-08 | 0.29 0.24 1.00 |
| 8, 5 | 3 | -1.398 | +0.114 | -1.356, +0.140 rim | 4.09 | 2.5e-08 | 0.67 0.37 1.00 |
| 8, 3 | 3 | -1.160 | +0.670 | -0.863, +0.789 rim | 1.04 | 2.0e-08 | 0.10 0.10 1.00 |
| 3, 1 | 1 | +3.690 | -4.366 | +0.846, +1.416 rim | 0.82 | 9.9e-09 | 0.73 0.48 1.00 |
| 9, 3 | 3 | -3.295 | -1.532 | -0.508, +1.243 rim | 0.88 | 5.1e-09 | 0.73 0.48 1.00 |
| 10, 5 | 3 | -0.630 | +1.106 | -0.710, +0.962 rim | 1.03 | 4.0e-09 | 1.00 0.31 0.54 |
| 9, 6 | 1 | +3.209 | +1.691 | +0.549, +1.483 rim | 0.89 | 4.0e-09 | 1.00 0.46 0.64 |
| 10, 3 | 3 | -0.227 | +1.673 | -0.533, +1.219 rim | 0.84 | 3.9e-09 | 0.26 0.16 1.00 |
| 9, 5 | 3 | -3.207 | -1.736 | -0.558, +1.545 rim | 0.82 | 3.6e-09 | 1.00 0.27 0.16 |
| 9, 8 | 1 | +2.203 | +1.228 | +2.658, +1.505 rim | 1.17 | 3.5e-09 | 0.46 0.34 1.00 |
| 8, 1 | 3 | -1.469 | +1.868 | +0.436, +1.301 rim | 0.84 | 2.9e-09 | 0.46 0.34 1.00 |
| 6, 1 | 3 | -1.075 | +2.201 | +0.387, +1.359 rim | 0.80 | 2.9e-09 | 1.00 0.46 0.64 |

| Surfaces | Radius on axis: first order | traced | Middle at 0.2: first order | traced | traced radius | Middle at 0.5: first order | traced | traced radius |
|---|---|---|---|---|---|---|---|---|
| 8, 6 | 0.216 | 0.223 to 0.232 | +0.270 | +0.262 | 0.227 to 0.237 | +0.674 | +0.658 | 0.232 to 0.249 |
| 6, 5 | 0.148 | 0.142 to 0.410 | -0.208 | -0.201 | 0.124 to 0.416 | -0.519 | -0.500 | 0.098 to 0.468 |
| 9, 2 | 0.295 | 0.307 to 0.401 | +0.306 | +0.272 | 0.276 to 0.380 | +0.770 | none | - |
| 5, 3 | 0.703 | 0.558 to 0.461 | +0.128 | +0.139 | 0.557 to 0.464 | +0.363 | +0.352 | 0.556 to 0.476 |
| 6, 3 | 0.614 | 0.554 to 0.596 | -0.153 | -0.157 | 0.551 to 0.611 | -0.404 | -0.384 | 0.503 to 0.642 |
| 8, 5 | 0.114 | 0.281 to 0.472 | -0.280 | -0.276 | 0.258 to 0.465 | -0.699 | -0.697 | 0.116 to 0.360 |
| 8, 3 | 0.670 | 0.675 to 0.702 | -0.232 | -0.204 | 0.659 to 0.725 | -0.565 | -0.543 | 0.558 to 0.733 |
| 3, 1 | 1.416 | 1.000 to 1.147 | +0.169 | +0.085 | 1.006 to 1.169 | +0.423 | +0.166 | 0.956 to 1.214 |
| 9, 3 | 1.243 | 1.079 to 1.101 | -0.236 | -0.179 | 1.062 to 1.132 | -0.806 | -0.699 | 0.815 to 1.028 |
| 10, 5 | 0.962 | 0.848 to 0.991 | -0.142 | -0.198 | 0.844 to 1.016 | -0.355 | -0.463 | 0.798 to 1.077 |
| 9, 6 | 1.483 | 1.299 to 1.335 | +0.272 | +0.194 | 1.294 to 1.355 | +0.836 | +0.751 | 0.991 to 1.149 |
| 10, 3 | 1.219 | 1.024 to 1.028 | -0.107 | -0.154 | 1.015 to 1.040 | -0.267 | -0.344 | 0.978 to 1.085 |
| 9, 5 | 1.545 | 1.242 to 1.261 | -0.281 | -0.155 | 1.238 to 1.284 | -0.846 | -0.637 | 1.014 to 1.220 |
| 9, 8 | 1.228 | 1.333 to 1.441 | +0.441 | +0.361 | 1.237 to 1.335 | +1.102 | +0.861 | 1.031 to 1.153 |
| 8, 1 | 1.301 | 0.994 to 1.076 | +0.087 | -0.038 | 0.991 to 1.080 | +0.026 | -0.096 | 0.967 to 1.126 |
| 6, 1 | 1.359 | 0.987 to 1.083 | +0.077 | -0.043 | 0.990 to 1.083 | +0.193 | -0.112 | 0.973 to 1.142 |

### retrofocus

| Surfaces | Passes | Place | Size | Second cut | Swell | Level | Colour |
|---|---|---|---|---|---|---|---|
| 3, 1 | 1 | +0.265 | -0.032 | +0.264, +0.034 rim | 0.93 | 6.4e-07 | 0.50 0.37 1.00 |
| 11, 1 | 3 | -0.182 | -0.037 | -0.181, +0.040 rim | 0.93 | 2.3e-07 | 1.00 0.33 0.21 |
| 6, 4 | 1 | +1.231 | -0.100 | +1.169, +0.089 rim | 2.23 | 2.3e-07 | 0.55 0.38 1.00 |
| 11, 5 | 3 | -0.684 | +0.286 | -0.654, +0.306 rim | 0.41 | 2.0e-07 | 1.00 0.36 0.70 |
| 5, 1 | 1 | +0.308 | -0.060 | +0.307, +0.065 rim | 1.00 | 1.7e-07 | 1.00 0.40 0.80 |
| 7, 1 | 3 | -0.221 | +0.067 | -0.222, +0.074 rim | 1.00 | 9.9e-08 | 1.00 0.35 0.23 |
| 4, 2 | 1 | -1.188 | +0.069 | -1.257, +0.069 rim | 5.12 | 7.5e-08 | 1.00 0.40 0.72 |
| 9, 1 | 3 | +0.790 | -0.336 | +0.022, -0.342 | 0.82 | 6.3e-08 | 0.49 0.35 1.00 |
| 6, 1 | 1 | -0.516 | +0.202 | -0.499, +0.220 rim | 0.98 | 5.4e-08 | 0.51 0.37 1.00 |
| 6, 2 | 1 | -1.601 | -0.086 | -1.483, +0.059 rim | 6.71 | 5.1e-08 | 0.20 0.12 1.00 |
| 4, 1 | 1 | -0.491 | +0.223 | -0.474, +0.242 rim | 0.97 | 4.5e-08 | 1.00 0.34 0.23 |
| 8, 1 | 3 | +0.237 | -0.104 | +0.235, +0.113 rim | 1.01 | 3.5e-08 | 1.00 0.41 0.76 |
| 8, 5 | 3 | +0.611 | -0.368 | +0.592, +0.388 rim | 0.80 | 2.3e-08 | 0.46 0.17 1.00 |
| 2, 1 | 1 | +0.367 | +0.213 | +0.355, +0.231 rim | 1.03 | 1.9e-08 | 1.00 0.42 0.77 |
| 5, 3 | 1 | +1.025 | -0.359 | +0.993, +0.379 rim | 1.62 | 1.9e-08 | 0.19 0.11 1.00 |
| 11, 3 | 3 | -0.669 | -0.073 | -0.665, +0.079 rim | 7.37 | 1.1e-08 | 0.58 0.38 1.00 |

| Surfaces | Radius on axis: first order | traced | Middle at 0.2: first order | traced | traced radius | Middle at 0.5: first order | traced | traced radius |
|---|---|---|---|---|---|---|---|---|
| 3, 1 | 0.032 | 0.030 to 0.029 | +0.053 | +0.053 | 0.030 to 0.029 | +0.133 | +0.131 | 0.031 to 0.031 |
| 11, 1 | 0.037 | 0.037 to 0.036 | -0.036 | -0.039 | 0.038 to 0.037 | -0.091 | -0.088 | 0.036 to 0.034 |
| 6, 4 | 0.089 | 0.136 to 0.197 | +0.234 | +0.237 | 0.140 to 0.204 | +0.594 | +0.611 | 0.142 to 0.235 |
| 11, 5 | 0.286 | 0.139 to 0.117 | -0.137 | -0.122 | 0.142 to 0.129 | -0.342 | -0.287 | 0.163 to 0.156 |
| 5, 1 | 0.060 | 0.059 to 0.059 | +0.062 | +0.066 | 0.062 to 0.058 | +0.154 | +0.157 | 0.064 to 0.063 |
| 7, 1 | 0.067 | 0.059 to 0.068 | -0.044 | -0.046 | 0.062 to 0.065 | -0.110 | -0.097 | 0.061 to 0.075 |
| 4, 2 | 0.069 | 0.104 to 0.345 | -0.244 | -0.260 | 0.111 to 0.414 | -0.611 | -0.699 | 0.085 to 0.373 |
| 9, 1 | 0.336 | 0.271 to 0.276 | +0.084 | +0.079 | 0.255 to 0.265 | +0.206 | +0.132 | 0.136 to 0.207 |
| 6, 1 | 0.202 | 0.188 to 0.200 | -0.103 | -0.096 | 0.182 to 0.194 | -0.258 | -0.203 | 0.165 to 0.180 |
| 6, 2 | 0.059 | 0.204 to 0.389 | -0.297 | -0.305 | 0.216 to 0.436 | -0.757 | -0.849 | 0.082 to 0.129 |
| 4, 1 | 0.223 | 0.214 to 0.230 | -0.098 | -0.086 | 0.203 to 0.216 | -0.246 | -0.212 | 0.201 to 0.210 |
| 8, 1 | 0.104 | 0.108 to 0.105 | +0.047 | +0.046 | 0.102 to 0.103 | +0.119 | +0.103 | 0.097 to 0.109 |
| 8, 5 | 0.368 | 0.308 to 0.294 | +0.122 | +0.119 | 0.304 to 0.312 | +0.306 | +0.279 | 0.294 to 0.322 |
| 2, 1 | 0.213 | 0.201 to 0.214 | +0.073 | +0.081 | 0.206 to 0.216 | +0.184 | +0.186 | 0.205 to 0.220 |
| 5, 3 | 0.359 | 0.461 to 0.623 | +0.205 | +0.189 | 0.467 to 0.619 | +0.512 | +0.478 | 0.473 to 0.623 |
| 11, 3 | 0.073 | 0.238 to 0.606 | -0.134 | -0.129 | 0.234 to 0.552 | -0.335 | -0.324 | 0.216 to 0.576 |

### zoom

| Surfaces | Passes | Place | Size | Second cut | Swell | Level | Colour |
|---|---|---|---|---|---|---|---|
| 28, 24 | 3 | +0.920 | -0.031 | +0.918, -0.031 | 0.52 | 2.6e-05 | 1.00 0.21 0.09 |
| 32, 13 | 3 | +1.516 | -0.004 | +1.516, +0.004 rim | 1.35 | 2.6e-05 | 0.50 0.11 1.00 |
| 13, 6 | 1 | +1.911 | -0.295 | +1.063, +0.297 rim | 0.30 | 1.2e-05 | 0.77 0.69 1.00 |
| 33, 27 | 1 | -3.071 | -0.106 | -3.071, +0.111 rim | 0.40 | 3.5e-06 | 0.04 0.01 1.00 |
| 19, 5 | 1 | -0.600 | +0.083 | -0.600, +0.088 rim | 0.52 | 1.8e-06 | 0.10 0.16 1.00 |
| 14, 8 | 1 | +0.374 | -0.030 | +0.374, +0.032 rim | 0.47 | 1.6e-06 | 0.26 0.00 1.00 |
| 3, 2 | 1 | +1.134 | -0.066 | +1.134, +0.070 rim | 0.96 | 1.4e-06 | 0.28 0.03 1.00 |
| 12, 8 | 1 | +0.582 | +0.034 | +0.582, +0.036 rim | 1.10 | 9.8e-07 | 0.09 0.00 1.00 |
| 9, 7 | 1 | +0.809 | +0.079 | +0.809, +0.083 rim | 0.94 | 9.6e-07 | 1.00 0.22 0.18 |
| 13, 4 | 1 | +0.896 | +0.138 | +0.896, +0.145 rim | 1.15 | 8.2e-07 | 1.00 0.70 0.62 |
| 16, 10 | 1 | +1.094 | +0.121 | +1.094, +0.127 rim | 1.17 | 5.5e-07 | 0.08 0.19 1.00 |
| 32, 6 | 3 | +1.117 | -0.105 | +1.117, +0.110 rim | 0.90 | 5.1e-07 | 0.28 0.04 1.00 |
| 12, 5 | 1 | +0.469 | -0.049 | +0.469, +0.052 rim | 1.19 | 4.9e-07 | 0.01 0.09 1.00 |
| 28, 6 | 3 | +0.562 | +0.130 | +0.561, +0.136 rim | 0.98 | 4.3e-07 | 0.85 0.71 1.00 |
| 32, 4 | 3 | +2.644 | +0.094 | +2.644, +0.099 rim | 1.14 | 4.0e-07 | 0.51 0.11 1.00 |
| 14, 12 | 1 | +0.719 | -0.214 | +0.719, +0.225 rim | 0.46 | 3.4e-07 | 0.00 0.11 1.00 |

| Surfaces | Radius on axis: first order | traced | Middle at 0.2: first order | traced | traced radius | Middle at 0.5: first order | traced | traced radius |
|---|---|---|---|---|---|---|---|---|
| 28, 24 | 0.031 | 0.020 to 0.016 | +0.184 | +0.184 | 0.014 to 0.014 | +0.460 | +0.457 | 0.014 to 0.034 |
| 32, 13 | 0.004 | 0.010 to 0.013 | +0.303 | +0.295 | 0.007 to 0.017 | +0.758 | none | - |
| 13, 6 | 0.295 | 0.110 to 0.088 | +0.299 | +0.236 | 0.083 to 0.098 | +0.745 | +0.528 | 0.079 to 0.187 |
| 33, 27 | 0.106 | 0.048 to 0.042 | -0.614 | -0.595 | 0.053 to 0.049 | -1.536 | -1.479 | 0.074 to 0.088 |
| 19, 5 | 0.083 | 0.057 to 0.044 | -0.120 | -0.122 | 0.057 to 0.045 | -0.300 | -0.293 | 0.060 to 0.049 |
| 14, 8 | 0.030 | 0.019 to 0.014 | +0.075 | +0.073 | 0.017 to 0.017 | +0.187 | +0.182 | 0.015 to 0.018 |
| 3, 2 | 0.066 | 0.065 to 0.064 | +0.227 | +0.228 | 0.064 to 0.064 | +0.567 | +0.566 | 0.063 to 0.062 |
| 12, 8 | 0.034 | 0.034 to 0.037 | +0.116 | +0.117 | 0.035 to 0.039 | +0.291 | +0.291 | 0.037 to 0.049 |
| 9, 7 | 0.079 | 0.077 to 0.078 | +0.162 | +0.161 | 0.075 to 0.076 | +0.405 | +0.406 | 0.072 to 0.074 |
| 13, 4 | 0.138 | 0.133 to 0.156 | +0.179 | +0.187 | 0.148 to 0.204 | +0.448 | +0.365 | 0.202 to 0.263 |
| 16, 10 | 0.121 | 0.123 to 0.136 | +0.219 | +0.218 | 0.134 to 0.160 | +0.547 | +0.546 | 0.123 to 0.156 |
| 32, 6 | 0.105 | 0.099 to 0.094 | +0.223 | +0.301 | 0.039 to 0.053 | +0.558 | none | - |
| 12, 5 | 0.049 | 0.053 to 0.063 | +0.094 | +0.090 | 0.057 to 0.064 | +0.234 | +0.239 | 0.059 to 0.071 |
| 28, 6 | 0.130 | 0.123 to 0.125 | +0.112 | +0.138 | 0.109 to 0.124 | +0.281 | none | - |
| 32, 4 | 0.094 | 0.097 to 0.105 | +0.529 | none | - | +1.322 | none | - |
| 14, 12 | 0.214 | 0.127 to 0.099 | +0.144 | +0.130 | 0.113 to 0.115 | +0.359 | +0.313 | 0.097 to 0.125 |

## Pictures

Each picture is one design with the light a quarter and half way to the top-left corner. The
top row is drawn from the table, as #804 is to draw it (`render()`: a seven-bladed iris,
which is the module's to choose, since no patent gives a blade count). The bottom row is the
same sixteen ghosts traced exactly (`render_traced()`: a round iris, the rays counted into
pixels). One exposure a design, the light's own image far over white.

![The doublet's flare](flare-ghosts/flare-doublet.png)

*Doublet. Bare glass, so the ghosts are near white. One small bright ghost on top of the
light, just beyond it, and large dim ones. Table and trace agree, down to the rim's cut into
the bright ghost on the right.*

![The double Gauss's flare](flare-ghosts/flare-gauss.png)

*Double Gauss. Mostly large ghosts that add to a veil. The traced caustic at the lower right
(the ghosts off surfaces 6, 5 and 8, 5) is what first order cannot draw: the table has them
as soft discs.*

![The retrofocus's flare](flare-ghosts/flare-retrofocus.png)

*Retrofocus. A string of ghosts on the line through the centre, in the same places in both
rows. The trace's are softer and ringed where the table's are sharp heptagons.*

![The zoom's flare](flare-ghosts/flare-zoom.png)

*Zoom at 72 mm. Many small coloured ghosts along the line, the busy flare of a many-element
lens. Several leave before the light is half way out, in both rows.*

**Photos of real flares.** I link and do not copy:

- Hullin et al. 2011, Figure 1, sets photographs of a Canon zoom's flare beside their
  renderings from this same patent
  ([paper, PDF](https://pure.mpg.de/rest/items/item_3567600/component/file_3591754/content)).
  It is the one photograph I found of a lens whose prescription is one of ours. Their Figure 4
  photographs coloured reflections inside two real lenses.
- I found no photograph tied to the other three designs. Wikimedia Commons'
  [Category:Lens flares](https://commons.wikimedia.org/wiki/Category:Lens_flares) has many
  flares, but I did not find one there with its lens's design stated, and I did not open the
  files one by one.

#804's acceptance asks for a comparison "to a photograph of a real lens's flare for one
design": the zoom against Hullin's Figure 1 is the one to use.

## The method's own patent

Lee and Eisemann's method is itself patented, which matters for shipping it:

| Patent | Holder | Claims | Status (Google Patents' legal events) |
|---|---|---|---|
| [US 9,595,132 B2](https://patents.google.com/patent/US9595132B2/en) | Sungkyunkwan University (S. Lee), priority 2013-09-10, granted 2017-03-14 | Claims 1 and 10 read on projecting flare with first-order matrices; claim 5 on a sprite's size from two projected points | Expired for failure to pay the maintenance fee, effective 2025-03-14 (event dated 2025-04-21) |
| [US 10,074,195 B2](https://patents.google.com/patent/US10074195B2/en) | the same; a division, granted 2018-09-11 | Pre-computed non-linear patterns in a look-up table, blended with the linear one. Not what we do | Lapsed for non-payment, effective 2026-09-11 |
| KR 10-1465658 and KR 10-1658883 | the same | The Korean counterparts | "Expired - Fee Related". I did not get the dates |
| US 2014/0210844 A1, EP 2702565 A1, WO 2012/146303 A1 | Max-Planck-Gesellschaft and Saarland University (Hullin et al. 2011) | The ray-traced method | Never granted: the US application abandoned 2016-02-03, the European one deemed withdrawn |

So nothing in force covers the matrix method that I could find, and the family is US and
Korea only. Two cautions for the maintainer:

- A US patent that lapsed for an unpaid fee can be revived on petition if the delay was
  unintentional (37 CFR 1.378), with protection for those who started in between
  (35 U.S.C. 41(c)(2)). US 10,074,195 lapsed three months ago.
- This is Google Patents' record read by me, not the USPTO's register and not a lawyer's
  opinion.

## For #804

**What the shader gets** (`shaders/FlareLenses.glsl`, 64 rows: 4 lenses × 16):

| Constant | Holds |
|---|---|
| `FLARE_COUNT[lens]` | How many of the lens's 16 rows are ghosts (6, 16, 16, 16) |
| `FLARE_CUTS[row]` | (place, size, place2, size2) |
| `FLARE_TINT[row]` | rgb brightness, and swell in a |
| `FLARE_FRINGE[row]` | (place, size) at 650 nm less at 450 nm, and in z whether the second shape is a rim's |
| `FLARE_LIGHT` | 0.01: the disc the light's own image is taken as |

**How to draw a ghost**, as `render()` does: for a light at L from the frame's centre, in
half diagonals, cover = iris shape at place × L with radius |size| × stop (turned where
size < 0), times the second shape at place2 × L with radius |size2| (× stop and iris-shaped
if it is an image of the iris, a fixed circle if a rim's). Scale both by swell, fade the edge
from the first-order radius to swell times it where swell > 1, and add
cover × tint / (stop × swell)².

**The reference to test against** is `flare_ghosts.render(design, light, width, height,
stop, blades)`, linear Rec.709, and `flare_ghosts.table(design)` for the figures. The
colours are constants, so the tolerance #804 states can be tight; the shapes' edges are a
pixel wide.

**For the maintainer to decide in #804**

- **Gain.** Ghosts are 10⁻⁵ to 10⁻⁹ of the light's own image, as in a real lens, where only
  a source thousands of times over white throws visible ghosts. The module needs a gain, and
  a choice: keep the designs' true levels against each other (the bare doublet about 100
  times the coated ones), or bring each design's brightest ghost to the same level. I would
  normalise each design and let the Flare amount do the rest.
- **How many.** The 16 are brightest first, so a Quality step that draws the first 8 draws
  the 8 brightest.
- **Swell.** Drawing it is a soft edge and a division. Leaving it out makes the fast designs'
  small ghosts sharp and far too bright.
- **Fringe.** `FLARE_FRINGE` lets a ghost be drawn three times, at shifted place and size,
  for a colour edge. It is first order's figure and unchecked against the trace: optional.
- **The zoom's other settings.** The table is the zoom at 72 mm. `zoomed()` gives 135 and
  194 mm, each with its own 528 ghosts: a second preset, or a Zoom control, if wanted.
- **Bundling.** Add `shaders/FlareLenses.glsl` to both builds' `--add-data` lists when the
  module's manifest includes it (`tests/test_release_workflows.py` will insist).

## What I could not get or verify

- **Coatings of any of the four lenses.** Not in the patents. The recipe above is an
  assumption, and the zoom's real coatings are known to be multi-layer.
- **Clear diameters**, but for the doublet's front. A rule stands in.
- **The retrofocus's iris distance** as a number: read off a drawing, to perhaps ±1 in 9.
- **The retrofocus's 1.1%**: whether the patent's "F = 100" is nominal, as I take it.
- **The doublet's field and back focus.** Not stated.
- **The zoom's certificate of correction**, pages 1 and 2: unread, so "(ABERRATION)" may be
  corrected there. Its spectral line for the indices: taken as d.
- **Hullin et al.'s supplementary shader** for coating reflectance, and their project page
  (it refused or timed out). The paper itself was read.
- **The Korean patents' lapse dates**, and the USPTO's own register for the two US patents.
- **Photographs** for three of the four designs.
- **`FLARE_FRINGE`** against the trace, and the trace at more than one wavelength.
- **Nothing was drawn on the GPU** beyond compiling the include and reading a row back, and
  nothing was timed: that is #804's.

## Sources

- S. Lee, E. Eisemann, "Practical Real-Time Lens-Flare Rendering", Computer Graphics Forum
  32(4), 2013, doi:10.1111/cgf.12145: read in full, with its supplementary pseudocode
  ([Eurographics Digital Library](https://diglib.eg.org/bitstreams/b02abb8a-017a-4e12-b280-5c2bb5bbbfca/download)).
- M. B. Hullin, E. Eisemann, H.-P. Seidel, S. Lee, "Physically-Based Real-Time Lens Flare
  Rendering", ACM TOG 30(4):108, 2011, doi:10.1145/2010324.1965003: read in full
  ([MPG.PuRe](https://pure.mpg.de/rest/items/item_3567600/component/file_3591754/content)).
- The four lens patents' page scans and the zoom's full text, from Google Patents (linked in
  the first table). US 2,645,156 (the Heliar Lee and Eisemann use) and US 2,701,982 were
  fetched and not used.
- The method patents' claims and legal events, from Google Patents (linked above).
- E. Hecht, *Optics*, for the single-layer coating's reflectance: the formula is standard,
  and its one worked value (1.41% on glass of 1.5) is a test. Cited from memory, not re-read.
- `lumensynth/spectral.py`, #798, #800, #804, `docs/research/dof-and-flare.md`.
