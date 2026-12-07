# Prior art for patchable visual modules

Research for issue #23 (parent map #21, vision #19). Question: how do existing
patchable visual systems connect their modules, what does the Resolume
ecosystem already offer for interference, lens, polarization and optics, is
there prior art for passing fields rather than pictures between real-time
modules, and what gaps could LumenSynth fill?

Gathered 2026-12-07. Every fact carries the URL it came from. Statements marked
**Unconfirmed** could not be traced to a primary source; statements marked
**Inference** are this note's reasoning, not a source's claim.

## Summary

- LZX's convention is one universal signal: 0 to 1 V on a 3.5 mm jack means
  0 to 100 % of whatever it drives, video and control alike, with every module
  locked to one shared sync. Because of that, LZX passes **coordinates**
  (horizontal and vertical ramps) between modules, not just pictures: a
  Navigator rotates the ramps before a shape generator draws from them. That is
  the clearest prior art for "fields, not pictures".
- Resolume's plugin seam is narrow: an FFGL effect gets the input texture(s)
  plus scalar parameters, effects chain strictly top to bottom, and the only
  2-input plugin type is the mixer (blend mode). There is no side channel
  between plugins. Anything a module wants to pass on has to travel inside the
  picture.
- Others already pack non-picture data into the picture under that constraint:
  a third-party FFGL lens plugin reads its depth field from alpha, luma, or a
  depth map packed side-by-side or over-under in the same frame.
- The ecosystem has many optics-flavoured single effects (chromatic aberration,
  lens flare, bokeh, diffraction-grating foil, thin-film soap bubble, pinhole
  diffraction, water caustics) and one moiré source, but no polarization
  effect was found, no effects that compute interference **between** two
  inputs, and no shared signal convention that lets one vendor's modules hand a
  field to the next.

## 1. LZX Industries: how a video synth patches

### The signal

- LZX's community-posted "Patchable Video Standard" (posted by `creatorlars`
  for LZX, 8 Jan 2019, marked "work in progress"): "An input voltage of +/-1V
  corresponds to +/-100% of a parameter's range"; signal generators output
  unipolar 0 V to +1 V; inputs tolerate up to +/-12 V so the system can
  cross-patch with Eurorack audio gear; inputs are 100 kΩ to 0 V; outputs must
  drive up to four inputs with no more than 5 % loss; signal paths pass DC to
  10 MHz; jacks are 3.5 mm TS. The standard is RGB with separate channels;
  composite inputs are decoded to RGB and encoding belongs to output modules.
  <https://community.lzxindustries.net/t/the-lzx-patchable-video-standard/842>
  (This is a forum post by an LZX-affiliated account, not a manual. The
  poster's identity as LZX's founder is **Unconfirmed**.)
- LZX's own glossary: LZX video is unipolar, "voltages outside 0 to 1 V are
  ignored"; the Encoder "accepts arbitrary signals in the zero to one volt
  range". Keys are "a video signal that controls a transition between two or
  more other video signals" (also called alpha, matte).
  <https://lzxindustries.net/docs/guides/glossary>
- The current (digital-I/O) system keeps the convention: the Digital Video In
  outputs "four 1 V video signals: Y, R, G and B" on its jack panel, and the
  basic patch is Y, R, G, B from Digital Video In "through your modules" into
  Digital Video Out. <https://lzxindustries.net/docs/guides/video-system/overview>
- Videomancer, LZX's FPGA instrument, has "1V modular RGB in and out" and four
  inputs "Configurable as control voltages or line level audio signals"; each
  parameter's value is the sum of its manual control, its modulation operator
  and MIDI; it runs at 10-bit precision; modulation updates once per frame or
  field. <https://lzxindustries.net/instruments/videomancer/manual/user-manual>

**Takeaway:** one range (0 to 1 = 0 to 100 %) for every signal, so any output
can drive any input, and a picture channel is just another signal.

### Sync

- "Video modules need a common timing reference to work together." A Video Sync
  Generator feeds each module its own copy; modules with SYNC THRU pass a
  buffered copy on (chains of up to four).
  <https://lzxindustries.net/docs/guides/video-system/video-sync>
