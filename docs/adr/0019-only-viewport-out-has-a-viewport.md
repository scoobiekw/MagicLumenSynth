# 0019. Only Viewport Out has a viewport

Status: accepted (2026-12-29). Context: scoobiekw/MagicLumenSynth#969 (the Outputs window) and #971
(the names). Amends 0004 and extends 0011.

## Context

A show's canvas has to reach projectors, LED walls behind wall processors, side strips and streams.
Each shows some part of the canvas at a resolution of its own.

0004 gave every Output an input region, so that a wall processor fed over Spout would need no Mapping.
Only the Mapping got one. And "Mapping" names an activity, so a box that ends the chain read as a step
with something after it, though a wall processor has no overlap, blend or warp to set.

## Decision

- **The names on screen change.** The Mapping module shows as **Viewport Out**, the part of the picture
  it takes as its **viewport**, the Mapping pane as **Outputs**, and the projector list as the **Output
  list**.
- **Nothing that is saved or addressed changes.** The module's id stays `mapping`, and so do instance
  ids, the `mapping` field, the `map_*` edits, OSC addresses, default sender names, `.lsmap` mapping
  files, saved pane ids and key action ids. Boxes already in a patch keep their names. A new box's id is
  still `mapping1`; only its name is "Viewport Out 1".
- **One box per output, one window over them.** Each Viewport Out keeps its own size, picture, on/off,
  blackout, address and calibration, as 0011 decided. The Mapping pane and the Canvas pane are
  one window, Outputs, over all of them (#974): a saved layout with either, or both, opens with it, and
  shortcuts changed for the Canvas pane (`canvas_*`) count for the window's own (`map_*`).
- **Only Viewport Out has a viewport** (changes 0004). Video Out, NDI Out, OMT Out and Full Screen send
  the whole picture. A Viewport Out whose surface fills its output straight is what 0004 wanted for a
  wall processor, so the others need no region of their own. The choice is then easy: part of the canvas,
  Viewport Out; all of it, one of the others.

## Consequences

- A patch, a controller or a script made before the change works as it did.
- "Projection mapping", fitting a picture to a surface, is still the right words for that activity. The
  add menu's search finds Viewport Out by "mapping", "projector", "LED" and "wall" (a manifest's
  `search`).
- The code says `mapping` where the screen says Viewport Out. `GLOSSARY.md` says which is which.
- Until a Viewport Out sends over NDI and OMT itself, part of the canvas goes out that way through a
  Viewport Out wired into an NDI Out or OMT Out.

## Considered

- **Renaming the module's id too.** It would move every OSC address, MIDI mapping and patch.
- **A region on each Output module**, as 0004 had it: four more places to place a viewport, and the same
  thing kept in two forms, since a Viewport Out needs its surfaces' regions anyway.
- **One module that drives several outputs.** 0011 decided against it, and that stands.
