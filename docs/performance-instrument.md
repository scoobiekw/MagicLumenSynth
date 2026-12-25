# Performance instrument: the A/B rig from TouchOSC and Resolume, in LumenSynth

Status: **direction agreed, nothing built** (2026-12-15). The user settled it question by question;
section 3 lists the decisions and section 6 the tickets.

The user performs with an instrument of their own: a TouchOSC layout on an iPad playing a Resolume
Arena composition, with NestDrop for MilkDrop, cameras on liquid-light plates, a PTZ camera through
Companion, and StageFlow for mirrors. The goal is the same instrument in LumenSynth, following the
same principles, and better where LumenSynth allows: one app instead of several, a layout that
follows the patch instead of being edited by hand, and effects chains that can be swapped.

Read from `magictronic2026_thankful.tosc` (883 controls, the current version) and the
`Latest 1080.avc` composition (older: some effects chains differ from the layout).

## 1. The instrument today

**Two sides, A and B, played in tandem.** A look is built on one side (crossfader fully to A or
fully to B), and the crossfader is often held between the two: Difference and Inverse Difference
most of the time, Alpha and Add about one time in ten. So the crossfade is a third look made from
A against B, not only a transition.

**Each side is four layers** (A = layers 1-4, B = 5-8, the same design twice):

1. **Source 1**: a 10-slot source picker (Nest 1, Nest 2, SpoutJam, Blow, Squish, PTZ), then hue
   and saturation, mirror X/Y, invert, flip X/Y, rotate, and a pan/zoom pad.
2. **Source 2**: the same, plus how it blends into source 1 (Alpha, Difference, Inverse
   Difference, Add).
3. **FX**: an effects chain over the blend of 1 and 2 (RGB Rotate, Delay RGB, Edge Detect,
   Twisted/Twirl, Feedback Pro), each effect with a bypass and one to three settings. Locked for the
   whole set today, partly so playing stays instinctive, partly because it was easier.
4. **Kaleidoscope**: repetitions, spike, move X/Y about the centre, zoom and rotation in time with
   the tempo with ×2 and ÷2, blur, centre.

**After the A/B mix:** a **Logo** layer (its own source picker, transform, colour, drop shadow),
then the **Composition** (crossfader blend mode, Acuarela and Feedback Pro, a master
pan/zoom), then **StageFlow**, used as an easy way to layer mirrors over the whole composition.

**Input buses.** Some Resolume layers are not in the mix at all: they pick a source, condition it,
and offer it to the rest.
- **Blow** and **Squish** are cameras on liquid-light plates and dishes. Colour (R, G, B, darken,
  exposure, saturation, hue, levels, automask) and geometry live on their layer, which also holds a
  few clips of the same plates: to change a plate, a clip goes on air, the plate is swapped by hand,
  and the camera comes back.
- **PTZ** is a camera with presets, zoom and focus, through Companion (VISCA).
- **Layer 9** is bypassed in the mix and picks what goes out over Spout to NestDrop's third deck,
  **SpoutJam**, which runs a MilkDrop preset over it: the FX loop. Its result comes back as the
  "SpoutJam" source. This loop is what the user plays most at the moment.

**NestDrop decks** (Nest One, Nest Two, SpoutJam): each has 25 preset buttons (a MilkDrop queue,
rarely changed, by drag and drop) and 14 faders: animation speed, zoom, rotation, warp, horizontal
and vertical motion, stretch, wave, strobe on, speed and pulse width, bass, mid, target fps.

**Always on screen:** the crossfader, the 8 layer opacities, composition and logo opacity, and tap
tempo with ×2 and ÷2. A 10-page pager holds the rest (sources 1 and 2, FX and kaleidoscope for each
side, Logo, Composition), and an outer 8-tab pager holds the NestDrop decks, the cameras, Resolume
and StageFlow.

**Clock.** Pulse listens to the music, finds the tempo and the downbeat, and leads over Ableton
Link. That matters for improvised music. Taps should guide Pulse's detection, not replace it.

**Where it pinches.**
- Several apps to run and keep in step.
- The layout is edited by hand whenever an effects chain changes, and everything uses explicit
  addresses.