- Glossary: without a shared genlock reference, signals "can't be combined
  cleanly". <https://lzxindustries.net/docs/guides/glossary>

**Takeaway for Resolume:** the host already supplies the shared clock: every
FFGL plugin in a composition renders at the composition's frame, and Resolume
hands plugins the BPM and bar phase (`FF_SET_BEATINFO`, below). LumenSynth does
not need its own sync convention, only a shared definition of phase and time.

### Ramps: coordinates as signals

- Glossary: a ramp generator outputs a sawtooth matched to the picture,
  horizontal (one per line) or vertical (one per frame); "Ramps supply
  coordinates for drawing shapes and patterns."
  <https://lzxindustries.net/docs/guides/glossary>
- Navigator takes H and V ramps as X/Y coordinates and rotates, anchors and
  translates them; the typical patch sends Visual Cortex's ramps through
  Navigator "before passing them to a shape or pattern generator", which then
  draws a rotated shape. <https://lzxindustries.net/modules/navigator/manual>

**Takeaway:** in LZX the thing patched between modules is often a **field**
(a coordinate per pixel), and geometry is changed by processing that field
before anything is drawn. This is the closest prior art to LumenSynth's
"Field" idea, and it is analog and per-pixel.

## 2. Resolume's plugin seam

### FFGL

- Plugin types: `FF_EFFECT = 0`, `FF_SOURCE = 1`, `FF_MIXER = 2`.
  `ProcessOpenGLStruct` carries `numInputTextures` and `inputTextures` (each a
  GL texture handle with width and height) plus `HostFBO`. Parameter types are
  scalars, colours, positions, options, events, text and file
  (`FF_TYPE_STANDARD`, `FF_TYPE_RED`, `FF_TYPE_XPOS`, `FF_TYPE_OPTION`,
  `FF_TYPE_EVENT`, `FF_TYPE_TEXT`, `FF_TYPE_FILE` and others). Hosts can pass
  `bpm` and `barPhase` via `FF_SET_BEATINFO`. The header defines no pixel
  format. <https://github.com/resolume/ffgl/blob/master/source/lib/ffgl/FFGL.h>
- Resolume's fork targets "Resolume 7.3.1 and up"; FFGL 2.2 is its latest
  stable SDK, and plugins can rename parameters and option elements on the
  fly. <https://github.com/resolume/ffgl>
- **Unconfirmed:** that Resolume always passes exactly one input texture to an
  effect and two to a mixer. This matches the plugin types and this repo's own
  plugins in `resolume/`, but no Resolume page states it.

### How Resolume chains

- Effects in one slot "are applied in order, starting with the top one", each
  processing the output of the one before; clip effects, then layer/group
  effects, then composition effects. <https://resolume.com/support/en/effects>
- The Video Router (Layer Router) source takes "the output of a single layer or
  the layers below the router into another layer"; on Arena groups can be
  inputs. <https://resolume.com/support/en/7.7/sources>. This is the only
  documented way to fan one stream out to several places.
