# 0016. The controller layout is a document in the patch, drawn by the web controller

Status: accepted (2026-12-21), not yet built: work starts after the 2026-12-30 show. Context:
the GUI builder (scoobiekw/MagicLumenSynth#688, Web controller P6 of epic #681), the TouchOSC
export (`lumensynth/touchosc_export.py`, `for_patch`; `docs/touchosc-style.md`), the served
layout (`lumensynth/served_layout.py`, #721) and the web controller (`lumensynth/web_controller.py`,
#684, with its Viewer pop-out and thumbnails, #767 and #768). Decided by the maintainer in a
grilling session on 2026-12-21. The format is written out in `docs/controller-layout-document.md`.

## Context

The iPad layout is computed whole, every time, by `touchosc_export.for_patch`: the top bar, the
Perform page's tab row, the Nest page, Salvos, crosspoint buttons and double-tap reset all come
from the patch and the style rules, and their behaviour rides in each control's tag for a Lua
script to read. The served layout hands the same TouchOSC tree to TouchOSC and to the web
controller, which draws it. Nobody can move a fader: an edit made in TouchOSC's editor is lost at
the next export, and the web controller has no layout of its own to edit.

#688 asks for a builder: a human places, sizes and binds controls, and both controllers show the
result. That needs a layout that is data the user owns, not a function's output, while keeping
what the generator does well (a usable instrument from any patch, rebuilt as the patch changes).

## Decision

- **One layout document, in the patch.** The patch carries a versioned JSON section,
  `"controller_layout"` (`{"version": 1, "canvas": [1024, 768], "pages": [...]}`), beside its
  window layout (ADR 0008): a show's controller belongs with the show. Version 1 holds one layout
  per patch; the format leaves room for a list of named layouts later. Layout edits go on the
  patch's own undo history (`graph_history.py`), as one undo step each.
- **Ownership is per page.** A page is **generated** (rebuilt from the patch as today's export
  does) or **edited** (kept as the user left it). Editing a generated page makes it edited;
  "regenerate this page" makes it generated again. A page's menu, order and colour can change
  without making it edited. *Amended 2026-12-22:* on a page with tabs each tab is generated or
  edited apart (and what shows on every tab apart from them), since Perform reads as one page of
  eleven tabs and one moved fader would otherwise freeze them all. Regenerating a tab or a page
  overwrites the edit there; it is not merged (`docs/controller-layout-document.md`).
- **The web controller is the primary renderer.** TouchOSC is compiled from the same document as
  a secondary output and gets what it can express. A widget kind may be web-only (the Viewer
  tile, thumbnails): TouchOSC gets a labelled placeholder or nothing. The compile is one-way:
  a `.tosc` edited in TouchOSC's editor is never imported.
- **The builder is an edit mode of the web controller**, on the iPad by touch and in a desktop
  browser alike. Editing is off by default and allowed from File > Settings > Web controller
  ("Allow editing"); it is refused while any Output is on air; one tablet edits at a time, and the
  others see its edits live. *Amended 2026-12-22, as built:* "on air" is an Output the app can
  tell is watched, a Full Screen or projector showing on a display or an NDI or OMT Output with a
  receiver. An Output over Spout or Syphon always sends, received or not (the Performance
  instrument's Projector does with no display), so counting it would refuse editing on any patch with an
  Output; the setting is its guard. *Amended again 2026-12-22 (MagicLumenSynth#844):* the builder is a
  setup-time tool, so the guards are stronger, and what counts as on air is the same. "Allow editing"
  is no longer kept: it is off whenever the app starts, and goes off by itself after 30 minutes with no
  edit. An Output going on air ends editing at once on every open page, rather than at the next edit; it
  is offered again once nothing is on air. A show lock, and counting any sending Output as on air, were
  considered and not built.
- **Behaviour comes only from a fixed set of widget kinds**, each with settings: fader, XY pad,
  joystick, zoom rocker, choice row or grid, button, preset, crosspoint, Salvo, tab row, label,
  destination panel, Viewer tile, thumbnail button, Group picker (#755), and those added later.
  The document never holds code; the renderers own the behaviour (the Lua scripts become the
  TouchOSC compiler's, chosen by kind).
- **A destination panel** is bound to one Matrix router destination, as the Nest pickers of the
  Performance instrument are: a single-destination router with the Matrix's Filter, its Sources as
  a 5x5 grid, the live route lit, Take and the Feedback hold as the Matrix requires. The generator
  builds the Nest page from destination panels.
- **Shared pages are page templates.** Widgets bind to "this tab's Group" (or this tab's Matrix
  output) and a parameter; the page's tabs list the Groups. Side A and Side B are one page, so
  one edit changes both.
- **One fixed canvas per document**, 1024 x 768 by default, scaled to fit the screen; no reflow.
  Widgets snap to an 8 px grid.
- **The style rules become warnings, never refusals**: overlap, leaving the canvas, a touch
  target under 44 px on Perform and Setup, a widget out of its tab's colour, the node budget. They
  are checked on the document, so the same checks serve the builder and the TouchOSC compile.
- **Every widget has a stable id** that survives moves and edits: TouchOSC and the web page keep
  values by id, and a regenerated page gives the same control the same id.
- **A widget whose parameter or Group is gone stays where it is, unbound**: greyed, its old
  address shown in the builder, inert on stage, and bound again if the address comes back. New
  parameters go to an **unplaced tray**, never onto an edited page by themselves.
- **The top bar is fixed chrome** (Perform, Inputs ▾, Routing ▾, Setup ▾, `touchosc-style.md`
  rule 1), built from the page list: which menu a page is in, its order and its colour are the
  page's to set, the bar itself is not a widget.
- **Colours are palette roles** (a tab's colour, Perform's order, Setup's tiles), so File >
  Settings > TouchOSC palettes still recolour every layout. An exact colour is only an explicit
  override on one widget.
- **Checks**: the TouchOSC compile is tested by the style tests run on the document and by
  structural tests (every widget arrives with its addresses and frame), not by byte equality with
  today's export.

### Order of work (after the show)

1. The generator builds the document, and today's TouchOSC tree is rendered from it.
2. The web controller draws the document.
3. The Viewer tile and destination panel kinds.
4. The builder: select, move, resize, bind, the tray, undo.
5. Regenerate a page, and the rules for what a patch change does to each page.

Each ships on its own. The show build is untouched until step 1 lands.

## Considered options

- *Keep the TouchOSC tree as the document*, edited in place: it carries behaviour as tags and Lua,
  can't say web-only kinds, and makes TouchOSC's limits the web controller's.
- *Import edits from TouchOSC's editor*: a round trip through Lua tags and frames TouchOSC renames
  and regroups; one-way is far simpler, and the builder replaces the editor.
- *The whole layout generated or the whole layout edited*: one moved fader would freeze every
  other page against patch changes. Per page keeps the rest live.
- *Layouts in settings*, like key bindings (ADR 0010): a controller layout names the patch's
  instances and Groups, as the window layout names its panes (ADR 0008), so it can't fit another
  patch.
- *Reflowing layouts* for phone and tablet sizes: twice the design work for one iPad in use; a
  fixed canvas scaled to fit is what TouchOSC does too.
- *Scripts in the document* for behaviour the kinds lack: a patch file that runs code, and two
  script languages to keep alike. New behaviour is a new kind.

## Consequences

- Until step 1 nothing changes: `for_patch` and the served layout stay as they are for the show.
- After step 1 the TouchOSC export is a compiler from the document, and its tests move from the
  tree it builds to the document plus the compiled tree's structure.
- A patch without `"controller_layout"` opens with every page generated, as today; an older app
  ignores the section, as it ignores any field it doesn't know.
- An edited page can drift from the patch (a renamed Group, a removed instance): unbound widgets
  and the tray make that visible rather than silently rearranging the page.
- TouchOSC users see placeholders for web-only kinds; that is the price of the web controller
  leading.
- GLOSSARY.md names the new terms: **Layout document**, **Widget kind**, **Page template**,
  **Destination panel**, **Unbound widget**, **Unplaced tray**, **Generated page** and **Edited page**.
