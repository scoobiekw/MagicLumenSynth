# The controller layout document

The format of a patch's `"controller_layout"`: the one layout both controllers show, the web
controller drawing it and TouchOSC compiled from it. Why it is this way is ADR 0016
(`docs/adr/0016-the-controller-layout-is-a-document-in-the-patch.md`); the build is
scoobiekw/MagicLumenSynth#688. Its first steps are built, on a branch kept off main until the
Performance rig is fully usable: `lumensynth/controller_layout.py` checks a document (`check`) and
warns on it (`warnings`); `lumensynth/layout_tree.py` reads today's generated layout into one
(`from_tree`, below) and arranges the layout both controllers are served by a patch's section
("Drawn by both controllers", below); and `lumensynth/layout_builder.py` is the builder, the web
controller's edit mode ("The builder", below). Details may still move while the rest is built (a
change after that is a new `version`).

The builder it serves has two uses (the maintainer, 2026-12-22): a quick change to a generated
layout, and a whole layout built by hand, any module's any control dragged from a palette onto
the canvas, with pages, tabs and containers to arrange them. So a widget binds any parameter's
address, wherever it stands, and nothing in the format belongs to the generator alone: every
control is a widget of its own, to move, resize and bind singly, the Source panel's too.

## The section

```json
"controller_layout": {
  "version": 1,
  "canvas": [1024, 768],
  "grid": 8,
  "pages": [ ...pages, in the order the top bar and its menus list them... ],
  "unplaced": [ ...the unplaced tray... ]
}
```

`"ordered": true` says the user has put the pages in order, and they stand in the section's; without
it they are in the generator's, as the patch has it now, with the user's own after them.
`"blank": true` says the user started from blank: a page the generator makes later is hidden, until
no page is hidden any more.