- Composition colour depth switches "between 8 bits per channel and 16 bits per
  channel rendering". <https://resolume.com/support/en/composition>
  **Unconfirmed:** whether plugins then receive 16-bit float or 16-bit
  normalised textures. A third-party plugin notes TouchDesigner textures are
  downsampled "to the max resolume supports (16 bit)"
  (<https://github.com/medcelerate/FFGLTouchEngine>), which is not Resolume's
  word.

### Wire and ISF

- Wire is Resolume's "node-based patching environment" for building sources,
  blend modes and effects; it can "chain effects", build "complex compositing
  routings" and feedback; saved patches appear in Arena/Avenue with their
  parameters; it loads ISF shaders. <https://resolume.com/software/wire>
- Inside Wire, nodes carry textures, numbers, booleans, triggers, arrays,
  shapes and FFT/OSC/MIDI data; inlets show "all the possible data types".
  <https://resolume.com/support/en/7.21/wire-node-anatomy>
- Wire's ISF node supports float, bool, color and event inputs; no vertex
  shaders (as of 7.8). <https://resolume.com/support/en/7.8/isf>
- ISF spec: inputs are "event", "bool", "long", "float", "point2D", "color",
  "image", "audio", "audioFFT"; filters take `inputImage`, transitions take
  `startImage`, `endImage`, `progress`; multipass `PASSES` can target
  `PERSISTENT` buffers with `FLOAT` 32-bit precision.
  <https://github.com/mrRay/ISF_Spec>

**Takeaway:** rich typed patching exists, but only **inside** one Wire patch.
Between plugins on Resolume's stack, the only currency is a picture plus the
host's own parameter automation.

## 3. What exists for interference, lens, polarization and optics

### Built-in and marketplace

- Resolume says it has "over a 100 built-in video effects" but its support page
  lists none by name. <https://resolume.com/support/en/effects>. A full
  built-in list was not found; **Unconfirmed** whether any built-in effect is
  named Lens, Chromatic Aberration, Moiré or Interference.
- Juicebar (Resolume's marketplace): 12 pages of effects
  (<https://get-juicebar.com/type/effect>). Optics-adjacent items found:
  RGB Bloom (per-channel blur for bloom, flare and chromatic aberration looks,
  <https://get-juicebar.com/detail/rgb-bloom>), MasterFX (includes a chromatic
  aberration step, <https://get-juicebar.com/detail/masterfx>), RGBRotate
  (<https://get-juicebar.com/detail/rgbrotate>), RefractionTile (tiles, not
  refraction, <https://get-juicebar.com/detail/refractiontile>), and Moire Cycle,
  a Wire source of oscillating moiré patterns
  (<https://get-juicebar.com/detail/moire-cycle>). None claims physical
  modelling. The catalogue was searched by keyword, not read page by page.
- VIDVOX's ISF library ("just over two hundred generators and filters",
  <https://github.com/Vidvox/ISF-Files>) includes Chromatic Aberration, Bloom,
  Dirty Lens, Smudged Lens, Lens Flare, Frosted Glass, Chroma Zoom and Optical
  Flow Distort (file names from the repo tree). These are image filters.

### Stoatworks Labs: physically modelled single effects

A third-party GitHub publisher with 284 repositories, most created Aug to Nov
2026, MIT unless stated, describing itself as "mostly built with Claude AI"
(<https://github.com/stoatworks-labs>). Its FFGL plugins model physics rather
than approximating a look, which is the territory #19 claims. From each repo's
own description:

| Repo | Optical phenomenon |
|---|---|
| [pinhole](https://github.com/stoatworks-labs/pinhole) | Fresnel diffraction through a pinhole, cos⁴ falloff, or a zone plate |
| [holofoil](https://github.com/stoatworks-labs/holofoil) | Colour from "a real diffraction grating under a lamp" |
| [bubble](https://github.com/stoatworks-labs/bubble) | Thin-film interference: "Newton's colours" on a draining soap film |
| [lenticular](https://github.com/stoatworks-labs/lenticular) | FFGL **mixer**: lenticular card; "the moiré fall[s] out of the lens" |
| [abomerration](https://github.com/stoatworks-labs/abomerration) | Sound-reactive chromatic aberration |
| [hyacinth](https://github.com/stoatworks-labs/hyacinth) | Depth of field, bokeh shaped by the aperture, lens flare |
| [gaffer](https://github.com/stoatworks-labs/gaffer) | Simulated lens on a depth map |
| [tilter](https://github.com/stoatworks-labs/tilter) | Tilt-shift with a real aperture |
| [porthole](https://github.com/stoatworks-labs/porthole) | Fisheye and exact defish |
| [millpond](https://github.com/stoatworks-labs/millpond) | Water-wave equations with caustics |
| [snowglobe](https://github.com/stoatworks-labs/snowglobe) | Refraction through a water-glycerol sphere |
| [convergence](https://github.com/stoatworks-labs/convergence) | Three-tube CRT projector misconvergence fringes |
| [penumbra](https://github.com/stoatworks-labs/penumbra) | FFGL mixer: coloured shadows from three lamps |
| [pitch](https://github.com/stoatworks-labs/pitch) | Camera-sampled LED wall moiré |

No repo description mentions polarization, birefringence or crossed polarizers
(searched all 284 descriptions). Each plugin is a self-contained effect;
none describes a convention for handing data to another plugin.

### Fields inside the picture

- Hyacinth takes depth "From: Plane, Radial, Luma, Haze, Subject, Clip Alpha,
  Side by Side or Over Under" and keeps "every depth as nearness"
  (README, <https://github.com/stoatworks-labs/hyacinth>); Gaffer reads depth
  from Radial, Luma, Alpha, Split H or Split V
  (<https://github.com/stoatworks-labs/gaffer>). That is: under FFGL's
  one-texture seam, a scalar field travels in alpha, in luma, or packed beside
  the picture in the same frame.

## 4. Prior art for passing fields rather than pictures

- **LZX ramps** (section 1): coordinate fields as patchable signals,
  transformed (Navigator) before a generator draws.
- **TouchDesigner** texture formats: 16- and 32-bit float RGBA, R and RG,
  where "Values can be any number both negative and positive"; 8- and 16-bit
  fixed formats are "limited to the range [0-1]"; 32-bit float "does not
  support any type of filtering". <https://docs.derivative.ca/Pixel_Formats>
  (Using float textures to carry data between operators is common practice;
  the page itself does not say so. **Unconfirmed** from a primary source.)
- **ISF** float persistent buffers between passes, within one shader
  (<https://github.com/mrRay/ISF_Spec>).
- **Depth packing** in FFGL plugins (section 3).
- No Resolume plugin family was found that passes phase, wavelength or a
  complex amplitude between separate plugins. **Unconfirmed absence**: a
  keyword search, not an exhaustive survey.

## 5. Conventions that would carry over to Resolume plugins

**Inference**, from the sources above:

1. **One range for everything.** LZX's 0 to 1 = 0 to 100 % maps directly to
   FFGL's normalised `FF_TYPE_STANDARD` parameters and to 0..1 texture
   channels. A LumenSynth field channel should have one documented meaning and
   range, the same in every module.
2. **Fields travel in the picture.** Since an effect sees only the texture
   above it, a field (phase, coordinate, depth, polarization angle) has to be
   encoded in RGBA. Precedents: LZX's separate R/G/B/Y channels, alpha as key,
   and Hyacinth's alpha / side-by-side depth. 8-bit compositions limit
   precision; 16 bpc helps (exact format **Unconfirmed**).
3. **Coordinates before drawing.** LZX transforms ramps then draws. A
   LumenSynth chain could transform a coordinate or phase field in earlier
   effects, with a later module turning it into intensity.
4. **Two inputs only where Resolume allows.** Interference between two
   sources maps to an FFGL mixer (blend mode), the only 2-input type; the
   Video Router fans one source out to several layers.
5. **Host owns sync and modulation.** Resolume supplies frame timing, BPM and
   bar phase, LFOs and MIDI/OSC, as LZX's sync generator supplies timing.

## 6. Gaps LumenSynth could fill

**Inference:**

- **Polarization:** nothing found in Juicebar, VIDVOX ISF or Stoatworks.
- **Interference as mixing:** found moiré as a source (Moire Cycle) or as a
  side effect (Lenticular, Pitch), and thin-film colour inside one effect
  (Bubble), but no mixer that treats two layers as wave fields with phase,
  wavelength and coherence.
- **A shared field convention across modules:** every optics plugin found is
  self-contained. No family documents a signal that one module emits and
  another consumes, the way LZX ramps do. That convention, not any single
  effect, is what would make LumenSynth "modular" rather than "another
  collection of FFGL effects" (#19).
- **Lens is crowded.** Chromatic aberration, bokeh, flare, tilt-shift, fisheye
  and pinhole diffraction already exist (several physically modelled). A
  LumenSynth Lens would need to distinguish itself, e.g. Seidel aberrations
  (coma, astigmatism, field curvature) as separate controls, or acting on a
  field rather than the picture.

## Open uncertainties

- Pixel format Resolume gives FFGL plugins at 8 and 16 bpc, and whether a
  plugin can rely on values outside 0..1 surviving between effects.
- Whether Resolume ever passes more than one texture to an `FF_EFFECT`.
- The full list of Resolume's built-in effects.
- Whether any Juicebar plugin descriptions (not names) cover polarization;
  only keyword searches were run.
- Stoatworks Labs is young and AI-assisted; descriptions are the vendor's
  claims and were not run or tested here.
