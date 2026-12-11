# 0001. The media server is a view of the patch

Status: accepted (2026-12-10). Context and options: `docs/media-server.md`, section 3.

## Context

A later major version adds an optional media-server way of working: objects on a canvas in Z
order, a timeline whose layers match that order, and media playback. There were two ways to
draw the layers (a Compositor module in the graph, or a Stage outside it). There were also two
ways to run time (a timeline that drives a fixed patch, or one that owns its clips and builds the
patch as it plays).

## Decision

- Layers are a **Compositor** module in the patch graph. Its growing picture inputs are the
  layers. Their Z order is the Compositor's own order, kept in the patch with the instance and
  starting as input order (the higher the input, the nearer the front); a new layer goes on top
  (amended 2026-12-11, #202: reordering changes that order in place and compiles nothing, where
  moving wires between inputs would recompile the patch and leave a layer's MIDI and OSC
  mappings on its old slot). Each layer's placement,
  opacity, blend mode and visibility are per-port Parameters. The canvas view is an editor pane
  over a Compositor instance.
- The **Show** (the patch's timeline section) drives a fixed patch: its tracks map one to one to
  a Compositor's inputs, shown in the Compositor's order, and a **Clip** is a span of time during which one chain feeds that
  layer. Keyframes set Parameters and **Cues** fire Triggers.
- No scenes. #15's decision stands: a Cue fires existing Triggers (Take, load a Look, play
  Media), and keyframes set values. There is no saved state of many parameters recalled at
  once.

## Consequences

- One model, one control path and one test seam (`Host`). OSC, MIDI learn, Modulators,
  Followers, glide, Presets and Looks reach every layer property. A performer can ride a
  running show.
- A clip off the timeline is not on air, so it idles (`on_air.py`).
- Every layer is a canvas-sized wire: memory grows with the layer count (127 MiB a layer at 4K
  in RGBA32F). A cheaper wire format is the lever, to be spiked on its own.
- Per-port parameters must also work on growing *inputs*; today they exist only on growing
  outputs (the Matrix router's).
- A long show keeps every instance it uses in one patch.
