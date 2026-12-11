# Patches

The patches here ship with MagicLumenSynth: **File > Open patch** lists every file with a `"name"`
field under your own saved patches (after **Starter rig**, rig.py's), and opens it unsaved, so
**Save as** keeps your copy. The builds carry this folder (`lumensynth/bundled.py`). **File > New
patch** starts an empty one.

## `interference_and_polarization.json`: Interference and polarization

Four light effects from the Interference and Polarizer modules, each on a Viewer along the top:

| Viewer | What it shows | How |
|---|---|---|
| **Two sources** | Young's fringes: two point sources of a 532 nm laser, hyperbolae between them, drifting as Source B moves | two Patterns (`circles`) give the beams' phases, into Interference (Laser) |
| **Newton's rings** | a lens on glass in white light: coloured rings that fade outwards as the path difference passes the light's coherence length; they breathe as the gap changes | a Pattern (`zone_plate`, path ∝ r²) into Interference's Path (White) |
| **Michel-Levy wedge** | a quartz wedge between polarizers: black at zero retardance, then the interference colours' orders; turning the analyser from crossed to parallel swaps each colour for its complement | Polarizer with a 1600 nm wedge, its analyser on a slow LFO |
| **Photoelasticity** | a point load in a photoelastic disc: isochromatic colour rings and the dark isoclinic cross where the stress lies along the polarizers, turning with them | a Pattern's phase (r) as an Airy stress function into Polarizer (Reading: stress), Spin 6°/s |

The Mixer differences Newton's rings with the disc, crossfading on an 8-bar LFO, into **Video Out**.
`tests/test_lumensynth_patches.py` checks the cross and the wedge's black.

## `kaleidoscope.json`: Kaleidoscope

An effect chain, with an LFO on each stage. Two Patterns' phases make white-light fringes (**Fringes**),
**Color** saturates them and turns their hue round once every 8 bars, and **Geometry** mirrors them
into a turning kaleidoscope whose segment count drifts over 16 bars. One Viewer per stage shows what
each effect adds. The LFOs are synced to the master clock, so the patch follows the tempo you tap.

## `fields.json`: Fields: wires into parameters

A wire can end on a field-driven parameter (the round ports under a box's inputs): then the
parameter varies across the canvas, its value plus Depth × what the wire carries there.

| Viewer | The wire | What it shows |
|---|---|---|
| **Vortex plate** | a radial Pattern's phase into Polarizer's **Fast axis** (Depth 180°) | a q-plate: the fast axis turns with the angle round the centre, so crossed polarizers show four dark brushes, turning with Spin |
| **Coherence** | radial spokes (a Picture) into Interference's **Coherence** | fringes only where the spokes are bright |
| **Laser through a sheet** | Interference's Picture into Polarizer's **Light**, and a Pattern's phase as its sample's thickness | light into light: laser fringes shining through a strained sheet |
| **Two plates** | the Vortex plate's **Polarization** into a second Polarizer's Sample | two retarders stacked: the second adds its wedge to the first's retardance |

`tests/test_lumensynth_patches.py` checks the vortex plate's four brushes.

## `modulation.json`: Modulation: LFOs and a Tracker

Modulators and Measurements without a camera. Two LFOs a quarter cycle apart move a spot round a
circle; a **Tracker** keys it and measures where it is (`Tracker/x`, `Tracker/y`). Followers of
those Measurements steer the optics: x moves Interference's Path offset and the Polarizer wedge's
angle, y turns the fringes' tilt. Replace the spot with a Camera In, and a hand or a light moved in
front of the camera plays the same patch.

## `matrix_router.json`: Matrix router: sources to screens

Four light sources (Fringes, a Michel-Levy Wedge, a photoelastic Disc and a Spiral) into a **Matrix**,
whose three outputs stand for three screens. Each output has a crosspoint parameter, the number of
the input it shows, and one input can feed any number of outputs: the left and right screens both
show input 1. An LFO on the centre's crosspoint (a rising saw over 4 bars) steps it through inputs
1, 2 and 3; the Matrix's quantize (next beat) lands each change on a beat. Set a crosspoint in the
Matrix's grid in the Parameters pane, or over OSC: `/lumensynth/matrix/output3 2`.

## `bus_router.json`: Bus Router: Program, Preview and Take

The same four sources into a **Bus Router** (**Looks**): **Program** is on air, **Preview** is lined
up next. **Take** swaps them at the next bar (its quantize), so the cut lands on the downbeat.
Program also feeds a kaleidoscope (**Geometry**) and a second Bus Router (**Effect in or out**) that
has the clean Program on input 1 and the kaleidoscoped one on input 2: its Take switches the effect
in or out on the next beat, whichever Look is on air. The Viewers show both Previews, so you can see
what each Take will bring. Over OSC: `/lumensynth/router/take`, `/lumensynth/fx/take`, and
`/lumensynth/router/preview 4` to line up the Spiral.

## `color_grades.json`: Color: six grades of one picture

One photoelastic disc into six **Color** modules side by side, one technique each:

| Viewer | Settings |
|---|---|
| **Duotone** | Saturation 0, then Tint A (dark purple) to Tint B (gold) at Tint amount 1: the darks take A, the lights B |
| **Posterize** | Posterize 4 (four levels per channel), Saturation 1.4 |
| **Threshold** | Threshold on: black or white by luminance, the level swinging on an LFO, so the mask grows and shrinks |
| **Channel swap** | brg: the colours change places, the light and dark stay |
| **Levels** | In black 0.25, In white 0.75, Levels gamma 0.6: a harder, darker picture |
| **Hue cycle** | Hue shift on a rising-saw LFO over 4 bars, round the colour wheel once |

## `geometry.json`: Geometry: mirrors, tiles and edges

Two-line light (532 and 633 nm) from two off-centre sources gives a full-frame, lopsided **Source**, so
each **Geometry** shows what it does:

| Viewer | Settings |
|---|---|
| **Quad mirror** | Mirror quad: the top-left quarter folded into all four |
| **Tiles, mirrored** | Tiles 4 with Edge mirror: each tile the mirror of its neighbour, no seams |
| **Spin off-centre** | Pivot (0.25, 0.3), Scale 0.6, Spin a quarter turn a bar, Edge repeat: the picture turns round a point that isn't the centre and fills in with copies |
| **Stretch, clamped edges** | Scale X 0.35, Flip H, Edge clamp, Position X on an LFO: past the picture's edge, its last column smears out |
| **Sliding mirror** | Mirror left to right, Position X on an LFO: the fold line stays put while the picture slides through it |

## `effect_chain.json`: Effect chain: moire from a turned copy

The moire technique from one Pattern: **Lines** (fine circles) and a **Geometry** copy of them, turned
2°, scaled 1.04 and shifted (its position and scale on slow LFOs), into a **Mixer** in **xor**: it
covers where exactly one of the two has a line, so the beats between them show as the moire. A
**Color** duotone grades it, its **Mix** (wet and dry, every Effect has one) swinging on an LFO
between the plain moire and the graded one.

## `magic_moire_studio.json`: Magic Moire Studio 1.6 as a patch

Magic Moire Studio's default screen, built from MagicLumenSynth modules: two Patterns (**Layer A**
and **Layer B**) into a **Mixer** (**Blend**), sent by a **Video Out** (**Live output**, sender
"Magic Moire Studio") at 1920 × 1080, and shown on **Viewer 1**. Two changes from the Studio's
default look make it show on a Viewer's dark background: both layers draw **white** lines (the
Studio's are black), and Layer B draws **wavy lines** instead of radial ones. Otherwise it draws the
Studio's look frame for frame: `tests/test_lumensynth_patches.py` checks it against the Studio's own
`render_frame`, with the same two changes. For the Studio's own default, set the colours to
`#000000`, Layer B's pattern to radial and the canvas to 2160 × 2160.

```
python -m lumensynth --patch patches/magic_moire_studio.json
```

### From the Studio to the patch

| Magic Moire Studio | In the patch |
|---|---|
| Layer A / B: pattern, weight, count, zoom, spin, start angle | `layer_a` / `layer_b`: `pattern`, `weight`, `count`, `zoom`, `spin`, `angle` (same units) |
| Spacing (px at the output size) | `spacing`: px ÷ the canvas's long side (84 px at 2160 = 0.0389) |
| Offset X / Y (px) | `offset_x` / `offset_y`: px ÷ the canvas's long side |
| Colour `#rrggbbaa` | `color` `#rrggbb` and `opacity` 0..1 |
| Spiral curl: clockwise / counterclockwise | `curl` -1 / 1. The Studio's default, follow spin, has no equivalent yet: the patch sets each layer's curl to where follow spin settles for its spin (A turns clockwise, so -1) |
| Blend mode | `blend`'s `mode`: the same six modes, the same maths (MoireField.glsl) |
| Show layer B off | `blend`'s `crossfade` 0 (A alone); 0.5 shows both at full |
| Sender name | `live`'s `sender` |
| Flip vertically | a Geometry module with `flip_v` between `blend` and `live` |
| Width, height | the patch's `canvas` (or `--size`) |
| FPS | File > Settings > frame rate |
| Look presets | Patches (File > Save), or a Preset per Pattern |

### OSC

The OSC layer is the host's, not the Studio's: `/lumensynth/<instance>/<parameter>`, with
`/norm` and `/depth` as in `host.py`. For example:

| Magic Moire Studio | MagicLumenSynth |
|---|---|
| `/moire/a/spin 12` | `/lumensynth/layer_a/spin 12` |
| `/moire/b/pattern spiral` | `/lumensynth/layer_b/pattern spiral` |
| `/moire/a/spacing/norm 0.3` | `/lumensynth/layer_a/spacing/norm 0.3` |
| `/moire/mode difference` | `/lumensynth/blend/mode difference` |
| `/moire/b/on 0` | `/lumensynth/blend/crossfade 0` |
| `/moire/live/name Stage` | `/lumensynth/live/sender Stage` |
