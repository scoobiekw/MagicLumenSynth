# 0008. The window layout is saved in the patch

Status: accepted (2026-12-12). Context: the pane layout (#50, `lumensynth/layout.py`), and #268,
which proposed named layouts kept apart from the patch.

## Context

Most applications keep their window layout apart from the documents they open: DaVinci Resolve,
Blender and TouchDesigner keep workspaces in their preferences, and a project opens into whatever
workspace is current. MagicLumenSynth has saved the layout in the patch since #50: the panes tiled
in the main window and in other windows (with their screen bounds), tab groups and hidden panes,
as the patch's `"layout"`.

#268 proposed named layouts kept in settings, loadable into any patch. On review the user chose
to keep the layout in the patch.

## Decision

- **The layout belongs to the patch.** Saving a patch saves its layout; opening a patch restores
  it. There are no layouts kept apart from patches.
- A patch's layout names its own panes: one per Viewer instance, the Mapping editor and the Matrix
  grid only where the patch has them. A layout kept apart from a patch would have to guess how
  its Viewers match another patch's.
- A patch is set up for a show: which screens its windows go on and which panes are in front is
  part of that, and moving it to the show machine brings the layout with it.
- **Reset layout** (Window menu) still goes back to the default; `layout.normalize()` still fits
  an old or foreign layout to the patch.

## Consequences

- This is not what most applications do, so the documentation says so: README.md ("Running from
  source") and GLOSSARY.md (**Patch**, **Layout**).
- Opening someone else's patch brings their layout. Reset layout is the way back.
- Bundled patches carry the layout they open with.
- #268 is closed as wontfix; this record is the reason. A later wish for shared layouts would be
  a new decision, superseding this one.
