# Guides to the bundled patches

MagicLumenSynth ships 29 example patches (**File > Open patch**, under "Bundled with
MagicLumenSynth"). Each one demonstrates an idea: a light effect, a way of wiring modules, or a
way to perform. These guides say, for each patch:

- **What it teaches**, and what to look for while it runs;
- **How it's built**: the modules and the wires between them, and the parameters, fields,
  Modulators and Routers that do the work;
- **Why it's built that way**: the reasoning behind each choice;
- **Try this**: changes to make, to see the idea from another side;
- **With what's new**: where a newer feature (a Group, the Group library, Swap or History) would
  teach the same thing better. These are suggestions: the patches haven't been rebuilt that way.

A bundled patch opens unsaved, so change anything: **Save as** keeps your copy, and opening it
again from the menu brings back the original. When a bundled patch opens, the app shows its
one-paragraph description; **Read the guide** opens its page here. The words in **bold** are the
app's own, as GLOSSARY.md defines them. `patches/README.md` has the developers' notes on the same
patches (what the tests check).

## A suggested order

From the simplest to the most involved. Each builds on words and ideas from the ones before.

| # | Patch | Teaches | Needs |
|---|---|---|---|
| 1 | [Magic Moire Studio](magic_moire_studio.md) | moire from two Patterns and a Mixer | |
| 2 | [Effect chain: moire from a turned copy](effect_chain.md) | moire from one Pattern; Geometry, the Mixer's xor, an Effect's Mix | |
| 3 | [Kaleidoscope](kaleidoscope.md) | a chain of Effects; Phase into Interference; LFOs synced to the clock | |
| 4 | [Color: six grades of one picture](color_grades.md) | what the Color module's settings do | |
| 5 | [Geometry: mirrors, tiles and edges](geometry.md) | what the Geometry module's settings do | |
| 6 | [Logo fill 1: a clip inside a solid logo](logo_fill.md) | transparency, and a Compositor's mask, one box per step | |
| 7 | [Logo fill 2: only a logo's light parts](logo_fill_light_parts.md) | the Luma key, a mask and multiply: a clip in a logo that keeps its shading and its black outline | |
| 8 | [Interference and polarization](interference_and_polarization.md) | path difference as color: four classic experiments | |
| 9 | [Light: thin film, beats and stacked retarders](light_physics.md) | coherence, beats, and retarders that add | |
| 10 | [Soap film: a draining, swirling thin film](soap_film.md) | a module made for Interference's Path: a moving soap film, its colors from white light; motion with no memory, looping; an XY pad for a stir point | |
| 11 | [Laser speckle: a rough surface in a laser's light](laser_speckle.md) | speckle: a noisy Path into a laser's Interference, and why white light shows none; a shader the patch carries | |
| 12 | [Fields: wires into parameters](fields.md) | field-driven parameters and the Polarization kind | |
| 13 | [Modulation: LFOs and a Tracker](modulation.md) | LFOs, a Tracker's Measurements and Followers | |
| 14 | [Clock: a show synced to the beat](clock_show.md) | an LFO on every division of the master clock; Takes and the Mixer's Auto quantized to the bar | |
| 15 | [Clip show: four clips on a Chataigne timeline](clip_show.md) | a show run from outside: Chataigne's cues and curves, chasing LTC, drive Media clips, Takes, Presets and Effects' Mix at their `/now` addresses | Chataigne, and a loopback audio device to play the LTC into |
| 16 | [Audio In: sound into light](audio_in.md) | Audio In's Measurements into Followers, and its Spectrum and Wave into an ISF shader | music, and a device in the Audio settings |
| 17 | [DMX In: a console's pixel map as light](dmx_pixel_map.md) | a lighting console's pixel map as a picture, into a Mixer and a Polarizer's Light | a lighting console (or `tools/dmx_send.py`) sending Art-Net |
| 18 | [Camera: your hand as a controller](camera_hand.md) | the brightness key with Auto, and Followers from a camera | a camera |
| 19 | [Camera: a color key](camera_color_key.md) | the color key, the Mask, counting blobs | a camera, something green |
| 20 | [Camera: motion and flow](camera_motion.md) | the motion key and optical flow | a camera |
| 21 | [Camera: the camera as the light](camera_light.md) | a picture used as light, and as a path difference | a camera |
| 22 | [Matrix router: sources to screens](matrix_router.md) | the Matrix router and its Crosspoints | |
| 23 | [Bus Router: Program, Preview and Take](bus_router.md) | Program, Preview, Take, and a Router as an effect switch | |
| 24 | [MIDI and OSC: the TouchOSC layout's tour](midi_osc_tour.md) | the TouchOSC layout and MIDI Learn: Groups, Takes, Auto, the clock and the Blackout from a controller | a tablet with TouchOSC, or a MIDI controller |
| 25 | [Outputs: Full Screen and Video Out side by side](outputs_side_by_side.md) | one Matrix into a Full Screen and a Video Out; Viewers that follow an Output | a projector or second display |
| 26 | [Mapping: two projectors, edge-blended](mapping_two_projector_blend.md) | one canvas across two projectors: Mappings, soft edges, the blend helper and Blend check, then Keystone and Bend | |
| 27 | [Mapping: three projectors, edge-blended](mapping_three_projector_blend.md) | three projectors in a row, the middle one soft on both sides; a ramp, a grid and circles to judge a blend on; the starting point of [the projector run sheet](../projector-test-plan.md) | |
| 28 | [Mapping: three projectors through a 4K quad splitter](mapping_quad_splitter_three_projectors.md) | the same blend through a 4K-to-quad-1080p wall controller: one 3840 × 2160 Mapping, a surface per projector's tile | |
| 29 | [Video effects rack: another app's picture](video_rack.md) | Live inputs from other apps, through Effects | another app sending Spout, Syphon or NDI |
| 30 | [Camera: clean plate, walk in to cut](camera_clean_plate.md) | a Clean plate, the Mask in a Mixer, and a Measurement trigger that Takes | a camera, a room you can walk into |
| 31 | [Performance instrument: two sides, a crossfader and mirrors](performance_instrument.md) | a whole show in one patch: inputs conditioned once, a Matrix routing sources and generators to fixed slots, two sides as copies of one Group, a crossfader held in Difference, a logo, composition effects and a mirror stage | cameras, NDI senders, a PTZ camera and a tablet with TouchOSC, to play it fully |

The camera patches open without a camera too: Camera In shows nothing, and the patch waits until
you connect one.

## Ideas that come up throughout

- **Phase, not a picture, into Interference.** A Pattern has two outputs: its Picture (lines you
  can see) and its Phase (how far through its repeat each pixel is). Interference makes fringes
  from the *difference* between two phases, or from a path difference, so the Phase output is
  the one wired in. A Picture carries brightness only; into a beam it lights the beam but adds no
  path difference. ([Kaleidoscope](kaleidoscope.md), [Interference and
  polarization](interference_and_polarization.md))
- **Synced or free LFOs.** An LFO synced to the master clock lasts a number of bars, so it
  follows the tempo you tap or Link; a free one runs in Hz whatever the tempo. The patches sync
  the movements meant to land with the music and leave the slow, physical drifts free.
- **Depth is a share of the range.** An LFO's or Follower's Depth is a share of the whole
  parameter range, swung both ways round the value you set, and clamped at the ends. A Depth of
  0.5 on a 0 to 180° analyzer set at 90° swings it from 0 to 180°.
- **One Viewer per stage.** Most patches wire a Viewer to each stage, so you can see what each
  module adds. A Viewer sends nothing anywhere: Video Out is what leaves the app.

## With what's new: suggestions for the patches

The patches were made before the app had Groups, the Group library, Swap, History and the Feedback
module. They still work as they are. These changes would teach the same things more clearly, or
teach the new things too. Each guide has its own list; the main ones are collected here.

- **The same four sources twice.** [Matrix router](matrix_router.md) and [Bus
  Router](bus_router.md) build the same Fringes, Wedge, Disc and Spiral. Each could be a Group
  in the Group library, placed in both, so a Swap on any input changes what that input is,
  live, the way the starter rig's Routers do.
- **"Looks" as a name.** Two Bus routers are named **Looks** ([Bus Router](bus_router.md),
  [clean plate](camera_clean_plate.md)), the retired word. Renaming them (for example
  **Sources**, **Scenes**) would keep to the glossary; their OSC addresses use the id `router`,
  so nothing else changes.
- **Experiments as Groups.** Each experiment in [Interference and
  polarization](interference_and_polarization.md), [Light](light_physics.md) and
  [Fields](fields.md) is two or three modules; as a Group each, with Controls for the one or two
  parameters that matter (wavelength, wedge, analyzer), the node graph would read as four boxes
  and the Group's Parameters would show what to play with.
- **The built-in Groups.** The rack in [Video effects rack](video_rack.md) is Color then
  Geometry: the built-in **Layer FX** Group (Key, Color, Geometry, with Controls already chosen)
  does the same and adds a Key.
- **Feedback and History.** [Effect chain](effect_chain.md), [Kaleidoscope](kaleidoscope.md) and
  [Camera: motion](camera_motion.md) would each show the Feedback module well (Trails behind the
  moving moire, Copies of the kaleidoscope, trails of what moved), and with it module History:
  a module keeping its own past frames.
- **Presets for grades.** [Color grades](color_grades.md) shows six settings of one module; each
  could be a Preset of one Color, recalled in turn, which is how a performer would keep them.
