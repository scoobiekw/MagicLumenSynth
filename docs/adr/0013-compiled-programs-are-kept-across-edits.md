# 0013. Compiled programs are kept across node-graph edits: an object per instance, handed from graph to graph

Status: accepted (2026-12-15). Context: scoobiekw/MagicLumenSynth#509; the measurements are
finding 5 of docs/research/render-performance.md (#504).

## Context

A node-graph edit builds a new Graph beside the running one, warms it up off air and swaps it in
(`Host._swap_in`). The new graph compiled every instance's program again: 18 to 21 programs for
one added box, a stall of the frame thread of about 100 ms (starter rig) to 320 ms (a heavy
patch) each time the performer changes the graph on stage.

Keeping the programs raises one question: a program object holds its uniforms' values, and
`Graph._set` sends a plain value only when it differs from what the instance last sent (a frame
sets over a thousand). Two users of one program object would each find the other's values in it.

## Decision

- The Host has one `Programs` (`lumensynth/programs.py`) for the life of its GL context, shared
  by everything a graph draws with: its instances' passes and the programs its services compile
  for themselves (an imported shader's passes, a MilkDrop preset's, a Mapping's, a Combine's, a
  Key's, an Output's encode pass, the history writer). A program is kept under its whole source:
  every argument given to `Context.program` (the vertex and fragment text with the prelude, the
  includes and the output variant already in it).
- **Within a graph, each instance has a program object of its own**, as before. Two instances
  of one module never share uniform state, and the per-frame saving of `_set` stays. The second
  instance of a module costs one compile (the driver's own cache makes it a cheap one).
- **From graph to graph, the objects are handed on.** The graph an edit builds takes the running
  graph's program objects (`Programs.take`: one another holder has and this holder hasn't), so
  it compiles only what is new: a new instance's pass, or a pass for a set of outputs not drawn
  before.
- A program handed on is as compiled: `take` sets its uniforms back to their defaults. While
  both graphs hold an object, an instance's pass goes by claim: it claims its programs before it
  sets uniforms and draws (`Graph._claim`), and when another has drawn with one since, it sets
  every uniform again: the values it has sent, and the rest as compiled. So if the new graph is
  given up (its warm-up failed), the running graph's next frame puts its own values back.
- **A service sets every uniform its shader reads before each draw**, skipping none because it
  was sent before and setting none anywhere else, so it needs no claim. This is the rule a new
  service's pass must keep (`Graph.program`).
- **Lifetime**: a program no graph holds is a spare for `programs.KEEP` (4) edits, then
  released. Undo, or wiring an output back up, within those edits compiles nothing; a removed
  module's program does not outlive four more edits. The Host releases every spare when it ends.
- A shader that doesn't compile is never kept: it is compiled, and reports its error, each time
  a graph is built with it.

## Considered

- **One program object per source, shared by all instances.** Fewer compiles when a patch has
  several instances of a module, but every such instance would have to send all its uniforms
  before every draw, giving back the Python time `_set` saves on each frame to save compiles
  that happen once.
- **Release at once** when the last holder gives a program back. Simplest, but rewiring an
  output off and on, or undo, then compiles each time.

## Not covered

Programs that don't belong to a graph are compiled where they are used, once: the Viewers'
downscale pass, the receivers' YUV pass, the projector and Full Screen windows' (contexts of
their own), and File > Paste Shadertoy shader's compile check, which must compile to report.
Program binaries on disk, and the slow first frame after a patch loads, are other tickets.
