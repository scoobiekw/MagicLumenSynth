# Patches

The patches here ship with MagicLumenSynth: **File > Open patch** lists every file with a `"name"`
field under your own saved patches (after **Starter rig**, rig.py's), and opens it unsaved, so
**Save as** keeps your copy. The builds carry this folder (`lumensynth/bundled.py`). **File > New
patch** starts an empty one.

These are notes for developers. The guides for users, one per patch (what each teaches, how and
why it's built, and what to try, in a suggested order), are in [`docs/patches/`](../docs/patches/README.md).
Each patch file's `"description"` is what the app shows of it: File > Open patch's tooltip, and a
dialog when it opens, whose **Read the guide** opens its guide on GitHub. Its `"category"` is the
submenu of **File > Open patch** it is listed in: one of `bundled.CATEGORIES` (Pictures and
effects, Live input, Control and timing, Routing and outputs, Projection mapping).
`tests/test_lumensynth_patch_guides.py` checks every patch here has all three.

## `interference_and_polarization.json`: Interference and polarization

Four light effects from the Interference and Polarizer modules, each on a Viewer along the top:

| Viewer | What it shows | How |
|---|---|---|
| **Two sources** | Young's fringes: two point sources of a 532 nm laser, hyperbolae between them, drifting as Source B moves | two Patterns (`circles`) give the beams' phases, into Interference (Laser) |
| **Newton's rings** | a lens on glass in white light: colored rings that fade outwards as the path difference passes the light's coherence length; they breathe as the gap changes | a Pattern (`zone_plate`, path ∝ r²) into Interference's Path (White) |
| **Michel-Levy wedge** | a quartz wedge between polarizers: black at zero retardance, then the interference colors' orders; turning the analyzer from crossed to parallel swaps each color for its complement | Polarizer with a 1600 nm wedge, its analyzer on a slow LFO |
| **Photoelasticity** | a point load in a photoelastic disc: isochromatic color rings and the dark isoclinic cross where the stress lies along the polarizers, turning with them | a Pattern's phase (r) as an Airy stress function into Polarizer (Reading: stress), Spin 6°/s |

The Mixer differences Newton's rings with the disc, crossfading on an 8-bar LFO, into **Video Out**.
`tests/test_lumensynth_patches.py` checks the cross and the wedge's black.

## `audio_in.json`: Audio In: sound into light

An **Audio In** (scoobiekw/MagicLumenSynth#384) on the Audio settings' device (`settings`):
Followers of `Audio In/low`, `high` and `level` move a polar-grid Pattern's zoom, angle and
weight, and one of `mid` turns a Color's hue; its Spectrum and Wave feed **Audio rings**, an ISF
shader the patch carries (`shaders`), through its `audioFFT` and `audio` inputs. With no device
(CI) it draws at rest. `tests/test_lumensynth_audio_in_module.py` checks the shader hears a tone
through the patch.

## `kaleidoscope.json`: Kaleidoscope

An effect chain, with an LFO on each stage. Two Patterns' phases make white-light fringes (**Fringes**),
**Color** saturates them and turns their hue round once every 8 bars, and a **Kaleidoscope** folds
them into a star whose segment count drifts over 16 bars, its picture turning one way under mirrors
that turn the other. One Viewer per stage shows what
each effect adds. The LFOs are synced to the master clock, so the patch follows the tempo you tap.

## `fields.json`: Fields: wires into parameters

A wire can end on a field-driven parameter (the round ports under a box's inputs): then the
parameter varies across the canvas, its value plus Depth × what the wire carries there.

| Viewer | The wire | What it shows |
|---|---|---|
| **Vortex plate** | a radial Pattern's phase into Polarizer's **Fast axis** (Depth 180°) | a q-plate: the fast axis turns with the angle round the center, so crossed polarizers show four dark brushes, turning with Spin |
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

## The camera patches

Five patches play from a **Camera In** (the first camera, `device` any; type a camera's name to
choose another). Each feeds a **Tracker**, or uses the camera's picture as light, and each opens
without a camera: Camera In then shows nothing, the Tracker measures an empty picture and the
optics sit at rest, so the patch is ready for when you plug one in. The Trackers' dish is 2 (half
heights), so it takes in the whole of a 16:9 camera picture; at 1 it would leave out the sides. A
Tracker's Measurements are named after it (`Hand/x`, `Dye/blobs`): rename the Tracker and its
Followers follow. `tests/test_lumensynth_patches.py` plays each one from generated pictures.

### `camera_hand.json`: Camera: your hand as a controller

The brightness key with **Auto** (Otsu's threshold, so the room's light needn't be set by hand)
follows the brightest thing in front of the camera: a hand lit against a dark background, or a
phone's torch. Followers of `Hand/x` and `Hand/y` move the Fringes' Path offset and turn their tilt;
`Hand/area` (gain 3) turns the Wedge's analyzer from crossed towards parallel, so bringing the hand
nearer swaps the wedge's colors for their complements. **Lost** is center: with nothing keyed the
fringes drift back to rest. Auto always keys the brighter part of what the camera sees, so against an
even, dark background that means the hand; in front of a lamp or a window, turn Auto off and set the
threshold above them. The Tracker's overlay (its Viewer) marks the centroid it found.

### `camera_color_key.json`: Camera: a color key

The color key follows a **dye**: pixels whose hue is within **Tolerance** of **Hue** (green here,
which skin and warm room light seldom are; click a color in the Tracker's Viewer to pick another).
Grays, black and white never match. The **Mask** output is the camera's picture where the dye is,
transparent elsewhere. `Dye/blobs` counts the dye's separate patches, reading 1 at **Most** (6):
each green thing shown adds segments to the Kaleidoscope's 3, and `Dye/x` turns it. Hold up green
cards one at a time.

### `camera_motion.json`: Camera: motion and flow

The motion key keys what changed since the frame before, and the Tracker's optical flow measures
which way it moved: `Motion/flow_x` and `flow_y` (across and up and down) and `Motion/swirl`
(round). Moving across the camera turns the Rings' **Flow** (rings grow or shrink), up and down
shifts the Film's colors (its **Path offset**: the Film's tilt fringes aren't drawn under a
wired Path, so a Follower on its tilt would change nothing, scoobiekw/MagicLumenSynth#280), and a circling hand spins the kaleidoscope (**Stir**). The Followers'
release is long (1.5 to 2 s), so a stir carries on after you stop, like a spoon in a cup.

### `camera_clean_plate.json`: Camera: clean plate, walk in to cut

1. Empty the scene and press the Tracker's **Clean plate** (Parameters, Key): the brightness key
   then measures only what is brighter than that picture, so the room, its lamps and windows drop
   out. **Clear plate** forgets it.
2. Walk in. **What's new** (the Mask) is you; **You, in light** puts laser fringes only there
   (a Mixer in Intersect: the Mask's coverage, the fringes' color).
3. The patch's **Measurement trigger** (`measure_triggers`; the **Measurements** list shows it under
   `area`, where **+ Trigger…** adds another) fires the Looks' **Take** when `Scene/area` rises past 0.15,
   and re-arms once it falls below 0.10. The Take waits for the next beat, then puts the Preview
   (you, in light) on air. Walk out and in again to take the camera back.

Until you keep a plate, the key takes everything brighter than its threshold, most of a lit room.

### `camera_light.json`: Camera: the camera as the light

The camera's picture as light, not as a picture to measure. Into a Polarizer's **Light**, the camera
shines through a strained sheet (a point load, read as stress) between parallel polarizers: the
stress's colors over the room, turning with Spin. Into Interference's **Path**, each pixel's
brightness is a path difference (Path scale 1200 nm), so the camera's picture comes out in thin-film
colors: dark things black and white, bright things through the orders. An 8-bar LFO crossfades the
two into Video Out.

## `matrix_router.json`: Matrix router: sources to screens

Four light sources (Fringes, a Michel-Levy Wedge, a photoelastic Disc and a Spiral) into a **Matrix**,
whose three outputs stand for three screens. Each output has a crosspoint parameter, the number of
the input it shows, and one input can feed any number of outputs: the left and right screens both
show input 1. An LFO on the center's crosspoint (a rising saw over 4 bars) steps it through inputs
1, 2 and 3; the Matrix's quantize (next beat) lands each change on a beat. Set a crosspoint in the
Matrix's grid in the Parameters pane, or over OSC: `/lumensynth/matrix/output3 2`.

## `bus_router.json`: Bus Router: Program, Preview and Take

The same four sources into a **Bus Router** (**Looks**): **Program** is on air, **Preview** is lined
up next. **Take** swaps them at the next bar (its quantize), so the cut lands on the downbeat.
Program also feeds a **Kaleidoscope** and a second Bus Router (**Effect in or out**) that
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
| **Channel swap** | brg: the colors change places, the light and dark stay |
| **Levels** | In black 0.25, In white 0.75, Levels gamma 0.6: a harder, darker picture |
| **Hue cycle** | Hue shift on a rising-saw LFO over 4 bars, round the color wheel once |

## `geometry.json`: Geometry: mirrors, tiles and edges

Two-line light (532 and 633 nm) from two off-center sources gives a full-frame, lopsided **Source**, so
each **Geometry** shows what it does:

| Viewer | Settings |
|---|---|
| **Quad mirror** | Mirror quad: the top-left quarter folded into all four |
| **Tiles, mirrored** | Tiles 4 with Edge mirror: each tile the mirror of its neighbor, no seams |
| **Spin off-center** | Pivot (0.25, 0.3), Scale 0.6, Spin a quarter turn a bar, Edge repeat: the picture turns round a point that isn't the center and fills in with copies |
| **Stretch, clamped edges** | Scale X 0.35, Flip H, Edge clamp, Position X on an LFO: past the picture's edge, its last column smears out |
| **Sliding mirror** | Mirror left to right, Position X on an LFO: the fold line stays put while the picture slides through it |

## `effect_chain.json`: Effect chain: moire from a turned copy

The moire technique from one Pattern: **Lines** (fine circles) and a **Geometry** copy of them, turned
2°, scaled 1.04 and shifted (its position and scale on slow LFOs), into a **Mixer** in **xor**: it
covers where exactly one of the two has a line, so the beats between them show as the moire. A
**Color** duotone grades it, its **Mix** (wet and dry, every Effect has one) swinging on an LFO
between the plain moire and the graded one.

## `logo_fill.json` and `logo_fill_light_parts.json`: Logo fill 1 and 2

A clip inside a logo, one box per step, the long way round of the Shape mask module, which both
guides end on. The clip is the clip show's plasma. The logos are `media/lumensynth_mask.png` (solid
black on nothing) and `media/lumensynth_logo.png` (the same letters chiseled, white to gray, on a
black plate): LumenSynth in Old English Text MT, each letter stretched to fill a curved band, as on
1960s posters. The font itself isn't in the repo.

- **Logo fill 1**: the logo cuts the clip in a Compositor's `mask` mode, and a second Compositor lays
  that over **Background** (Solid).
- **Logo fill 2**: a Luma key takes the logo's black away first, so the clip fills the light parts
  only; then the logo goes back beneath the filled parts, which multiply it.

The Compositors named **Show ...** are only for the first Viewers: black can't be seen on a Viewer's
black. `tests/test_lumensynth_patches.py` checks each step's picture, and that a Shape mask gives the
same ones.

## `light_physics.json`: Light: thin film, beats and stacked retarders

| Viewer | What it shows | How |
|---|---|---|
| **Thin film** | a draining soap film's bands: dark at the thinnest, then the orders' colors, fading to pastel where it is thicker than white light's coherence length | a Thin film module's path into Interference's Path (white light, Reflected), Drain 0.85, Swirl 0.25 |
| **Two-line beats** | two spectral lines, 532 and 600 nm, each with its own fringes: where they are in step the fringes are sharp, where out of step they blur into each other's colors, every λ₁λ₂/Δλ (about 4700 nm) of path | Interference (Two lines) with 40 tilt fringes across, its Path offset on an LFO so the beats slide |
| **One wedge** | a 1500 nm quartz wedge between crossed polarizers: black at zero retardance, the orders either side | Polarizer, Wedge 1500 |
| **Wedge, plate, reversed wedge** | three retarders stacked through **Polarization**: the same wedge, a uniform 450 nm plate, and the wedge turned round (Wedge angle 180). The wedges cancel, leaving the plate's one flat color; an LFO on the reversed wedge's thickness pulls them out of step, and bands sweep across | Polarizer → Polarizer → Polarizer, each one's Polarization into the next one's Sample |

Retardances along the same fast axis add, and a wedge turned round has the opposite slope, so it
takes away what the first one adds. `tests/test_lumensynth_patches.py` checks the flat color and
the beats.

## `soap_film.json`: Soap film: a draining, swirling thin film

**Thin film** (scoobiekw/MagicLumenSynth#763) into Interference's Path in white light, with **Reflected**
on (Interference 0.3.0: the half wave the film's front surface adds, at every wavelength, so the
thinnest film is black) and Exposure -1. One Viewer shows the colors (and Video Out sends them), one the
film's path as gray. Drain 1 thins the top to nothing; Swirl 0.3 at Scale 0.35, Speed 2 loops/min
(a loop every 30 s); the stir point wanders on a 16-bar LFO on Stir X. The Perform view holds the
film's controls, so the patch's TouchOSC export draws Stir X/Y as an XY pad.
`tests/test_lumensynth_thin_film.py` checks the dark top and the colors below it, and the XY pad.

## `mapping_two_projector_blend.json`: Mapping: two projectors, edge-blended

A 3000 × 1080 canvas (Young's fringes, a 532 nm laser at Exposure -1.5, so nothing passes white)
into two **Mappings** at 1920 × 1080, **Left projector** and **Right projector**, as the blend
helper sets them (`mapping.blend`, 2 across, overlap 0.4375): input regions 0-0.64 and
0.36-1 of the canvas, one to one, soft across the 840 px they share. **Left / Right on the
wall** (Geometry, Position X ∓0.18, 540 px) put each Mapping's canvas-fitted picture back where
its projector lands, and **Wall** (Mixer, add) sums them. `tests/test_lumensynth_patches.py`
checks the Wall is the canvas, and each projector sends half the light in the overlap's middle.

## `mapping_three_projector_blend.json`: Mapping: three projectors, edge-blended

A 5184 × 1080 canvas into three **Mappings** at 1920 × 1080, **Left**, **Middle** and **Right
projector**, as the blend helper sets them (`mapping.blend`, 3 across, overlap 288 px = 0.15):
input regions 0-0.37037, 0.314815-0.685185 and 0.62963-1, one to one, soft 15 % across each
288 px overlap (the middle soft on both sides). The canvas is a test picture for judging blends
(**Test picture**, a Compositor): a gray ramp (a Pattern's Phase through Color, Saturation 0),
a 108 px cyan grid and magenta circles, into each Mapping through a neutral **match** Color of
its own (for matching projectors' brightness and color). **… on the wall** (Geometry, Position X ∓0.314815 and
0) and two add Mixers sum the three, as the wall does. `tests/test_lumensynth_patches.py` checks
the blend plan is square at 288 px, the Wall is the canvas, each neighbor sends half the light
in each overlap's middle, and the ramp runs white to black. `docs/projector-test-plan.md` starts
from it.

## `mapping_quad_splitter_three_projectors.json`: Mapping: three projectors through a 4K quad splitter

The three-projector patch's canvas and test picture, for a 4K-to-quad-1080p wall controller (one
3840 × 2160 input cut 2 × 2, tiles numbered left to right, top to bottom): one **Mapping**, **Quad
splitter**, at 3840 × 2160, with three surfaces pinned to tiles 1-3 (top-left, top-right,
bottom-left), each showing its own input (picture1-3, each from a neutral per-projector
**match** Color), with the three-projector patch's input regions and soft edges; tile 4 has no
surface. `tests/test_lumensynth_patches.py` checks each tile is what that patch's Mapping sends,
and tile 4 is black.
Until Combine output (#197) lands, this is how a splitter is driven.

## `video_rack.json`: Video effects rack: another app's picture

Another app's video through MagicLumenSynth's effects. **Texture In** takes a Spout sender (Windows)
or Syphon server (macOS), **NDI In** an NDI source on the network; `source` any takes the first one
found, or type a sender's name. A Bus Router (**Source**, cutting immediately) picks which goes on:
`/lumensynth/source/program 2` for NDI. **Grade** (Color) saturates and posterizes it and turns its
hue once every 4 bars; **Mirror** (Geometry) folds it left to right, breathing in and out on an LFO.
With no source the Viewers stay black until one appears. To send the result back, add a **Video Out**
after Mirror, and first type the other app's sender into Texture In's `source`: on "any" it could
take the Video Out's own picture, a feedback loop.

## `performance_instrument.json`: Performance instrument: two sides, a crossfader and mirrors

Step 1 of the performance instrument (scoobiekw/MagicLumenSynth#533, docs/performance-instrument.md
4.1): the A/B rig from what exists. Five input Groups of one design, each conditioned once (UVC
Camera 1 and 2, NDI PTZ with its head, NDI Phone, NDI Guest: a source behind a Bus router with two
standby clips, Color, Geometry), five Clips and nine generators (two MilkDrop presets, two ISF and
two Shadertoy shaders carried in the patch's `shaders`, three Patterns) are the Sources of
`sources`, a Matrix (#548), with the sides, the composition, the mirrors and the FX return
re-entering after them. Its outputs Cam 1, Cam 2, PTZ, Deck 1, Deck 2, Clip and FX (labels, #551)
are every source picker's inputs 1-7, and Aux, routed to nothing as the patch opens, their
input 8; FX send feeds the FX return (`fx_loop`): four chains
(Feedback and Twirl, Kaleidoscope and RGB shift, Edges and Delay, a MilkDrop preset) on a Bus
router's inputs, only the one on Program running. FX send starts on Mirrors, its Re-entry, so the
chains play the whole picture, one frame late (#882). No slot starts on a MilkDrop generator, and every
Bus router's Preview only selects (Keep Preview off).
Two sides, `side_a` and `side_b`, copies of one Group, each fed by two source-picker Bus
routers (`side_a_src1`, `side_a_src2`: Program, Preview, Take) just outside it, since a
Group refuses a Bus router fed from outside it; inside, Color/Geometry, a Mixer, Edges, Delay RGB,
Feedback, Twirl, RGB shift and a Kaleidoscope. Then `composition`
(the crossfader Mixer in Difference, a Compositor laying the `logo` Group over it, Feedback, pan and
zoom) and `mirrors` (two Geometry mirrors and a Kaleidoscope, each over a Mixer in Add). After
the Mirrors mix, `fx_loop_return`, a Compositor in the FX return Group, lays the chain on Program
over the whole picture: its second opacity is the strip's FX return level, 0 as the patch opens
(#882).
Last, `destinations`, a Matrix router after the processors (#631): its inputs are the program (the
mirrors under the FX return's level), the crossfader (before the logo, the composition's effects and the mirrors), each side alone, the logo and the Source
matrix's Cam 1, Cam 2 and PTZ; its Output labels Projector (the one Output, Full Screen), NDI
(an NDI program feed), Clean (a clean feed) and Record (spares, each on a Viewer, hidden from the window). Its Salvos are Show (the routing at
load: the program on the Projector), Clean, Safe: Logo and Safe: Cam 1, these three switching the
Projector and NDI; a Safe one idles the sides, the composition and the mirrors, since a
Matrix output that reaches no Output (a spare on its Viewer) keeps nothing on air. The window
shows four Viewers (#883): Side A and Side B, each wired after its side's Blur, and between them
Program (the Projector's picture) with Preview, which follows Selected, as a tab behind it.
`tests/test_lumensynth_performance_instrument.py` checks the sides and the input Groups are one
design each, the Matrix's wiring and that its Re-entries close their loops on it, that a generator
runs only while routed, the FX return's level (the Projector's picture at 0, at 1 and in Add and
Screen, and what FX send gives the chains), slot 8's Aux, what the window's Viewers show and keep running, the Destinations' routing, labels and Salvos and that Safe: Cam 1 idles the
processing, every Group Control answers at `/lumensynth/<group>/<control>`, and that
the crossfader in Difference is black when both sides pick the same sources. The generated TouchOSC layout is `performance_instrument.tosc`
beside it (#534): a tab row with each tab's level under it, the Master at the right under the
Composition tab, Tap and the crossfader; one page the four chains share (A1, A2, B1, B2), one each
the sides' effects and kaleidoscopes share, and a page each for the logo, the mirrors, the FX
return and the composition; over them a top row: a slot tab per Matrix output, sharing the Source panel (the output's
crosspoint as the rig's 5x5 grid of the Sources, the Re-entries under it, and 14 faders following
what is routed), Perform, and Setup (a page for each input Group, and Routing); each module's
controls grouped under its name, an effect's with a Bypass.

## `dmx_pixel_map.json`: DMX In: a console's pixel map as light

A lighting console's pixel map as a picture (scoobiekw/MagicLumenSynth#122): **DMX In** reads
Art-Net universe 0 from channel 1 as an 8 × 8 RGB map, rows from the top (192 channels).
**Pixels on the rings** (a Mixer in intersect, at the middle) gives a Pattern's rings the map's
color where they are; **Through a strained disc** (a Polarizer, the stress reading, parallel
polarizers) takes the map as its **Light**, so the console's colors shine through the disc's
stress colors. An 8-bar LFO crossfades the two into **Video Out**. The universes DMX In reads are
the DMX pane's (host-wide settings; the patch opens with the pane shown below the Master clock):
watch universe 0 there. With no console the map is black, and so is the disc. `python tools/dmx_send.py map --size 8` stands in for a console (pass `--port`
for a copy on ports of its own). `tests/test_lumensynth_patch_tours.py` sends dmx_send's map as
Art-Net over loopback to a real `dmx.DmxIn` and checks each map pixel, the rings' color and the
disc going from black to lit.

## `outputs_side_by_side.json`: Outputs: Full Screen and Video Out side by side

One **Matrix** feeding two kinds of Output at once: output 1 to **Projector (Full Screen)**, a
window on a display (`display` none until you choose one, so the patch opens anywhere), and output 2
to **To other apps (Video Out)**, a Spout sender on Windows or a Syphon server on macOS ("Magic
LumenSynth"). The two Viewers follow the two Outputs (`follows` output), so each shows what that
Output sends. The Full Screen shares its own frame too, as "Magic LumenSynth Full Screen
projector". For NDI, add an **NDI Out** on output 2 beside the Video Out.
`/lumensynth/matrix/output1 2` puts the Spiral on the projector on the next beat.
`tests/test_lumensynth_patch_tours.py` checks the two senders send different pictures, and the
same one once both crosspoints name input 2.

## `midi_osc_tour.json`: MIDI and OSC: the TouchOSC layout's tour

The starter rig's ids (`routera`, `routerb`, `mixer`, `output1`), which the shipped TouchOSC layout
(`lumensynth/touchosc/MagicLumenSynth.tosc`) addresses, with three Looks (built-in Groups of the
Group library) on each Router: Fringes, Rings and Grid on Router A (Quantize next beat), Spirals,
Grid and Rings on Router B (next bar); the Mixer's Auto over 8 beats. The layout's input rows grow
to three. What each control does:

| Control | Address | In this patch |
|---|---|---|
| Router A / B Program, Preview | `/lumensynth/routera/program 2`, `/preview 3` | which Look is on air, which is lined up |
| Take | `/lumensynth/routera/take` | swaps them at the Router's Quantize (A: the beat, B: the bar); lit while armed |
| Quantize | `/lumensynth/routera/quantize next_bar` | Now, Beat, Bar |
| Mixer crossfade, Auto, length, Mode | `/lumensynth/mixer/crossfade`, `/auto`, `/auto_length 8`, `/mode` | A to B; Auto fades it over the length in beats |
| Tap, clock source | `/lumensynth/tap`, `/lumensynth/clock_priority` | the master clock |
| FPS | `/lumensynth/frame_rate` | the frame rate, and what the app runs at |
| Blackout | `/lumensynth/blackout` | every Output to black over File > Settings' beats (4), and back; the patch and Viewers play on |

Presets and Swaps aren't on the layout; any OSC sender (or a MIDI control learned with MIDI Learn)
reaches them: `/lumensynth/mixer/preset/save Wide`, `/lumensynth/mixer/preset/recall Wide` (Default
is each module's defaults), `/lumensynth/group1/swap Spirals`. `tests/test_lumensynth_patch_tours.py`
plays every control of the layout against the patch, checks every control that follows the host
gets feedback, Router B's Take landing on the bar, the Blackout fading `output1` to black and back,
and a Mixer Preset saved and recalled over OSC.

## `clock_show.json`: Clock: a show synced to the beat

Every plain division of the master clock drives one synced LFO, so the whole show repeats every 16
bars: 1/16 (Rings' weight), 1/8 (Rings' zoom), 1/4 (Spiral's angle, a saw), 1/2 (Spiral's
weight), 1 beat (Grid's angle), 2 beats (Grid's zoom), 1 bar (Color's hue, a saw), 2 bars
(Color's saturation), 4 bars (the Kaleidoscope's rotation, a saw), 8 bars (its zoom) and 16
bars (the laser Fringes' path offset). **Deck A** (Rings, Spiral) and **Deck B** (Grid, Fringes)
are Bus Routers whose Takes land on the next bar; the **Mixer** (add) has Auto's Quantize next bar
(scoobiekw/MagicLumenSynth#167 added it to the Mixer, immediate by default) and a 4-beat length: a
press waits for the bar, then fades over it. Nothing runs free (no Spin, Flow or Drift), so tap the
tempo and it all follows. `tests/test_lumensynth_patch_tours.py` checks one LFO per division, the
output the same 16 bars on, and the Takes and Auto landing on the bar.

## `clip_show.json`: Clip show: four clips on a Chataigne timeline

The app's half of the clip show (docs/chataigne.md, scoobiekw/MagicLumenSynth#612): four Media clips
(`media/clip_show_*.mp4`, 6 s loops at 640 x 360, about 0.8 MB together) on two Bus Routers into a
Mixer, then Geometry, Kaleidoscope, Twirl, RGB Shift, Blur and Color into a Viewer. Written, with
the clips, the Chataigne project and its LTC file, by `tools/chataigne_clip_show.py`: change the
tool and run it again rather than editing the patch. A Media names its clip relative to this
folder (media.resolve), and the builds carry `media/`. The Effects rest at Mix 0 (Blur at Amount
0) until the timeline brings each in. `tests/test_lumensynth_chataigne_clip_show.py` checks that
every message the project sends is one this patch answers, the clips' size and length, the LTC
file's timecode, and that at most two of the resting Effects run at once.

## `laser_speckle.json`: Laser speckle: a rough surface in a laser's light

**Rough surface** is an ISF shader the patch carries (`shaders`): a random height (gray, 0 to 1) per
grain of **Grain** canvas heights; **Boil** is the share of each height that glides on to a new
random one every second, without a jump. Into Interference's **Path** (Path scale 2000 nm, Path offset 3000 nm: 3 to 5 µm of path), it
gives a 532 nm **Laser** speckle, each grain bright or dark by its own path, twinkling as a 4-bar
LFO nudges the offset; in **White light** the same surface is an even gray, its path far past white
light's coherence length. `tests/test_lumensynth_patch_tours.py` checks the laser's speckle
contrast, the white light's evenness, and that Boil 0 holds the surface still.

## `magic_moire_studio.json`: Magic Moire Studio 1.6 as a patch

Magic Moire Studio's default screen, built from MagicLumenSynth modules: two Patterns (**Layer A**
and **Layer B**) into a **Mixer** (**Blend**), laid over a **Solid** (**Background**) by a second
alpha Mixer (**Over background**), sent by a **Video Out** (**Live output**, sender
"Magic Moire Studio") at 1920 × 1080, and shown on **Viewer 1**. The Background starts at opacity 0,
the Studio's transparent default. Two changes from the Studio's
default look make it show on a Viewer's dark background: both layers draw **white** lines (the
Studio's are black), and Layer B draws **wavy lines** instead of radial ones. Otherwise it draws the
Studio's look frame for frame: `tests/test_lumensynth_patches.py` checks it against the Studio's own
`render_frame`, with the same two changes. For the Studio's own default, set the colors to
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
| Color `#rrggbbaa` | `color` `#rrggbb` and `opacity` 0..1 |
| Spiral curl: follow spin (the default) | `follow_spin` on (both layers), with `curl_ease` (the Studio's 5 s reversal) and `curl_trail` (its 0.5 turns) |
| Spiral curl: clockwise / counterclockwise | `follow_spin` off, `curl` -1 / 1 |
| Blend mode | `blend`'s `mode`: the same six modes, the same maths (MoireField.glsl) |
| Background: Transparent / White / Black / a color | `background`'s `opacity` 0, or `color` `#ffffff` / `#000000` / the color at `opacity` 1 (the color's alpha, for one see-through) |
| Show layer B off | `blend`'s `crossfade` 0 (A alone); 0.5 shows both at full |
| Sender name | `live`'s `sender` |
| Flip vertically | a Geometry module with `flip_v` between `over_background` and `live` |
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
| `/moire/background white` | `/lumensynth/background/color #ffffff` and `/lumensynth/background/opacity 1` |
| `/moire/live/name Stage` | `/lumensynth/live/sender Stage` |
