# TouchOSC layout style

The rules an exported layout (`lumensynth/touchosc_export.py`, `for_patch`) follows, read from
the maintainer's hand-made rig, `magictronic2026_thankful.tosc` (800 x 600, one iPad, landscape;
see `docs/performance-instrument.md` 4.10). The export draws at 1024 x 768, the rig's 4:3 scaled
by 1.28. A departure from the rig is a regression unless it is clearly better; the tests in
`tests/test_lumensynth_touchosc.py` (marked "style") check each rule below.

## The rig, measured

| What | Rig (800 x 600) | Export (1024 x 768) |
|---|---|---|
| Master pager (the outer tabs) | tab bar 30 high **along the bottom**; pages 800 x 570 above it | master row 44 high at y 722; everything else above y 718 |
| Resolume page's inner pager (Comp) | 296 high from the top, its tab bar 30 high **under its pages** | Perform's pages 340 high, its tab row (44) under them |
| Levels | a fader per inner tab, 40 x 200, right under the tab bar, in the tab's colour | a fader under each tab, in its colour |
| Master | the composition's level, magenta, at the right | the level named Master, as the others, under its Group's tab |
| Crossfader, Tap, ÷2, ×2 | along the bottom of the Resolume page | along the bottom, over the master row |
| Faders | 18-40 wide; 43-80 pitch | 30-52 wide; 48-100 pitch on a page (as wide as it has room for), 55-73 on the Nest page |
| XY pads | square, 113-240 (Cam pages: 240, bottom right) | as tall as the faders they stand with, square where they fit |
| Smallest touch target | 17 x 20 (a page's toggles) | 20 px either way; on Perform and Setup a button or a row's step 44 (a standard iPad's 44 pt) |

## Rules

1. **Tab rows sit under what they pick.** The master row (Setup, the Nest page's slot tabs, a
   destination Matrix's tab, Perform) runs along the screen's bottom, as the rig's master pager: Setup at its left end and
   Perform at its right: each in a corner, the quickest places to hit (Fitts's law). Perform's tab row sits under
   its pages, the levels under it. Setup's tab row sits at the bottom of Setup, right over the
   master row. Each tab row spans the width between the margins (8 px), its steps equal.
2. **A colour per tab.** A tab, the level under it and every control on its page share one colour
   (the rig colours a layer's tab, fader and panel alike, its Bypass too). An unpicked tab shows its
   colour at about half strength (`TAB_OFF`, the rig's `tabColorOff`), the picked one at full. A
   page several tabs share (A1, A2, B1, B2) takes the colour of the tab picked: the tab row tells
   its controls (notify `"target" {t, n, r, g, b}`).
   - Perform's tabs take the rig's Resolume tab colours in order: red, green, teal, orange, blue,
     yellow, dark green, cyan, dark blue (1, 2, FX A, Kaleido A, 5, 6, FX B, Kaleido B, Logo), then
     purple and on; the Master's Group's tab(s) take the rig's Composition magenta.
   - The master row's slot tabs and Setup's tabs take the rig's outer pager's in order: light
     blue, light green, gold (Blow, Squish, PTZ: its cameras), red, green, purple (Nest One, Nest
     Two, SpoutJam), then on; Perform the rig's Resolume teal, Setup grey.
   - A tab that continues another's page ("Logo 2" after "Logo") keeps its colour.
   - File > Settings > TouchOSC replaces any of these (`lumensynth/touchosc_palette.py`, kept in the
     settings folder's `touchosc.json`): the rules hold for any palette, the rig's is the default.
   - Labels stay white; the strip's own controls (crossfader, its rows) keep their orange.
   - What lights over a tab's colour (the input an output shows, a waiting Take's blink, a hold's
     ring) is white, so it stands apart from every colour a palette has.
3. **An X and its Y are one XY pad**, on the addresses the two faders had (feedback drives both
   axes): floats of one instance whose ids differ only in a last `x` and `y` (`position_x` and
   `position_y`, `dx` and `dy`, `iMouse.x` and `iMouse.y`, `offset_x` and `offset_y`), and a PTZ
   head's `pan` (X) and `tilt` (Y), whichever comes first. On every page: the Perform pages, Setup's, and the Nest page,
   where the pads stand just after the routed input's own last fader (a PTZ camera's preset buttons
   between), moving as the routed input changes, so an input with fewer faders gives its pads their
   room; as tall as the faders, square where they fit (the faders close up to 43 for the input that
   needs it, and only its pads narrow), one per pair the routed input plays (of the rig's 14
   places, a pad takes one). Its name under it: "X / Y".
   A Perform or Setup page's fader has its name inside its foot, white, sized to its column, as the
   strip's levels show theirs, so the fader runs its column's full height (the maintainer's choice
   over the rig's name under it); the Nest page's faders keep theirs under them for now. A page
   fader is half its column wide, up to 40, with as much room between, and a button a 44 px square,
   as the rig's effect pages (20 wide on 40; the maintainer: narrower, more space between).
   Pads are as big as their page allows (the maintainer: "Big XY pads, long faders preferred"): a
   cluster's pad first runs the cluster's full height, its rows (Mirror) beside it over the faders.
4. **Nothing overlaps**, and nothing leaves its page or the screen.
5. **Touch targets** are at least 20 px either way (a row's steps each, a Preview row's half
   height included). On Perform and Setup a button (a Bypass, a Take) and a row's each step (a
   grid's lines too) are at least 44 px either way, Apple's 44 pt on a standard iPad (1024 x 768
   pt, the export's size), as the maintainer asked, a tab row's steps too (the room the looks'
   bars held under the levels paid for it); a Preview under its Program keeps the rig's half
   height, and a row longer than the screen is wide (more than
   20 steps) narrows its steps to fit, down to the 20 px.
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
   one grid a page, 150 px wide, and only where each of its lines stays 44 px tall or more. A
   group's own row of choices (Geometry's Mirror) is a grid as well, at the group's right end beside
   its last column, its name in the foot of the group's name row, so the group's pad and faders run
   its full height and Mirror sits between the Flips and the blend grid (the maintainer's choice).
   A choice that starts with Off (Mirror's) offers no Off step: Off is a Bypass in the group's name
   row, beside the grid's name over its second column, and the rest are the grid (Mirror's six
   folds, three lines of two), its lines as tall together as the group's faders (the maintainer's
   ask). The Bypass is lit while the choice is Off; pressed, it sends Off, and released, the
   choice last heard or picked for that tab (OFF_SCRIPT).
   An effect's Bypass sits right after its name, a 44 px button, its name's label as wide as its
   text, a gap under that row (the
   maintainer's choice over the rig's Bypass under the panel), so no row is kept under the group
   and its faders and pads take that height; a group too narrow for both has the Bypass as its
   name bar, the name over it; every name row on such a page is as tall.
   A group whose controls start with buttons, after a group ending in a column of buttons with a
   row free, puts those buttons on that free row, under the other group's last button, the ones
   past it beside them in its own columns (the maintainer's: the Luma key's Black and White under
   Colour's Invert on the A1/A2/B1/B2 page).
10. **Salvos and destinations, as a router's panel** (#632). The rig has no router, so these follow
    a broadcast router's hardware panel, the maintainer's ask, to keep the page uncluttered:
    - A Salvo is a button that loads it, lit white while the host names it the Salvo loaded last
      (`/lumensynth/<matrix>/salvo/loaded`). A **Safe** Salvo (its name starts with the word Safe)
      can't be hit by accident: at the far right, at least two touch targets from the others, red,
      and it loads only when held (0.6 s, its ring filling), as a Feedback crosspoint does.
    - The Nest page: the Source matrix's Salvos in a row under the Re-entries, 44 px tall, in the
      grid's columns where they fit; the faders start under it, their bottoms the rig's.
    - A Matrix with Salvos other than the Nest page's (the Destinations) gets a master tab before
      Perform and a page of its own: its Salvos along the top, two targets tall; under them a
      **modal XY panel**: only the destinations at first, each showing the source routed there;
      a press swaps them for the sources (the one it shows lit), a source's punch routes it and
      goes back to the destinations (Back, without routing); Take, Use take and Quantize under it.
      A Matrix without Salvos keeps its basics on Setup's Routing page.

## Not yet

The upper pane's tab layout (what goes where on a Perform page) waits for the maintainer's rough
layouts; a later ticket makes the export follow them. Where `_arrange` puts things today is not a
rule here.
