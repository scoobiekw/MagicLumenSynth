# 0011. The canvas view is a pane over the Mapping instances

Status: accepted (2026-12-14). Context: #290 (research, prior art and staged plan, with the
maintainer's decisions), ADR 0001 (the media server is a view of the patch), ADR 0004 (one input
region for every Output, which expects "the canvas view"), ADR 0008 (the layout is saved in the
patch).
Extended by 0019 (2026-12-29): the Mapping shows as Viewport Out, and the panes are one window, Outputs
(#974): the canvas view is what it opens with, **All outputs**, and pane `"canvas"` is retired into
`"mapping"`. A lock holds in the whole window now (#957).

## Context

A Mapping drives one projector, and the Mapping pane edits one Mapping at a time. With several
projectors there is no place that shows every Mapping's input regions together, so overlaps and
gaps can't be seen without flipping between Mappings. Other tools (Resolume's Advanced Output,
MadMapper, Millumin, WATCHOUT, disguise) give one editor over many outputs.

There were two ways to build ours: one module that drives several outputs, or a pane that shows
and edits every Mapping instance in the patch. The maintainer also wants it ready for 3D mapping
(projector poses, surfaces cut from 3D models, blend maps) without being rebuilt.

## Decision

- **A pane, not a module.** The **Canvas view** (pane `"canvas"`) reads and edits the patch's
  Mapping instances. Each projector keeps its own Mapping, with its size, sender, blackout, test
  card, blend curve, projector window, OSC address, MIDI learn and mapping files. The pane is in
  a patch's layout only where the patch has a Mapping, and joins as a tab behind the Mapping pane.
- **Each Mapping's colour is stored on its instance** (`"colour": "#rrggbb"`, beside
  `position`). It is not worked out from the order, and it is not in the mapping, so mapping
  files (`.lsmap`) don't carry it. A new Mapping, and one in a patch from before colours, gets the
  first colour of `mapping.PALETTE` no other Mapping has. Changing it is a node-graph undo step,
  as renaming a box is.
- **Lock is stored on the instance too** (`"locked": true`), so a calibrated projector stays
  protected after a reload. Only the canvas view respects it: the Mapping pane and OSC still edit
  a locked Mapping. Solo and hide are the page's view state, not saved.
- **Overlaps and gaps come from a picture worked out per pixel** (the **Overlap picture**), not
  from intersecting rectangles, and the pane draws regions as polygons of any number of points. A
  region from a 3D model's UV outline, and masks, can then count without a new design.
- **3D names are reserved now**: a mapping's `projector` (a projector pose), a surface's `model`
  (`{"model", "part"}`) and the patch's top-level `"venue"`. Fields the host doesn't read are
  already kept as they are; tests now prove that these round-trip through patches and mapping
  files.

## Consequences

- No parameter, OSC address or MIDI mapping moves. A patch from before the canvas view opens
  with colours filled in and the pane added behind the Mapping pane.
- An edit that spans several Mappings (a seam drag, a blend, an overlap's width) is several
  Mappings' edits. Each Mapping has its own undo history today, so one undo step across Mappings
  needs a general history over instances. That is the first piece of #290's stage 2, and it gets
  its own ADR.
- The Mappings list, colours and selection are one component, so a later venue view (3D) can
  show the same Mappings with the same picks.
- 3D code waits for its own ADR (units, axes, model format, who renders), #290's stage 6.
