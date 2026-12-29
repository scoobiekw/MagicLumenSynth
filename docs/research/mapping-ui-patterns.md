# Mapping pane: what other mapping software does, and what to change

Research for [#951](https://github.com/scoobiekw/MagicLumenSynth/issues/951), 2026-12-28, to decide what to build after
the shows. It starts from a corner dragged outside the drawn viewport that can't be reached again, and asks for the
patterns users of other mapping software already know. No code changed. Our pane was read from the code at `e6cab1b4`,
not tried in a running copy.

## The answer first

**Weakest points of this research**

- No maker's page I read says what a user does about a point dragged out of view. So the corner design below follows
  our own node graph, not another maker, and the node graph's drag was read from the code, not tried.
- HeavyM refused automated fetching. Its column comes from a search engine's summaries of its help pages.
- None of the programs was run, and no video was watched.

**What nearly all of them share**

1. The editing view zooms, apart from the output itself. Most also pan and have a "fit" command.
2. Input and output are two views of the same surfaces, switched or side by side.
3. Drag a corner to get close, then arrow keys (usually 1 px, 10 with Shift).
4. A four-corner perspective first, then more points, then curves.
5. Snapping, with a way to turn it off.
6. Surfaces in a list that can be hidden, and in several programs locked.
7. A test picture and outlines on the wall.
8. Undo.

**Where our pane differs**

- **Behind:** no zoom, pan or fit command, and the view cuts off whatever is past its edge; nothing in the surface list
  to hide or lock one; Shift and Ctrl do nothing once a drag has started; corners snap only to other corners; mesh rows
  and columns are only typed counts; no way to reset a surface's corners.
- **Level or ahead:** corners, mesh, bezier masks, undo, test card and Input/Output views are all there. A 0.1 px nudge
  step (none of the others documents one under 1 px), a typed position for any one point, a crosshair on the wall at
  the picked points, a blend helper and camera mapping.

**Build first:** drag, pan, zoom, scrollbars and Fit on the stage, as the node graph has them. Then hide and lock in
the surface list, Shift and Ctrl while dragging, a "reset corners" button, and snapping to the output's edges.
[Ranked list](#recommendations-ranked).

## How sure each claim is

A linked claim was read in that source, through a tool that summarises pages; the claims the recommendations lean on
were checked again against the page's own sentences. Marks:

- **(s)** from a search engine's summary only. The page would not open, and the link is my best match for the claim.
- **(u)** a user's report. **(f)** a maker's staff on their forum.
- **(i)** my inference.
- **–** not found in the pages read. That is not proof it is missing.

MadMapper's views are described in its version 5 manuals (2020–21); version 6 is current. disguise's zoom and fit are
its Feed view's, and WATCHOUT's its Stage window's: neither documents zoom inside its warp editor.

## Side by side

### Projection mapping tools

| | Ours | MadMapper | Resolume | HeavyM (s) | Millumin | kantanMapper |
|---|---|---|---|---|---|---|
| **Zoom** | [none][o-fit] | [Ctrl/Cmd +/−][mm-keys] | [wheel, Ctrl/Cmd +/−][rz-keys] | [wheel, Ctrl/Cmd +/−, 80–1060 %][hm-nav] | [pinch; Alt+mouse][ml-ws] | [yes (u)][td-zoombug] |
| **Pan** | none | [yes, gesture –][mm5-mask] | [Space+drag][rz-keys] | [middle or Space+drag][hm-nav] | [two fingers; Alt+mouse][ml-ws] | [yes (u)][td-zoombug] |
| **Fit** | [automatic, frame only][o-fit] | [fit window; zoom to selected][mm-keys] | – | [reset to 100 %, centred][hm-nav] | [fit content, ⌘⌥F][ml-ws] | – |
| **Point past the output** | [up to 8 frames out][o-reach], then unreachable | – | [panels hid one (s, u)][rz-forum] | – | – | – |
| **Get back an unseen point** (i) | [Ctrl+Z, Tab + arrows, X/Y][o-step] | [Tab + arrows (f)][mm-full] | [Whole Area resets a slice][rz-keys] | – | [Tab + arrows][ml-sc]; [Reset mapping][ml-map] | [Reset Keystone, Reset Warp][td-kan] |
| **Nudge** | [1, 10, 0.1 px][o-nudge] | [arrows (f)][mm-full] | [1, 10 px][rz-keys] | [arrows; Shift more][hm-faces] | [arrows; Shift more][ml-sc] | – |
| **Snap** | [corner to corner][o-snap], tick box | [to objects, on/off][mm-keys] | [edges, centre, slices][rz-in] (input); [Ctrl/Cmd off][rz-keys] | [magnet][hm-nav] | [hold Shift][ml-sc] | – |
| **Lock** | [Mapping only, Canvas view only][o-adr] | [per surface][mm5-ui] | – | [shape, group or all][hm-panels] | [padlock per layer][ml-layers] | [handles only][td-kan] |
| **Hide, solo** | [a parameter, not in the list][o-gloss] | [hide][mm-surf]; [show only selected][mm5-ui] | [screen off][rz-screens] | [show/hide][hm-panels] | [eye, solo][ml-layers] | [eye][td-kan] |
| **Input, output** | [buttons][o-views] | [side by side or one][mm5-ui] | [two tabs][rz-out] | [a slice selector for input][hm-slice] | [workspace + slice editor][ml-map] | [canvas + texture editor][td-kan] |
| **Corner pin → mesh** | [tick Mesh; counts, Smooth, Bend][o-mesh] | [Alt+click adds points; bezier box][mm5-mesh] | [corners + inner points; bezier][rz-out] | [free polygons][hm-faces]; [output warp][hm-warp] | [grid, or double-click; bezier][ml-map] | [add row/column; new counts reset it][td-kan] |
| **Masks** | [drawn, bezier, feather, invert][o-mask] | [freehand or shapes; feather][mm5-mask] | [slice and output masks][rz-in] | [mask shapes][hm-masks] | [drawn, feather, invert][ml-masks] | [a shape as mask][td-kan] |
| **On the wall** | [test card, outlines, crosshairs, blend check][o-gloss] | [test pattern][mm-out], [handles][mm-full] (f), [video cursor][mm-keys] | [test card][rz-setup], [guide + crosshair][rz-keys] | [cursor in output][hm-warp] | [test card][ml-start]; [controls optional][ml-map] | [the editor over the picture][td-kan] |
| **Typed positions** | [any point, px][o-point] | [handle X/Y][mm5-ui] | [slice box, takes sums][rz-in] | [one point's X/Y][hm-faces] | [double-click a corner][ml-ws] | [shape translate][td-kan] |
| **Add, rename, copy, order** | [buttons, Name field, drag][o-list] | [double-click renames; Ctrl/Cmd+D][mm-surf] | [+ menu, Ctrl/Cmd+D, Alt+drag][rz-keys] | [Ctrl/Cmd+D, Alt+drag][hm-shape] | [⌘L, ⌘D, double-click][ml-layers] | [tree with groups; Alt copies][td-kan] |
| **Undo** | [yes, a drag is one step][o-gloss-undo] | [unlimited][mm-feat] | [its own history][rz-undo] | [yes][hm-rel28] | [yes][ml-sc] | – |

### Show control, media servers and calibration

| | Ours | QLab | IzzyMap | disguise | WATCHOUT | CamSchnappr |
|---|---|---|---|---|---|---|
| **Zoom** | [none][o-fit] | [scale pop-up][ql-vo] | [Alt+wheel, +/−, 5–500 %][iz-start] | [yes, gesture –][dg-edit] | [wheel][wo-stage] | [middle drag, model window][td-cam] |
| **Pan** | none | – | [Alt+drag][iz-start] | – | [Ctrl+Alt+drag][wo-stage] | [right drag, model window][td-cam] |
| **Fit** | [automatic, frame only][o-fit] | [fits the window by default][ql-vo] (layout tab) | [E fits, C centres][iz-start] | [F selection, A all][dg-keys] | [Frame All / Selected][wo-stage] | [H, model window][td-cam] |
| **Point past the output** | [up to 8 frames out][o-reach], then unreachable | [a region can't leave the stage][ql-vo] or [miss its output][ql-log]; warp points – | [a user lost a handle (u, 2021)][iz-lost] | – | – | – |
| **Get back an unseen point** (i) | [Ctrl+Z, Tab + arrows, X/Y][o-step] | [W A S D + arrows, typed, reset size][ql-vo] | – | [type x/y][dg-edit] | [Ctrl+arrows to the neighbour][wo-keys]; [Initialize][wo-warp] | [Tab, then Shift+click brings it][td-cam] |
| **Nudge** | [1, 10, 0.1 px][o-nudge] | [1, 10 px][ql-vo] | – | [1 px][dg-edit] | [1, 10 px][wo-keys] | [1, Alt 10 px][td-cam] |
| **Snap** | [corner to corner][o-snap], tick box | [edges, guidelines; ⌘ off][ql-vo] | [A toggles][iz-keys] | [rectangle edges, can be off][dg-feed] | [Ctrl+N toggles][wo-edit] | – |
| **Lock** | [Mapping only, Canvas view only][o-adr] | – | – | [Ctrl+W, effect unstated][dg-keys] | – | – |
| **Hide, solo** | [a parameter, not in the list][o-gloss] | [grids only][ql-vo] | [solo master, unexplained][iz-keys] | [hold I, click to isolate][dg-keys] | [disable a display][wo-dev] | – |
| **Input, output** | [buttons][o-views] | [two tabs][ql-vo] | [Tab: input, output, either split][iz-start] | [a feed level][dg-add]; [warp window][dg-warp] | [separate warp and mask windows][wo-warp] | [model + projector windows][td-cam] |
| **Corner pin → mesh** | [tick Mesh; counts, Smooth, Bend][o-mesh] | [split 1–32; perspective, linear, bezier][ql-vo] | [slice types][iz-start] | [layers: 4-point, 9-point, grid, custom][dg-warp] | [one mesh: Add Splits, Ctrl+click, bezier][wo-warp] | none: solves from 6+ points |
| **Masks** | [drawn, bezier, feather, invert][o-mask] | [an image file][ql-vo] | [subtracting shapes][iz-comp] | [soft-edge textures, images][dg-mask] | [mask editor][wo-mask] | [blend masks][td-cam] |
| **On the wall** | [test card, outlines, crosshairs, blend check][o-gloss] | [grids, guides][ql-vo] | – | [warp points][dg-warp] | [test patterns, warp points][wo-warp] | [crosshairs, point numbers][td-cam] |
| **Typed positions** | [any point, px][o-point] | [centre, picked point][ql-vo] | [input only, 2020 (u)][iz-v3] | [rectangle x/y][dg-edit] | [point, offset, handle][wo-warp] | – |
| **Add, rename, copy, order** | [buttons, Name field, drag][o-list] | [add or draw; named A, B…][ql-vo] | [right-click renames; reorder][iz-start] | [right-click add; Ctrl+D][dg-keys] | [add, name in Properties][wo-dev] | points only |
| **Undo** | [yes, a drag is one step][o-gloss-undo] | [app-wide][ql-keys] | [yes][iz-keys] | [yes, with history][dg-keys] | [yes][wo-edit] | – |

TouchDesigner's older [stoner][td-stoner] warp editor (not in the tables) does document the view: wheel zooms,
middle drag pans, H resets.

## The first five minutes

What each maker's beginner path has you do. MadMapper and Millumin have you focus the projector on a test picture
before touching any point, and CamSchnappr has you pick its screen first.

- **MadMapper** ([first mapping guide, v5][mm5-first]): extend the desktop; select the projector, show its test
  pattern full screen, focus and frame; add a quad (it arrives showing the test card); give it media; drag the four
  corners in the output view; finish with the arrow keys.
- **Resolume** ([input maps][rz-maps]): open the Advanced Output (one screen, one slice). For mapping: make copies of
  the slice on the input, then at the venue set the output from the input shapes, move them roughly, drag corners.
- **HeavyM (s)**: draw a few [faces][hm-faces] over the real edges, then nudge each until it fits.
- **Millumin** ([getting started][ml-start]): drag a clip in and play it; connect the projector; aim and focus on the
  test card; size the clip roughly over one face; press M and drag its corners; one layer per face.
- **kantanMapper** ([page][td-kan]): open its window, drag out a quad, move it, edit its points, drop a picture on it.
- **CamSchnappr** ([page][td-cam]): load the 3D model, pick the projector's screen, roughly match the view, then
  click six or more model points and drag each onto the real object.
- **QLab**: no mapping tutorial found. The [manual][ql-vo] starts with one stage per display and an Edit button.
- **IzzyMap** ([getting started][iz-start]): video into a Projector actor, double-click it, shape the one rectangle
  on the input, then switch to the output.
- **disguise**: no beginner tutorial found. The [mapping page][dg-feed] has you name a mapping on a video layer and add
  a feed rectangle.
- **WATCHOUT** ([quick start][wo-quick]): new show, add a display, drop media, move it on the Stage. No warping step.
- **Ours** ([guide](../guide/inputs-and-outputs.md)): add a Mapping, wire a picture in, open the projector window,
  turn on edit (E), drag the corners, then bend, mesh or mask; T for the test card.

## Recommendations, ranked

Sizes: **small** is the page only; **medium** is page and host, or a new interaction with its tests; **large** is
several pull requests.

| # | Change | Fixes | Who already does it | Size | Changes how something works today? |
|---|---|---|---|---|---|
| 1 | Drag, pan, zoom, scrollbars and Fit on the stage as in the node graph; [design below](#the-unreachable-corner-what-to-build) | The lost corner; fine work on a small pane | Our node graph. Fit: [MadMapper][mm-keys], [Millumin][ml-ws], [disguise][dg-keys], [WATCHOUT][wo-stage], [IzzyMap][iz-start] | Medium | Alt+drag, which moves a point today, would pan. With Background drag set to Pan, so would a drag on the empty stage |
| 2 | Eye and padlock on each row of the surface list ([drawing](mapping-ui-surface-list.svg)) | Knocking a calibrated surface; hiding one to reach another's corner | [MadMapper][mm5-ui], [Millumin][ml-layers], [HeavyM (s)][hm-panels] (both); [kantanMapper][td-kan] (eye) | Eye small, lock medium | The eye is today's `visible` parameter, so it changes the wall. The lock changes nothing until pressed |
| 3 | Press Shift once a drag is under way for one axis, Ctrl/Cmd for no snapping | Squaring an edge; placing a corner near another without it jumping | [Resolume][rz-keys] (both); [QLab][ql-vo] (⌘, no snap) | Small | No. Held at the press they stay the node graph's selection modifiers |
| 4 | "Reset corners" for the current surface (back to the whole output, one undo step) | A surface dragged into a mess, or partly off the stage | [Resolume][rz-keys], [QLab][ql-vo], [kantanMapper][td-kan] | Small | No |
| 5 | Snap to the output's edges and centre too, and show what it snapped to | Filling a projector or centring by eye | [Resolume][rz-in], [QLab][ql-vo] | Medium | Yes: with Snap on, a corner let go near an edge jumps to it |
| 6 | Double-click on a meshed surface adds a row or column there; a way to remove one | Bending one spot without re-counting the whole grid | [Millumin][ml-map], [MadMapper][mm5-mesh], [WATCHOUT][wo-warp], [kantanMapper][td-kan] | Medium | A double-click does nothing there today |
| 7 | Tab steps through mesh points too; Ctrl+arrows picks the neighbouring point | Mesh points are skipped by Tab | [WATCHOUT][wo-keys] (neighbour) | Small | Tab's round gets longer on a meshed surface |
| 8 | Double-click a name to rename; Ctrl/Cmd+D duplicates the surface | Habits from other tools | [MadMapper][mm-surf], [Millumin][ml-layers], [Resolume][rz-keys] | Small | No |
| 9 | A pointer on the wall, under the mouse, while edit is on | Aiming at a corner while watching the wall | [HeavyM (s)][hm-warp]; [MadMapper][mm-keys] lists a video cursor (what it shows is unconfirmed) | Medium | Only while edit is on |
| 10 | Guide: test card first; and tile the Canvas view beside the Mapping pane to see input and output together | The first five minutes; side-by-side views | [MadMapper][mm5-first] and [Millumin][ml-start] (test card); [MadMapper][mm5-ui], [IzzyMap][iz-start] (side by side) | Small, words only | No |

Not recommended: **Space+drag to pan**, though Resolume and HeavyM use it. The node graph doesn't, and Space is
[Take][o-take] here, so a slip could put the next picture on air.

## The unreachable corner: what to build

**Drag works as it does in the node graph** (the maintainer's call, 2026-12-28).

**Why the corner is lost** (from the code):

1. The stage fits the output's frame with a [16 px margin][o-fit] and [hides what is past its edge][o-css].
2. A drag keeps the pointer and [does not clamp it][o-at], so a corner goes as far as the mouse does.
3. The host accepts points [up to 8 frames outside the output][o-reach], which is right: a corner pin may need it.

The ticket's workarounds miss two cases: [Tab steps corners and mask points only][o-step], not mesh points, and not the
keystone frame's corners (Reset frame brings those back).

![Today, after letting go as proposed, and after Fit](mapping-ui-corner.svg)

**The design.** The stage becomes a canvas the view moves over, as the node graph's boxes are.

| Drag | Node graph, and the stage as proposed | Stage today |
|---|---|---|
| On a handle or surface | moves it and the selection, anywhere | the same, but cut off past the edge |
| On empty background | box select, or pan, as [Background drag][o-graph] says | box select |
| Shift or Ctrl/Cmd held at the press | add to or take from the selection | the same |
| Middle drag; Alt+drag (or right drag, as Pan says) | pans, over a handle too | nothing; Alt+drag moves the point |
| Near or past the edge | nothing scrolls by itself, nothing stops the drag | the same |
| Letting go | the view stays put; [scrollbars][o-bars] show there is more | the point is cut off |

- **Use the node graph's [own rules][o-graph]** for drag and wheel, so Mouse navigation's settings apply to both.
- **The view never moves during a drag or when it ends.** As the node graph, it fits itself only when a Mapping is
  opened, or when a resize, an undo or another patch leaves nothing in view.
- **Scrollbars**, as the node graph's: there while the output or any handle is outside the view.
- **Fit** (F, and a button beside Undo and Redo): the whole output and every handle in view, never closer than today's
  view. It counts every surface's corners and mesh points, every mask's points and bezier handles, and the keystone
  frame when shown. F already fits the node graph and is free in the Mapping pane's keys.
- **Wheel** zooms about the pointer, or pans, as Mouse navigation's Wheel says. The node graph stops at 3 times; a
  small pane needs more for pixel work, so allow 8 (my figure).
- Tab, R and C that pick a point out of view pan to it, as the node graph's find box brings a box into view.
- The view belongs to the window and is not saved in the patch.

**What stays the same.** Handles, lines and the 3 px drag threshold keep their size on screen. The snap distance stays
10 screen px, so snapping gets finer as you zoom in and coarser as you zoom out. Nudge steps stay in output px.

**Also**

- The Canvas view drags input regions on a [stage that clips the same way][o-css-canvas]: give it the same, or ticket it
  apart. The Camera view already keeps its corners on the picture.
- The picture behind the handles is a [240 × 135 preview][o-thumb], so it blurs when zoomed. The points stay exact and
  the wall is the reference; a sharper preview is a separate, later choice.
- Touch (the pane in a tablet's browser) needs pinch and two-finger pan as well. Extra work, only if you map that way.

**Done when** a test drags a surface corner, a mesh point and a mask point out past the stage, in Output and (for a
corner) Input, lets go, finds the view unmoved and a scrollbar there, presses F and drags each handle back; and another
middle-drags and Alt+drags from on a handle and finds the view panned and the point where it was.

**Left out on purpose**

- Arrows at the edge pointing to hidden points, scrolling as a drag nears the edge, and refitting by itself when a drag
  ends: the node graph does none of them.
- Stopping a drag at the stage's edge: simplest, but typed values, OSC, the keystone and mapping files can still put a
  point outside, and going further would need several drags.

## Questions for you

1. Which mapping software do you, and anyone you expect to use this, already know? It decides between, say, Resolume's
   and MadMapper's habits.
2. Do you map with a mouse, a trackpad, or touch? That decides which gestures must work first.
3. Should a surface's lock stop only the mouse in the pane, or also nudges, OSC, MIDI and the keystone? Should the
   pane then honour the Mapping's lock too, which today [stops only the Canvas view][o-adr]?
4. Should the eye in the list turn a surface off on the wall (the `visible` parameter, as other tools do), or only in
   the editor?
5. The ticket speaks of many ease-of-use things and names one. What else bothered you at the last setup?

## What I couldn't confirm

- For every program: whether a point can be dragged off the output, and how to get an unseen one back, except where
  the tables say. Watching the videos or running the programs would settle it.
- **HeavyM:** its help site and home site returned 403. Everything in its column is a search summary.
- **Resolume:** its forum returned 403, so the thread where a user lost a point behind the window's side panels was
  seen only as a search summary.
- **WATCHOUT 6:** its manual page returned 404; only version 7 was read.
- **disguise, WATCHOUT:** no zoom or pan is documented inside their warp editors.
- **MadMapper 6:** wheel and trackpad gestures, and whether its views still sit as the version 5 manual shows.
- **Ours:** that the corner is lost is the maintainer's report plus the code; I did not reproduce it.

[o-fit]: ../../lumensynth/page/mapping.js#L924
[o-css]: ../../lumensynth/page.html#L509
[o-css-canvas]: ../../lumensynth/page.html#L464
[o-at]: ../../lumensynth/page/mapping.js#L1282
[o-reach]: ../../lumensynth/regions.py#L21
[o-step]: ../../lumensynth/page/mapping.js#L1435
[o-nudge]: ../../lumensynth/mapping.py#L165
[o-snap]: ../../lumensynth/mapping.py#L918
[o-views]: ../../lumensynth/page/mapping.js#L187
[o-mesh]: ../../lumensynth/page/mapping.js#L298
[o-mask]: ../../lumensynth/page/mapping.js#L357
[o-point]: ../../lumensynth/page/mapping.js#L1152
[o-list]: ../../lumensynth/page/mapping.js#L223
[o-graph]: ../../lumensynth/page/graph.js#L43
[o-bars]: ../../lumensynth/page/graph.js#L214
[o-take]: ../../lumensynth/keys.py#L94
[o-thumb]: ../../lumensynth/app.py#L614
[o-adr]: ../adr/0011-the-canvas-view-is-a-pane-over-the-mapping-instances.md
[o-gloss]: ../../GLOSSARY.md
[o-gloss-undo]: ../../lumensynth/mapping.py#L96

[mm-keys]: https://docs.madmapper.com/madmapper/6/2.-the-interface/keyboard-shortcuts
[mm-surf]: https://docs.madmapper.com/madmapper/6/4.-surfaces
[mm-out]: https://docs.madmapper.com/madmapper/6/6.-outputs
[mm-feat]: https://madmapper.com/madmapper/features
[mm-full]: https://forum.garagecube.com/viewtopic.php?f=20&t=36347
[mm5-ui]: https://madmapper.com/files/01-Introduction%20to%20the%20User%20Interface.pdf
[mm5-first]: https://madmapper.com/files/02-My%20First%20Video%20Mapping.pdf
[mm5-mask]: https://madmapper.com/files/04-Masking.pdf
[mm5-mesh]: https://madmapper.com/files/05-Mesh%20Warping.pdf

[rz-keys]: https://resolume.com/article/51
[rz-in]: https://resolume.com/support/en/input-selection
[rz-out]: https://resolume.com/support/en/output-transformation
[rz-screens]: https://resolume.com/support/en/screens
[rz-undo]: https://resolume.com/support/en/undo
[rz-maps]: https://resolume.com/support/en/input-maps
[rz-setup]: https://resolume.com/support/en/output-setup
[rz-forum]: https://www.resolume.com/forum/viewtopic.php?p=44741

[hm-nav]: https://help.heavym.net/hc/en-us/articles/360016719480-Overview-Navigation
[hm-faces]: https://help.heavym.net/hc/en-us/articles/360018758119-Drawing-and-editing-Faces
[hm-shape]: https://help.heavym.net/hc/en-us/articles/4407129748626-Shape-manipulation-transformations
[hm-warp]: https://help.heavym.net/hc/en-us/articles/4410182398098-Distorting-the-Output-with-the-Warping-module
[hm-panels]: https://help.heavym.net/hc/en-us/articles/360016811879-The-Mapping-panels
[hm-masks]: https://help.heavym.net/hc/en-us/articles/360018758279-Drawing-and-editing-Masks
[hm-slice]: https://help.heavym.net/hc/en-us/articles/6577548993426-Using-the-Slice-Selector-to-crop-the-input-of-a-player
[hm-rel28]: https://www.heavym.net/heavym-2-8-update/

[ml-ws]: https://help.millumin.com/docs/playback/workspace/
[ml-map]: https://help.millumin.com/docs/playback/mapping
[ml-sc]: https://help.millumin.com/docs/general/shortcuts
[ml-layers]: https://help.millumin.com/docs/playback/layers/
[ml-masks]: https://help.millumin.com/docs/playback/masks/
[ml-start]: https://help.millumin.com/docs/general/getting-started

[td-kan]: https://docs.derivative.ca/Palette:kantanMapper
[td-cam]: https://docs.derivative.ca/Palette:camSchnappr
[td-stoner]: https://docs.derivative.ca/Palette:stoner
[td-zoombug]: https://forum.derivative.ca/t/kantan-mapper-rendering-bug-when-panning-zooming-macbook-air-m2/568083

[ql-vo]: https://qlab.app/docs/v5/video/video-output/
[ql-keys]: https://qlab.app/docs/v5/general/keyboard-shortcuts/
[ql-log]: https://qlab.app/docs/v5/general/change-log/

[iz-start]: https://support.troikatronix.com/support/solutions/articles/13000014931-getting-started-with-projection-mapping-in-isadora
[iz-keys]: https://support.troikatronix.com/support/solutions/articles/13000025650-izzymap-keyboard-shortcut-reference
[iz-comp]: https://support.troikatronix.com/support/solutions/articles/13000014932-using-izzymap-s-composite-mapping-mode
[iz-lost]: https://community.troikatronix.com/topic/7275/logged-mapping-circle-troubles-publishing-output-quad-offset-has-strange-behavior
[iz-v3]: https://community.troikatronix.com/topic/6331/feature-requests-logged-mapper-functions-improvements-in-v3

[dg-keys]: https://help.disguise.one/designer/getting-started/designer-keyboard-shortcuts
[dg-edit]: https://help.disguise.one/designer/feed-outputs/editing-feed-rectangle
[dg-add]: https://help.disguise.one/designer/feed-outputs/adding-feed-rectangles
[dg-warp]: https://help.disguise.one/designer/feed-outputs/warping-outputs
[dg-feed]: https://help.disguise.one/designer/mapping/mapping-types/feed-mapping
[dg-mask]: https://help.disguise.one/designer/feed-outputs/blending-masking-outputs

[wo-warp]: https://docs.dataton.com/guide/watchout/devices/warp-geometry.html
[wo-stage]: https://docs.dataton.com/guide/watchout/the-user-interface/the-stage-window.html
[wo-keys]: https://docs.dataton.com/guide/watchout/keyboard-shortcuts/display-warp.html
[wo-edit]: https://docs.dataton.com/guide/watchout/keyboard-shortcuts/edit-commands.html
[wo-mask]: https://docs.dataton.com/guide/watchout/devices/display-masks.html
[wo-dev]: https://docs.dataton.com/guide/watchout/the-user-interface/the-devices-window.html
[wo-quick]: https://docs.dataton.com/guide/watchout/getting-started/quick-start-tutorial.html
