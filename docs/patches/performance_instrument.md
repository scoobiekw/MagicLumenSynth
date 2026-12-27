# Performance instrument: two sides, a crossfader and mirrors

`patches/performance_instrument.json` · **File > Open patch > Routing and outputs > Performance instrument: two sides, a crossfader and mirrors** · [All guides](README.md)

## What it teaches

**How to play a whole show from one patch.** The patch is an A/B instrument: inputs conditioned
once, a **Source matrix** routing them, clips and generators to fixed slots, two **sides** that
each build a look, a **crossfader** held between them, a **logo**, the **composition** and a
**mirror stage**. [The performance instrument design](../performance-instrument.md) has the plan it
comes from.

It teaches five ideas:

- **Condition an input once, use it anywhere.** Each camera gets its color and geometry once,
  upstream, and every source picker offers the conditioned picture.
- **Fixed slots, routed sources.** The sides' source pickers have eight fixed slots (Cam 1, Cam 2,
  PTZ, Deck 1, Deck 2, Clip, FX, Aux); a **Matrix** decides what plays in each, from 25 Sources (the
  cameras, five clips and generators: MilkDrop presets, ISF and Shadertoy shaders, Patterns), as
  NestDrop's 25-preset queue did for a deck. Only what a slot routes runs.
- **One design, two copies.** Side A and Side B are two copies of one **Group**: change the
  design, copy it, and both sides play the same way, at `/lumensynth/side_a/...` and
  `/lumensynth/side_b/...`.
