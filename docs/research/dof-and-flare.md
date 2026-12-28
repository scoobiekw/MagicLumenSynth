# Depth of field and flare: what Stoatworks Labs does, and a roadmap for our own

Research for the depth of field and flare roadmap (map issue: #798). It follows
Reusing Stoatworks Labs' lens work (#14), which recommended our own aberration-first Lens
(#761) and left depth of field, bokeh and flare to the Stoatworks plugins. The maintainer now
wants the app's own, and decided on 2026-12-21:

- **Flare is physically based**: ghosts placed, sized and coloured from a real lens design, not
  from a table set by eye.
- **Depth of field is a module of its own**, beside Lens, not part of it. The two share the
  iris shape and chain.
- **Depth comes from wired fields only** in the first build. Estimating depth from the picture
  is later research.

Everything about Stoatworks below was read from the repos at the commits named. Nothing was
built or run. Figures marked *estimate* are mine.

| Repo | Commit read | What it does here |
|---|---|---|
| [hyacinth](https://github.com/stoatworks-labs/hyacinth) | `2fce194` (2026-12-05, v0.1.1) | Depth of field, bokeh sprites, lens flare, depth estimation, tracking: 21 passes |
| [gaffer](https://github.com/stoatworks-labs/gaffer) | `9c7328f` (2026-12-19) | Thin-lens depth of field from a depth map, one pass |
| [tilter](https://github.com/stoatworks-labs/tilter) | `91c764c` (2026-12-19) | Tilt-shift: a signed blur field, then a disc blur |

All three are MIT, "Copyright (c) 2026 Stoatworks Labs" (#14 checked the licence files).
No other repo in the organisation (292 listed on 2026-12-21) does depth of field or flare.

## Summary

- **Depth of field.** Both Stoatworks gathers rest on one fact: a thin lens's circle of
  confusion (CoC) is linear in *nearness* (1/distance), not distance:
  `CoC = Blur size × (n − n_focus)`, signed, positive in front of focus. A depth field holds
  nearness, white near. gaffer is one full-resolution pass with near/same/far layers and
  area-over-area weights. hyacinth is a scatter-as-gather at half size over a 96-point spiral,
  with a tile-max pass to size the reach, plus instanced sprites for highlights. Both are
  sound, measured and portable. **We adapt gaffer's gather as the Show step and hyacinth's
  tiles as the way to skip work**, with an MIT notice.
- **Flare.** hyacinth finds lights as the brightest compact peak in each of 16×9 cells. It
  draws each light's six ghosts, a halo, a starburst, a streak and a glow as additive sprites.
  The ghosts' line through the centre, their iris shape and the spike count are physics. The
  ghost table (place, size, colour, strength) is "placed and coloured by eye". **We keep the
  light finding and the iris-shaped ghost, and replace the table with ghosts computed from a
  lens design** (Lee and Eisemann 2013's first-order ray-transfer matrices).
- **The host's passes are full-screen fragment passes**, with scaled targets (÷1 to ÷8),
  loops and repeats. There are no mipmaps, no instanced sprites and no fixed-size targets.
  So depth of field and flare are both written as **gathers**. Flare's light list needs one
  small host addition, a pass target of a fixed size (16×9). It would also serve the FFT
  (#764, #765). Crisp bokeh from tiny point highlights needs a sprite pass. That is a later
  ticket, built only if the gather's look falls short.
- **Cost.** Hyacinth's own figures, on an M4 Max, are 0.99 ms at 1080p and 3.16 ms at 4K for
  its defaults. The Zephyrus's RTX 2070 Super Max-Q is slower, perhaps 2 to 3 times
  (*estimate*). Both modules are measured on the Zephyrus before they are specified (ticket
  #799), the same way #11 measures Lens. Depth of field's prototype is: its recommended Show
  step costs 0.91 ms at 1080p and 3.54 ms at 4K (section 9).

## 1. Depth of field at Stoatworks

### The circle of confusion

gaffer derives it in `source/Lens.h` and hyacinth repeats it in `kScene`'s `cocOf`. A point at
distance d, with the lens focused at s, blurs to a disc of diameter
`A f s / (s − f) × |1/s − 1/d|`. That is linear in the difference of nearness. Both keep
depth as nearness (1 near, 0 at infinity) and the CoC radius as `BlurPx × (n − nf)`. The
consequences are physical and visible: blur behind focus levels off toward infinity, while
blur in front keeps growing. hyacinth's harness fits the disc radius to the thin lens with a
slope of 0.9988 at 720p, each point within 0.03 px (README, "Measured offline").

A plain picture wire read as nearness is therefore the whole depth interface. Nothing else in
the module needs to know where depth came from.

### gaffer: one pass, three layers

`source/Shaders.cpp` lines 265–526 (fragment shader, `#version 410 core`):

- **The reach.** The loop reaches only as far as anything that can land on this pixel: its own
  CoC, or the near plane's CoC for things in front (`R = min(max(centreCoc, |CocGain(1 −
  Focus)|), CocMax)`). If R is under half a pixel, it returns the pixel untouched, byte for
  byte.
- **Samples.** Samples lie on a golden-angle spiral, spread evenly by area (`sqrt(i/n)`).
  They are stratified: half fall inside the pixel's own disc and half over the rest of the
  reach. Each sample carries its stratum's area. The count is Fast 16, Good 32, Best 64,
  Extreme 128 (`tapsFromParam`, `Lens.cpp`).
- **Iris.** A polygon is made by scaling each sample's radius by `inradius / cos(angle off
  the nearest edge normal)`, then normalised to the unit disc's area. It is evaluated at
  `ang + π`, so odd blade counts come out the right way up. The NOTES call this the trap that
  "silently renders a circle".
- **Scatter asked from the receiving end.** A sample counts if *its own* CoC (times the iris
  shape) reaches this pixel. Its weight is `coverage × area / (π r²)`, an area over an area.
  The NOTES warn: "do not tune one".
- **Layers.** Samples are sorted against the pixel's own nearness:
  - **near**: composited over, with opacity equal to the share of the reach it covers;
  - **same**: its summed weight is its opacity;
  - **far**: shows through what *same* leaves.

  This is the whole occlusion model. A sharp subject stays sharp in front of a blurred
  background.
- **Highlights.** Bright samples are weighted by a power mean (raise, average, take the root),
  not a per-sample weight. The NOTES record that a per-sample weighting drew the sampling
  pattern.
- **Stated limit.** A far surface blurred much harder than this one is clipped at this
  pixel's own disc. That is "the price of one pass and no buffers."

### hyacinth: half size, tiles, sprites

`source/Shaders.h` lists the passes. The depth of field part:

1. **prefilter** (half size): linear light, with clipped highlights restored by a gain above
   a Threshold (`restored`), less the light the sprites will carry. The signed CoC goes in
   alpha.
2. **highlights** (quarter size): what each 4×4 block has above Threshold.
3. **tiles** and **dilate**: the largest CoC in each 8×8 tile, then dilated. A pixel whose
   neighbourhood has nothing blurred skips the gather.
4. **gather** (half size): scatter-as-gather over a 96-point spiral, with a mip level chosen
   so each sample stands for its share of the disc (`lod = log2(sqrt(area)) − 0.5`). What is
   in front of the pixel lies over it by coverage. What is at or behind it may reach no
   further than about twice the pixel's own disc, so a sharp thing is never painted over by
   the background behind it.
5. **sprites** (half size, additive, instanced): one quad per highlight block, drawn as the
   iris at that block's CoC. Light is conserved to 0.4 %. The iris turns upside down in front
   of focus. Longitudinal colour gives each channel its own disc. Sprites behind a sharp
   subject are occluded.
6. **composite** at full size. Sharp pixels come from the picture itself, so Mix 0 and
   in-focus areas pass through bit for bit.

Depth sources: Plane, Radial, Luma, Haze (dark channel), Subject (colour histograms), Clip
Alpha, and packed Side by Side or Over Under. Luma, Haze and Subject are snapped to the
picture's edges by a colour guided filter (He, Sun and Tang 2010). The README is plain that
"the depth estimators are guesses at depth, not measurements of it."

Aperture extras, all on the sprites only (the main gather is a round disc): Shape (Iris,
Mirror, Star, Heart), Blades, Blade Curve, Cat Eye (mechanical vignetting as the overlap of two
circles), Swirl (a hand-set field squeeze), Squeeze (anamorphic), Bubble (a zero-mean disc
profile standing in for spherical aberration), Onion Rings, Fringe.

### tilter: what a gather cannot do

`docs/NOTES.md` records two findings worth carrying over:

- **A gather aliases at large radii.** No affordable tap count stops a sparse tap sum folding
  detail into stipple at 4K radii (173 px). tilter blurs a **box-downsampled copy chosen by
  radius**. That is how we stand in for mipmaps: scaled passes at ÷2, ÷4 and ÷8.
- **"A gather cannot render a true point highlight and no setting will make it."** A 3 px
  highlight covers under 1 % of a 19 px disc, so most output pixels miss it. Clean discs
  around true points need a scatter, which is why hyacinth has sprites.

## 2. Flare at Stoatworks (hyacinth only)

`source/Shaders.cpp` lines 1139–1402 and `source/Iris.cpp` lines 156–171.

- **Finding the lights** (`kLightsFragment`, a 16×9 target): the brightest highlight texel in
  each cell. It counts only if no texel within 7 is brighter (so a light on a cell edge isn't
  found twice). It is weighted by *compactness*: the inner 7×7's mean against the ring
  outside it. "A wide bright area (a sky, a lit wall) throws veiling glare, not ghosts." The
  output is position, energy and colour per cell. Lights can also come from a point (Light
  X/Y) or the tracked point.
- **Elements**, drawn as 10 instanced quads per light (`kFlareVertex` / `kFlareFragment`):
  - **Six ghosts** on the line from the light through the centre, at `centre + axis ×
    GhostAt`. Each is the iris shape (`shapeSd`) with a radius, softness and tint from the
    table. Each channel is drawn at a slightly different size (4 % "dispersion"). Energy is
    `2 % × reflect / area`.
  - **Halo**: a thin Gaussian ring at 0.11 heights, with a 3 % channel offset.
  - **Starburst**: one Gaussian line per blade-edge normal through the light (N spikes for
    even N, 2N for odd). The length grows with √energy.
  - **Streak**: a long horizontal line, tinted blue (the anamorphic look).
  - **Glow**: two Gaussians, only for a light the picture doesn't have.
- **Dirt** (composite): hashed specks lit by a blurred copy of the highlights, so dirt shows
  only where light falls on it.
- **What is physics, in hyacinth's own words**: "the line they all lie on, their shape and that
  they move with the light; what is taste is the table" (`Iris.cpp`). The ghost table is six
  rows of hand-set numbers.

**Cost** (README, M4 Max): "Haze, flare, dirt, 400 orbs" is 1.96 ms at 1080p and 7.28 ms at 4K,
for the whole plugin.

## 3. Physically based flare: the method

The maintainer chose physical ghosts. Two published methods fit:

- **Hullin, Eisemann, Seidel and Lee, "Physically-Based Real-Time Lens Flare Rendering"**, ACM
  TOG 30(4), SIGGRAPH 2011 ([project page](https://resources.mpi-inf.mpg.de/lensflareRendering/)).
  It traces a grid of rays through the full lens prescription for every two-reflection ghost
  path, with aberrations and anti-reflection coatings. Its quality is high, but it is a
  vertex-grid ray tracer: too heavy for our budget and our fragment-only passes.
- **Lee and Eisemann, "Practical Real-Time Lens-Flare Rendering"**, Computer Graphics Forum
  32(4), EGSR 2013 ([TU Delft page](https://graphics.tudelft.nl/Publications-new/2013/LE13)).
  It takes the same ghost paths to **first order**. Each path through the lens multiplies 2×2
  ray-transfer matrices (translation, refraction, reflection), giving one matrix per ghost.
  The matrix says where the ghost lands on the line through the centre, how big the aperture's
  image is, and its sign (flipped or not). The coatings' reflectance per wavelength gives its
  colour. The paper reports physically plausible results at high frame rates.

**Recommendation: Lee and Eisemann's matrices, computed on the CPU from a few built-in lens
designs.** Then each ghost in the shader is the iris SDF at a position, scale and colour, the
same per-pixel work as hyacinth's table, so physics costs nothing at run time.

- **Ghost paths.** A lens with k surfaces has k(k−1)/2 two-reflection paths: dozens for a
  double Gauss. Keep the brightest G (G = 8 to 16, a Quality step) by their reflectance
  product, per design.
- **Lens designs.** Choose 3–4 published prescriptions (radii, thicknesses, glasses) for
  contrasting looks: a double Gauss (a 50 mm prime), a simple doublet (cheap plastic lens),
  a wide-angle retrofocus, and perhaps a zoom-like many-element design for busy flares.
  Prescriptions in expired patents and textbooks are facts, not copyrightable code. Record
  where each comes from. *Check before the build*.
- **Colour.** Single-layer quarter-wave coating reflectance at the spectral table's
  wavelengths, coloured through Interference's spectral-table host service, as Lens and
  Diffraction do. Coatings give ghosts their real purple, green and amber casts.
- **Generated table.** A Python generator writes the per-design ghost constants into a GLSL
  include (`FlareLenses.glsl`), and a test checks it is current, like the generated `.tosc`
  files. No new host service.
- **Starburst.** In the first build, an analytic spike per blade-edge normal, as hyacinth does
  (the right topology). Later, the iris's actual Fraunhofer pattern from #765's GPU FFT,
  which gives the true spike profile and its rainbow fringe ("Flare: starburst from the iris's
  diffraction"). This is Ritschel et al.'s approach to glare (Eurographics 2009), used here for
  the camera's iris instead of the eye.
- **Halo and streak.** No first-order model covers them. Make them separate, named controls,
  0 by default, and say in their tips that they are a look, not a derivation. A ring halo and
  an anamorphic streak are what performers will ask for.

## 4. The modules, in this app

### Where depth comes from

There is no depth kind. Kinds are Picture, Phase, Coordinates and Polarization
(`lumensynth/prelude.py`), and a Picture wire can already be read as a single value: Interference's
**Path** input is one. So **Depth of field takes a Depth input of kind Picture, read as
nearness: white near, black at infinity** (hyacinth's and gaffer's convention). Every source
is then a wire:

| Depth from | How, with modules that exist |
|---|---|
| A ground plane or a horizon | Pattern's **Phase** output for Lines (phase counts cycles without wrapping, so it's a ramp across the frame), turned to the horizon and shaped through Color. *Check in the recipes ticket* that a Phase wire reads well as nearness |
| Radial, round a subject | Pattern's Phase for Circles (distance from its centre), the centre on a Modulator or the Tracker's x and y |
| A keyed or tracked subject near, the rest far | The Tracker's **Mask** output, or a Key's **Matte**, softened by Blur |
| A depth map made elsewhere | Media or NDI In carrying it, alone or packed side by side (Geometry crops the half) |
| A depth camera | Its depth stream as an NDI or Spout picture from the camera's own software |
| Any field | Pattern, Thin film (#763) or any picture: depth as an effect, not a measurement |

This adds no new host work. A first set of **Depth recipes** (library Groups) makes the common
cases one Swap away. Estimating depth from the picture (hyacinth's Luma, Haze and Subject
guesses, or a learned model such as MiDaS or Depth Anything) is later research
(#808). It adds licence, model-size and GPU-time questions, and the maintainer chose
wired fields first.

### Depth of field beside Lens

Lens (#761) images a flat picture with aberrations that vary across the frame. Its **focus
field** multiplies Focus per pixel, 0 sharp and 1 full. Its "signed (depth) field" was left for
"Lens and depth" in #21. Now:

- **Depth of field is its own Effect**: Picture and Depth in, Picture out, with a **Blur**
  output (the signed CoC as a picture: red in front, blue behind, like hyacinth's Show Blur)
  for display, debugging and chaining.
- **Lens's focus field stays as it is.** A patch that wants both chains Depth of field into
  Lens. Or it wires Depth of field's Blur output, through Color, into Lens's focus field, so
  Lens's aberrations grow where the depth blur does. This closes #21's "Lens and depth" in two
  modules. The physically exact combination, W020 per pixel from depth inside the Seidel
  gather, stays possible later. It isn't needed for the look.
- **Shared iris.** One GLSL include, `Iris.glsl`, holds the aperture: blades, blade curve,
  rotation, area normalisation, the flip in front of focus, and the polygon mapping of the
  spiral. Depth of field, Flare's ghosts and, if it wants it, Lens all use it. It is adapted
  from hyacinth's `shapeSd` and gaffer's polygon mapping, with the MIT notice in the file
  header and in THIRD_PARTY_NOTICES.md. **Not** hyacinth's star and heart: those are Inigo
  Quilez SDFs with no licence stated (#14).

### Flare is an Effect fed by brightness

**Flare**: Picture in, Picture out (the picture plus its flare), with a **Flare** output (the
flare alone, over black, for a Compositor or a Mixer's Add). Where the lights come from:

- **Highlights** (default): hyacinth's method. A quarter-size pass keeps what is above
  **Threshold**. A pass into a fixed 16×9 target keeps each cell's brightest compact peak.
  The ghosts then read that small target.
- **Point**: one light at **Light X/Y**, declared as a point pair so TouchOSC and the web
  controller draw an XY pad (#568, #681). The Tracker needs no special mode: a Modulator from
  its x and y Measurements onto Light X/Y does it. That is this app's way, where hyacinth has
  a mode.

**As a gather, not sprites.** Each pixel loops over the found lights (up to L = 16) and each
light's G ghosts, and evaluates the iris SDF at the ghost's place and scale. That is ALU only:
no texture reads beyond the small lights target. It runs at ÷2 or ÷4, since ghosts are soft,
and the module's last pass adds it to the full-size picture. Cost grows with L × G, so both
are Quality steps. A per-light bounding test skips ghosts that can't reach the pixel.
*Estimate*: L 8 × G 12 at ÷4 is about 96 SDF evaluations for a sixteenth of the pixels. That's
cheap, but the prototype measures it.

**Veiling glare.** Wide bright areas glow but throw no ghosts, as hyacinth's compactness test
decides. That is the existing **Blur** of the bright part, added back. A **Glare** control
does it inside Flare, at ÷4.

### Quality steps and the budget

**The budget** (#5): four modules at 1080p60, or one at 4K60, is about 498 M module-pixels a
second. The planning figure is **about 100 bilinear taps and 3k flops per pixel per module**.
The frame is 16.7 ms, and render-performance.md's heavy patch already takes 11.7 ms of GPU
at 4K. So at 4K, Depth of field expects **Half size** (#705). (Measured since: section 9.)

| Step | Depth of field (measured, section 9) | Flare (*estimate*) | Target on the Zephyrus, 1080p (*estimate*) |
|---|---|---|---|
| Draft | 32 taps at ÷2, tile skip, ÷2/÷4/÷8 prefilter | L 4, G 6, ÷4 | under 1 ms |
| Show | 64 taps, otherwise the same | L 8, G 12, ÷4 | DOF ≤ 2.5 ms, Flare ≤ 1 ms |
| Best | 128 taps, otherwise the same | L 16, G 16, ÷2 | DOF ≤ 5 ms, Flare ≤ 2 ms |

**Naming.** GLOSSARY's **Quality** is File > Settings' Low/Medium/High, and says "a module has
no quality of its own". #761 gives Lens a per-module Quality with Draft, Show and Best. Depth
of field and Flare follow whatever #761 settles: the same word and steps, or a renamed per-module
control (for example **Samples**) with its own GLOSSARY entry. This is an open question on the
map.

**Skipping work.**
- **At rest**: Blur size 0 or Flare 0 (the manifest's `rests`).
- **In focus**: tiles with no CoC above half a pixel skip the gather (hyacinth's tile and
  dilate, as two scaled passes: a ÷8 max, then a 3×3 dilate).
- **Nothing bright**: no light above Threshold skips the ghost loop.

## 5. What the host lacks

| Need | Used by | Today | Ticket |
|---|---|---|---|
| A pass target of a fixed size (16×9 lights, and 512² or 1024² for an FFT) | Flare's light list; #765's FFT | Targets are the canvas ÷1 to ÷8 only (`MAX_SCALE`) | #801 (Flare can write into a corner of a ÷8 target meanwhile, but that's a hack) |
| Mipmaps of a pass target | DOF prefilter | None | Not needed: scaled ÷2/÷4/÷8 passes, chosen by radius (tilter's way) |
| Instanced sprites (a quad per texel of a target) | Crisp bokeh from point highlights | Fragment passes only | #806, built only if the gather's bokeh falls short |
| Uniform arrays from Python (ghost tables) | Flare | Parameters are scalars | Not needed: a generated GLSL include of constants |
| The spectral table | Flare's coating colours | Interference's host service (`services.py`, `light`) | Reuse |

The prelude is `#version 330 core`. Stoatworks' shaders are `410 core`, and what we adapt
(loops, `texelFetch`, uniform arrays) is 330-clean. *Check while porting*.

## 6. What to adapt, with the MIT notice

| Piece | From | Into |
|---|---|---|
| Area-over-area gather, stratified spiral, near/same/far layers, `ang + π` polygon mapping, power-mean highlights | gaffer `source/Shaders.cpp` @ `9c7328f` | Depth of field's gather |
| `shapeSd` (polygon with blade curve), area normalisation, the flip in front of focus, `profileOf` (Bubble) | hyacinth `source/Shaders.cpp` (`kIris`), `source/Iris.cpp` @ `2fce194` | `Iris.glsl` |
| Tile max and dilate; reach-limited back layer | hyacinth `kTileFragment`, `kDilateFragment`, `kGatherFragment` | Depth of field's Show and Best |
| Highlight restore above a Threshold (`restored`, `excessOf`) | hyacinth `kScene` | Depth of field and Flare |
| Compact-peak light finding | hyacinth `kLightsFragment` | Flare |
| Ghost as iris SDF, with per-channel size | hyacinth `kFlareFragment` | Flare, its table replaced by Lee and Eisemann's matrices |

The notice goes in each adapted file's header and once in THIRD_PARTY_NOTICES.md, with the
repo and commit. **Not taken**: hyacinth's star and heart SDFs (licence unknown); its depth
estimators and tracker (wired fields first; the Tracker exists); its orbs and dirt (looks, not
optics; dirt may come later as a Flare control); the C++ harnesses (their checks are rewritten
as pytest and a NumPy reference at our module seam, as #761 does for Lens).

## 7. Roadmap

Map: #798. Order and blocking edges:

1. **Prototype: measure Depth of field and Flare on the Zephyrus** (#799). It runs
   after #11's timing run, never at the same time, with ROGER idle.
2. **Research: physical flare ghosts from lens designs** (#800): Lee and Eisemann's
   matrices, lens designs and their sources, a NumPy reference, the generated table.
3. **Host: pass targets of a fixed size** (#801).
4. **Iris: the shared aperture shape** (#802).
5. **Depth of field** (#803). Blocked by 1 and 4.
6. **Flare** (#804). Blocked by 1, 2, 3 and 4.
7. **Depth recipes** (#805). Blocked by 5.
8. **Depth of field: crisp bokeh from small highlights, a sprite pass** (#806).
   Blocked by 5. Lowest priority: built only if the gather's look falls short.
9. **Flare: starburst from the iris's diffraction** (#807). Blocked by 6, #764 and #765.
10. **Research: depth estimated from the picture** (#808). Lowest priority, unblocked.

## 8. Open questions

- **Per-module Quality naming** (section 4): follow #761.
- **Which lens designs**, and whether their prescriptions are clear to ship (#800).
- **Halo and streak**: kept as named looks beside the physical ghosts, or left out?
  Recommended: kept, 0 by default (#804).
- **Sprites for small highlights** (#806). From a point of 10 px or less the gathers draw the
  iris's shape only roughly, even at 128 taps (section 9). Whether that matters on show content
  is for the maintainer's eye.
- **Alpha through a half-size gather** (section 9): it needs five channels, and a prepass writes
  one target.
- **Sharp edges and bleed at half size** (section 9): the composite steps a sharp edge and the
  prefilters ignore depth. #803's acceptance wants sharp pixels unchanged, so it needs a stated
  tolerance, a depth-aware composite and prefilter, or a full-size pass for the edges.
- **Flare's cost on the Zephyrus** is unmeasured: the figures above are estimates or hyacinth's
  M4 Max figures. Depth of field's is measured (section 9).
- **Stoatworks' fidelity** comes from their code, comments and own harness reports. Nothing
  was run, and their READMEs say nothing was compared with a real lens.

## 9. What the depth of field prototype showed (#799)

`tools/dof_prototype/` (throwaway) holds the gathers, and `tools/dof_profile.py` times them
and draws the sheets below. All of them use `Iris.glsl`, so the shape and the flip are the
module's. "Full" and "half" are the size the gather runs at; "tiles" is gaffer's gather reaching
only as far as hyacinth's tile max and dilate say; "pre8" adds a ÷8 prefilter to the ÷2 and ÷4.

**Weak points first.**

- **Small highlights take the iris's shape only roughly.** From points of 2 to 10 px at Blur
  size 8 % (a 43 px radius at 1080p), 16 and 32 taps draw separate copies of the point, one per
  tap, at full and at half size. 64 is a soft, lumpy pentagon. 128 and hyacinth's 96 read as a
  pentagon with a grainy inside, 128's edges the straighter. At 4 % 128 draws a crisp hexagon.
- **The half-size gathers bleed a sharp foreground's colour** into the blurred background beside
  it, because the prefilters ignore depth: 1 to 4 levels of 255 round a red disc, the most with
  pre8 at 16 to 64 taps. Full size bleeds nothing.
- **The half-size composite steps a sharp edge** slightly. Full size doesn't.
- The charts are still pictures. Nothing here says how the noise looks in motion, and no show
  content was tried.
- The prototype takes alpha from the sharp picture, so a transparent edge doesn't blur.

| Sheet | What it shows |
|---|---|
| [points-round](dof-prototype/points-round.webp) | 2, 5 and 10 px points, round iris, beside a NumPy scatter of every point |
| [points-5-blades](dof-prototype/points-5-blades.webp) | The same with five blades: corner up behind focus, down in front |
| [points-6-blades-mid](dof-prototype/points-6-blades-mid.webp) | Six blades at Blur size 4 % |
| [occlusion](dof-prototype/occlusion.webp) | A disc at the focus before a far checkerboard, a near bar over it |
| [ramp](dof-prototype/ramp.webp) | Stripes and squares on a ramp of depth |

**Grain and bleed**, on the occlusion chart, 2 to 30 px outside the disc (levels of 255; a
perfect blur of this background is close to even):

| Gather | Grain (standard deviation) | Red over green |
|---|---|---|
| gaffer full 16 / 32 / 64 | 14.3 / 11.6 / 7.1 | 0 |
| gaffer half 32 | 9.5 | 1.3 |
| hyacinth 96 | 4.1 | 2.3 |
| tiles full 64 | 7.1 | 0 |
| tiles half 16 / 32 | 10.2 / 8.6 | 2.3 |
| tiles half 16 / 32 / 64, pre8 | 6.8 / 5.8 / 3.5 | 3.9 to 4.1 |
| tiles half 128, pre8 | 4.4 | 2.3 |

### Cost, and the Draft, Show and Best steps

Measured on the Zephyrus on 2026-12-27 with the computer quiet. The full tables and conditions
are in [render-performance.md](render-performance.md) (addendum, 2026-12-27). GPU ms of the depth
of field's own passes, Blur size 8 %:

| Step | Gather | 1080p | Full 4K | 4K at Half size |
|---|---|---|---|---|
| Draft | tiles half 32, pre8 | 0.64 | 2.36 | 1.36 |
| Show | tiles half 64, pre8 | 0.91 | 3.54 | 1.65 |
| Best | tiles half 128, pre8 | 1.53 | 5.92 | 2.26 |

**Recommended: one path for all three steps, differing only in taps.** A ÷8 tile max and dilate,
÷2, ÷4 and ÷8 prefilters chosen by radius, and gaffer's near/same/far gather at half size, with
32, 64 and 128 taps. All three are within section 4's targets at 1080p. The pictures set the
taps, more than the cost does.

- **Not 16 taps.** A small highlight comes out as 16 dots, to save 0.14 ms against 32 at 1080p.
- **Show is 64, not the 32 estimated before.** 32 still draws dots; 64 costs 0.27 ms more at
  1080p.
- **Best is 128**, the nearest here to a real iris. At full 4K it costs 5.9 ms, so use it at
  Half size there.
- **The tiles pay for themselves.** With everything in focus the path costs 0.21 ms at 1080p and
  0.75 ms at 4K, against 0.37 and 1.40 ms without them. With everything blurred they add 0.03 ms
  at 1080p and 0.10 ms at 4K.
- **The ÷8 prefilter costs at most 0.02 ms** and takes the grain from 8.6 to 5.8 at 32 taps. It
  bleeds more (the table above).
- **Not full size.** 64 taps at full size cost 3.1 ms at 1080p and 12 to 13 ms at 4K, are
  grainier, and draw a small highlight as separate copies. It is the only way here with no bleed
  and no stepped edge.
- **hyacinth's 96 samples are the close alternative** for Best: 1.2 ms at 1080p and 4.6 ms at
  4K, highlights better than 64 taps and nearly as good as 128, and less bleed (2.3). It is left
  out only so that the three steps are one code path.
- At full 4K, Show takes about a fifth of a 60 fps frame. Half size (#705) more than halves it.

These are one prototype's passes, timed in runs of 20 s on a card that hadn't been heating for
hours, as it will have in a show.

## Sources

- Stoatworks Labs repos at the commits in the first table: hyacinth `README.md`,
  `source/Shaders.h`, `source/Shaders.cpp`, `source/Iris.cpp`; gaffer `docs/NOTES.md`,
  `source/Shaders.cpp`, `source/Lens.cpp`; tilter `docs/NOTES.md`. Organisation repo list:
  `gh repo list stoatworks-labs` (2026-12-21).
- #14's research, `research/stoatworks-lens-reuse.md`, scoobiekw/MagicMoireStudio commit
  `853a0e7` (licences, attribution, the IQ SDFs).
- #5 (method and budget), #11 and #761 (Lens), #21 ("Lens and depth"), #764 and #765 (FFT).
- M. B. Hullin, E. Eisemann, H.-P. Seidel, S. Lee, "Physically-Based Real-Time Lens Flare
  Rendering", ACM TOG 30(4):108, 2011, doi:10.1145/2010324.1965003.
- S. Lee, E. Eisemann, "Practical Real-Time Lens-Flare Rendering", Computer Graphics Forum
  32(4):1–6, 2013, doi:10.1111/cgf.12145.
- J. Jimenez, "Next Generation Post Processing in Call of Duty: Advanced Warfare", SIGGRAPH
  2014 Advances in Real-Time Rendering course ([slides](https://iryoku.com/?p=1707)): the
  scatter-as-gather family hyacinth's gather belongs to. Cited for context, not re-read here.
- T. Ritschel et al., "Temporal Glare: Real-Time Dynamic Simulation of the Scattering in the
  Human Eye", Computer Graphics Forum 28(2), Eurographics 2009: starburst as the aperture's
  Fraunhofer pattern. Cited from memory, not re-read here.
- `docs/research/render-performance.md` (the frame on the Zephyrus, Half size), GLOSSARY.md
  (Quality, Half size, Effect, Kind), `lumensynth/manifest.py` (passes, `MAX_SCALE`).
