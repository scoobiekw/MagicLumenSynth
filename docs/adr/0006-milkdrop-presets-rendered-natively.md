# 0006. MilkDrop presets (NestDrop's included) are rendered by the host itself

Status: accepted (2026-12-11). Context: the Shaders folder (docs/adr/0005), which showed a greyed
"NestDrop" in the add menu until this was decided.

## Context

The user asked for NestDrop, and for MilkDrop-style presets from other players too. Here is
what those are:

- **MilkDrop** (Ryan Geiss, for Winamp; MilkDrop 2's source was released under a BSD licence in
  2013) draws a **preset**: a `.milk` text file of `key=value` lines. It holds base values (zoom,
  rot, warp, decay, wave mode and colour...); **per-frame equations** run once a frame and
  **per-pixel (per-vertex) equations** run at each point of a warp mesh, both in a small
  expression language (ns-eel). It also holds up to four **custom waves** (per-frame and
  per-point equations) and four **custom shapes** (per-frame equations, drawn up to 1024 times
  each). MilkDrop 2 presets (`PSVERSION` 2 and up) add a **warp shader** and a **composite
  shader** in HLSL (Direct3D 9 pixel shaders, shader models 2 and 3). The audio reaches a
  preset as `bass`, `mid` and `treb` (1 is normal, relative to the recent average; `_att` the
  same, damped), and as the waveform and spectrum the waves draw.
- **NestDrop** (Nest Immersion; Windows only; a free Classic edition and paid Midnight and Midnight
  Pro editions) is a VJ app built on the MilkDrop engine. It plays `.milk` presets (its library has
  about 1900, kept in `Plugins\Milkdrop2\Presets` under its install folder), queues and blends them,
  adds "sprites" (images, or Spout and NDI streams, drawn into the preset), and sends its output
  over **Spout** (NDI in Midnight Pro), with MIDI and OSC control. It has no plugin, SDK or
  library that another app could embed.
- **Other MilkDrop players** read the same presets: Winamp's MilkDrop 2
  (`Winamp\Plugins\Milkdrop2\presets`), **projectM** (libprojectM, LGPL 2.1, a C++ reimplementation
  used by Kodi, VLC and others, with HLSL translated to GLSL by HLSLParser), BeatDrop, MilkDrop 3
  (a fork whose **`.milk2`** "double preset" blends two presets into one file) and foobar2000's
  foo_vis_milk2. projectM ships its presets as `.milk` files too.

## Options considered

1. **Receive NestDrop's Spout output.** This already works: Texture In receives a Spout sender,
   and NestDrop is one. It needs nothing built. It keeps NestDrop's whole engine (sprites, preset
   blending), but it needs NestDrop running beside the host, and only on Windows. The presets are
   not modules: a patch can't keep them, and they can't take the host's parameters, audio,
   inputs or clock.
2. **Wrap libprojectM** (through its C API, rendering into the host's GL context). It is the most
   faithful option open to us. Against it: it has no prebuilt libraries (releases ship source),
   so the build would compile C++ on Windows, macOS and Linux; the LGPL needs it shipped as a
   library the user can replace, with its notices; and a library that changes GL state inside
   the host's context is a new class of failure (the FFGL host gives each plugin a context of
   its own for that reason, docs: ffgl_gl.py).
3. **Render presets natively** in Python and GLSL, as the host already does for ISF and
   Shadertoy: parse the preset, compile its equations, translate its HLSL shaders to GLSL, and
   draw MilkDrop 2's frame (warp, waves, shapes, borders, composite) with moderngl.

## Decision

Option 3, with option 1 noted in the docs as the way to use NestDrop itself.

- A new kind, **MilkDrop**, with its folder `Shaders/MilkDrop`. It is named after the format, not
  NestDrop: NestDrop, Winamp, projectM, BeatDrop and MilkDrop 3 all play MilkDrop presets, and
  a folder named after one app would mislead about the rest. The add menu's greyed NestDrop entry
  goes, replaced by Shaders > MilkDrop, with subfolders as nested submenus (as for the other kinds).
- A preset is a module (`milkdrop_<name>`, version `1.0.<crc32 of its text>`; `1.1.` since NestDrop's
  controls, scoobiekw/MagicLumenSynth#535, with a pin to `1.0.` of the same text opening at `1.1.`). A patch carries its
  text (`embedded` / `from_embedded`, as it does a shader's text), so a patch opens elsewhere as it was.
- Its parameters (through declared_inputs.py): the base values a preset sets and its per-frame
  equations start from each frame (zoom, rot, warp, cx, cy, dx, dy, sx, sy, decay, gamma, echo), so
  they can be set, modulated and kept in Presets. Also a time speed (as ISF's TIME has), how
  strongly it answers the audio, and how strongly a picture wired to its **Picture in** is drawn
  into its feedback each frame (as NestDrop's sprites are; its shaders read it as `sampler_source`).
- Audio comes from the host's audio input (audio.py, scoobiekw/MagicLumenSynth#123): `bass`, `mid`
  and `treb` from its low, mid and high bands, relative to their own recent average as MilkDrop
  computes them (1 with no audio). The waves draw the input's waveform, which the audio input now
  publishes beside its four Measurements.
- File > Import shaders offers NestDrop's preset folder, Winamp's MilkDrop 2 presets, projectM's
  presets and `.milk` files in Downloads and its zips, each copied into a subfolder of
  `Shaders/MilkDrop` named after where it came from. Images beside a preset, or in the MilkDrop
  folder's `textures`, are what its shaders' samplers read.

## What it can't do (yet)

- The HLSL is translated by rewriting, not by a parser. Most shaders translate. One that relies on
  what HLSL allows and GLSL doesn't (a `float4` assigned to a `float3`, a scalar swizzle, an
  HLSL-only intrinsic) doesn't compile. Its preset then runs with MilkDrop's fixed warp or
  composite instead, and the log says why. (The module's about says its shaders are translated;
  whether one compiled is known only once it runs.)
- Default waves, motion vectors and the brighten, darken and solarize filters follow MilkDrop 2's
  descriptions, not its source: they look right without matching pixel for pixel.
- No preset blending or queues: that is the patch's job (a Mixer, Looks, Take and Auto).
  No NestDrop sprites as such: wire a picture to Picture in instead.
- A `.milk2` double preset is offered as its first preset; the two are not yet blended.
- A preset hears the audio input's left channel only (#853), so the left and right channels a wave
  reads are the same signal (the right read a little later, as MilkDrop's own modes do).
- `megabuf` and `loop` run in per-frame and per-point equations, not in per-pixel ones (those
  run on the GPU): a per-pixel equation using them is left out, and the about says so.
- MilkDrop's blur textures are blurred, not scaled by `blur1_min`/`blur1_max`; per-pixel code sees
  the per-frame code's built-in variables and q1..q32 only, as MilkDrop 2's does.

## Consequences

- No new dependency and nothing native to build; it runs wherever the host runs (macOS and Linux
  included), and a preset's errors are the module's errors, as a shader's are.
- Fidelity is ours to keep: a preset that looks wrong is a bug in `milkdrop_*.py`, to be fixed
  against MilkDrop 2's documented behaviour. If that proves too costly, wrapping libprojectM
  (option 2) is still open, behind the same module interface.
