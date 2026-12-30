# TouchOSC layout style

The rules an exported layout (`lumensynth/touchosc_export.py`, `for_patch`) follows, read from
the maintainer's hand-made rig, `magictronic2026_thankful.tosc` (800 x 600, one iPad, landscape;
see `docs/performance-instrument.md` 4.10). The export draws at 1024 x 768, the rig's 4:3 scaled
by 1.28. A departure from the rig is a regression unless it is clearly better; the tests in
`tests/test_lumensynth_touchosc.py` (marked "style") check each rule below.

## The rig, measured

| What | Rig (800 x 600) | Export (1024 x 768) |
|---|---|---|
| Master pager (the outer tabs) | tab bar 30 high **along the bottom**; pages 800 x 570 above it | a **top bar** 56 high (#727, the maintainer's choice over the rig's): Perform, Inputs ▾, Routing ▾, Setup ▾; nothing under y 748 |
| Resolume page's inner pager (Comp) | 296 high from the top, its tab bar 30 high **under its pages** | Perform's pages 344 high under the bar, its tab row (44) under them |
| Levels | a fader per inner tab, 40 x 200, right under the tab bar, in the tab's colour | a fader under each tab, in its colour |
| Master | the composition's level, magenta, at the right | the level named Master, as the others, under its Group's tab |
| Crossfader, Tap, ÷2, ×2 | along the bottom of the Resolume page | along the bottom, the lowest control, 20 clear under it: Timing, the crossfader, Tap; ÷2 and ×2 in the Timing popout (#903) |
| Faders | 18-40 wide; 43-80 pitch | 30-52 wide; 48-100 pitch on a page (as wide as it has room for), 55-73 on the Source panel |
| XY pads | square, 113-240 (Cam pages: 240, bottom right) | as tall as the faders they stand with, square where they fit |
| Smallest touch target | 17 x 20 (a page's toggles) | 20 px either way; on Perform and Setup a button or a row's step 44 (a standard iPad's 44 pt) |

## Rules

1. **A top bar picks the page; the bottom edge stays clear** (#727). The maintainer chose this over
   the rig's master pager along the bottom (research of 2026-12-20, "Choice C"): there its tabs sat
   10 px under the crossfader, in the iPad's bottom gesture area (#686). The bar, as iPadOS puts its
   own tab bar, holds four labelled items 44 high: **Perform** at the left, one tap; **Inputs ▾**
   (the Source panel's slot tabs, and the Colours page), **Routing ▾** (each Router outside the Groups, a page of its own) and **Setup ▾**
   at the far right (Setup's tabs), each a menu of colour tiles (at least 44 either way) that
   closes when a page is picked or the screen under the bar is pressed. Any press in the bar also closes
   whatever is open over a page (a dropdown, a popout, Timing, a menu) and does its own work, all in one
   tap; so nothing that opens covers the bar, empty or not (TouchOSC gives a touch to the group on top).
   What opens over a page has a light border all round, and a dropdown dims the page behind it. While a menu's page shows,
   its own tab shows in the bar too, and stays there after, so going back is one tap (the
   maintainer's default; were the slot pages used every few bars, Inputs would be tiles in the bar).
   An item with nothing to pick is left out. The master pager and Setup's tab row are hidden tab
   rows the bar's buttons and tiles switch by script (MENU_SCRIPT, BAR_SCRIPT). The crossfader's
   row is the lowest control, with 20 px clear under it for the Home indicator. Perform's tab row
   sits under its pages, the levels under it, spanning the width between the margins (8 px), its
   steps equal.
2. **A colour per tab.** A tab, the level under it and every control on its page share one colour
   (the rig colours a layer's tab, fader and panel alike, its Bypass too). An unpicked tab shows its
   colour at 50% (`TAB_OFF`, about the rig's `tabColorOff`), the picked one at full. A
   page several tabs share (A1, A2, B1, B2) takes the colour of the tab picked: the tab row tells
   its controls (notify `"target" {t, n, r, g, b}`).
   - Perform's tabs take the rig's Resolume tab colours in order: red, green, teal, orange, blue,
     yellow, dark green, cyan, dark blue (1, 2, FX A, Kaleido A, 5, 6, FX B, Kaleido B, Logo), then
     purple and on; the Master's Group's tab(s) take the rig's Composition magenta.
   - The menus' slot tiles and Setup's tiles take the rig's outer pager's in order: light
     blue, light green, gold (Blow, Squish, PTZ: its cameras), red, green, purple (Nest One, Nest
     Two, SpoutJam), then on; Perform the Master's tab's colour (rule 11), else the rig's Resolume teal; Setup grey.
   - A tab that continues another's page ("Logo 2" after "Logo") keeps its colour.
   - File > Settings > TouchOSC replaces any of these (`lumensynth/touchosc_palette.py`, kept in the
     settings folder's `touchosc.json`): the rules hold for any palette, the rig's is the default.
   - Labels stay white, on a picked tab too, whatever its colour (the maintainer's choice, over the
     dark ink #736 gave light colours). The strip's own controls (crossfader, its rows) keep their
     orange.
   - What lights over a tab's colour (the input an output shows, a waiting Take's blink, a hold's
     ring) is white, so it stands apart from every colour a palette has.
   - **Module cards** (#727): on Perform and Setup pages each instance's controls, its name and its
     Bypass stand on a card, its tab's colour at 13% with a 50% outline, cards 8 px or more apart
     (a common region, NN/g), so modules of one colour don't run together.
   - **A bypassed module is not shown by colour alone** (#727, Apple's "don't rely on colour"):
     while its Bypass is on (the host's feedback), the button's fill goes and it reads "Bypassed" in
     a white outline, its card dims (5% fill, 25% outline), a shade dims its controls and a hatch
     of faint white slashes crosses them (#736: it reads from across a dark room; labels, so both
     renderers draw it) (BYPASS_SCRIPT). **No slash crosses a name**: the hatch keeps off the name
     row and stops either side of each label, and the labels stand over the shade, as bright as
     before, so a lit Bypass no longer looks like a picked
     Program or tab. A grid's Bypass (Geometry's Mirror, its Off) looks and acts the same, but as
     it stands in its instance's card, its shade and hatch cover its grid alone.
3. **An X and its Y are one XY pad**, on the addresses the two faders had (feedback drives both
   axes): floats of one instance whose ids differ only in a last `x` and `y` (`position_x` and
   `position_y`, `dx` and `dy`, `iMouse.x` and `iMouse.y`, `offset_x` and `offset_y`), and a PTZ
   head's `pan` (X) and `tilt` (Y), whichever comes first. On every page: the Perform pages, Setup's, and the Source panel,
   where the pads stand just after the routed input's own last fader (a PTZ camera's controls there
   are its Setup page's, laid out as there with no name over them, its preset buttons beside them), moving as the routed input changes, so an input with fewer faders gives its pads their
   room; as tall as the faders, square where they fit (the faders close up to 43 for the input that
   needs it, and only its pads narrow), one per pair the routed input plays (of the rig's 14
   places, a pad takes one). Its name under it: "X / Y".
   A Perform or Setup page's fader has its name inside its foot, white, sized to its column, as the
   strip's levels show theirs, so the fader runs its column's full height (the maintainer's choice
   over the rig's name under it); the Source panel's faders keep theirs under them for now. A page
   fader is half its column wide, up to 40, with as much room between, and a button a 44 px square,
   as the rig's effect pages (20 wide on 40; the maintainer: narrower, more space between).
   Pads are as big as their page allows (the maintainer: "Big XY pads, long faders preferred"): a
   cluster's pad first runs the cluster's full height, its rows (Mirror) beside it over the faders.
4. **Nothing overlaps**, and nothing leaves its page or the screen.
5. **Touch targets** are at least 20 px either way (a row's steps each, a Preview row included). On Perform and Setup a button (a Bypass, a Take) and a row's each step (a
   grid's lines too) are at least 44 px either way, Apple's 44 pt on a standard iPad (1024 x 768
   pt, the export's size), as the maintainer asked, a tab row's steps too (the room the looks'
   bars held under the levels paid for it); a Preview under its Program is 2/3 its height (the
   maintainer's, over the rig's half, #727), and a row longer than the screen is wide (more than
   20 steps) narrows its steps to fit, down to the 20 px.
   A Bus's row (#727): its Program row is unnamed, as its Preview is: full height over the
   Preview's 2/3, which tells them apart; its sources take the room, up to 10 sharing the line
   with Take. No Router's Quantize is on the controllers: the global one, in Timing, is the only one (#903).
6. **Edges line up.** Faders that start together end together; the levels share one top and one
   bottom, down to the crossfader's row, the master level too, as wide and as tall as the others
   (the maintainer's choice over the rig's taller Composition fader); a tab row's steps abut.
7. **Count.** The instrument stays under 2,500 nodes, a budget measured on the maintainer's iPad
   rather than the rig's 884 (2026-12-17): the instrument's layout (895 nodes) with 1 to 6 hidden copies of its
   Perform pages, up to 2,683 nodes, 1,218 scripts and 4,160 OSC messages (4,105 receiving feedback),
   opened, switched tabs, followed a fader both ways and blinked its Takes with no lag at every
   size (`tools/touchosc_budget_variants.py` makes them). A layout heading past 2,500 is measured
   again, larger, before the budget moves.
8. **Chains run left to right.** A page's groups stand in signal order, each instance after those
   feeding it (a source's Colour, then its Geometry; Edges, Delay RGB, Feedback, Twirl, RGB shift),
   the maintainer's choice over the rig's geometry-first look (#590).
9. **A page is filled, as the rig's are.** Its columns spread across its width, up to 100 apart
   (the rig's camera pages' 80, scaled), its faders widening with them; a Setup page takes as few
   bands as hold its groups, so its faders run its height; a line of rows shares its spare width
   among its rows' steps, up to 80 each (#590). A row of choices that would stand alone on a line
   of its own (a blend mode) is a grid instead, two steps a line, at the page's right under the
   lines above it, and the groups take the height it would have had (the maintainer's choice);
   one grid a page, 150 px wide, and only where each of its lines stays 44 px tall or more.
   A choice of three or fewer is plain buttons; a choice of four or more is a dropdown (the
   maintainer): one button in its module's card, saying what it is on, that opens its choices over
   the page and closes on a pick. So it is on every page and tab, a chain's panel, the Source
   panel's popout and a camera's panel there, unless the page can't lay it out without leaving out
   a control or taking another page. On a page several Groups share, the button follows the tab. A
   Compositor layer's level and blend then stand on the card of the module that feeds it. These
   stay buttons: a Router's inputs and source rows, Quantize, a Matrix's crosspoints, a
   chain-picking Router's Program and Preview and the blend column beside its panel (rule 13),
   Perform's strip, and the Timing popout. The grid above, and the rows below, are what a page has
   where a choice stays buttons.
   A
   group's own row of choices (Geometry's Mirror) is a grid as well, at the group's right end beside
   its last column, its name in the foot of the group's name row, so the group's pad and faders run
   its full height and Mirror sits between the Flips and the blend grid (the maintainer's choice).
   A choice that starts with Off (Mirror's) offers no Off step: Off is a Bypass in the group's name
   row, beside the grid's name over its second column, and the rest are the grid (Mirror's six
   folds, three lines of two), its lines as tall together as the group's faders (the maintainer's
   ask). The Bypass is lit while the choice is Off; pressed, it sends Off, and released, the
   choice last heard or picked for that tab (OFF_SCRIPT).
   Where such a choice is a dropdown (Mirror's on the chain pages), its label is the Bypass (the
   maintainer: "Make the label a mirror bypass, outside of picker"): a button that reads "Mirror",
   44 px high, as wide as the dropdown and over it, no part of its panel. While bypassed it
   has a white outline and still reads "Mirror", and the dropdown's button is dimmed and hatched, as a card is. The dropdown lists the
   folds alone, so picking one while bypassed turns the mirror on with it, and its button goes on
   showing the fold that would come back. Only the generator makes this pair: a dropdown added
   from the Library has its Off step, having no Bypass beside it.
   An effect's Bypass sits right after its name, a 44 px button, its name's label as wide as its
   text, a gap under that row (the
   maintainer's choice over the rig's Bypass under the panel), so no row is kept under the group
   and its faders and pads take that height; a group too narrow for both has the Bypass as its
   name bar, the name over it; every name row on such a page is as tall.
   A choice of two or three steps over nothing but faders stands in that row too, a wider gap after
   the Bypass, no wider than its names need, where the group has room (the maintainer's ask); the
   faders take the height its own row had.
   Each group owns its columns, on its own card (rule 2): the packing of one group's buttons under
   another's last button (the Luma key's Black and White under Colour's Invert) went with the
   cards (#727). A Bus's line is its own: no other row joins it.
10. **Salvos and destinations, as a router's panel** (#632). The rig has no router, so these follow
    a broadcast router's hardware panel, the maintainer's ask, to keep the page uncluttered:
    - A Salvo is a button that loads it, lit white while the host names it the Salvo loaded last
      (`/lumensynth/<matrix>/salvo/loaded`). A **Safe** Salvo (its name starts with the word Safe)
      can't be hit by accident: at the far right, at least two touch targets from the others, red,
      and it loads only when held (0.6 s, its ring filling), as a Feedback crosspoint does.
    - The Source panel: the Source matrix's Salvos in a row under the Re-entries, 44 px tall, in the
      grid's columns where they fit; the faders start under it, their bottoms the rig's.
    - Every Matrix outside the Groups other than the Source panel's (the Destinations) gets a
      **Router page** in Routing ▾ (GLOSSARY.md): its Salvos, if any, along the top, two targets
      tall; under them (or from the top) a **modal XY panel**: only the destinations in use at first,
      each showing the source routed there; a press swaps them for the sources (the one it shows
      lit), a source's punch routes it and goes back to the destinations (Back, without routing);
      its Take under it while Use take is on. A Bus router outside the Groups gets one too: its
      Program, Preview and Take.
11. **Setup is for setting up** (the maintainer's ask, 2026-12-21). What a show plays is on
    Perform, Inputs ▾ and Routing ▾; Setup holds the inputs' pages and **Routing settings**: a line
    per Matrix outside the Groups, its short label and its Use take. Perform, top left, takes the Master's tab's colour (Composition's
    magenta), so the way back to the show matches the tab it plays; with no Master, Perform's teal.
12. **A colour is a button that opens a picker** (the maintainer's ask, 2026-12-29: "show current
    color on a button, have the picker on a pop out"): a button (44 px) filled with the colour it is
    now, never the tab's, its name under it, laid out as any button is. It opens the picker (#867) in
    a panel over the page, as a dropdown does (rule 9), closed by a tap anywhere else, another tab or
    the top bar: a pad (hue across, black to white upwards), a Saturation fader 44 wide at its right
    and the patch's eight Saved colours (GLOSSARY.md) in two lines of four under both, each at least
    44 px high, always full in their own colour. A tap picks one; a hold (0.6 s) turns it into the
    colour shown and stores that. The pad and the fader are drawn in the colour picked. The picker is
    300 wide. The colours of what feeds the Source panel are on a page of their own, **Colours** in
    Inputs ▾: the Source panel's one set of controls has no room for them.
13. **A tab shows the chain that is on air** (#889, the maintainer's ask: "Router control to choose
    chain. Panel for selected fx chains controls"). Where a Group's Bus router picks between
    chains of the Group's own Effects (an input's chain: every member its picture runs through; two
    or more taking a picture from outside themselves: told by the wiring, never by a name, and no
    way of wiring one takes the others' panels away), the Group's tab
    has the router's row along the top, the page's full width (room for many chains; the
    maintainer's ask), and down the right its Take and the Group's blend mode as a column of Alpha,
    Add, Diff and IDiff. Beside the column is one panel: the
    Controls of the chain on Program, laid out as a page of that chain alone would be, so its
    columns spread to the page's width. It follows Program whoever changes it (the row, the other
    controller, the app, a Take), by the feedback of the router's Program (CAMERA_SCRIPT, as the
    Source panel's camera panel is shown). A Group with no such router, one whose chains have no
    Control, or one with a Control of its own that isn't a row keeps its page as rule 9 lays it out.

## Not yet

The upper pane's tab layout (what goes where on a Perform page) waits for the maintainer's rough
layouts; a later ticket makes the export follow them. Where `_arrange` puts things today is not a
rule here.