- **The crossfade is a look of its own.** The crossfader starts in **Difference**, held in the
  middle: what you see is A against B, not a transition from one to the other. Its `curve`
  (`/lumensynth/crossfader/curve`, on the **Crossfader** Mixer in the Composition group) shapes
  the move: **Full middle**, the default (each side full from its own end to the center, as
  Resolume's), **Linear**, **S-curve** (slow off each end, quick through the middle), **Equal
  power** (about 0.71 each in the middle, so the brightness holds) or **Ease at center** (quick
  off each end, slow through the middle, to hold the blend). S-curve and Ease at center ease Full
  middle's levels, so the blend held in the middle is both sides at full. **Alpha** is the plain
  crossfade: half of each side in the middle, on every curve. The first and last twentieth of the
  fader's travel are landing zones: Side A alone, and Side B alone. Auto moves the position
  evenly, so it follows the curve too.
- **A loop through another effect.** The Matrix's **FX send** output goes into a chain of effects
  (one of them a MilkDrop preset's Picture in), and the result comes back into the Matrix as
  **FX return**, as the SpoutJam deck did. The sides, the composition and the mirrors come back
  too (the **Re-entries**), so any of them can be sent through the FX chain or played in a slot.
- **A send and return over the whole picture** (scoobiekw/MagicLumenSynth#882). The **FX return**
  level, on the strip after Mirrors, lays the FX chain's picture over everything, the logo and the
  mirrors included: at 0 the picture is untouched, at 1 (blend Alpha) it is the whole picture
  through the effects, and in Add or Screen the effects are laid over the untouched picture, as a
  mixing desk's return. FX send starts on **Mirrors**, the whole picture's Re-entry, so the
  effects' picture is one frame behind the picture it is laid over; route FX send to any one
  Source to play that through the effects.

What to look for: **Side A** shows Deck 1 (Plasma), **Side B** shows Deck 2 (Rough surface),
and **Program**, between them, shows the two differenced: black where they agree, color where
they don't. **Preview**, a tab behind Program, follows Selected: the box last clicked in the node
graph, or what the Bus router whose Preview changed last has lined up, before a Take puts it on
air. With no camera the camera inputs are black, so each side's Source 1 adds
nothing until one is plugged in.

## How it's built

```
inputs, each a Group, one design:
  UVC Camera 1, UVC Camera 2   Camera In -> Color -> Geometry
  NDI PTZ                      the same with NDI In, plus a PTZ head (VISCA over IP)
  NDI Phone, NDI Guest         the same with NDI In

Source matrix (Matrix Router, Quantize immediate)
  inputs  1-5   the input Groups (after their Color and Geometry)
          6-10  Clip 1-5 (Media)
          11-19 Spiral Bloom, Shader Tide (MilkDrop); Plasma, Rough surface (ISF);
                Disk distance, Game of life (Shadertoy); Spiral, Circles, Zone plate (Pattern)
          20-25 empty, for your own
          26-30 Side A, Side B, Composition, Mirrors, FX return (the Re-entries)
  outputs Cam 1, Cam 2, PTZ, Deck 1, Deck 2, Clip, FX -> every source picker's inputs 1-7
          FX send (starts on Mirrors, input 29) -> FX return (Group): each of four chains; the
            one its Bus Router has on Program -> input 30, and its level (below)
          Aux (starts on nothing) -> every source picker's input 8

Side A source 1, Side A source 2 (Bus Routers: inputs 1-8, the Matrix's outputs; the Preview Viewer shows what one lines up)
Side A (Group)                                            Side B (Group) and its pickers: the same
    black (Solid) ───────────────────────────────────────┐ layer 1
    source 1's Program -> Color -> Luma key -> Geometry ─┤ layer 2: its opacity
    source 2's Program -> Color -> Luma key -> Geometry ─┴► layer 3: its opacity and blend (Compositor, Difference)
  -> Edges -> Delay RGB -> Feedback -> Twirl -> RGB shift
  -> FX mix (Mixer: before the effects, after them) -> Kaleidoscope (Kaleidoscope) -> Blur

Composition (Group): Crossfader (Mixer: A, B; Difference) -> Composition (Compositor: + Logo)
  -> Feedback -> color (Color: hue rotate, saturation) -> pan and zoom (Geometry)
Logo (Group): Logo 1-3 (Media) -> Logo picker (Bus Router) -> Color -> Geometry
Mirrors (Group): three times: a mirror over a Mixer (Add): Geometry, Geometry, Kaleidoscope;
  then the Mirrors mix (Mixer: the composition without them, with them; Alpha)
FX return (Group), its level: FX return (Compositor: layer 1 the Mirrors mix, layer 2 the chain on
  Program, its opacity the strip's FX return, its blend Return blend)
Destinations (Matrix): inputs 1 FX return (the program: the Mirrors mix under the FX return's
  level), 2 Composition (the Crossfader: before the logo,
  the composition's feedback, color and pan and zoom, and the mirrors),
  3 Side A, 4 Side B, 5 Logo, 6-8 the Source matrix's Cam 1, Cam 2, PTZ
  outputs Projector -> Projector (Full Screen) and the Program Viewer;
          NDI, Clean, Record -> a Viewer each (spares; their Viewers are hidden: Window shows them)
```

Source 2's layer blends in **Difference** the way Resolume's does: its opacity (`blend`) at 0 is
source 1 alone, at 0.5 the full difference, at 1 source 2 alone (Compositor 0.2.0, for Add and
Difference inverted too). **Diff 50** is the old way: the full difference with the opacity all the way
up. The crossfader's **Reveal** brings Side B in brightest parts first, over the whole fader, and A2's
and B2's bring source 2 in over source 1 so; they have it where the other rows have Mask.
TouchOSC shows eight of the blend modes, each 50 to the right of its full mode: Alpha | Mask,
Add | Add 50, Diff | Diff 50, Inverse Diff | Inverse Diff 50. The app keeps every mode.

The sides' sources are numbered the same everywhere, the Matrix's output labels: 1 Cam 1, 2 Cam 2,
3 PTZ, 4 Deck 1, 5 Deck 2, 6 Clip, 7 FX, 8 Aux. They start on UVC Camera 1, UVC Camera 2, NDI PTZ, Plasma,
Rough surface, Clip 1, FX return and, Aux, nothing (black, until it is given a Source:
`/lumensynth/sources/output9 <input>`; Aux is the Matrix's output 9, after FX send, so the
outputs before it keep their numbers). FX send starts on Mirrors. No slot starts on a MilkDrop
generator (Spiral Bloom, Shader Tide): MilkDrop's preset maths run on the frame thread and cost
more than the rest of a frame at 60 fps, so route one only when it is played. The app reopens the
patch as it was left (last_patch.json), so the routing chosen in a show stays at the next start. Route one with
`/lumensynth/sources/output<n> <input>` (`output4 13`: Plasma on Deck 1). A Re-entry routed into
what feeds it (Side A or FX return into any slot, anything but a Source into FX send) is feedback,
one frame behind: the app asks first, and over OSC it needs `confirm` after the input number
(`/lumensynth/sources/output8 29 confirm` puts FX send back on Mirrors). The patch opens with FX
send on Mirrors and asks nothing: the crosspoint is saved in it.

| Group | Its Controls (`/lumensynth/<group>/<control>`) |
|---|---|
| **uvc1**, **uvc2**, **ndi_phone**, **ndi_guest** | `red`, `green`, `blue`, `darken`, `exposure`, `saturation`, `hue`, `levels`; `x`, `y`, `zoom`, `rotate`, `flip_x`, `flip_y` |
| **ndi_ptz** | the same without `x`, `y` and `zoom`, plus the camera's own: `pan`, `tilt`, `ptz_zoom`; `focus_mode` (autofocus) and `focus` (where the focus is, near to far: set it with autofocus off; with it on, it follows the camera, and its wheel says AUTO). On both controllers `ptz_zoom` and `focus` are wheels: two full drags take either from one end of its range to the other; `exposure_mode`, and `iris`, `shutter` and `gain` (with the exposure on manual; iris and shutter also in their priority mode); `max_speed` (how fast it pans, tilts and zooms); `preset`, `recall`. Its Source panel plays the camera only, laid out as the head on its Setup page, with buttons 1-8 for its presets (a tap recalls, a hold stores); its color and geometry are on its Setup page |
| **fx_loop** (FX return) | each chain's, a panel of the FX return tab: Feedback's `trails` (its decay), `fb_zoom`, `fb_rotate`, `fb_hue`, `fb_x`, `fb_y`; Twirl's `twirl` (its angle), `twirl_radius`, `twirl_x`, `twirl_y`; the Kaleidoscope's `segments`, `kaleido_rotate`, `kaleido_spin`, `kaleido_zoom`, `kaleido_x`, `kaleido_y`; RGB shift's `rgb_turn` (its rotate), `rgb_red`, `rgb_green`, `rgb_blue`; Edges' `edge_level` (its threshold), `edge_softness`, `edge_width`, `edge_glow`; Delay's `echo` (in beats), `delay_taps`, `delay_hue`, `delay_regen`, `delay_freeze`; MilkDrop's `send_mix` (how strongly it draws the sent picture in), `preset_zoom`, `preset_rotation`, `preset_warp`, `preset_decay`, `preset_bypass`; then `return` (the FX return's level over the whole picture: the strip's FX return) and `return_blend` (its blend: Alpha, Add, Screen and the Compositor's others); which chain is on air is its Bus router's, `/lumensynth/fx_loop_router/program` (1-4), `.../preview`, `.../take`; what the chains are sent is the Source matrix's FX send, `/lumensynth/sources/output8` (29, Mirrors, where it starts: the whole picture) |
| **side_a**, **side_b** | `s1_hue`, `s1_saturation`, `s1_x`, `s1_y`, `s1_zoom`, `s1_rotate`, `s1_flip_x`, `s1_flip_y`, `s1_mirror`, `s1_black`, `s1_white`, `s1_threshold`, `s1_softness` (its Luma key) and the same for `s2_`; `s1_opacity`, `blend_mode`, `blend` (source 2's opacity); `edges`, `edges_threshold`, `edges_width`; `delay`, `delay_green`, `delay_blue`; `feedback`, `feedback_decay`, `feedback_zoom`, `feedback_rotate`; `twirl`, `twirl_angle`, `twirl_radius`; `rgb_shift`, `rgb_red`, `rgb_green`, `rgb_blue` (each channel's distance), `rgb_rotate`; `fx` (the effects' level); `kaleidoscope`, `segments`, `kaleido_zoom`, `kaleido_rotate`, `kaleido_spin`, `kaleido_texture_x`, `kaleido_texture_y`, `kaleido_source_x`, `kaleido_source_y`, `kaleido_source_zoom`, `kaleido_source_spin` (the picture under its mirrors), `kaleido_spike_x`, `kaleido_spike_y`, `kaleido_ratio` (stretches its mirrored space, to stripes at the ends), `kaleido_polar` (its starburst), `kaleido_x`, `kaleido_y` (its center), `kaleido_blur` (the Blur after it) |
| **logo** | `program` (which logo), `hue`, `saturation`, `darken`, `invert`, `x`, `y`, `zoom`, `rotate`; on its TouchOSC page also the logo's blend, the Composition's `logo_mode` (`/lumensynth/composition/logo_mode`) |
| **composition** | `crossfade`, `mode` (the crossfader's blend), `auto` (fade over 8 beats, on the bar), `master` (the crossfader's picture, under the logo), `logo`; `hue_shift` (Hue rotate) and `saturation`, the whole composition's color; `feedback`, `feedback_decay`, `feedback_zoom`, `feedback_rotate`; `x`, `y`, `zoom`, `rotate`; `logo_mode` (the logo's blend: the Compositor's, so the Composition's Control, laid out on the Logo page, `"touchosc_page": "logo"`) |
| **mirrors** | `mirrors` (the Mirrors mix: 0 the composition without them, 0.5 and up with them); for n 1 to 3: `mirror<n>` (0 off, 0.5 layered at full, 1 the mirror alone), `mirror<n>_blend`, `mirror<n>_mode` (the fold; Mirror 3's, a Kaleidoscope, is its shape), `mirror<n>_rotate` |

Each side's source pickers are Bus routers of their own, beside the side's Group:
`/lumensynth/side_a_src1/program` (1-8) cuts, `.../preview` lines one up, `.../take` swaps them.

Each effect's on/off is its **Mix** (`edges`, `delay`, `feedback`, `twirl`, `rgb_shift`,
`kaleidoscope`): 0 is bypassed, and an Effect at 0 isn't drawn at all (#541). They all start at
0, so the sides show their blend clean. A side plays as a stack of four layers, each with a level,
as a Resolume composition: its two sources (layers 1 and 2 of its Compositor, over black, source 2
with a blend mode), then the effects (`fx`: the FX mix lays the effects' picture over what is
beneath it) and the kaleidoscope (its mix). The **Perform view** holds the strip the TouchOSC
layout keeps on screen, each level named after the tab it sits under: the crossfader and its
blend (the blend, a choice of the composition's Group, is laid out on its page); A1, A2, A FX, A Kaleido and the same for B; Logo; Mirrors (the Mirrors mix: at 0 none of the three is on air); FX return (its level over the whole picture: at 0 no chain runs); and Master,
the composition's level of the crossfader's picture (the logo stays over it).

## Why it's built that way

- **Inputs outside the sides.** A camera's color and geometry are set once for the room and the
  plate, not twice, once per side. The sides pick from the conditioned pictures.
- **One Matrix, single-destination outputs.** Each output is one slot of the pickers, so a slot
  keeps its place on the controller while what plays there changes: the TouchOSC layout's Source
  panel shows an output's crosspoint as the rig's 25 buttons, and the faders under them follow what
  is routed. Clips and generators enter raw: each side's source Color and Geometry condition what
  a layer picks. The Matrix comes before everything it feeds in the patch, so the Re-entries'
  wires are the ones that close their loops (one frame behind) and nothing upstream waits.
- **No standby clips on the cameras.** To change a plate, route a clip (Clip 1-5) into the
  camera's slot on the Matrix, change the plate by hand, and route the camera back: the Matrix
  reaches every source, so a camera needs no switch of its own (each input Group used to have a
  Bus router with two standby clips).
- **Each side's source pickers are Bus routers, for their Preview bus**: line the next source up,
  look at it on the Preview Viewer, and Take it when it's right. They sit just outside the side's Group,
  because a Group refuses a Bus router fed from outside it and the inputs come from outside (an
  architecture question for later); so their addresses are their own (`side_a_src1`), not the
  side's. They cut at once (Quantize immediate), as the rig's source pickers do.
- **The Matrix outside any Group**, for the same reason: it feeds the source pickers.
- **The FX send and return sit between two routers, the chains of effects between them.** The
  Source matrix's FX send is the first: it picks what is sent. In the **fx_loop** Group (named FX
  return) it feeds four chains, each into an input of the second, a Bus router, `fx_loop_router`:
  1 Feedback and Twirl, 2 Kaleidoscope and RGB shift, 3 Edges and Delay, 4 the MilkDrop preset
  Spiral Bloom. Its Program is the return, which comes back at two points: the Matrix's input 30
  (slot 7, in a side) and the second layer of the FX return's level, after the Mirrors. Only
  the chain on Program runs: a Router's other
  inputs stay idle, so MilkDrop costs a frame only while it is the one on air. Swap chains mid-show
  with `program` (a cut) or line one up on `preview` and `take` it.
- **The FX return tab shows the chain on Program.** Under the Bus router's row, which has the
  tab's full width, the tab holds its Take and the return's blend (Alpha, Add, Diff, IDiff) down the right, and one
  panel: the Controls of the chain that is on Program and no other's, each effect a card with its
  Bypass, its faders and an XY pad for its position. It follows Program whoever changes it (this
  controller, the other one, the app, a Take), so what is under the hand is always what is on air.
  The layout builds the panel for any Group whose Bus router picks between chains of its own
  Effects (it reads the wiring, not the names). A panel has every Effect the chain's picture runs
  through, so one that feeds two chains is on both; an input with nothing on it has no panel, and
  Controls beyond a panel's room go on a tab after it (FX return 2). A chain's Controls are the Group's Controls on
  that chain's Effects, so add or drop one in the Group's Controls. The router's buttons are named
  after each chain's last Effect (Twirl, RGB shift, Delay, Preset), as every Bus router's inputs
  are. With FX return routed in a slot, the Source panel plays one fader an Effect, as it did: the
  panel's other Controls carry no Performance mark (`"performance"` on the chains' Effects), so
  they stay off it.
- **The FX return's level comes after the Mirrors** (scoobiekw/MagicLumenSynth#882). As a Source
  in a slot the return is the bottom of a side's stack: the side's effects, the crossfader, the
  logo, the composition's effects and the mirrors are all done to it again. So the level is a
  Compositor of two layers after the Mirrors mix, the last stage before the Destinations: the
  Mirrors mix, and over it the chain on Program. It is a member of the FX return Group, so its
  level and blend are that Group's Controls and its page is one Perform tab with the chains'
  Controls; the Destinations' input 1 therefore reads FX return. At level 0 the picture is the
  Mirrors mix exactly and no chain runs, but the Compositor still draws: one pass more a frame
  than before.
- **FX send starts on Mirrors.** The Matrix's FX send (output 8) opens on input 29, the Mirrors
  Re-entry, so as the patch opens the level's 1 is the whole picture through the effects. A
  Re-entry is last frame's picture, so **the effects' picture is one frame late** against the
  picture it is laid over (at 60 fps, a sixtieth of a second). The return is laid over the picture after
  the point the Re-entry is taken from, so it is never in its own send. Routed to one Source
  (its page is under **Inputs ▾**), the chains play that Source in this frame, as before the
  level. The return's own Color and Geometry are gone: they were neutral, and cost two passes
  whenever the loop ran. With FX send on a Re-entry the Matrix draws that output itself each
  frame, one small pass, also while the level is at 0.
- **Slot 7 still plays the return in a side**, through the Matrix. While FX send is on Mirrors, as
  it starts, slot 7 plays the whole picture back into itself: the side is part of what is sent,
  so it is **video feedback**, one frame behind, and it builds on itself as feedback does. Route
  FX send to one Source and slot 7 plays that Source through the effects, as it did before the
  level.
- **Slot 8, Aux, is a spare of the sides' own.** The pickers are eight wide; the eighth plays the
  Matrix's Aux output, which routes nothing until it is given a Source, so a side can hold one
  more picture without giving up a camera, a deck or the clip.
- **A copy of the patch saved before #882 keeps its own routing** and plays as it did: open the
  bundled patch again to get the level, the panel's Controls and Aux.
- **Every Bus router's Preview only selects** (Keep Preview off, GLOSSARY.md): what it lines up
  runs only while something shows it (the Preview Viewer, which follows Selected, while its tab is
  in front), so nothing lined up runs a second chain unseen. A Take puts it on air from the frame
  it was last left at.
- **Every `zoom` runs from no zoom to 3x.** Each Group's Zoom (a Geometry's scale) has its
  range set to 1 to 3 in the patch, so its fader's foot is no zoom and its top is x3. Those
  Geometries' Weight (their inertia, 0 to 5 s) starts at 0.5 s, so a move or zoom eases in.
- **The window shows the Viewers that are used** (scoobiekw/MagicLumenSynth#883): Side A, then
  Preview and Program as tabs of one pane, then Side B. A shown Viewer runs what it shows, as a
  preview where it isn't on air: each side's Viewer is wired after the side's Blur, so it shows the
  side with its effects even while the crossfader is at the other end. One Viewer that follows
  Selected took the place of a "next" Viewer on each picker's Preview: with four of those shown,
  and FX lined up on A2's and B2's Preview, the window kept an FX chain running that nobody played.
  A2 and B2 now line up Clip. The Destinations' spares (NDI, Clean, Record) keep their Viewers,
  since a Matrix output lives by its wire, but hidden: an unshown Viewer keeps nothing running.
- **Side B starts on Deck 2.** Two sides on the same sources cancel to black in Difference.
- **Delay RGB keeps 32 frames**, about half a second at 60 fps: its colors can lag by up to that
  (a beat down to about 113 BPM); a longer delay is held at it. Each frame of history takes 17 MB
  at 1080p: the Delay's default of 60 frames, twice, would take the whole history budget (File >
  Settings, 2 GB) and stop the Feedbacks after it. On a 4K canvas a frame takes four times as
  much, so the two Delays need a budget of about 5 GB, or a shorter Max length.
- **Twirl and RGB shift after the Feedback**, where the empty place was left for them: Resolume's
  Twisted and RGB Rotate. The Twirl's opacity is its `twirl` (Mix); its angle swings from 0 to
  360° and back over 2 bars, an LFO synced to the tempo on `twirl_angle` (Depth 0.125 of its
  -720..720° range), so `twirl_angle` sets the center of the swing. RGB shift starts with each
  channel moved 1% of the frame height from its place, at 0°, 120° and -120°: `rgb_red`, `rgb_green` and
  `rgb_blue` push each further, and `rgb_rotate` turns all three directions together (put an LFO
  on it, a saw over a bar, to spin them with the beat). Both cost little at 1080p on the dev PC: about
  0.07 ms for the Twirl and 0.1 ms for the RGB shift when up, whatever their settings, and
  nothing at Mix 0.
- **A Kaleidoscope at the end of each side** (scoobiekw/MagicLumenSynth#586), in place of Resolume's
  Kaleido FX on the rig's Kaleido A and Kaleido B tabs, and moving as that did, in time with the
  tempo: its mirrors turn once every 16 bars (`kaleido_spin` 0.0625 turns a bar: the rig's 64
  beats) and its zoom swings in and out over 8 bars (the rig's 32-beat ping-pong: an LFO synced to
  the tempo, Depth 0.065, about x0.74 to x1.35), so `kaleido_zoom` sets the center of the swing.
  Its opacity is `kaleidoscope` (Mix, 0 at the start: not drawn, #541); `segments` is the rig's
  Repetitions; `kaleido_x`/`kaleido_y` move its center (the rig's Move), and the pattern turns
  and zooms about it; `kaleido_texture_x`/`y` stretch the picture under the mirrors across and up
  and down (the rig's Texture: Kaleido FX's Tex Width and Height), `kaleido_source_zoom` zooms it
  and `kaleido_source_x`/`y` move it (Kaleido FX's Shift), while the mirrors stay put; `kaleido_spike_x`/`y` bend its rings into stars and polygons
  (the rig's Spike), and `kaleido_blur` is a Blur after it (the rig's Fast Blur: at 0 it isn't drawn)
  (scoobiekw/MagicLumenSynth#589). They are the Kaleido tab's page in the rig's order: Repetitions,
  Texture, Spike, Move, Blur at the right. To fit that one page, `kaleido_zoom`, `kaleido_rotate`,
  `kaleido_source_x`/`y`, `kaleido_source_spin`, `kaleido_ratio` and `kaleido_polar` are Controls
  left off it (`"on_controller": false`): the rig has no faders for them either (its zoom and rotation
  are automation, here the Zoom LFO and Spin, and its page has no Shift, Ratio or Polar); they
  still answer over OSC and MIDI.
- **The logo's blend on the Logo page, the composition's color in its place**
  (scoobiekw/MagicLumenSynth#654). The logo's blend is the Composition Compositor's layer 2 mode,
  so it stays a Control of the Composition (a Group's Controls are its members' parameters), but
  it carries `"touchosc_page": "logo"`, which only the TouchOSC export reads: it lays it out as a
  grid at the Logo page's right, beside the logo's own controls. The Composition page has Hue
  rotate and Saturation instead, of a Color after the composition's Feedback, so a hue rotate
  turns the whole picture at once rather than compounding in the trails, and before its pan and
  zoom, so the mirrors and the Composition Re-entry get it too. A copy of the patch saved before
  this keeps its own Controls: open the bundled patch again to get them.
- **A destination router after the processors**, as a video engineer's rig has one: the
  **Destinations** Matrix's Salvos switch the program's destinations at once. **Show** (the routing at
  load) puts the program on the Projector; **Clean** the crossfader alone, before the logo, the
  composition's effects and the mirrors; **Safe: Logo** and **Safe: Cam 1** bypass the processing altogether, and since only what
  reaches an Output runs, the sides, the composition and the mirrors go idle: most of the
  frame. Clean and the Safe ones switch the Projector and NDI; Show all four. A Matrix
  output that reaches no Output keeps nothing running. The spares have Viewers, not Outputs, so
  the patch opens with no NDI device; wire an NDI Out to NDI to send it.
- **Mirrors in Add**, each over what came before, so the mirrors layer over the composition as
  StageFlow's did. A Mixer's crossfade follows Resolume's curve (its `curve`'s default, Full
  middle): `mirror<n>` at 0.5 is the mirror
  at full over the composition at full; past 0.5 the composition fades, and at 1 the mirror
  alone is on air. All three start at 0.5 and switched off.
- **One switch a mirror**: the Bypass of its Mixer, which passes the composition on as it was (in
  Add, a bypassed Geometry would lay the picture over itself). Picking a fold or a shape on the
  controllers switches the mirror on ("switches" on that Control); the level is only its strength.
- **One level over the three**: the Mirrors mix after them, the strip's Mirrors level, fades from
  the composition without them to the composition with them, so at 0 no mirror is on air,
  whatever the three are at (none of them runs then), and at 0.5 and up all three are.
- **A Luma key on each slot** (A1, A2, B1, B2), after its Color, so Exposure, Levels and Darken
  set what counts as black or white before it keys: **Black** and **White** (toggles, under
  Color's Invert on the TouchOSC page; both on keys both) to transparent, **Threshold** (how near black or white is keyed out wholly) and **Softness** (how
  much further is partly kept). Keyed out, the slot's layer shows the layers beneath it in the
  side's Compositor. It starts bypassed, so the rig looks as it did: press its Bypass (its name
  on the TouchOSC page) to key. A patch saved before it has no key: open the bundled patch again.

## Try this

- Plug in a camera: **UVC Camera 1**'s Camera In takes the first one it finds. Type your second
  camera's name into **UVC Camera 2**'s `device`, your NDI senders into the NDI Groups' NDI In
  `source`. **NDI PTZ head** takes the PTZ camera's address from the NDI source you chose beside it; if the
  camera's VISCA is somewhere else, type that into its `address` (a Tongveo gets its `profile`
  by itself; for another camera, pick or Learn one). Until the head's camera answers over VISCA, its controls move the camera
  over NDI through the Group's NDI In; once it answers, VISCA has priority (docs/adr/0014).
- Put clips in **Clip 1-5** and the **Logo** Media (PNG with alpha for a logo), then play a clip in
  a camera's slot: `/lumensynth/sources/output1 6` puts Clip 1 in Cam 1, `output1 1` brings the
  camera back.
- Route Spiral to Deck 1 (`/lumensynth/sources/output4 17`) and watch Side A change; wire a
  preset of your own into an empty input (20-25) and it joins the grid.
- Move the crossfader (`/lumensynth/composition/crossfade`) from 0 to 1, then try its other
  blends (`mode`): Difference Inverted, Add, Alpha. Then its curves
  (`/lumensynth/crossfader/curve`): Ease at center to linger in the blend, Equal power for an
  Alpha fade that keeps its brightness.
- Put the whole picture through the effects: raise the strip's **FX return** (FX send starts
  on Mirrors). Then set Return blend to Add and bring the level to half: the effects over
  the untouched picture. Pick another chain on the FX return tab (its Program row): the panel
  under the row changes to that chain's Controls.
- Play one Source through the effects in a slot: send Shader Tide into the FX chain
  (`/lumensynth/sources/output8 12`), line FX (slot 7, the FX return) up on Side A's source 2
  (`/lumensynth/side_a_src2/preview 7`) and bring the **Preview** tab to the front to watch it,
  then Take it (`/lumensynth/side_a_src2/take`). Put FX send back on Mirrors on its page,
  under **Inputs ▾** (the app asks first: it is a Re-entry).
- Give Aux a Source (its page under **Inputs ▾**, or `/lumensynth/sources/output9 14`) and pick
  slot 8 on any source row.
- Turn up side A's `kaleidoscope` and its `segments`, and side B's `delay`.
- Turn up side A's `twirl` and watch it swing on the beat; then side B's `rgb_shift`, and turn
  its `rgb_rotate`.
- On the Mirrors tab raise Mirrors, then tap Mirror 1's fold and pick one from its list: that switches it on. Its Bypass switches it off again.
- Load the Safe: Cam 1 Salvo (`/lumensynth/destinations/salvo/load "Safe: Cam 1"`): the Projector
  shows Cam 1 and the processing stops; load Show to bring the program back.
- Open `patches/performance_instrument.tosc` (File > Export TouchOSC layout for this patch makes
  it again) in TouchOSC: the bar along the top has Perform, Inputs ▾, Routing ▾ and Setup ▾. Under Inputs ▾, Cam 1 ... FX send and Aux share the Source panel: the output's
  25 Sources as the rig's grid with the Re-entries under them and the routed generator's faders
  under those; Perform is the strip and the sides' pages, the FX return's among them, its level under its tab. Routing ▾ has the Destinations, and Setup ▾ the inputs' own pages and the Routing settings.
- Color the moire patterns (Spiral, Circles, Zone plate): Inputs ▾ > **Colors** has a card for each, a
  picker for its Color and one for its Background, with its Opacity beside it (at 0 the
  background is not seen). Pull the Saturation fader down for a dusty blue or a warm gray; tap one of
  the eight colors under a pad to use it, hold one to store the color shown there. The eight are
  saved with the patch.
- Give each slot its own Sources with the Source matrix's **Filter** (#640): tick **filter** in the
  Matrix pane and the grid's cells become check boxes; untick, say, every generator in Cam 1's
  column and every camera in Deck 1's. In TouchOSC, Cam 1's tab now lists only what is left,
  packed from the first button, and Deck 1's its own list: so 25 buttons can serve more than 25
  Sources (a Source wired past 25 that isn't a Re-entry joins the list). The Matrix refuses a
  Source you unticked, wherever the pick comes from (the app, OSC, MIDI, a Salvo); one that is
  already on that slot stays until you pick another, and a Safe Salvo always loads whole (#941).
  Type a name and **Save filter set** to keep it in the patch; a button per
  Filter set appears on the Source panel, over the faders, and loads it (`/lumensynth/sources/filterset/load
  <name>`); over OSC, `/lumensynth/sources/filter/output4 13 0` leaves Plasma out of Deck 1 and
  `.../filter/clear` offers everything again.

## With what's new

- **Mask blend modes** are in the Mixer and the Compositor now, so the logo can cut a shape out of the
  picture: set its blend to Mask.
- **Planned:** swapping the FX chain on air with a crossfade (#525), Control slots that stay put when a
  chain is swapped (#527), and saved Looks for each side (#528).