| Field | What it is |
|---|---|
| `version` | The format's version, 1. An app that meets a version newer than its own draws every page as generated, never edits the section and writes it back unchanged. |
| `canvas` | Width and height in points of the one fixed canvas; 1024 x 768 (a standard iPad's landscape screen) by default. Renderers scale it to fit the screen, keeping its shape; nothing reflows. |
| `grid` | The snap in points, 8. The builder snaps frames to it; the generator's own frames need not sit on it. |
| `pages` | The pages (below). |
| `unplaced` | Bindings the patch offers that no page shows, waiting in the builder's tray (below). |

A patch without the section has every page generated, as today. Version 1 has one layout per
patch; a later version may hold a list of named layouts, each this shape.

## Pages

```json
{
  "id": "nest",
  "title": "Source panel",
  "menu": "inputs",
  "colour": {"role": "slot", "index": 3},
  "ownership": "edited",
  "source": "nest:matrix1",
  "tabs": [ ...for a page template... ],
  "widgets": [ ... ]
}
```

| Field | What it is |
|---|---|
| `id` | Stable, unique among the pages. |
| `title` | The page's name in the top bar or its menu. |
| `menu` | Where the top bar offers it: `perform` (the bar's Perform item: one page), `inputs`, `routing` or `setup` (`touchosc-style.md` rule 1). The bar is fixed chrome, not a widget; a menu with no page is left out. |
| `colour` | A palette role (below): the page's tile and, unless a tab or widget says otherwise, its widgets' colour. |
| `ownership` | `generated`: rebuilt from the patch whenever what it shows changes, its widgets not stored (a generated page in the section is a stub keeping its id, menu, order and colour). `edited`: kept as the user left it, widgets and all. Moving, resizing, binding, adding or removing a widget makes a page edited; changing its title, menu, order or colour does not. "Regenerate this page" sets it back to generated. |
| `set` | On a page of the generator's: which of `title`, `menu` and `colour` the user gave it. The rest follow the patch, so a slot renamed there renames its page; given back, a field leaves the list. |
| `hidden` | `true`: neither controller shows the page, and it keeps all it holds. At least one page is shown. |
| `copy_of` | On a page the user made as a copy: the `source` of the generator's page it was, whose controls it is drawn from. |
| `source` | Which page of the generator's this is (`perform`, `setup:<tab>`, `routing:<matrix>`, `nest:<matrix>`), so a page can be regenerated; absent for a page the user made. |
| `tabs` | Present on a **page template** only: its tabs, each giving the context its widgets bind to, or showing widgets of its own (a widget's `tabs`). A tab may carry its own `ownership` (below). |
| `widgets` | The widgets of what is edited of it, in drawing order. |

### Pages and tabs of the user's own

Built (scoobiekw/MagicLumenSynth#836; `lumensynth/layout_pages.py`), from the builder's **Pages…**,
each one Undo step. A page the user made has an id `own:<n>` and no `source`, is `edited`, and the
generator never touches it.

- **New page** (`{"do": "new_page", "menu"}`): empty, last in Inputs, Routing or Setup, and shown at
  once. **Copy page** (`"copy_page"`): all a page shows now, edited apart from it after; a copy of
  Perform goes in Inputs, since the bar has one Perform. **Delete page** (`"delete_page"`): only a
  page of the user's own, since the generator would make one of its own again.
- **Title, menu, colour** (`{"do": "page", "key", "value"}`), of any page, Perform's menu aside. An
  empty title gives a page of the generator's its own back. A page's colour is its tile's and that
  of its widgets that had the page's old one. **Earlier** and **Later** (`{"do": "order", "by"}`) move it in
  its menu.
- **New tab** (`{"do": "new_tab"}`): an empty tab after the others, on Perform or on a page of the
  user's own. A page without tabs, the generator's too, gets two: all it showed on the first, and
  a tab row across the top (what stood there moves down with the rest of the page, shrunk where it
  would leave the canvas), which moves, turns and resizes as any widget but isn't deleted while the page has tabs. Not on a Source
  panel, whose tabs are its Matrix's outputs, nor on a page holding an XY router panel. A tab the user made has an id
  `tab:<n>`.
- **A tab's name and colour** (`{"do": "tab", "tab", "key", "value"}`): of any tab. The generator's
  tab is edited by it, as by an edit to a widget on it. **Delete tab** (`"delete_tab"`): one the user
  made or one of a page of their own, with what it alone shows; the last but one leaves a page without tabs.
- **Shows on** (Edit…; `{"do": "tabs", "id", "tabs"}`): which of the page's tabs a widget shows on.
  On a tab it had no address for it plays what it plays on its first. On Perform a widget put on
  others than it had becomes a copy of its own, so one of the strip can be shown on some tabs alone.

### Clearing and hiding pages

Built (scoobiekw/MagicLumenSynth#846; `lumensynth/layout_pages.py`), from **Pages…** too, each one
Undo step.

- **Clear page** (`{"do": "clear", "page"}`): everything on it goes, but the row its tabs are picked
  by. On This tab (`"only"`), what that tab shows, but Perform's strip, which every tab shows.
- **Start from blank** (`{"do": "blank"}`): every page is hidden, the user's own too, and an empty
  one of the user's own is made and shown. What the patch gains later is on no page; the Library
  has it, under "Not on a page yet".
- **Hide page** (`"hide"`) and **Show** (`"show"`): any page, but the only one shown. Pages… lists the
  hidden ones. "Regenerate this page" shows one again too, as the generator makes it.

With Perform hidden, another page has its place: first on the bar, under its own name, and the page
the layout opens on. It is the first of the user's own, else the first shown. The master row keeps
the steps of hidden pages, so the others stay where they were, and each such step shows a page that
is shown: a controller standing on a page as it is hidden, or remembering it, never goes dark
(`layout_tree._passed_on`).

### How both controllers draw them

How both controllers draw the user's own pages (`layout_tree.py`): each such page is a group of its own in the tree,
a step of the master row and a tile in its menu. A copy's group is a copy of the generator's, its
tabs sharing controls as the original's do; any other is an empty group, with a group in it for each
tab, holding a copy of the generator's control or one made for each widget. What every tab of such a page shows
alike is one control. The top bar is made again only when it would list something else than the generator's does.

### Page templates

A page several tabs share is one page with `tabs`. Each tab names the context its widgets bind to
and has its own label and colour:

```json
"tabs": [
  {"id": "a", "label": "Side A", "group": "group3", "colour": {"role": "layer", "index": 0}},
  {"id": "b", "label": "Side B", "group": "group7", "colour": {"role": "layer", "index": 1}}
]
```

A tab gives a Group (`"group"`) or a Matrix router destination (`"matrix"` and `"output"`, as the
Source panel's tabs do). A widget's binding then says `{group}`, `{matrix}` or `{output}` where the
tab's value goes, so one widget serves every tab and one edit changes them all. A tab row widget
picks the tab; the picked tab's colour is the page's widgets' `tab` role. A page with tabs and no
tab row has a tile for each tab in its menu, as the Source panel's slot tabs have today.

Where the tabs' addresses share no pattern (a Group's copies' members have ids of their own:
`side_a_s1_color`, `side_b_s2_color`), a binding gives an address for each tab instead,
`{"address": {"<tab id>": "/lumensynth/side_a_s1_color/hue", ...}}`, and the widget shows on the
tabs it names. A widget's `"tabs": ["<tab id>", ...]` says the same for one with no binding (a
label, a container): it shows on those tabs alone. Tabs are so the format's paging inside a page: the
Perform page is one page whose tab row's tabs each show their own widgets over the strip, which
shows on them all.

### Generated or edited, each tab apart

Ownership is kept for a page's tabs apart (the maintainer, 2026-12-22), so an edit on one
Perform tab leaves the others to the generator:

- A page's `ownership` is for what it shows on every tab (the strip; all of a page without tabs).
  A tab's own `"ownership"` is for what that tab shows; a tab that doesn't say is as its page.
- A widget belongs to the tabs it shows on, or to the page when that is all of them
  (`controller_layout.scopes`). **An edit to a widget is an edit to every tab that shows it**
  (`mark_edited`): one to a control of the Composition tab's alone makes that tab edited; one to
  A1's Saturation, which A2, B1 and B2 play through the same widget, makes those four. The
  builder can instead edit one tab alone (**This tab**): the widget (its card, whole, for one in a
  card) then becomes two (`split`), the edited tab's keeping the id and the other tabs' taking `~`
  after it.
- **A tab goes `without`** a widget its page shows on every tab when it has its own of it, or none:
  the tab's `"without": ["nest:sources/mark_fader/1"]` lists the ids. All of a Source panel's widgets
  are its page's own, each playing the picked tab's output, so this is how one Source panel tab is edited
  alone; the widget stays the page's on the rest, generated or edited as the page is. Perform's
  strip is one control for all of its tabs and is only edited for them all.
- **Stored** (`stored`): a page generated all through is a stub; an edited one is whole; one of
  both keeps its tabs and the widgets of its edited tabs only.
- **Drawn** (`drawn`): what is generated comes from the document the generator makes of the patch
  now, what is edited from the section. A generated tab's label and colour follow the patch, a
  tab the generator adds appears, generated, and a generated tab or page it no longer makes goes.
- **Regenerate** (`regenerated`), a tab or a whole page: back to generated, and the edit there is
  thrown away; or what the page shows on every tab alone (Perform's strip), its tabs left as they
  are. It is an overwrite, never a merge of the edit with what the generator makes now
  (a merge may come later). A page the user made has no `source` and nothing to regenerate.

## Widgets

```json
{
  "id": "w-9q4k",
  "kind": "fader",
  "frame": [584, 456, 48, 248],
  "bind": {"address": "/lumensynth/{group}/mix"},
  "label": "Mix",
  "colour": {"role": "tab"},
  "settings": {"double_tap": "reset"}
}
```

| Field | What it is |
|---|---|
| `id` | Stable and unique in the document; it survives moves and edits, and TouchOSC and the web page keep a control's value by it. The generator derives its ids from the page and the binding (`nest/fader/{output}/zoom`), so a regenerated page gives the same control the same id; a widget made in the builder gets a short random one. |
| `kind` | One of the widget kinds (below). There is no code in the document: a kind's behaviour is the renderers'. |
| `frame` | `[x, y, width, height]` in canvas points. |
| `bind` | What it plays: an OSC `address` (with `{group}`, `{matrix}`, `{output}` from the tab on a template page), or the kind's own fields (a mark fader's `matrix` and `output`). Absent for a label, a tab row or a container, and for a kind that names what it plays in its settings (a crosspoint, a Salvo). |
| `label` | Its text, where the kind shows one; absent, the renderer names it from the binding (the parameter's short label, which follows renames). |
| `colour` | A palette role; `{"rgb": "#rrggbb"}` only as an explicit override (a page's or a tab's too, where the palette has no role for its colour). |
| `settings` | The kind's settings; an unknown setting is kept and ignored. |
| `tabs` | On a page with tabs: the tabs it shows on; absent, all of them (above). |
| `widgets` | A `container`'s alone: the widgets it holds, their frames from its own corner. |

**Unbound** is not stored: it is what a widget is when its binding no longer resolves (its
instance, parameter or Group gone). It stays where it is, greyed, with its old address shown in
the builder and inert on stage, and binds again if the address comes back.

### Widget kinds

| Kind | Plays | Settings (examples) | In TouchOSC |
|---|---|---|---|
| `fader` | a float | `orientation`, `double_tap` (`reset`), `name_inside`, `spring` (`true`: back to rest on release, the parameter's saved value) | fader |
| `xy` | two floats, X and Y (`bind.x`, `bind.y`) | `double_tap` | XY pad |
| `joystick` | two floats, sprung to the centre | `modes` (`x`, `y`: the parameters saying rate or position for each axis) | XY pad with the joystick script |
| `wheel` | a float nudged by a drag along it, endlessly | `sensitivity` (how much of the value's range a drag from one end of it to the other covers, 0.5), `orientation`, `double_tap` (`reset`) | a fader with the wheel script, its handle back at its middle when let go, and a fader that takes no touch: it sends the value and shows it, a bar along its side |
| `zoom_rocker` | a float nudged up and down | `step` (how much of the value's range a press moves it, 0.05), `repeat` (seconds between nudges while it is held, 0.1; 0: a hold nudges once) | two buttons with the rocker script, + over − (taller than wide) or − left of + (wider), and a fader that takes no touch: it sends the value and shows it, a bar along their side |
| `choice` | a choice parameter, as a row, a column or a grid | `choices` (the steps, in order), `columns` (how many across: 1 a column, none a row), `labels` (`names`, `numbers`, `inputs`: a Router's, as many as `steps`), `preview` (a Preview row, 2/3 high), `off_as_bypass`, `popout` (a dropdown: one button that opens its choices over the page) | radio with the choice script; a dropdown: a button and a hidden panel of them |
| `button` | a toggle or a Trigger | `mode` (`toggle`, `momentary`), `hold` (s), `role` (`bypass`: its module's Bypass, which shades its card; with `off`, a choice's Off, where the layout draws that apart from the row; `auto`: the routed camera's `param`, an auto setting, its two `labels`), `armed` (a Take: it blinks while it waits), `readout` (an address whose value it shows: Tap's BPM) | button |
| `colour_pad` | a colour | `picker` (`true`: a Colour picker, with a Saturation fader at its right and the patch's eight Saved colours under both, all inside its frame; without it, as pads made before there was one, the pad alone), `popout` (`true`, with `picker`: its frame is a button in the colour it is now, which opens the picker over the page; without it, as pickers made before there was one, the picker stands on the page) | a button and a hidden panel; in the panel, or on the page, an XY pad with the colour pad script: the hue across, black through the full colour to white upwards; it is drawn in the colour it shows; a picker's fader and eight buttons beside it, each with a script of its own |
| `text` | a text, shown and not typed | | label showing the host's feedback |
| `preset` | recalls a Preset, or the routed PTZ camera's preset (`bind.matrix`, `bind.output`) | `slot`, `store_on_hold` | button with the preset script |
| `crosspoint` | one Crosspoint of a Matrix, on a Source panel | `matrix`, `output`, and `input` (that input, as a Re-entry's button) or `place` (the output's Filter's Source in that place, 1 on, as a Source panel grid's button); the Feedback hold comes from the Matrix. A Matrix output's row on any other page is one `choice`, also while it is drawn as a button for each input (a Filter on it, or a Feedback crosspoint), so an edited page follows its Filter | button with the crosspoint script |
| `salvo` | loads a Salvo or a Filter set | `matrix`, `salvo` or `filter_set`; a Safe Salvo holds | button with the Salvo script |
| `mark_fader` | a Performance mark of whatever a Matrix output routes (`bind.matrix`, `bind.output`): the routed input's `mark`th, a fader | `mark`, `double_tap`; what follows the routing (below) | fader with the Source panel script |
| `mark_xy` | the same, of the routed input's XY pairs: an XY pad, or a joystick where the pair is a camera's | `mark`, `double_tap` | XY pad with the Source panel script |
| `tab_row` | picks a template page's tab, or a page | `tabs` (ids), `orientation` | radio with the tab script |
| `label` | nothing | `text`, `size`, `follow` (a name to follow) | label |
| `destination_panel` | one Matrix destination whole (below): its grid, Re-entries and marks as one widget the renderer arranges, where they aren't placed singly | `matrix`, `output`, `grid`, `re_entries`, `marks` | the Source panel controls it is drawn as today |
| `xy_router` | a Matrix's outputs in use (`bind.matrix`), each showing what it routes; tapping one opens its Sources to pick from (a Router page's XY router panel) | `outputs`, `inputs` | the two groups it is drawn as today |
| `container` | nothing itself: it holds widgets (`widgets`), each still its own, which move, copy and hide with it; a container may hold containers | `card` (drawn as a module's card, `touchosc-style.md` rule 2: tinted, edged, shaded while its Bypass is on) | boxes under its widgets |
| `viewer_tile` | a Viewer's picture (#767) | `viewer` (`side_a`, `side_b`, `selected`) | web only: a labelled placeholder |
| `thumbnail_button` | a button with a picture (#768) | what it shows; else a button's | button, no picture |
| `popout` | opens the panel of what the tab's output routes that the Source panel's faders can't play | `inputs`, those that have one | button with the popout script, its panels |
| `group_picker` | swaps a Group from a library folder (#755) | `folder`, `columns` | buttons, no pictures |

New kinds are added to this list; a kind TouchOSC can't express gets a labelled placeholder or
nothing there.

### What follows the routing

A Source panel's widgets play whatever their tab's Matrix output routes, so their settings say when
they show and where:

- `inputs`: the Matrix inputs the widget shows for (the ones that have that mark, the camera with
  presets). While the output routes another, it is hidden. Any kind may have it: a PTZ camera's
  panel there is its card and its controls as on its Setup page (a `container`, a `joystick`,
  `fader`s, `choice`s), each bound to the camera's own addresses and showing for the one input
  that plays the camera.
  A widget the user added there has none stored: one that plays a source's module, or one of its
  Group's, is shown for the input that source is wired to as the layout is drawn
  (`layout_tree._sourced`), so rewiring the source keeps its controls. A control of a module that
  is no one input's source is always shown.
- `moves`: `{"<input>": [x, y, width, height]}`, its frame while that input is routed, where it
  isn't `frame`. Today's generator puts an input's XY pads and presets after that input's own
  faders, so they stand in a different place for each; a widget moved in the builder loses its
  `moves` and stands in one place.
- a crosspoint's `place`: the grid's place it is, which shows the tab's output's Filter's Source
  in that place (with no Filter, the input of that number).

Widgets that follow the routing overlap only for an input they share.

### Destination panel

Bound to one Matrix router destination (`matrix`, `output`, or `{matrix}`/`{output}` on a
template page), as the Performance instrument's Source panel pickers are: a single-destination router
showing the Matrix's Filter for that output. Its Sources fill a 5x5 grid from the first place,
the input the output routes lit, Take and the Feedback hold as the Matrix requires; the Sources
after the grid's 25 in a row under it (`re_entries`); with `marks`, the faders and XY pads of the
Performance marks of whatever the output routes, which follow the routing. The generator builds
the Source panel from destination panels.

### Colours

A colour is a palette role, so File > Settings > TouchOSC palettes recolour every layout:

| Role | Colour |
|---|---|
| `{"role": "tab"}` | the picked tab's colour on a template page; the page's colour elsewhere |
| `{"role": "layer", "index": n}` | Perform's colours in order (the rig's Resolume tabs) |
| `{"role": "master"}` | the Master's magenta |
| `{"role": "slot", "index": n}` | the menus' slot tiles' and Setup's tiles' colours in order |
| `{"role": "strip"}` | the crossfader strip's orange |
| `{"role": "setup"}` | Setup's grey |

## The unplaced tray

```json
"unplaced": [
  {"address": "/lumensynth/colour4/hue", "page": "perform", "tab": "side_a_src1",
   "bind": {"address": "/lumensynth/colour4/hue"}}
]
```

A parameter the generator would place on an edited page or tab lands here instead (`page`, and
`tab` on a page with tabs, say where it would have gone): the builder's tray lists them to drag onto a page. Generated pages take theirs
as ever. A tray entry whose address goes is dropped.

Built (scoobiekw/MagicLumenSynth#839). The tray is worked out as the document is drawn
(`controller_layout.drawn`) and not stored: it is what the generator would put on a page, or a tab,
that is edited, and that neither that page nor one of the user's own plays (`bind`: what a control
of it is bound by; `from`: the generator's widget to copy instead, for one that is no module's parameter, as Tap). So a control deleted from an edited page is in its tray too, and whatever is put
back leaves it. What follows a Matrix's routing is not listed. The **Library** button counts it, and the
Library's "Not on a page yet" lists it, with what is on no page at all (below).

## When the patch changes under an edited page

A widget whose parameter, module or Group is gone stays where it is, **unbound**
(`lumensynth/layout_tree.py`): a grey box with the address it played, on both controllers, which
sends and hears nothing. Nothing of it is stored: it is bound again as soon as the address is back
(Undo, say), and until then can be rebound (Edit…) or deleted. A control the tabs of Perform share
is grey on the tab whose module went, and plays on the others. The builder gives its box a dotted line and says
"unbound, was /lumensynth/…".

The generator shares its controls among Perform's tabs anew as modules come and go. An edited tab
that no longer fits the groups it makes, or that it makes no more, is drawn in a group of its own,
each widget where the document has it; a page the generator makes no more keeps its place in its
menu while any of it is edited. A tab the generator makes in place of an edited one stands beside it.

## Warnings

The style rules (`docs/touchosc-style.md`) are checked on the document and shown as warnings in
the builder, never refusals: widgets overlapping (rule 4), a frame leaving the canvas, a touch
target under 44 points on a `perform` or `setup` page or under 20 elsewhere (rule 5), a widget on
a template page off its tab's colour (rule 2), two module cards under 8 points apart (rule 2: on
a tab they share; a card inside a card aside), the compiled layout over the 2,500-node budget
(rule 7). The budget is of the layout both controllers are served, as arranged by the document
(`layout_tree.count`), so its warning names no page or widget and the builder shows it on every
page. A label or a container is not
played, so it overlaps nothing; widgets overlap only on a tab they share, and those that follow
the routing only for an input both show for, each where it stands for that input. The TouchOSC compile is
tested the same way, plus structural checks (every widget
arrives with its addresses and frame), not by byte equality.

## Read from today's generated layout

`controller_layout.from_tree` reads the layout `touchosc_export` generates (its tree, as both
controllers are served it) into a document, every page generated and written out in full. It is
how a generated page becomes widgets the builder can change, until the generator makes the
document itself (ADR 0016's order of work, step 1):

- **Pages**, as the top bar lists them: Perform (`perform`), then each menu's. Their ids are
  their `source` (`nest:sources`, `routing:destinations`, `setup:uvc1_color`: the page's first
  instance), so a page keeps its id while the patch around it changes.
- **Perform** is one page: a tab for each of its tab row's, named by the first instance it plays
  (`side_a_src1`), its widgets on the tabs that show them, the strip on all.
- **The Source panel** is one page, a tab for each output it routes, and every control a widget of
  its own (the maintainer, 2026-12-22): a `crosspoint` for each place of the grid and each
  Re-entry, a `mark_fader` or `mark_xy` for each mark, and a `preset` for each of a camera's. A
  PTZ camera's own panel there (its controls laid out as on its Setup page, shown while its
  input is routed) is a `container` with `card` holding a widget for each control, as a Setup
  page's card does, every one of them with `inputs`, the input that plays the camera; a camera
  two inputs play has a panel for each, the second's ids ending `#2`. **A Router page**'s panel is one `xy_router`, its Salvos a `salvo` each.
- **A module's card** is a `container` with `card`, holding the module's controls and its name,
  each a widget of its own.
- **Ids** come from the page, the kind and the binding (`perform/fader/crossfader/crossfade`),
  so the same layout reads to the same ids.
- What only TouchOSC needs (scripts, tags, rings, hatches, a control's remembered values) is not
  read: it is the renderers' own.

The Performance instrument reads to 10 pages and 394 widgets, with no warning.

## Drawn by both controllers

The web controller and TouchOSC are served one layout (`served_layout.py`), and it is arranged by
the patch's section before it is served (`layout_tree.arrange`), so an edit shows on both and a
change to the section is served like any change to the patch. Each widget was read from controls
of the generated layout and keeps their behaviour; the document decides where it stands, how big
it is and whether it is there:

- a widget moved or resized is drawn so, with its name, ring and box, and a card with its
  controls; a Source panel control moved in the builder stands in that one place whatever is routed;
- the panel a Source panel's Popout opens is generated: its button (kind `popout`) moves and is
  deleted as any widget, what the panel holds isn't listed;
- the panels of the chains a Group's Bus router picks between (the Performance instrument's FX
  return tab: under the router's row, the Controls of the chain on Program, #889) are generated
  too: the tab's rows are widgets, what a panel holds isn't listed, and the panels stay where the
  generator put them, under the rows, while any of the generator's widgets is left on the tab
  (Clear, or the last of them deleted, takes the panels too; Regenerate brings them back);
- a PTZ camera's panel on a Source panel is one group in the generated layout, shown while its
  input is routed: it goes where its card goes, and a control moved off the card gets a group of
  its own, no bigger than the control and its name, shown for the same input (TouchOSC draws a
  group's controls inside its frame, and a bigger group would lie over the grid). A panel an
  edited page has none of (a page edited before the panel was read into the document, or its
  card removed whole) is left as the generator made it, and noted: Regenerate the page to
  arrange it;
- a widget of the generator's that an edited tab or page no longer has is not drawn;
- what is generated is as the generator made it, and a patch with nothing edited is not touched.

- a widget the generator doesn't make is drawn as a copy of the generator's widget of its kind
  that plays the same, of any page, where it makes one: the copy is a control of its own, with
  ids that stay the same each time the layout is made, among its page's widgets on every tab;
- a card added whole is a copy of the generator's card (the one its `of` setting names) and of
  each of its controls and headings; the card's copy is named for its Bypass's copy, as the
  generator's is, so that Bypass dims it;
- a card or a heading that is a copy of none is made: the generator's card's boxes, named after its
  Bypass where it has one, and a label with its text or the name it follows;
- a fader or a tab row turned has its own orientation, a fader's name over it as the
  crossfader's is, a tab row's steps down it;
- a fader made a zoom rocker keeps the generator's fader, which still sends, follows the host
  and its tab, and remembers as it did, as a bar that takes no touch; the rocker's two buttons,
  made beside it, move its value (`ROCKER_SCRIPT`). So the kind is new and what it plays is
  untouched;
- a fader made a wheel keeps the generator's fader the same way, as the bar that shows the
  value; the wheel, made beside it, moves that value by each move of the finger
  (`WHEEL_SCRIPT`), and two taps on it send the parameter's reset. The generator makes two
  zoom rockers itself, a PTZ camera's zoom and focus positions, the same way (a press moves
  zoom 2 % and focus 0.5 %, once however long it is held: held steps pile up on a slow lens, which
  then runs on after the finger lifts); an edited page's fader or wheel (#865) for one is still that widget (a float's id
  says `fader` whichever kind it is) and is drawn as it was left;
- a choice made a grid or a row has its rows of steps made again from the generator's: a line's
  row for each line (`<row>`, `<row>_line2`, ...), each step's name on its step; made a column
  it is one row with TouchOSC's orientation turned (read back as `columns` 1), its steps'
  names down it;
- a widget bound to another parameter, or with a setting its control is made with (`double_tap`,
  `spring`, `mode`, `hold`), has its control made again in its place, as the generator makes one
  of its kind (`layout_controls.Maker`, with `touchosc_export`'s own makers), so it sends, shows
  the host's value and follows its tab as any other. A control that plays one parameter on each
  tab does so by its tab's target, and its tab row asks the host for what it plays now;
- a widget with a label or a colour of its own has it written on the control it has; a control
  with its own colour keeps it whatever tab is picked (`COLOUR_SCRIPT`). A control the generator
  left unnamed is made again with its name;
- a widget none of whose addresses are in the patch is a grey box, "Unbound", that takes no
  touch, and binds again if the address comes back.

- a group of controls that several tabs share is one group in the generated layout, which the tab
  row points at the tab picked. Where the document has some of its tabs differ, the group is copied
  for them (`layout_tree._units`): one more group for each way it is shown, with a name and ids of
  its own that stay the same each time the layout is made, and their steps of the tab row show the
  copy, pointed at the same tab in the same colour. So every kind, a card, a heading, a Source
  panel control, stands where it does on each tab, and plays, follows and remembers as it did. Tabs that
  look alike share a group; the copies count to rule 7's node budget (a Perform side's is some 130
  nodes, the Source panel's 200);
- a control put down outside its page's group has the group reach it (TouchOSC draws nothing of a
  control outside its group), under the strip and what else lies over it.

A change to the section is served as a whole layout, never as an update of the controls that
moved: a control drawn again starts its script again, and only a whole layout has the tab rows
tell every control its tab's colour and target again.

Not drawn yet, each noted when the layout is made (`ServedLayout.notes`, and the log), the
generator's layout standing there meanwhile:

- a Source panel control written by hand onto another page than its own;
- a setting the builder doesn't offer (below), written into the section by hand;
- a control of Perform's strip that a section written by hand has stand differently on some tabs:
  it is one control for them all;
- a tab added to a Source panel by hand: its tabs are its Matrix's outputs.

So the web controller does not yet draw the document by itself, kind by kind, as ADR 0016 has
it: that comes with the kinds' own renderers, and this is what makes an edit visible on both
controllers until then.

### The exported file

The `.tosc` file File > Export TouchOSC layout for this patch writes is arranged the same way
(`layout_tree.exported`): the generated layout, arranged by the patch's section, written back as
a `.tosc` (`touchosc_wire.xml`, which `touchosc_wire.tree` reads back as the same tree). So a
tablet that loads the file shows what the served layout shows, every edit with it, and what is
not drawn yet (above) is the generator's in the file too: the app's "saved" message lists it.
Where the section changes nothing (a patch without one, nothing edited, one a newer app wrote)
the file is the generator's own, byte for byte, and so it is when the section can't be arranged,
with a note of why. An arranged file differs from the generator's in its writing, not in what
TouchOSC reads of it: each property the generator leaves at TouchOSC's default is left out, and
numbers are written as 32 bits hold them.

## The builder

The web controller's edit mode (`lumensynth/layout_builder.py`, and the page's
`lumensynth/controller_page/builder.js`). **File > Settings > Web controller > Allow editing** offers it: the page
then shows **Edit layout** where its main pointer is a mouse or a trackpad. A page on a tablet or a phone
only plays: editing is for a mouse and a keyboard. One page edits at a time, the others see each edit as it lands, and
TouchOSC is served the same layout.

The builder is for setting up, never for a show, and two things keep it out of one (MagicLumenSynth#844):

- **Allow editing doesn't outlive setup.** It isn't kept: it is off whenever the app starts. It goes
  off by itself 30 minutes after it was switched on or the last edit, whichever is later
  (`layout_builder.AllowEditing`).
- **An Output on air ends editing** (below), and it can't start while one is.

Every open page is told when either changes (`{"edit": true | false}`), within half a second: Edit
layout comes or goes without a reload, and a page in edit mode leaves it, told why. Edit layout comes back
once nothing is on air, if Allow editing is still on. The controller's feedback thread looks, never the
frame thread, and only while a page is open that the setting lets edit.

**Window > Layout editor** opens the same page in a window on the computer the app runs on, already in
edit mode, to edit with the mouse. It edits whatever Allow editing says, which is for browsers on other computers, and
with the web controller off the page is served to this computer alone. The turn, and the rule below
on an Output on air, are the same for it.

**Window > Controller** opens it in a window there too, to play alone (`&host=play`): the host refuses its edits
whatever Allow editing says (`Builder.barred`), and it is sent each edit as a tablet is.

An edit doesn't generate the layout again: what the generator made is kept while the rest of the patch
is the same, and a copy of it is arranged (`served_layout.ServedLayout`'s `generated`, `layout_tree.Read`).

The page shows a move, a resize or a removal at once, over the layout as served, and asks the host for one
edit at a time; one made meanwhile starts from what is shown, and waits. Where only places changed the page
is sent those alone (`{"moves"}`); else the innermost groups that hold what changed (`{"parts"}`), mostly one
tab, and it draws only those again. A page that only plays is sent the whole layout, as TouchOSC is. Of the builder's state it is sent only what differs. TouchOSC still gets a whole
layout after an edit.

A page left in edit mode keeps the turn, so a page refused because another has it is offered
**Take over** (`{"edit": "take"}`): it starts editing, and the page that had the turn is told and
drops back to playing. Nothing is lost by it: every edit is the patch's as it is made.

On air, here, is an Output the app can tell is watched: a Full Screen
or a Viewport Out's projector showing on a display, or an NDI or OMT Output with a receiver. An Output
over Spout or Syphon sends whether or not anything receives it (a Full Screen with no display
does too), so it doesn't count: for a show that goes out that way, Allow editing going off by itself is the
guard. The layout editor's window on this computer doesn't need the setting, so there only an Output on air stops it.

In edit mode a box stands over each widget the layout shows now, and a bar offers:

- **Arrange / Play**: in Arrange a touch selects a widget and a drag moves it, or resizes it by
  a corner, on the 8 px grid (the arrow keys nudge, Shift for 1 px), kept on the canvas; in Play
  touches play the layout, to change page or tab;
- **Turn** (a fader's or a tab row's direction) and **Kind…** (another kind that plays the
  same: Changing a control, below),
  **Copy** (another of the control or the card selected, beside it: below),
  **Edit…** (what it plays, its name, its colour and its kind's settings: below), **Delete** (a card goes with its widgets), **Library** (a control of any
  parameter of the patch, or a copy of any control or card the generator makes: below), **Regenerate…**
  (this tab, what every tab shows, or the whole page, back to what the generator makes: an
  overwrite), **Pages…** (pages and tabs of your own, any page's title, menu, place and colour,
  and clearing, hiding and starting from blank: above);
- **All tabs / This tab**: whether an edit is one to every tab that shares the control, or to the
  tab shown alone (`"only"`: the tab's id, on any edit to a widget); on This tab an edit to
  Perform's strip is refused, and says why;
- **Undo / Redo**: the patch's own (Edit > Undo in the app's page too): each edit is one step,
  named for what it did ("Move Saturation"). The builder takes back steps of the Layout document
  only: with a step of the node graph on top its Undo is off, and the app's takes that one.
  Which step is on top is looked at as it is taken, so an edit made in the app as Undo is pressed
  on the page is never the step taken back;
- the warnings of the page shown (the style rules, above), a warned widget's box in amber.

The page asks, the host does (`layout_builder.edit`): an edit is `{"do": "move" | "remove" |
"add" | "copy" | "turn" | "kind" | "bind" | "label" | "colour" | "set" | "tabs" | "regenerate", "page", ...}` (or one of a page's or a tab's, above) over the controller's socket, done to the document drawn in
full, and kept by the running patch as the live edit `{"op": "controller_layout", "section"}`
(edits.py: the section set whole, nothing compiled). An edit to a widget is one to every tab that
shows it, so moving a control the four sides share makes those four tabs edited and leaves the
rest generated; one to a widget in a card is one to every tab the card shows on, a card being
kept whole. Where a widget's tabs were edited apart (it is two in the document, the second with
"~" after its id) an edit to all tabs is done to every part of it, and one to This tab to that
tab's part. An edit is worked out on the page's own thread, never the
frame's, and set only if the section is still the one it was worked out from: with the app's Undo
or Redo of a layout step in between it is worked out again, from the layout as that left it. The section is saved with the patch (File > Save), and a
patch with nothing edited has none, again once everything edited is regenerated. (A section that holds
something else of the user's, a page's title say, is kept.) A section a newer app wrote is shown
and never edited: the builder refuses, and says why.

The page that edits is told the builder's state after each of its edits, and when the layout
changes under it (an edit in the app, a module added).

Not built yet:

- binding a control that plays what its page's routing says (a Source panel control, a crosspoint, a
  Salvo, a Preset), or one control to a parameter of a different type;
- a copy of what follows its page's tabs or routing (a Perform side's cards, a Source panel control) on
  another page than its own;
- what a Source panel's Popout opens: its controls aren't listed, moved or taken away one by one;
- the panels of the chains a Group's Bus router picks between (#889): the same, and no widget
  can be made to show for one chain alone;
- what Timing opens (#903): its button moves, its panel stays as generated;
- typing a text on the controller (a text is shown);
- one tab alone of what Perform shows on every tab (its strip).

## Adding a control

The **Library** (scoobiekw/MagicLumenSynth#845) is a panel that stays open beside the page, which is scaled
to the room left (on a screen held upright, under it). It is browsed by where a control sits in the
patch, one level at a time, with a trail across the top to go back up:

- **What follows the tabs** of the page shown, one parameter of each tab's own module, where the page has any;
- **the Groups**, each opening to its modules, and a module to its controls: every parameter, whether the
  generator placed it or not and whatever `on_controller` says of it, and the pairs of numbers a pad plays;
- **the modules in no Group**;
- **what is not in the patch**: a text (a heading, its words set in Edit…) and a box (an empty card),
  `{"do": "add", "blank": "text" | "box"}`, and what the generator makes, page by page, to copy.

A **type** picked (Faders, Buttons, Choices, Colours, XY pads) stays on from level to level: a level lists
only what has a control of it, with how many. A **search** is of the level shown and all below it, or, with
one tap, of the whole patch, and says where each result sits. **Not on a page yet** leaves what no page
plays, and what the generator would have put on this page (the unplaced tray, above); it goes with both.
Each control is drawn as the kind it would be added as, in the colour it would have. One that is on a page
has a ✓: tapping it shows that page and tab, and selects the control there. All of it is worked out in the
page, from what the builder's state says the patch has: nothing is asked of the host until something is added.

A row is **dragged onto the page**, its control's middle where it is dropped (by touch it is lifted with a
drag sideways, as a drag up or down scrolls the list), or tapped, which puts it in the middle of the page. A
Group or a module is dragged the same way, whole, or tapped open, its first row then all of it. Each is one
Undo step ("Add Hue shift"), and the panel stays where it was. **Edit…**'s "Plays" picks from the same
panel, with only what the control can play in it.

- A parameter (`{"do": "add", "bind": ...}`, bound as `"bind"` binds) becomes a control of the
  kind that plays its type, a size to touch: a float a `fader`, a choice or a Router's inputs a
  `choice`, a toggle or a Trigger a `button`, a colour a `colour_pad`, a text a `text`, and a
  pair an `xy` or a camera's `joystick`. Kind… and Edit… then change it like any other.
- A choice of three or fewer is added as a row of buttons; of four or more, as a dropdown
  (`"popout": true`). Kind… changes either into the other (a dropdown needs three choices or more).
- It shows on every tab of the page, or, one that follows the tabs, on those it has a parameter
  for; with **This tab** picked, on the tab shown alone, which plays its own parameter.
- A copy (`"from"`: the generator's widget) of what follows its page's tabs or its output's
  routing, a Perform side's control or card or a Source panel control (a crosspoint too), is added to that
  page alone, on the tabs its original shows on; a Salvo's button goes on any page. Its `"of"` setting names the original. A Source panel control's copy
  stands in the one place it was put, whatever its output routes. On any other page the row
  is greyed and says so.

## Changing a control: its size, direction and kind

What the user asked of the builder on 2026-12-22: "Controls should be resizable, reorientable
(change fader direction) and swappable (for example a radial encoder for a fader. Rather than a
limited rotary, I like the edge-on feel, like using a scroll wheel)." And later that day:
"rotation of button groups too, a 10x1 should be viewable as a 1x10. Perhaps also allow a 'Fit
inside 5x2 matrix'".

- **Size**: built. The selected widget's corner resizes it on the grid.
- **Direction**: built (`{"do": "turn"}`, the bar's **Turn**). A fader's or a wheel's
  `orientation` becomes the other of `vertical` and `horizontal` (the setting says only what
  isn't the kind's usual: a fader's `horizontal`, a tab row's `vertical`), and its frame's
  width and height change places
  about its centre, on the grid and kept on the canvas. The same for a `tab_row`. One Undo step
  ("Turn Hue shift"). Both controllers are served it: the fader's own orientation, its name over
  it as the crossfader's is; a tab row's steps, each with its text and colour, down the row.
  - *A row of buttons turns too* (a `choice`, whatever its steps are: names, numbers or a
    Router's inputs). A row becomes a column, its `columns` 1 (10 × 1 as 1 × 10), and a column
    a row again; a grid's lines become its columns (5 × 2 as 2 × 5). The frame changes as a
    fader's does. A column is the row's own control with its steps down it and each step's
    name on its step, so it plays, follows the host and its tab as the row did; a Router's
    inputs' names are spread down it again by the choice script when the inputs' count comes.
  - Not built: turning a run of buttons that are widgets of their own. In what the generator
    makes, each `preset`, `salvo` and `crosspoint` is one button, so a row of them is several
    widgets (the `xy_router` is one, with no direction); turning the run takes a container
    that turns what it holds.
- **Kind**: built (`{"do": "kind", "kind", "columns"}`, the bar's **Kind…**, which lists what the
  selected control can become). A control's `kind` changed for another that plays the same
  thing, its `bind`, label, colour and frame kept, and of its settings those the new kind has,
  the rest as that kind is made (`controller_layout.MADE`): a float as a `fader`, a `wheel` or
  a `zoom_rocker`; a choice as a row, a column (`columns` 1), or with `columns` a grid that
  many across, its frame changed so its steps stay the size they were. A toggle or a Trigger
  has one kind, a `button`. Refused, saying why: a kind that plays something else (that is a
  rebind, not a swap), a fader that springs back, a grid of steps that aren't names (a
  Router's inputs are a row or a column).
  One Undo step ("Make Hue shift a zoom rocker", "Make Blend a row"). Both controllers are
  served it (Drawn by both controllers, above).
  - *Fit in a grid*: for a choice **Kind…** lists the shapes it fits, columns × lines: "Row,
    10 × 1", "Fit in 5 × 2", "Fit in 4 × 3", "Fit in 3 × 4", "Fit in 2 × 5", "Column, 1 × 10" (but the one it
    is). The grids offered are, for each number of lines, the fewest columns that hold its
    steps. Its cells fill line by line and those left over stay empty: 17 steps 2 across are 9
    lines, the last with one step and an empty cell. The edit takes any `columns` that
    makes more than one line.
- **The wheel**: built (the kind `wheel`; **Kind…** offers it for any float that doesn't
  spring back). An endless control seen edge-on, turned by dragging along it as a scroll wheel
  is: it has no end stops and no position of its own, each move of the finger nudges the value
  by the distance moved (`sensitivity`: how much of the value's range a drag from one end of
  the wheel to the other covers, 0.5 as made), a second stroke goes on from where the value is,
  and it stops at the parameter's ends. Not a rotary with a limited sweep. The value shows in a
  bar along its side, as a fader's does. On the controller page its lines move as it turns, and
  stand still once the value is at an end.
  - *In TouchOSC it is a fader with a script, not TouchOSC's encoder.* The encoder is a round
    knob turned about its centre: the limited-rotary feel the user asked not to have, and a
    control this app has never made (no captured defaults to build one from). A fader is
    dragged in a straight line along its length, which is the scroll wheel's motion under a
    finger: the script takes each move as a step and puts the handle back at the middle when
    the finger lifts, so every stroke starts with the whole length ahead of it. TouchOSC draws
    a fader's grid lines where they are, so there its lines stand still and the handle follows
    the finger; only the page draws them turning.
  - *Double tap resets it* (`double_tap`: `reset`, as a fader's), sending the parameter's
    reset. A wheel shows no place to drag back to, so a reset is the one quick way to the saved
    value; and a tap on a wheel moves nothing (the first value of a touch is only where the
    finger landed), so unlike a fader's there is no jump to put back first and no way to reset
    by accident while playing it.

## What a control plays, its name, colour and settings

**Edit…** opens a list for the control selected, which stays open over its edits. Each choice in
it is one edit, one Undo step named for what it did ("Bind Saturation to Contrast"):

- **Plays: …** opens the parameters to pick from, by module (tap one to open it) or found by
  name. Only those the control's kind can play are listed, so a finger can't pick a wrong one;
  asked by anything else, the host refuses and says why ("Bypass is a switch: a fader plays a
  number"). The list is `layout_controls.catalogue`: every parameter and Trigger of every module
  of the patch, those off the layout by `on_controller` too, and the pairs a pad plays. First in
  it are the modules that **follow the tabs** (`layout_builder.follows`): on Perform, "Colour" is
  each side's own, so a control bound to its Contrast plays the picked side's. An XY pad's axes
  are bound one at a time, or to a pad's pair together; a joystick to a camera's pan and tilt.
  A widget bound anew loses its old label, and keeps its place, its colour and the settings that
  still mean something (a choice's steps are the new parameter's).
- **Name**: the control's label, 60 characters at most; empty, its parameter's name again. A
  heading's is its text.
- **Colour**: a role of the palette, the tab's ("Its tab's"), or any colour.
- **The kind's settings** (`layout_builder.SETTINGS`): a fader's double tap and whether it springs
  back; a wheel's sensitivity and double tap; a zoom rocker's step and repeat; a pad's double tap;
  whether a button switches or is on while pressed, and whether it must be held first.

## Adding a Group or a module whole

The builder's palette offers every parameter singly, and a Group or a module whole: a
container with a widget for each of its controls, which are then edited singly like any other.
What comes with it is what the `on_controller` flag leaves on, the same that the generator lays
out:

- **A Group** brings its Controls but those marked `"on_controller": false` on the Control
  (`groups.on_controller`: the flag that was `"touchosc": false`, still read under that name).
- **A module** brings its parameters but those its instance marks off, per parameter:
  `"on_controller": {"zoom": false}` on the instance (`controller_flag.py`). The generator leaves
  such a parameter off its pages, the strip and a Source panel's marks; it is not counted as left
  out, and it still answers over OSC and MIDI.

Built: **a module's card whole** (the Library's "Copy from Setup" places, "uvc1 geo · the whole card"; `{"do": "add", "from": the
card's id}`). Every card the generator makes is offered, and added as big as it is, kept on the
canvas: a container called what the card was (its `label`), its `"of"` setting naming the
generator's card it is a copy of, with a widget of its own for each control and heading, at the
places they had in it. One Undo step ("Add Uvc1 geo"). Its controls are then moved, resized,
turned, swapped and removed singly, and **resizing the card scales its widgets with it** (any
card: moving it takes them as they are). Their text keeps its size, so a card made much smaller
crowds its names. A card with a control that plays a different parameter on each tab (a Perform
side's) is added to its own page alone.

Built too: **any Group or module whole** (`{"do": "add", "whole": its id}`, the Library's "Deck, whole: a
card of 5 controls"), whether the generator made it a card or not, on any page, on every tab or on
This tab alone. It is one card (a `container`, called what the Group or the module is), headed with
its short label, which follows a rename; a module's Bypass is in its head and dims the card, as on
the generator's. Its controls are of the kinds one added singly has, two numbers a pad plays (a
position's X and Y, a camera's pan and tilt) one pad; a Group's are its Controls, under their own
names, in one card whatever modules they are of. They stand in lines, choices, then what is tall,
then buttons (`layout_cards.pack`), as big as one added singly, or, where the page hasn't the room,
all of them smaller until it has: none is left out, and the style rules warn of what is too small to
touch. What the module hides from the app's page (`hidden`) doesn't come. It is laid out once, as it
is added: a Control added to the Group later doesn't join it.

**Copy** (`{"do": "copy", "id"}`) makes another of any widget of the page but its tab row, 16 points
right and down of it, on the tabs it shows on (or This tab alone): of a card, with all it holds, as
they are now.

A flagged control can still be dragged on singly (built): the flag says what comes with the whole, and
what the generator places, not what a widget may bind. Both flags are set in the app's page: right-click
a parameter, or a Group's Control in the Group's panel > **Allow on controller** (ticked while it is),
a step of Undo ("Leave Rings zoom off the controller"); the edit is `{"op": "on_controller"}`
(edits.py). It changes the generated pages at once, and what is added whole after it; an edited
page's widgets stay.

## Worked example: an edited Source panel

The Source panel as the generator would build it for a Matrix `matrix1` feeding the sides' pickers,
then edited: the user moved the Salvo row under the faders, added a Viewer tile for Side A and a
label. Its two tabs are the Matrix's outputs 1 and 2 (Nest One, Nest Two), so the destination
panel and its Salvo row serve both. A generated Perform page and an empty tray are shown with it.

```json
"controller_layout": {
  "version": 1,
  "canvas": [1024, 768],
  "grid": 8,
  "pages": [
    {
      "id": "perform",
      "title": "Perform",
      "menu": "perform",
      "colour": {"role": "layer", "index": 2},
      "ownership": "generated",
      "source": "perform"
    },
    {
      "id": "nest",
      "title": "Source panel",
      "menu": "inputs",
      "colour": {"role": "slot", "index": 3},
      "ownership": "edited",
      "source": "nest:matrix1",
      "tabs": [
        {"id": "nest1", "label": "Nest One", "matrix": "matrix1", "output": "output1",
         "colour": {"role": "slot", "index": 3}},
        {"id": "nest2", "label": "Nest Two", "matrix": "matrix1", "output": "output2",
         "colour": {"role": "slot", "index": 4}}
      ],
      "widgets": [
        {
          "id": "nest/tabs",
          "kind": "tab_row",
          "frame": [8, 64, 1008, 48],
          "settings": {"tabs": ["nest1", "nest2"]}
        },
        {
          "id": "nest/panel",
          "kind": "destination_panel",
          "frame": [8, 120, 1008, 472],
          "bind": {"matrix": "{matrix}", "output": "{output}"},
          "colour": {"role": "tab"},
          "settings": {"grid": [5, 5], "re_entries": true, "marks": {"faders": 7, "pads": true}}
        },
        {
          "id": "nest/salvos",
          "kind": "salvo",
          "frame": [8, 688, 600, 48],
          "colour": {"role": "tab"},
          "settings": {"matrix": "{matrix}", "salvo": "*", "columns": 5}
        },
        {
          "id": "w-v7c2",
          "kind": "viewer_tile",
          "frame": [624, 600, 184, 136],
          "settings": {"viewer": "side_a"}
        },
        {
          "id": "w-l0p3",
          "kind": "label",
          "frame": [816, 696, 200, 40],
          "settings": {"text": "Side A", "size": 18}
        }
      ]
    }
  ],
  "unplaced": []
}
```

Read it as the renderers will:

- The top bar shows Perform (the generated page, rebuilt from the patch as today) and an Inputs ▾
  menu with one tile, Source panel, in slot colour 3.
- On the Source panel the tab row picks Nest One or Nest Two. With Nest One picked, the panel plays
  `matrix1`'s output 1: its Filter's Sources in the 5x5 grid, the routed one lit, the Sources
  after 25 in a row, and under them up to 7 faders and the XY pads of the routed input's
  Performance marks. Everything in `tab` colour takes slot colour 3; with Nest Two picked, slot
  colour 4 and output 2.
- `nest/salvos` with `"salvo": "*"` is a row of every Salvo of the tab's Matrix, as today's Salvo
  row; a Safe one goes at its far right and holds.
- `nest/...` ids come from the generator, so they are the ids the page had while generated, and
  TouchOSC keeps their values across the edit; `w-v7c2` and `w-l0p3` were made in the builder.
- The Viewer tile is web-only: TouchOSC gets a labelled placeholder in its frame.
- If `matrix1` were removed, the panel and Salvo row would stay, greyed and unbound, showing
  `matrix1` in the builder, and come back to life if a Matrix of that id returned. "Regenerate
  this page" would rebuild it from `nest:matrix1` and drop the Viewer tile and label.
