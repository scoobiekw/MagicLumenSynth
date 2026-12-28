# 0017. A live edit from another thread lands over two frames, its textures from a pool, its programs compiled at launch

Status: accepted (2026-12-21). Context: scoobiekw/MagicLumenSynth#735, measured in #719; follows
0013. Numbered 0014 until 2026-12-21, a number the VISCA ADR already had.

## Context

A Swap mid-show is a live edit: the Host builds a new Graph beside the running one, warms it up
off air and swaps it in (`Host._swap_in`). An edit sent from another thread (OSC, the page) was
applied whole at the start of the next frame, so that frame paid for all of it. At 1080p, with
two-module chains, a Swap to a chain already compiled made that frame about 20–30 ms against
3.6 ms steady (cProfile: the new graph's framebuffers and textures, about 7 ms; the warm-up and its
wait for the GPU, about 5 ms; deep copies for the undo history, about 4 ms; the edit itself,
about 2 ms), and the first Swap to a chain about 400 ms, compiling. Either drops frames at 60 fps.

## Decision

- **A pool of textures and framebuffers** (`lumensynth/gl_pool.py`), the Host's, as `Programs`
  is: a graph takes its wires', pass targets' and Outputs' textures there, and gives them back
  as it is released, so an edit's graph draws into the ones the graph before it drew into. A
  framebuffer stays with its textures (making one is where the driver gives a texture its
  memory, about half a millisecond each). Spares are kept for `KEEP` (4) edits and never past
  `LIMIT` (1 GiB), or, since 2026-12-27, past what the running patch's next edit can take, as long as
  1 GiB of the graphics card stays free (`edit_room.spares`, read once a second). When another program
  takes that memory the spares go, one a frame, down to `LIMIT` again; a patch load starts from
  `LIMIT`. History rings are not pooled: a spare ring would sit outside the history budget the
  performer sets.
- **Staged landing.** An edit from another thread that may compile waits, with any edit behind
  it, until the frame after it arrives has run; then its graph is built and warmed up (without
  waiting for the GPU: `Graph.warm_up(wait=False)`), and the next frame starts by applying the
  edit as before, taking that graph (`Graph.adopt`: the same instances, modules and wires) in
  place of building one. So the work falls on two frames, and the old graph never runs between
  the warm-up and the swap. An edit whose graph no longer matches (the patch changed between,
  a patch loaded) gives the graph back and is applied as it always was. Edits on the frame
  thread (tests, the app's own) still apply at once; in-place edits still compile nothing.
- **Cheaper copies.** The undo history copies patches with a JSON-only copy, and the shader text
  work a build repeats (output variants, mixing, the clock check) is cached.
- **Precompile at launch** (`Host.precompile`): the app compiles every program the Group
  library's Groups draw with, as they would be placed, draws each once into a pixel (a driver
  finishes compiling on first draw), and keeps them under a holder per Group, so `programs.KEEP`
  never ages them out. It also leaves spare textures for the running patch's wires and the
  library's pass targets in the pool. Saving or removing a Group does it again on the next
  frame, compiling only what is new.

## Considered

- **Building the new graph on another thread.** The GL context belongs to the frame thread; a
  shared context per edit is more machinery than staging, which gets the same split.
- **A crossfade between the chains**: still the plan for on-air swaps (performance instrument
  4.2), and it needs all of this first.
- **A program cache on disk**: launch would compile less, but it is the frames after launch
  that matter here.

## Consequences

An edit from another thread lands a frame later than before (about 17 ms at 60 fps). Spare
textures hold up to one graph's worth of GPU memory between edits.