- TouchOSC warns about the number of distinct controls, even with pagers.
- A chain is fixed for the whole set.

## 2. What LumenSynth has, and what it needs

| Today | In LumenSynth | Status |
|---|---|---|
| Source pickers, input buses, a clip while a plate is changed | **Bus router**: Program/Preview, **Take** on the next bar (#73) | Built |
| A side's four layers, the same design twice | A **Group** per side, two copies; **Controls** answer at `/lumensynth/<group>/<control>` (#243) | Built |
| Swapping an effects chain | Group library and **Swap** (`/lumensynth/<group>/swap <name>`, #244, #246) | Built, not quantised, cuts at once |
| A/B crossfader and its blend modes | **Mixer**: alpha, add, difference, difference_inverted, xor, intersect, and LumenSynth's own mask, mask_inverted, luma_mask, luma_mask_inverted, and reveal (the Mixer alone: B arrives brightest first; the crossfader's button) (the Compositor also add_50, difference_50, difference_inverted_50: Resolume's 50 blends); **Auto** fades over beats | Built |
| NestDrop decks | MilkDrop **Preset modules**, rendered natively (ADR 0006) | Built, with NestDrop's speeds, band gains and wave mode (#535); presets picked by Group Swap |
| SpoutJam FX loop | A Preset module's `source` input draws a live picture into the preset | Built; needs the user's presets to check |
| Colour, transform, mirror, kaleidoscope | **Color**, **Geometry** (mirror modes), **Kaleidoscope** (#586: its own centre, turn and zoom, and the picture's under it) | Built |
| Edge Detect, Delay RGB, Feedback Pro | **Edges**, **Delay** (RGB), **Feedback** | Built |
| Twirl, RGB Rotate (spatial colour shift) | **Twirl**, **RGB shift** (#531) | Built |
| Logo: images with alpha, masks over cameras | **Media** plays PNGs with straight alpha; Mixer and Compositor alpha, intersect and mask modes (#530); Key | Built |
| PTZ through Companion | **PTZ** module, VISCA over IP (#274) | Built, no Companion needed |
| StageFlow mirrors over the composition | Geometry's mirror modes on the Composition | Partial: one mirror, not a layered stack |
| Movement in time with the tempo | **Modulators**: LFOs synced from 1/16 beat to 16 bars, ×2/÷2 on rates (#279) | Built (#529): once, loop and bounce, restart on the bar, a scale on each rate |
| Recalling a look | Per-instance Presets | Missing at the Group level |
| Tap to Pulse | Tap, ÷2, ×2 and **Resync** guide Pulse over OSC; Pulse moves Link (4.7) | Built (#532) |
| The TouchOSC layout | **Export TouchOSC layout for this patch** (#79, #398, #534): a strip and pages for one iPad, shared pages for copies of a design | Partial: labels fixed at export (#526) |

## 3. Decisions

1. **Sides are Groups.** A and B are two copies of one Group design: source 1, source 2 and their
   blend, the FX slot, the kaleidoscope. Mix layers and input buses are separate: inputs are
   conditioned once, upstream, and the sides pick conditioned inputs.
2. **Chains swap, on air.** Only each side's FX layer is swappable; the composition effects and the
   kaleidoscope stay fixed. A swap on a live side crossfades from the old chain to the new one over
   a number of beats, starting on the bar, with both chains running for the fade.
   **Gate:** every chain in the side's library is compiled when the patch loads, so a swap compiles
   nothing during the set. If a measured swap still drops a frame at 1080p or 4K, swaps lock to the
   side that is off air, and looks fall back to settings only.
3. **Fixed Control slots.** The FX slot shows a fixed set of slots (to be sized; about 8 faders, 3
   XY pads and 6 toggles) at fixed addresses. Each chain maps its parameters to the slots. When a
   chain loads, LumenSynth sends each slot's name and value back to TouchOSC, so the labels follow
   the chain and the layout never changes.
4. **Looks.** 8 per side, a row of buttons: tap recalls on the next bar, hold saves, the lit one is
   the last recalled. A look holds the side's whole state, its FX chain included, and glides to it
   over a number of beats (a setting).
5. **Movement in time.** Everything that moves has a rate in beats, with ×2 and ÷2 and a scaling
   factor. Shapes: loop, bounce, once. Whether movements restart together on the bar or run free at
   the right speed is a setting, because the user wants to try both.
6. **Clock.** Pulse over Link leads. Tap goes to Pulse, to guide its detection.
7. **Camera changes.** A clip of the same plates on the camera's Bus router, Take on the next bar.
   No tally for now (later, TallyArbiter is the reference).
8. **Controller.** TouchOSC on one standard iPad stays the main interface, with two-way sync.
9. **Later, not now:** large-stage mapping across many outputs (StageFlow's real job).

## 4. Design

### 4.1 Signal flow

```
inputs (each a Group: source -> Color -> Geometry)
  UVC Camera 1, UVC Camera 2, NDI PTZ, NDI Phone, NDI Guest
Source matrix (#548): inputs 1-25 the Sources (the inputs, 5 clips, generators: MilkDrop presets,
  ISF, Shadertoy, Pattern), 26 on the Re-entries (Side A, Side B, Composition, Mirrors, FX return)
  outputs Cam 1, Cam 2, PTZ, Deck 1, Deck 2, Clip, FX -> every source picker's inputs 1-7
  output FX send (it starts on Mirrors, its Re-entry, #882) -> four chains of effects -> the one
  a Bus router has on Program, back as FX return
  output Aux (it starts on nothing) -> every source picker's input 8

side A (Group)                         side B (Group, a copy)
  Bus router (source 1) -> Color/Geometry      the same
  Bus router (source 2) -> Color/Geometry
  Mixer (blend 2 into 1)
  FX slot (swappable Group, fixed Control slots)
  Kaleidoscope

Mixer (crossfader A/B, blend mode) -> Logo (Bus router of images; alpha or mask)
  -> Composition FX (fixed) -> Mirror stage
  -> the FX return's level (a Compositor: the FX return laid over the whole picture, #882)
Destinations (Matrix router, #631): inputs FX return (the program), Composition (the crossfader,
  before the logo and the mirrors), Side A, Side B, Logo, and the Source matrix's Cam 1, Cam 2, PTZ
  outputs Projector -> the Full Screen Output; NDI, Clean, Record (spares, on Viewers)
```

The inputs are offered to every source picker, so a camera is conditioned once and used anywhere.
The Source matrix gives each picker's slots a fixed meaning (slot 4 is always Deck 1) while what
plays there is routed: a single-destination router per slot, as NestDrop's queue was per deck. A
generator runs only while a slot routes it (only what an output on air shows runs), so
25 of them cost what the routed ones cost. Routing a Re-entry back into what feeds it is video
feedback, one frame behind, and asks to be confirmed (#553).

The Destinations matrix is the rig's destination router after the processors (#631): its
Crosspoints decide what each Output shows, and so what renders, since only what reaches an Output
runs (a Router's cut has no pass). Its Output labels are Projector, NDI, Clean and
Record. Only the Projector has an Output (Full Screen); the spares are kept by Viewers, which keep
them in the Matrix's row (its outputs grow by their wires), until an NDI Out or a recorder is
wired to one, so the patch opens with no NDI device. Four Salvos are saved with it:

| Salvo | Projector | NDI | Clean | Record |
|---|---|---|---|---|
| **Show** (the routing at load) | FX return | FX return | Composition | FX return |
| **Clean** | Composition | Composition | | |
| **Safe: Logo** | Logo | Logo | | |
| **Safe: Cam 1** | Cam 1 | Cam 1 | | |

Clean and the Safe Salvos switch the program's destinations, the Projector and NDI, and
leave the others as they are. Only what reaches an Output runs, following the port each wire leaves
from, so a Matrix output on a Viewer alone keeps nothing on air (on_air.py): with Safe: Cam 1
loaded, the Record spare still routes the program, but the sides, the composition, the mirrors and
the FX return go idle, until an Output is wired to it. A camera's receiver stays open while idle, so
cutting back is instant. Headless at 1920x1080 with no cameras or NDI, Show draws 32 passes
(43 before #631, when a Matrix kept on air what any of its outputs showed: the FX return ran though
no side had it on Program), Clean 24, Safe: Cam 1 5 and Safe: Logo 4. Show puts the program back,
as it was. The Program Viewer shows the Projector.

### 4.2 Swapping a chain on air

Swap today loads a library Group into a slot as one live edit, at once. On air it needs three
things:
- **Quantise**: start on the next beat or bar, like Take and Auto.
- **Crossfade**: the slot runs the old and the new chain side by side and mixes from one to the
  other over the fade, then drops the old one. The cost is a second chain's GPU time for those
  beats.
- **Pre-warm** (built, #735): at launch the app compiles the programs of every Group in the
  library into the shared program store (`Host.precompile`, `lumensynth/programs.py`, #509, #513)
  and draws each once, so a swap takes compiled programs.

The ticket measures a swap at 1080p and 4K (`tools/frame_profile.py`) and applies the gate in 3.2.

**Measured, #719** (1080p, this PC's GPU, two-module chains): a Swap compiles the new chain on the
next frame, so that frame takes about 32 ms (median of 20 swaps, against 3.6 ms steady), and the
first swap to a chain about 400 ms while its programs compile: one or two frames dropped at 60 fps
each time. Switching between chains that are already in the patch, an FX send Matrix feeding every
chain and an FX return Matrix choosing which one comes back, costs one crosspoint (0.3 ms) and no
slower frame; only the chain the return shows runs (on air), so the idle chains cost nothing.
Most of the 32 ms was the live edit itself (building the new graph and its framebuffers, running
it once off air, the undo history), not compiling: #735, below.

**Measured, #735** (`tools/swap_bench.py --cold`, 1080p, this PC's GPU, two-module chains, each
switch sent from another thread; measured while CI ran on the PC, so steady frames were about
9–10 ms, p95 about 22 ms). A Swap's graph now takes its textures and framebuffers from a pool
(`lumensynth/gl_pool.py`), is built and warmed up as the frame after the Swap arrives ends, and
lands as the next starts (ADR 0017), and the undo history copies cheaply. The worst frame after a
warm Swap went from about 36 ms (median of 20) to about 17–19 ms, split over two frames; the first
Swap to each chain after launch went from about 45 ms (one of three about 350 ms, compiling) to
about 20 ms (none over 26 ms), as later ones, after `Host.precompile` (about 0.4 s at launch for
the built-in and four saved Groups). A Swap's own work on those frames, timed apart from the GPU,
is now about 2 ms and 1 ms. Under that load even the two-Matrix route went over 16.7 ms on a third
of its switches, so whether a warm Swap stays under 16.7 ms on an idle GPU is to be checked with
the same tool; a route through Matrices (0.3 ms) is still the lightest change of chain.

A Swap keeps a send and return wired even when the library Group's ports are named otherwise than
the Group's (#719): see Swap in GLOSSARY.md.

### 4.3 Control slots and label feedback

A Group slot declares its slots (kinds and count). A chain saved for that slot maps its Controls to
slots; an unused slot is shown as empty. The slots answer at fixed addresses
(`/lumensynth/<side>/fx/slot/<n>`), so TouchOSC needs no change when a chain swaps. OSC feedback
gains names: on a swap, and on request, LumenSynth sends each slot's label and value, and the
TouchOSC layout shows the label next to the control.

Label feedback is built (#526). Feedback sends a label as `<address>/label <text>`: for each
Group Control, its name at its parameter's address and at the Control's own
(`/lumensynth/<group>/<control>/label`, which a Swap keeps); for each Matrix output, its label; and for
each Router, its inputs' labels as one message (`/lumensynth/<router>/inputs/labels <text> ...`).
They go out on a rename, a Swap, a patch load and `/lumensynth/sync`, as any changed value does. The
exported layout's labels listen for them: a label shows what the export drew until the name changes,
then shows the new name, cut the way the export cut it ("1 Saturation" on the sides' shared page reads
"Saturation"). A slot will answer `/lumensynth/<side>/fx/slot/<n>/label` in the same shape.

Each instance and Group also has a **short label** (#581, `lumensynth/short_labels.py`): its name
shortened to about 12 characters (without its Group's or the patch's name in front, cut at a word)
until it is edited beside the name in the Parameters pane, in the node graph's rename or with
`/lumensynth/<id>/short_label <text>` ("" goes back to the name shortened). Feedback sends it at
that address on a change, a rename and a sync. The exported layout uses it where a module's name
shows: a Group's tab, a group's name over its controls, a slot row's name and a Router's inputs;
a Group's tab and a group's name follow it live, as the labels above do.

### 4.4 Looks

A look is a snapshot of a side: every parameter in the Group, the FX chain's name, and modulator
settings. Recall is quantised (next bar) and glides over N beats; the FX chain part uses the
crossfade in 4.2. Looks are stored with the patch. OSC: `/lumensynth/<side>/look/<n>` recalls,
`/lumensynth/<side>/look/<n>/save` saves; feedback says which look was recalled last.

### 4.5 Movement in time

Modulators already sync to the master clock and stay in step with the bar. Additions:
- a **once** shape: one pass through, started by a trigger or a look, then holds;
- **bounce** and **loop** named as such in the shape list (the triangle and saw shapes);
- a **restart on the bar** setting, global or per modulator, to try against free-running;
- a **scale** on each rate, alongside ×2 and ÷2, so a movement can be tuned between the halvings.

Built in #529 (`lumensynth/modulators.py` has the detail). Shapes are listed as loop (the rising
saw) and bounce (the triangle); patches keep `saw_up` and `triangle`, so they load and save
unchanged. A modulator's settings, beside shape, sync, rate and the rest:
`/lumensynth/<instance>/<param>/mod/scale <0.25..4>` (the period × it; `/norm` on a log curve,
0.5 is ×1), `.../mod/restart <clock|bar|free>` and `.../mod/start`, a Trigger that starts a
once's pass (listed among the Triggers, so MIDI learns it). The patch-wide switch is
`/lumensynth/restart_on_bar <1|0>`, saved as the patch's `"clock": {"restart_on_bar": true}`;
synced modulators whose restart is `clock` (the default) follow it. It is off by default, so a synced
LFO runs as before: in step with the beat count, at phase 0 on the bar lines its division divides.
Under restart on the bar a once's start waits for the next bar line.

A look (#528) starts a once by firing its start as part of its recall: the look keeps modulator
settings, so a recall that lands on the bar sets them and then sends `mod/start` to each modulator
whose shape is once (all of them, or those the look names), in that one step. A pass that was
running when a patch was saved isn't saved; it rests until started.

### 4.6 Logo and masks

The logo is a Bus router choosing images (PNG with alpha) or masks. A **mask** blend mode on the
Mixer and the Compositor: the B picture's alpha (or luma) cuts out the A picture, so a logo or shape
can mask a camera. Alpha mode already lays an image with alpha over the mix.

Built (#530) as four modes after Magic Moire Studio's six: **mask** (B's alpha keeps A), **luma
mask** (B's brightness, Rec.709 luminance in linear light, keeps A), and each **inverted** (cuts A
out). B's colour isn't drawn. They are LumenSynth's own (`shaders/LumenMask.glsl`, reference
`lumensynth/masks.py`): Magic Moire Studio has no mask modes, and its six keep their numbers. On
the Mixer the crossfade runs as intersect's does: A alone at 0, A fully masked by B in the middle
(the first half is the mask's strength), B alone at 1. On the Compositor a mask layer masks
everything beneath it, its opacity the mask's strength.

### 4.7 Tap to Pulse

Pulse's manual (hybridconstructs.com/support/pulse/preferences) gives two routes:
- **OSC input**: Pulse listens on port 3334 (by default) for `/tap`, `/resync`, `/half` and
  `/double`, each an int32 or float32 of 1.
- **BPM Feedback** (Link): tap in the main application, and Pulse starts detecting in the new range.
  LumenSynth's tap already moves Link peers while Link leads, so this may work with no new code.

The ticket checks the Link route first. If it is not enough, LumenSynth's tap, ×2, ÷2 and a new
Resync forward to Pulse over OSC (host and port in Settings).

Built (#532). Checked by hand with Pulse 2.0.1, BPM Feedback on, LumenSynth following Link:
- **Link alone** carries a tap and ×2, ÷2 (Pulse takes the session's new tempo and detects around
  it), but not a Resync: LumenSynth can't move Pulse's downbeat over Link. So the OSC route is
  needed for Resync, and gives Pulse its own HALF and DOUBLE (pinned, as its buttons are).
- **Both at once** halve twice: ÷2 given to Link's peers and sent as Pulse's /half took 239.6 to
  59.9. So a press sent to Pulse is not given to Link's peers: Pulse moves the session, and
  LumenSynth follows it.
- File > Settings > Pulse: on or off (off by default), Pulse's host, its OSC Input port and the four
  addresses. Pulse's own default port, 3334, was taken by TouchOSC on the maintainer's PC: set
  both to a free one (3336 was used).
- Resync: Pulse's bar restarts on the beat hit, and Link brings LumenSynth's bar along. With no
  Pulse, LumenSynth's Resync starts its own bar on the nearest beat (kept while Link leads).

### 4.8 MilkDrop decks

ADR 0006 keeps queues and blending out of the Preset module ("that is the patch's job"). A deck of
25 presets as 25 instances behind a Bus router is heavy. A **MilkDrop deck** needs a design: one
instance that holds a queue of presets and switches between them, or a lighter way to keep 25
presets ready. That revisits ADR 0006, so it starts as a design question. Meanwhile the Source
matrix (#548) is the deck: presets as Matrix inputs, Deck 1 and Deck 2 as its outputs, and only the
routed presets run; what it lacks is NestDrop's blend from one preset to the next. The NestDrop-style
controls (speeds for zoom, rotation and warp, strobe on, speed and pulse width, per-band gains)
belong on the Preset module either way: built (#535, `lumensynth/milkdrop_controls.py`): speeds for
zoom, rotation, warp, horizontal and vertical motion and stretch, per-band gains and a wave mode
override, the controls that only work inside a preset's per-frame variables. The strobe is a generic
effect for any chain, not the preset's: the **Strobe** module (#754), not yet in the instrument. Picking presets is the Group library's Swap: each preset saved
as a library Group, swapped into a deck Group (decided on #535, which supersedes the deck design
question, #536). The user will point to the SpoutJam presets they play, as
the test set for the FX loop.

### 4.9 Mirror stage

A layered mirror stack over the composition: a short chain of Geometry mirrors, each with its own
mix, playable as a group. Possibly no new module: a Group of Geometry instances and Mixers.

### 4.10 The TouchOSC layout

One standard iPad, landscape. Built from the patch, never edited by hand:
- an **always-visible strip**: crossfader and its blend mode, side and logo levels, the two rows of
  looks, tap, ×2, ÷2, resync;
- **pages** for each side (sources, FX slots, kaleidoscope), the inputs (cameras, PTZ, decks, FX
  loop), and the composition (logo, composition FX, mirrors);
- controls of one design (side A and side B) share one page design, so the count stays down;
- labels from feedback (4.3), so a swapped chain relabels itself.

Built (#534), drawn as the maintainer's rig is: a tab row over the strip, each tab's level right
under it (the Perform view's entry named as the tab), the Master at the right under the
Composition tab, as tall as the others, the levels running down to the crossfader along the bottom between Timing and Tap (Timing opens the global Quantize, ÷2, ×2 and Resync, #903), as the rig's ÷2 and ×2
(#532). The room once kept for the looks (#528) went to the levels, as the maintainer asked. The tabs are A1, A2, A FX, A Kaleido, B1, B2,
B FX, B Kaleido, Logo, Mirrors, FX return (#882: the chains' Bus router and, under its row, the Controls of the chain on Program, #889; the level under the tab), Composition; under them, along the bottom, a master row, as the rig's outer pager: a
slot tab for each output of the Source matrix (Cam 1, Cam 2, PTZ, Deck 1, Deck 2, Clip, FX, FX
send, Aux; #548), then Dest, then Perform, then Setup. The slot tabs share one **Source panel**, the rig's Nest One:
the output's crosspoint as a 5x5 grid of the Sources, named by their labels (#551), where the rig
has its 25 queue buttons (rows 34 high on a 50 pitch, the rig's 40 on 60, so a row of the
Re-entries fits under them), and under them the rig's 14 faders (closer together where X/Y pads stand beside them), playing what the output routes:
its parameters marked for performance (#552; a Group's, its marked Controls), one block of OSC
messages per Matrix input, the routed one's enabled by the crosspoint's feedback. A Re-entry's
button takes a hold where it would feed back (#553). Setup, a tab row of its own, holds a page for
each input Group (UVC Camera 1, UVC Camera 2, NDI PTZ, NDI Phone, NDI Guest), laid out
alike as one design, NDI PTZ with its head, and Routing. A page groups each module's controls
under its name, an effect's Bypass beside its name (the maintainer's choice over the rig's Bypass under the panel); A2's page holds
its blend mode (hidden on A1) as a grid at its right, two modes a line, Geometry's Mirror a grid beside it; a source's Preview row sits under its Program at half height, as
the rig's, and each geometry cluster with its Mirror row inside it, a page's groups in signal order from left to right; the crossfader's
blend is on the Composition page, the strip keeping the levels alone; Tap shows the tempo; tabs of one kind share one set of
controls, which carry one block of OSC messages per tab and play the picked tab's (Resolume's
`/selected`, done in the layout: A1, A2, B1 and B2 are one page). For the levels, each side became
a stack as in Resolume: a Compositor of its two sources over black (layer 1 and 2 opacities, 2's
blend mode), then an FX mix over the effects, then the kaleidoscope's mix; and the composition's
layer 1 opacity is the Master. Each colour section has an Invert. As in the rig, every tab has a colour of its own (#568),
which its level, its page's controls and the strip's take share, and an X with its Y is one XY pad on every page
(`docs/touchosc-style.md` gives the rules the tests check). The instrument patch lays out all 290 of its controls (and the
effects' Bypasses, and the Source panel's faders and pads) in 803 TouchOSC nodes (the hand-made layout had 884). Labels are baked in, each named after its control,
for #526 to drive. The Destinations Matrix (#638) has a page of its own under the Dest tab (#632), as a router's
panel: its Salvos (Show, Clean; Safe: Logo and Safe: Cam 1 apart at the right, red, held to load)
over a modal XY panel: the destinations (Projector, NDI, Clean, Record), each showing its source;
pick one, then punch a source, and it goes back to the destinations. A Source matrix Salvo would
have a row of its own on the Source panel.

## 5. Build order

1. The patch with what exists: inputs, two sides as Groups, crossfader, logo, composition FX,
   mirror stage, a fixed FX chain. Played from an exported layout.
2. Paged TouchOSC export with the strip, and label feedback.
3. Pre-warm, then on-air swap with the gate measurement, then Control slots.
4. Looks.
5. Movement: once, restart on the bar, scale.
6. Mask mode, Twirl, RGB shift.
7. Tap to Pulse.
8. MilkDrop deck (design first) and NestDrop-style controls.

## 6. Tickets

Sub-issues of #523, the tracking issue:

| Step | Ticket | Needs |
|---|---|---|
| 1 | #533 The instrument patch from what exists | (#531 for its FX chain) |
| 2 | #534 Paged TouchOSC export with the strip | #533, #526 |
| 2 | #526 Feedback sends labels | |
| 2 | #548 The Source matrix and the Source panel | #534, #551, #552, #553 |
| 2 | #551 Matrix input and output labels | |
| 2 | #552 Parameters marked for performance | |
| 2 | #553 Confirm a crosspoint that feeds back | |
| 3 | #524 Compile a Group library at patch load | |
| 3 | #525 Swap on air: quantised, crossfading (the gate) | #524 |
| 3 | #527 Fixed Control slots | #526 |
| 4 | #528 Looks | #525 |
| 5 | #529 Movement: once, bounce, restart on the bar, scale | |
| 6 | #530 Mask blend mode | |
| 6 | #531 Twirl and RGB shift | |
| 7 | #532 Tap guides Pulse | |
| 8 | #536 MilkDrop deck (design first, revisits ADR 0006) | |
| 8 | #535 NestDrop-style controls on the Preset module | |
