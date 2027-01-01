# 0004. One input region for every Output

Status: accepted (2026-12-10). Context: `docs/media-server.md`, section 3, "Outputs smaller than
the canvas"; the Mapping spec, #64.
Amended by 0019 (2026-12-29): only Viewport Out (the Mapping) has one.

## Context

In a media-server show the canvas is the whole stage, and each Output covers part of it. The
Mapping module (#65) gives each surface an *input region* of its input picture. Video Out and
Full Screen send the whole picture.

## Decision

- The input region is one idea, written once: four corners, frame-relative 0..1, origin
  top-left, +y down.
- Mapping surfaces use it, and so do Video Out and Full Screen, as an optional instance field.
  Absent, an Output sends the whole picture, so old patches are unchanged.
- An Output's send texture is sized per Output, not by the canvas.

## Consequences

- An LED processor fed over Spout can take its part of the canvas without a Mapping.
- The canvas view can draw every Output's region over the canvas from one field.
- #65 should define the region in this shared form as it is built.
