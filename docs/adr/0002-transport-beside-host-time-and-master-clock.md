# 0002. A Transport beside host time and the Master clock

Status: accepted (2026-12-10). Context: `docs/media-server.md`, section 3, "Time underneath
both".

## Context

A Show needs a position that can stop, jump and loop. Today `Host.time` only moves forward.
Rate parameters, glides and Modulators accumulate on it, so the picture at a moment depends on
its history and cannot be rebuilt by a seek. The Master clock gives beats, not a show position.

## Decision

- Three axes of time:
  - **host time** never jumps or stops, and drives everything that accumulates;
  - the **Master clock** stays the music;
  - the **Transport** is the show position, with play, pause, locate, loop and rate.
- A seek sets only absolute things: keyframed values, which Clip feeds each layer, and Media
  positions. Accumulated things carry on.
- A Show is laid out in seconds (timecode) by default. A Show can choose to lay out in bars on
  the Master clock instead.
- A Show runs free, and any Cue can hold: the Transport stops there until Go.
- The shader uniform `time` is host time and stays so. A show position, when modules need it,
  is a separate uniform.

## Consequences

- "A patch loaded at t runs as if it had run since 0 s" stays true for host time.
- The Transport can be built and tested headless before any timeline exists, and Media modules
  can follow it.
