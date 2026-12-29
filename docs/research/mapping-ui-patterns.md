# Mapping pane: what other mapping software does, and what to change

Research for [#951](https://github.com/scoobiekw/MagicLumenSynth/issues/951), 2026-12-28, to decide what to build after
the shows. It starts from a corner dragged outside the drawn viewport that can't be reached again, and asks for the
patterns users of other mapping software already know. No code changed. Our pane was read from the code at `e6cab1b4`,
and its first-time workflow was walked in a throwaway copy.

Since the first draft the maintainer has said: drag should work as in the node graph; they know **MadMapper and
Resolume**; they map with a **mouse and a trackpad**; the workflow wasn't intuitive or discoverable; the pane should
be **designed for full screen use**, with nothing else in sight and a **larger preview**; **Space stays Take**, and
Take stays off Enter; surfaces need **both ways to hide**; and about 98 % of mapping is done before the show, but a
mistake spotted during one gets tweaked. Their last attempt: they opened the pane and **couldn't tell where they
were or what they were changing**, hence a wizard.

## The answer first

**Weakest points of this research**

- No maker's page I read says what a user does about a point dragged out of view. So the corner design below follows
  our own node graph, not another maker, and the node graph's drag was read from the code, not tried.
- HeavyM refused automated fetching. Its column comes from a search engine's summaries of its help pages.
- None of the other programs was run, and no video was watched. Neither MadMapper's nor Resolume's pages say what
  a trackpad does in their mapping views.
- Our walk used the browser page, not the app's window, and couldn't open a projector window.
- The full-screen layout, the status lines and the wizard are sketches. Nobody has tried them.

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

- **Behind:** the picture behind the handles is a small still; no zoom, pan or fit command, and the view cuts off
  whatever is past its edge; nothing in the surface list
  to hide or lock one; Shift and Ctrl do nothing once a drag has started; corners snap only to other corners; mesh rows
  and columns are only typed counts; no way to reset a surface's corners.
- **Level or ahead:** corners, mesh, bezier masks, undo, test card and Input/Output views are all there. A 0.1 px nudge
  step (none of the others documents one under 1 px), a typed position for any one point, a crosshair on the wall at
  the picked points, a blend helper and camera mapping.

**A bug found on the way** ([#952](https://github.com/scoobiekw/MagicLumenSynth/issues/952)): the Mapping pane's
picture is a still, not live, and with default settings it isn't retaken while any output is on air, which a Mapping
is as soon as it exists. **Wire a picture into a new one and its Output view stays black.** Until that is fixed,
File > Settings' "Update the modules' thumbnails while an Output is on air" brings the still back.

**Build first:** drag, pan, zoom, scrollbars and Fit on the stage, as the node graph has them. Then make the pane
[say where you are and what you are changing](#where-am-i-and-what-am-i-changing), give it a larger live picture of
its own, add [a projector wizard](#a-projector-wizard) inside it, and
[lay it out for the full screen](#designed-for-the-full-screen), with a View menu entry (today
[no menu leads to it](#our-workflow-walked)). [Ranked list](#recommendations-ranked).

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

## Our workflow, walked

A fresh throwaway copy with the starter patch, in the browser page, at 1280 × 800 and 1920 × 1080.

1. With no Mapping in the patch, the File, View and Window menus don't lead to one. View > Projector window is greyed;
   only its tooltip says to add a Mapping under Outputs.
2. You add it in the node graph: right-click or Tab, then Outputs (or type "map").
3. Its pane opens by itself. The stage is small: 271 × 164 px at 1280 × 800, 417 × 271 px at 1920 × 1080.
4. The new Mapping has no picture wired in, so the stage is black. The pane opens on Output, which doesn't say why;
   only the Input view says "Nothing is wired into picture 1".
5. **Wiring a picture in leaves the Output view black.** The pane [shows the box's thumbnail][o-picture], a still
   [retaken after an edit][o-still] and [not retaken while anything is on air][o-thumbs-pause]. Six seconds after
   wiring it was still black while the Mapping's full preview showed the picture. Turning on File > Settings'
   "Update the modules' thumbnails while an Output is on air" made the picture appear. It still doesn't move, and the
   setting's frame-time cost wasn't measured.
6. Neither the pane nor its parameters card says that it is on no screen. The card says it is on air over Spout. The
   way to a projector is View > Projector window ([Windows only][o-win]).
7. The side panel shows **a fifth of its controls** at 1920 × 1080 and a ninth at 1280 × 800.
8. **The surface list is a few pixels tall**, at both sizes: it can't be read or clicked. It
   [shrinks to make room][o-list-css] for everything below it, and stopped when told not to shrink
   ([#953](https://github.com/scoobiekw/MagicLumenSynth/issues/953)).
9. The only instructions are one paragraph of small text at the bottom of that side panel.
10. The lost corner happens: a corner dragged past the stage could not be clicked again.

## What a MadMapper or Resolume user will try

| Habit | Whose | Here, as recommended |
|---|---|---|
| Wheel zooms | [Resolume][rz-keys] | the same |
| Ctrl/Cmd + and − zoom | both ([MadMapper][mm-keys], [Resolume][rz-keys]) | the same (today: nothing) |
| Ctrl/Cmd+0 fits the window | [MadMapper][mm-keys] | the same, beside F |
| Space+drag pans | [Resolume][rz-keys] | **No, and it can bite**: Space stays [Take][o-take]; pan with middle or Alt+drag |
| Shift keeps one axis, Ctrl stops snapping, while dragging | [Resolume][rz-keys] | the same, pressed once the drag is under way |
| Ctrl/Cmd+D duplicates | both ([MadMapper][mm-surf], [Resolume][rz-keys]) | the same |
| Alt+drag duplicates | [Resolume][rz-keys] | pans, as in the node graph |
| Alt+click adds mesh points | [MadMapper][mm5-mesh] | the same; a click that doesn't move isn't a pan |
| Double-click a name renames | [MadMapper][mm-surf] | the same |
| Arrows nudge | both ([MadMapper (f)][mm-full], [Resolume][rz-keys]) | already the same |

## Recommendations, ranked

Sizes: **small** is the page only; **medium** is page and host, or a new interaction with its tests; **large** is
several pull requests.

| # | Change | Fixes | Who already does it | Size | Changes how something works today? |
|---|---|---|---|---|---|
| 1 | Drag, pan, zoom, scrollbars and Fit on the stage as in the node graph; [design below](#the-unreachable-corner-what-to-build) | The lost corner; fine work on a small pane | Our node graph; [MadMapper][mm-keys] and [Resolume][rz-keys] zoom | Medium | Alt+drag, which moves a point today, would pan. With Background drag set to Pan, so would a drag on the empty stage |
| 2 | Lines at the top of the pane saying which Mapping, which screen, which picture, and whether a drag shows on a wall; a picker for the Mapping; [design below](#where-am-i-and-what-am-i-changing) | Not knowing where you are or what you are changing (the maintainer) | [Resolume][rz-screens] names each screen and its slices; the rest is mine (i) | Small, or medium if the host has to send the screen (i) | No: it only says, and adds a way to switch Mapping |
| 3 | A larger, live picture for the pane, its own and not the box's thumbnail; [below](#designed-for-the-full-screen) | The black or still stage; blur at full screen | [MadMapper][mm5-ui], [Resolume][rz-in] (i) | Medium | The pane's picture moves, at a frame-time cost while shown |
| 4 | A projector wizard inside the Mapping pane; [design below](#a-projector-wizard) | A setup spread over three places; being lost on a new Mapping | None of the programs, in what I read | Medium | A Mapping with no picture or screen shows it on opening |
| 5 | Lay the pane out for the full screen, opened from View > Mapping even with no Mapping; it says what is missing (no picture, no screen); [design below](#designed-for-the-full-screen) | [What a newcomer meets](#our-workflow-walked): no way in, a tiny stage, controls and surface list out of sight | [MadMapper][mm5-ui], [Resolume][rz-screens] | Large | Yes: the pane's controls move |
| 6 | Eye, handles switch and padlock on each row of the surface list; [design below](#hide-and-lock) | Knocking a calibrated surface; reaching another's corner without changing the wall | [MadMapper][mm5-ui], [Millumin][ml-layers], [HeavyM (s)][hm-panels] (hide and lock); [kantanMapper][td-kan] (eye) | Hiding small, lock medium | The eye is today's `visible` parameter, so it changes the wall. The other two change nothing until pressed |
| 7 | Double-click a name to rename; Ctrl/Cmd+D duplicates the surface | Habits from both | [MadMapper][mm-surf], [Resolume][rz-keys], [Millumin][ml-layers] | Small | No |
| 8 | Press Shift once a drag is under way for one axis, Ctrl/Cmd for no snapping | Squaring an edge; placing a corner near another without it jumping | [Resolume][rz-keys] (both); [QLab][ql-vo] (⌘, no snap) | Small | No. Held at the press they stay the node graph's selection modifiers |
| 9 | "Reset corners" for the current surface (back to the whole output, one undo step) | A surface dragged into a mess, or partly off the stage | [Resolume][rz-keys], [QLab][ql-vo], [kantanMapper][td-kan] | Small | No |
| 10 | Snap to the output's edges and centre too, and show what it snapped to | Filling a projector or centring by eye | [Resolume][rz-in], [QLab][ql-vo] | Medium | Yes: with Snap on, a corner let go near an edge jumps to it |
| 11 | Alt+click or double-click on a meshed surface adds a row or column there; a way to remove one | Bending one spot without re-counting the whole grid | [MadMapper][mm5-mesh], [Millumin][ml-map], [WATCHOUT][wo-warp], [kantanMapper][td-kan] | Medium | Neither does anything there today |
| 12 | Tab steps through mesh points too; Ctrl+arrows picks the neighbouring point | Mesh points are skipped by Tab | [WATCHOUT][wo-keys] (neighbour) | Small | Tab's round gets longer on a meshed surface |
| 13 | A pointer on the wall, under the mouse, while edit is on | Aiming at a corner while watching the wall | [HeavyM (s)][hm-warp]; [MadMapper][mm-keys] lists a video cursor (what it shows is unconfirmed) | Medium | Only while edit is on |
| 14 | Guide: test card first; and tile the Canvas view beside the Mapping pane to see input and output together | The first five minutes; side-by-side views | [MadMapper][mm5-first] and [Millumin][ml-start] (test card); [MadMapper][mm5-ui], [IzzyMap][iz-start] (side by side) | Small, words only | No |

Ruled out: **Space+drag to pan**, though Resolume and HeavyM use it, so **Space stays [Take][o-take]**. Take doesn't
move to Enter to make room (the maintainer's call): the key listener [runs before the pane's own][o-capture], so with
Take bound to Enter by hand, Enter while drawing a mask took the next picture to air and left the mask open (seen in a
throwaway copy).

## Designed for the full screen

Both programs you know give mapping a whole window with the list at the left. MadMapper shows the surfaces, each with
show and lock, the selected one's settings under them, and input and output side by side with zoom and fit above
([manual, v5][mm5-ui]). Resolume lists screens and slices at the left ([Screens][rz-screens]) and puts the selected
one's numbers at the right ([Input Selection][rz-in]).

![Toolbar on top, surfaces left, input and output in the middle, the selection's settings right](mapping-ui-fullscreen.svg)

| Part | Holds |
|---|---|
| Top bar | which Mapping; Input, Output, Both or Camera; Edit, Test card, Blend check, Snap; Fit, Undo, Redo; Set up |
| Left | the screen it is on; surfaces with eye, handles switch and padlock; masks |
| Middle | the stage, as large as it can be; Both shows input and output together, stacked or side by side, as MadMapper can |
| Right | the selected surface's point, input, soft edge, mesh and corners, in sections that fold; with none selected, the projector's keystone, blend helper and mapping file |
| Bottom | one line of hints, as the node graph has |

- **Opening it:** View > Mapping, there with or without a Mapping, and a button on the pane. It fills the app window;
  the same item goes back. Nothing else stays in sight (the maintainer's call); Space still Takes, and blackout still
  works.
- **In a small tile** it still works: the side columns fold away.
- **A larger preview texture** (the maintainer's call). Today's picture is a [240 × 135 thumbnail][o-thumb], which a
  single view in a 1920 px window would stretch about five times, and which is [a still][o-still], on air or off.
  Don't enlarge the thumbnails, which every box pays for. Give the pane its own picture, the way a
  [Viewer pane's feed][o-feed] does: a copy scaled on the graphics card to the stage's size, made only while the pane
  shows it. I would start at no more than 1280 px wide and 15 fps (2.8 MB a frame, sent raw), then measure frame time
  on the show machine before raising either. Zoomed in further it softens; the points stay exact.

## Hide and lock

Mapping is mostly done before the show, but a mistake spotted during one gets tweaked, so these have to be safe on
air.

![Each surface row with an eye, a handles switch and a padlock](mapping-ui-surface-list.svg)

| Control | Does | Changes the wall |
|---|---|---|
| Eye | turns the surface off (today's `visible`) | yes |
| Handles switch | hides its outline and handles in the pane, to reach a corner under them | no |
| Padlock | stops drags, nudges, typed values, Delete and the eye for that surface | no |

- **Both ways to hide** are the maintainer's call. The drawings' icons are placeholders.
- **What the lock stops is my proposal; the maintainer wasn't sure.** It stops hands on the pane. It leaves OSC, MIDI
  and the keystone alone, since those are set up on purpose. The pane should also obey the Mapping's lock, which today
  [stops only the Canvas view][o-adr].
- **Mid-show** the pane's picture has to be live ([#952](https://github.com/scoobiekw/MagicLumenSynth/issues/952)) and
  cheap: measure its frame time.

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
- **Ctrl/Cmd + and −** zoom and **Ctrl/Cmd+0** fits, the MadMapper and Resolume keys. Nothing in our keys uses them;
  the stage would take them from the browser's page zoom while it has the focus.
- **Trackpad:** pinch zooms, Alt+drag pans, and the scrollbars work. A two-finger swipe zooms, as in the node graph,
  unless Mouse navigation's Wheel is set to Pan, which makes a mouse wheel pan too. Middle drag needs a mouse. None of
  this was tried on a trackpad.
- The view belongs to the window and is not saved in the patch.

**What stays the same.** Handles, lines and the 3 px drag threshold keep their size on screen. The snap distance stays
10 screen px, so snapping gets finer as you zoom in and coarser as you zoom out. Nudge steps stay in output px.

**Also**

- The Canvas view drags input regions on a [stage that clips the same way][o-css-canvas]: give it the same, or ticket it
  apart. The Camera view already keeps its corners on the picture.
- Zooming needs the [larger preview](#designed-for-the-full-screen); today's blurs.
- Touch screens are left out: you map with a mouse and a trackpad.

**Done when** a test drags a surface corner, a mesh point and a mask point out past the stage, in Output and (for a
corner) Input, lets go, finds the view unmoved and a scrollbar there, presses F and drags each handle back; and another
middle-drags and Alt+drags from on a handle and finds the view panned and the point where it was.

**Left out on purpose**

- Arrows at the edge pointing to hidden points, scrolling as a drag nears the edge, and refitting by itself when a drag
  ends: the node graph does none of them.
- Stopping a drag at the stage's edge: simplest, but typed values, OSC, the keystone and mapping files can still put a
  point outside, and going further would need several drags.

## Where am I, and what am I changing

The maintainer opened the pane and couldn't tell. [Its top row][o-head] has the Mapping's name and colour, Output,
Input and Camera, the size, and buttons. The stage names each surface. That is all it says.

| Question | Today | Add |
|---|---|---|
| Which projector is this? | a name. The pane [shows the Mapping picked in the node graph or Canvas view, else the first][o-follow], and has no picker | a picker in the pane, each Mapping with its screen: "Mapping 2, screen 3" |
| Will a drag show on a wall? | nothing. It does, at once | "On screen 2: changes show on the wall now", or "On no screen (Spout only)". [The app knows the screen][o-screens] |
| What am I looking at? | the words Output and Input | a sentence: "where each surface lands on the projector", or "which part of the picture each surface takes" |
| What picture is this? | nothing | "Picture: Video Out" |
| What will move? | handles, names, a highlight in the list | "Moving: Door, top right corner", the other surfaces dimmed, and Edit (outlines on the wall) one press away |

These lines are there every time the pane opens, wizard or not.

## A projector wizard

**Worth building, as a strip of steps inside the Mapping pane, after recommendations 1 to 3.** Setting up is rare
and goes in a fixed order, which is when [NN/g][nng-wiz] and [Microsoft][ms-wiz] say a wizard helps. Both warn that
one takes you away from the real interface, and Microsoft that one shouldn't cover for a badly designed feature. So it
is not a dialog box: it uses the pane's own stage and buttons, under the
[lines that say where you are](#where-am-i-and-what-am-i-changing), and teaches them.

![Status lines, then the wizard's strip of steps, above the stage](mapping-ui-wizard.svg)

| Step | You do | The app does |
|---|---|---|
| 1 Picture | confirm what goes on the projector (Video Out's picture, picked) | adds a Mapping and wires it |
| 2 Screen | pick a screen (with Identify screens), press "Open on screen 2" | opens the projector window; Esc closes it |
| 3 Aim | press "Show test card", then move and focus the projector | turns the test card and edit on |
| 4 Fit | drag the four corners, watching the wall | shows each drag on the wall at once |
| 5 Done | "Another projector" or "Finish" | turns both off; offers the blend helper for two or more |

- It shows by itself only while the Mapping has no picture or no screen. Otherwise a Guide button brings it back.
- Nothing changes on the wall until you press a step's button, and each button says if it will.
- The step shown comes from the patch's state, so closing it loses nothing and reopening carries on.
- The list of steps is visible, with the current one marked. Back returns to a step.
- It makes ordinary edits, so it obeys the on-air edit lock. It is a setup tool.
- On a Mac, step 2 has to say that projector windows are [Windows only][o-win] for now.

What it won't fix: a Mapping that is already set up never shows it, so there the status lines have to answer. Nor does
it help you find hide, mask or mesh again later, which is the full-screen layout's job.

## Questions still open

- [What should a surface's lock stop](#hide-and-lock)? You weren't sure; the design there is my proposal.

## What I couldn't confirm

- For every program: whether a point can be dragged off the output, and how to get an unseen one back, except where
  the tables say. Watching the videos or running the programs would settle it.
- **HeavyM:** its help site and home site returned 403. Everything in its column is a search summary.
- **Resolume:** its forum returned 403, so the thread where a user lost a point behind the window's side panels was
  seen only as a search summary.
- **WATCHOUT 6:** its manual page returned 404; only version 7 was read.
- **disguise, WATCHOUT:** no zoom or pan is documented inside their warp editors.
- **MadMapper 6:** how its views pan, what the wheel and a trackpad do, and whether they still sit as the version 5
  manual shows.
- **Resolume:** nothing about a trackpad in the Advanced Output pages read.
- **Ours:** the projector window step, the app's own window, a trackpad and the Mac build weren't tried.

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
[o-win]: ../../lumensynth/projectors.py#L178
[o-picture]: ../../lumensynth/page/mapping.js#L932
[o-thumbs-pause]: ../../lumensynth/app.py#L1200
[o-feed]: ../../lumensynth/viewer_feed.py
[o-still]: ../../lumensynth/thumbs.py#L1
[o-capture]: ../../lumensynth/page/keys.js#L123
[o-head]: ../../lumensynth/page/mapping.js#L183
[o-follow]: ../../lumensynth/page/canvas.js#L43
[o-screens]: ../../lumensynth/app.py#L1536
[o-list-css]: ../../lumensynth/page.html#L555
[nng-wiz]: https://www.nngroup.com/articles/wizards/
[ms-wiz]: https://learn.microsoft.com/en-us/windows/win32/uxguide/win-wizards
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
