# Projector test session: run sheet

The first session with real projectors, building towards the show. Viewport Out (then called Mapping) shipped phase by
phase (0.2.17, 0.2.18), and none of it has been checked on real projectors. Use this sheet so
the time with projectors goes to testing, not setup or guessing.

Work down it in order: each step builds on the one before. Each step says **what to do**, what
**good** looks like, and what to **write down**. Tick the boxes as you go, and write numbers
down, not just "fine": the next build sessions will work from your notes.

**What we know about the rig** (the user's answers, 2026-12-12):
- **Two or three projectors, unmatched**: different models, resolutions and brightness. The
  specifics come on the day, so step 1 records them first.
- **Driven through a splitter**, not separate GPU outputs: most likely a **4K-to-quad-1080p wall
  controller**, one 3840 × 2160 (UHD) input cut 2 × 2 into four 1920 × 1080 outputs, numbered
  **left to right, top to bottom** (tile 1 top-left, 2 top-right, 3 bottom-left, 4
  bottom-right). The projectors take tiles 1, 2 (and 3); the spare tile is black. A Datapath
  FX4 or Matrox TripleHead2Go in a 1 × 3 row is the alternative. Either way, Windows sees the
  splitter as one display.
- **Cables**: plenty of short runs, plus HDBaseT and HDMI-over-fibre extenders.
- **The camera scan is a priority**: step 6 has real time for it.
- **Screen**: not known yet. A **flat** screen is assumed; Bend (7.3) is there if it curves.

**Three routes**, and the sheet covers each:
- **A. Through the splitter** (the plan): one Viewport Out at the splitter's input size (3840 ×
  2160), a surface per projector, each pinned inside its tile. Patch: **Mapping: three
  projectors through a 4K quad splitter** ([guide](patches/mapping_quad_splitter_three_projectors.md)).
- **B. Separate GPU outputs** (the fallback, or to compare): one Viewport Out per projector. Patch:
  **Mapping: three projectors, edge-blended** ([guide](patches/mapping_three_projector_blend.md)).

- **C. Through the splitter with Combine output** (#197, being built now for this 2 × 2
  layout): **if it has landed by the day, use it in place of route A.** One Viewport Out per
  projector (as in route B), tiled into the 4K output by a **Combine**, so each projector keeps
  its own blend helper part, Keystone, test card and Blackout, clipped to its tile. Set up in
  [3.1](#31-route-c-with-combine-output-197); from then on, follow route B's steps.

**The test doesn't need #197.** Route A works today. What it lacks: the blend helper can't set
up the surfaces of one Viewport Out (5.1 does it by hand); **Keystone**, the **test card** and
**Blackout** cover all the projectors at once; and a corner pinned past its tile's edge spills
onto another projector. Each step says where that matters.

**Words**: the app's own words are in **bold**, as [GLOSSARY.md](../GLOSSARY.md) defines them.
A **Viewport Out** is one output; a **surface** is one corner-pinned picture in it; the **Outputs
pane** is where they're edited.

## Contents

0. [Before the day](#0-before-the-day)
1. [Record the projectors](#1-record-the-projectors)
2. [The signal chain: splitter, extenders, Windows](#2-the-signal-chain-splitter-extenders-windows)
3. [Start the app and open the patch](#3-start-the-app-and-open-the-patch) (3.1: with Combine output)
4. [One projector at a time](#4-one-projector-at-a-time)
5. [The blend](#5-the-blend)
6. [The camera scan (priority)](#6-the-camera-scan-priority)
7. [Corner pins, Keystone and Bend](#7-corner-pins-keystone-and-bend)
8. [Save, reload, and run for a while](#8-save-reload-and-run-for-a-while)
9. [What to capture, and where](#9-what-to-capture-and-where)
10. [Fallbacks](#10-fallbacks)
11. [The checklist of what's never been checked](#11-the-checklist-of-whats-never-been-checked)

**A rough timetable** for a day: signal chain and Windows (steps 1–3) 1½ h; one projector at a
time (4) 30 min; the blend (5) 1½ h; the camera scan (6) 1½ h; pins, Keystone and Bend (7)
45 min; save, reload and a 30-minute run (8) 45 min. If the signal chain eats the morning,
keep the camera block and shorten 7.

---

## 0. Before the day

- [ ] **Which build.** Run from source at `main`: it has these patches. Either way the app
  keeps its log in the settings folder's `logs\` (`%APPDATA%\MagicLumenSynth\logs\lumensynth.log`;
  **Help > Show the log folder** opens it).
  ```powershell
  git pull
  ```
- [ ] **Pre-flight on the show PC**, with the splitter (or a spare monitor) connected:
  ```powershell
  .venv\Scripts\python.exe tools\list_displays.py --expect 3840x2160 --hz 60 --projectors 1
  ```
  It lists the displays as **View > Projector window** numbers them, with size, refresh rate and
  Windows scaling. It warns about scaling that isn't 100 % (Windows often puts a 4K display at
  150 %), refresh rates that differ, a display that isn't the `--expect` size or the `--hz`
  refresh, and too few displays. Through a splitter the projectors are **one** display:
  `--expect 3840x2160` for the quad controller (`5760x1080` for an FX4 or TripleHead2Go with
  three tiles in a row). For route B: `--expect 1920x1080 --hz 60 --projectors 3`. It takes
  display 1 (Windows' main display) to be the control monitor; if the control monitor is
  another, add `--app <its number>`.
- [ ] **Self-test** the window and preview on that PC:
  ```powershell
  .venv\Scripts\python.exe -m lumensynth --self-test
  ```
  It exits 0 when the page started and the preview got frames, and writes `self-test.json` to
  the settings folder (`%APPDATA%\MagicLumenSynth`). Keep it (step 9).
- [ ] **Open both patches once** (step 3) on the show PC with no projectors: every Viewer runs,
  and no module shows an error in the Parameters pane.
- [ ] **Camera**: check which camera mapping PRs are merged into the build you'll run: #349,
  #355, #358 and #362 for one projector's scan (6.4), and #370 and #371 as well for all the
  projectors in one go (6.5). Print the **Markers** (from the Camera view) if you'll use marker
  detection. Install the HDMI/SDI → UVC converter's driver if it needs one, and
  check it shows in Camera In's **Device** list.
- [ ] **Make the session folder** (step 9), and copy this sheet into it to write on.

**Bring**: a spare known-good cable per run; **active** DP → HDMI adapters (passive ones often
stop at 1080p30 or hand over the wrong mode); a **certified high-speed HDMI 2.0 cable** (or a
DisplayPort-to-HDMI 2.0 adapter) for the 4K input, since 4K at 60 Hz needs one; the splitter's
manual, power supply and remote, and any configuration software (Datapath **Wall Designer** for
an FX4, Matrox **PowerDesk** for a TripleHead2Go); the extenders' manuals (EDID switch settings); a tape measure; masking tape; a
phone on a small tripod (a light-meter app helps in 5.3); the PTZ camera, its converter, a USB 3
port, and a network cable for VISCA.

## 1. Record the projectors

Do this first, while they warm up (15–30 minutes before judging colour or brightness).

- [ ] Label them **L**, **M**, **R** (or **L**, **R** for two), left to right from the audience.
- [ ] Fill in the table, in `hardware.md` in the session folder:

| | Make and model | Native resolution | Aspect | Brightness (lumens, from the spec) | Lamp / laser hours | Lens (throw, zoom) | Input used |
|---|---|---|---|---|---|---|---|
| L | | | | | | | |
| M | | | | | | | |
| R | | | | | | | |

- [ ] In each projector's menu: the **same kind of picture mode** on all (a "standard" or "sRGB"
  mode, not dynamic or presentation), a similar colour temperature, and **off**: its own
  keystone and warping (use lens shift and zoom for the rough fit), **dynamic contrast / auto
  iris** (a blend can't follow a black level that moves), any built-in edge blend, noise
  reduction and overscan. Input range **full** (0–255) if it has the setting.
- [ ] Unmatched projectors differ in brightness. Note which is brightest and dimmest by eye on a
  white field (any input); 5.3 matches them.

**Write down**: the table, and the menu settings you used on each.

## 2. The signal chain: splitter, extenders, Windows

### 2.1 The splitter

A splitter shows the GPU one display (its **input mode**, from the **EDID** it sends the GPU),
and cuts the picture into tiles, one per output (its **output layout**). Set it up (front panel,
remote or software) before Windows.

**The 4K quad wall controller** (the plan):

| Tile | Output | Its part of the 3840 × 2160 input (px) | Projector |
|---|---|---|---|
| 1 | top-left | x 0–1920, y 0–1080 | **L** |
| 2 | top-right | x 1920–3840, y 0–1080 | **M** (**R** with two projectors) |
| 3 | bottom-left | x 0–1920, y 1080–2160 | **R** |
| 4 | bottom-right | x 1920–3840, y 1080–2160 | none: black (a spare, or a check monitor) |

- [ ] **Mode**: 2 × 2 **splitter / video wall** mode, each output one quarter of the input,
  **not** a multiviewer or a "1 to 4" copy (where every output shows the whole picture).
  **Bezel compensation off**: the overlap is made in the app, not by the controller.
- [ ] **Input mode / EDID**: **3840 × 2160 at 60 Hz**. Many such controllers default to, or only
  take, 4K at **30 Hz**, or 60 Hz in YCbCr 4:2:0. Look for an EDID setting (a switch or menu
  item) offering 4K60 4:4:4 / RGB, and check what the GPU actually sends (2.3). Write down what
  you got: 30 Hz shows as stutter in moving content, and 4:2:0 as soft coloured edges on the
  grid.
- [ ] **Each output's mode**: the controller sends 1920 × 1080 to each output. A projector of
  another native size (1920 × 1200, 1280 × 800) scales it: a little softer, and (for 16:10) with
  bars or a stretch, depending on its aspect setting. Set its aspect to **normal / native**
  (no stretch), and note which.
- [ ] **No scaling or cropping inside the controller** beyond cutting the tiles: each output
  should be exactly its quarter, pixel for pixel.
- [ ] **Cables to the projectors**: tiles 1, 2 and 3. Mark which cable carries which tile.

**FX4 or TripleHead2Go in a row** (the alternative): output layout 1 × 3 (or 1 × 2), left to
right as L, M, R; input mode the sum of the tiles at 60 Hz, 5760 × 1080 (3840 × 1080 for two);
each output the projector's native mode if the box allows a mode per output (an FX4's regions
can each be scaled to their output; a TripleHead2Go sends one mode to all).

**Good**: each projector shows its tile of the desktop, and tile 4 the fourth quarter (drag a
window around: it moves from tile to tile with no gap or repeat at the edges). **Write down**:
the controller's make, model and firmware, its mode, its EDID setting, the input mode and
refresh the GPU sends, and which tile feeds which projector.

### 2.2 Extenders (HDBaseT, HDMI over fibre)

For each run with an extender in it:

- [ ] **Where the extenders go**: on the 1080p runs from the splitter to the projectors, not on
  the 4K input. Many HDBaseT extenders carry 4K only at 30 Hz or in 4:2:0; 1080p60 they all
  carry. Keep the PC next to the splitter, with a short HDMI 2.0 cable between them.
- [ ] **EDID through the extender**: set it to pass the projector's EDID through to the
  splitter, not a fixed EDID of its own, unless that fixed one is 1080p60. Its manual names the
  switch.
- [ ] **The mode actually received**: read it from the **projector's** own source / information
  menu, not from Windows: resolution, **refresh rate (60 Hz, not 30 or 50)**, and colour
  format. Compare it with what the splitter sends.
- [ ] **A stable handshake**: switch the projector off and on, and pull and replace the cable
  at the extender: the picture comes back on its own within a few seconds, at the same mode,
  with no flicker or dropouts.
- [ ] **Clean picture in motion**: with content moving (step 5.5), no sparkles, lines or
  dropouts. Watch the dark parts of the ramp: a weak link shows there first.
- [ ] If a run misbehaves, swap in a short direct cable for the same projector: that splits
  the extender from the rest of the chain.

**Write down**, for each run: the extender's model, its length, its EDID setting, the mode the
projector reports, and anything that failed.

### 2.3 Windows display settings

Settings > System > Display:

- [ ] **Extend these displays** (never duplicate). The control monitor is the **main display**,
  with the app's window on it.
- [ ] The splitter's display (route A), or each projector (route B): **Scale 100 %** (Windows
  usually puts a 4K display at 150 %: change it), **Display resolution** the splitter's input
  mode (3840 × 2160), landscape. (A ceiling-mounted projector
  flips the picture in its own menu, not in Windows.)
- [ ] Advanced display: **60 Hz** (not 30). The GPU's own panel shows what it sends: on NVIDIA,
  Change resolution lists the refresh and the output colour format. Route B: the same refresh rate on every projector; different
  rates make the windows swap at different times, which judders across a blend.
- [ ] In the GPU's panel, set the splitter's (or each projector's) output to **RGB, full range**.
  HDMI often defaults to "limited" 16–235, which lifts black and shows as a grey band in a
  blend's black. On NVIDIA: Display > Change resolution > Output colour format RGB, Output
  dynamic range Full.
- [ ] Run the pre-flight again (step 0's command). It should say **OK: nothing in the way**.

**Write down**: the pre-flight's output, the GPU and driver version, and which GPU output feeds
the splitter (or which feeds which projector).

## 3. Start the app and open the patch

- [ ] Start it from a terminal in the checkout:
  ```powershell
  .venv\Scripts\python.exe -m lumensynth
  ```
  It logs to the terminal and to `lumensynth.log` in **Help > Show the log folder** (it rotates
  at 2 MB, keeping four older files, `lumensynth.log.1` the newest).
- [ ] **File > Open patch**:
  - Route A: **Mapping: three projectors through a 4K quad splitter**. One Viewport Out, **Quad
    splitter**, at 3840 × 2160, with three surfaces, **Left / Middle / Right projector (tile 1 /
    2 / 3)**, each pinned to its quadrant; tile 4 is black.
  - Route B: **Mapping: three projectors, edge-blended**. Three Viewport Outs at 1920 × 1080.

  Both have a 5184 × 1080 canvas: three 1920 px projectors overlapping by 288 px (15 %). The
  picture is a grey ramp (white at the top, black at the bottom), a cyan grid and magenta
  circles, and each projector has a **match** Color (neutral for now, 5.3).
- [ ] **Two projectors**: route A, delete the **Right projector (tile 3)** surface; the other
  two stay in tiles 1 and 2 (the top row), and 5.1 sets their regions for one overlap. Route B: see "Changing it for
  your projectors" in [its guide](patches/mapping_three_projector_blend.md).
- [ ] **File > Save as** with a name of your own (`projector test 3 opened`), so the bundled
  patch stays as it is.
- [ ] **View > Projector window > Identify screens**: each screen shows its number for 3 s.
  Through a splitter the whole 4K display is one screen, so its number lands in one tile.
- [ ] **View > Projector window > Quad splitter > `<n>: <name> (3840 × 2160)`** (route B: each
  Viewport Out on its own projector's screen). Esc on a projector window closes it, as the menu's
  **Close** does.

**Good**: a borderless full-screen window across every tile, each projector showing its own, and the app's window
untouched on the control monitor. The Viewport Out's Parameters show `… · projector window on
<screen> at 60.0 Hz` (the rate the window presents at). **Write down**: the screen numbers, and
the Hz. If a Viewport Out says **showing in a window**, the screen it remembered isn't connected:
choose it again from the menu.

### 3.1 Route C: with Combine output (#197)

Only if #197 has landed (check `main` before the day). Start from **Mapping: three projectors,
edge-blended** (route B's patch: one Viewport Out per projector, 1920 × 1080 each).

- [ ] Add a **Combine** (right-click the node graph > Outputs). Its defaults are this rig:
  3840 × 2160, 2 × 2, tile 1 top-left, 2 top-right, 3 bottom-left, 4 bottom-right.
- [ ] Wire **Left projector** into its **Tile 1**, **Middle projector** into **Tile 2**, and
  **Right projector** into **Tile 3** (each Viewport Out to the tile whose controller output feeds
  that projector). Tile 4 stays unwired: black.
- [ ] Each Viewport Out should be its tile's size (1920 × 1080): if not, the Combine's panel warns,
  and its **Fit Viewport Outs** sets them.
- [ ] **View > Projector window > Combine > `<n>: <name> (3840 × 2160)`**. Close the Viewport Outs'
  own projector windows if any are open, and empty their **sender** if you don't want them sent
  separately as well.
- [ ] Turn on the Combine's **Identify**. **Good**: each projector shows its tile's number and
  its Viewport Out's name, outlined in amber. Turn it off.

From here, follow route B's steps: the blend helper (5.1, for matched projectors), Keystone
(7.2), the test card and Blackout all work per Viewport Out, and stay inside its tile: a corner or
Bend past the edge is cut off at the tile, not drawn on the neighbour. **Write down**: anything
that leaks between tiles, and the Combine's frame rate in its Parameters.

## 4. One projector at a time

### 4.1 Test card, tiles and size

- [ ] Press **Test card** in the Outputs window head (or T). Route A: a whole card on each
  surface, all with the one Viewport Out's name, so with one surface to a projector each projector shows
  a card of its own. Route B: one card per Viewport Out, with its name.

**Good**: every edge of the card reaches the edge of each projector's picture (nothing cut off
by overscan or the splitter); the lines are sharp (a soft card means a mode isn't native: a
projector scaling, or a window stretching a Viewport Out whose size isn't its screen's, #346); the
circles are round on the wall. Route A: each projector shows exactly its own card, with no strip of its
neighbour's. **Write down**: anything cut off, soft or stretched, and
on which projector.

### 4.2 Rough placement, and measuring the overlap

- [ ] With the test card on, use each projector's **lens shift and zoom** (not its keystone) to
  land the pictures side by side, each overlapping the next by about **15 % of a picture's
  width**. On a 3 m wide picture, about 45 cm.
- [ ] Mark each picture's corners on the screen with masking tape.
- [ ] Measure, from the screen's left edge: each projector's **left and right edges** in cm,
  and (if they differ) its **top and bottom**. Measure the screen's total width and height.

**Write down**: the measurements, in a table like this one (5.1 uses them):

| | Left edge (cm) | Right edge (cm) | Top (cm) | Bottom (cm) |
|---|---|---|---|---|
| L | | | | |
| M | | | | |
| R | | | | |

### 4.3 Edit mode, crosshair and typed corners (0.2.18)

- [ ] Test card off (T). Press **Edit** (E): each surface's outline and corner handles are
  drawn into the output, on the wall.
- [ ] Click a corner handle in the Outputs window's **Output** view. **Good**: an **amber
  crosshair** marks that corner on the wall, so you can see which corner a nudge moves.
- [ ] Nudge it with the arrows (1 px; Shift 10 px; Alt 0.1 px). **Good**: the crosshair and the
  picture's corner move together on the wall, by the step you expect, with no lag you'd mind.
- [ ] In the **Point** section, type an **X** and **Y** (px of the output): the corner moves
  exactly there. Ctrl+Z puts it back.
- [ ] Step through the corners with **Tab**: the crosshair follows.

**Write down**: whether the crosshair is easy to see on the wall, how a 1 px nudge looks from
the audience, and whether typed corners land where the pane says. Put every corner back
(Ctrl+Z) before step 5.

## 5. The blend

Order: **viewports and soft edges → Blend check → match brightness and colour → Blend
parameters → content**.

### 5.1 Viewports and soft edges

Each surface shows its **part of the canvas** (its viewport) and fades out across the
overlaps it shares (its soft edges). There are three ways to set them by hand; use the one for
your rig. **With the multi-projector camera scan merged (6.5), do that first**: it sets the
shares and soft edges from what the camera sees, unmatched projectors included, and the recipes
here become the check.

**Unmatched projectors** (any route), from the measurements in 4.2. This is the recipe for
projectors of different resolutions (the blend helper can't do it yet, #352):

1. **The canvas**: its shape is the screen's. For a screen S cm wide and T cm high, a canvas
   about 1080 px high is round(1080 × S / T) × 1080 (at most 8192 wide). Edit > Canvas size has
   only presets (#353), so set it from PowerShell, at the page's port (8775 unless the app
   started on another; the log says):
   ```powershell
   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8775/api/canvas -ContentType application/json -Body '{"width": 5000, "height": 1080}'
   ```
   Route B: the patch's Wall Viewer only lines up at 5184 × 1080; ignore it at another size.
2. **Each surface's viewport** is its projector's footprint, as a share of the screen:
   left = left edge ÷ S, right = right edge ÷ S, top = top ÷ T, bottom = bottom ÷ T. Select the
   surface, switch the Outputs window to **Input**, and type each corner in **Point** (in canvas
   px: the share × the canvas size), or drag the corners.
3. **Its soft edges**: each side it shares, the overlap's width ÷ its own footprint's width, as a
   % in **Soft % L R T B**. The two sides of one overlap get different percentages when the
   projectors' footprints differ in width: that's right, since each is a share of its own
   region.
4. Each projector's resolution then only sets how finely it draws its part. The pixels look
   square on the wall when each surface fills its projector's picture (corner pins, step 7).

**Route A, every projector taking 1920 × 1080**: the patch already has the surfaces for a 288 px
overlap on a 5184 × 1080 canvas. For another overlap of O projector px, with three projectors:

| Surface (tile) | Viewport across (canvas px) | Down | Soft % L R |
|---|---|---|---|
| Left (1) | 0 to 1920 | 0–1080 | 0, O ÷ 1920 |
| Middle (2) | 1920 − O to 3840 − O | 0–1080 | O ÷ 1920, O ÷ 1920 |
| Right (3) | 3840 − 2·O to 5760 − 2·O | 0–1080 | O ÷ 1920, 0 |

The canvas is (5760 − 2·O) × 1080 (set it as in step 1 above). With two projectors (tiles 1
and 2): Left 0 to 1920, Right 1920 − O to 3840 − O, on a (3840 − O) × 1080 canvas. Type the
viewports in the **Input** view's **Point**, and the soft edges in **Soft % L R T B**. Each
surface's corner pin stays its tile, as the patch has it. Or set the numbers up with the blend
helper on route B's patch, and copy them over by hand.

**Route B, matched projectors**: the **blend helper** (0.2.17), in the Outputs window:
- [ ] Check **Left projector**, **Middle projector** and **Right projector**, in that order.
  **Across** 3, **Down** 1. **Overlap px ↔**: your measured overlap in projector px (overlap
  cm × 1920 ÷ a projector's picture width in cm).
- [ ] Read the preview. If it says the picture would be **stretched**, press **Fit canvas**: it
  sets the canvas at once to the size that keeps the pixels square at this overlap. (Edit >
  Canvas size only has presets: leave it alone.) **Fit overlap** goes the other way.
- [ ] Press **Blend**. With projectors of different sizes, the helper refuses an overlap in px,
  and a share stretches each projector differently (#352): use the unmatched recipe.

**Route A, corners stay in their tiles.** With a splitter, a surface's corner pin must stay
inside its tile: tile 1 x 0–1920 y 0–1080, tile 2 x 1920–3840 y 0–1080, tile 3 x 0–1920 y
1080–2160 (output px). Past it, the surface draws on another projector (on the quad, the tile
beside or below it). Check each corner in **Point** if in doubt. (In a 1 × 3 row: thirds across,
x 0–1920, 1920–3840, 3840–5760.)

**Good**: on the wall, the grid lines run on through each overlap, and the circles are round
across the projectors. **Write down**: the canvas size, and each surface's viewport and soft
edges as typed.

### 5.2 Blend check: white, grey, black (0.2.17)

- [ ] Set **Check: white** in the Outputs window head (route B: on every Viewport Out), or over OSC
  `/lumensynth/splitter/blend_check white` (route B: `/lumensynth/left/blend_check white`, and
  `middle`, `right`). **Good**: one even field across the screen, with no bright or dark band at
  any overlap, seen from the audience. Unmatched projectors will differ in brightness here:
  that's 5.3's job; judge only the overlaps' shape for now.
- [ ] **Check: grey**. A band on grey but not on white means the projectors don't add in linear
  light: **Blend gamma** (5.4).
- [ ] **Check: black**, with the room as dark as the show: the overlaps show brighter than the
  rest, since two projectors' black adds up: **Black level** (5.4).
- [ ] **Check: off** when done (a Blend check left on is saved in the patch).

**Write down**, for each overlap and each check: even, a bright band or a dark band, and how
wide. Photos with the phone's exposure locked (step 9).

### 5.3 Match brightness and colour

Unmatched projectors won't match out of the box. Match them on **Check: white**, then grey:

- [ ] **In the projectors first**: bring the brighter ones down in their own menus (an eco or
  lamp mode, brightness, a picture mode), and their colour temperature towards the others'.
  This keeps the most contrast.
- [ ] **Then in the patch**: each projector's **match** Color (**Left / Middle / Right match**)
  changes only that projector's picture. Lower the brighter ones' **Value** (0.95, 0.9 …)
  until white looks the same on all; trim **Gain R / G / B** for a colour cast. Measure, don't
  guess: a light-meter app at the same distance on each projector's white, or one photo with
  locked exposure.
- [ ] Check grey again: a projector can match at white and not in the greys. A little
  **Gamma** on its match Color helps.

**Good**: white and grey look the same on every projector, from the audience. **Write down**:
each projector's menu changes, each match Color's Value and Gains, and the light-meter
readings before and after.

### 5.4 Blend parameters: gamma and black level

The Blend parameters are on the Viewport Out, in the Parameters pane (group **Blend**). Route A: one
set for all three projectors. Route B: per Viewport Out, the same unless one projector differs.

- [ ] **Blend gamma** (default 1): with **Check: grey**, raise it if the overlaps look **dark**,
  lower it if bright. Try 1.0, 1.2, 1.4, 1.8, 2.2. Then check white again.
- [ ] **Blend gamma R / G / B**: only if an overlap has a **colour cast** on grey.
- [ ] **Black level** (0–0.25, default 0): with **Check: black**, raise it until the black
  outside the overlaps matches the overlaps'. Small steps (0.005, 0.01, 0.02): it lifts the
  black of everything outside the soft edges.
- [ ] **Blend luminance** (0.5) and **Blend power** (1): leave them unless the middle of an
  overlap is off while its ends are right.
- [ ] Blend check off: look down the **grey ramp** at each overlap. **Good**: no band at any
  grey, from white at the top to black at the bottom. A band at some greys only means a
  projector's response isn't sRGB: note at which height (grey) it shows.

**Write down**: the final Blend gamma (and per channel), Black level, Blend luminance and power,
and what each change did on the wall. Route A: if one overlap needs a different gamma from the
other, note it: one Viewport Out has one set, and that's a reason for #197.

### 5.5 Content

- [ ] Wire the show's content (or any patch's picture) into the **match** Colors in place of
  **Test picture**, at the canvas size from 5.1.

**Good**: the content crosses every overlap with no seam, band or doubled edges in motion.
**Write down**: anything you see only with moving content (judder in an overlap, tearing, one
projector a frame behind; through a splitter the projectors should never be a frame apart).

## 6. The camera scan (priority)

Camera-assisted mapping stage 1: #341 (patterns and decode), #342 (patterns on the Viewport Out,
capture loop, camera lock), #343 (the Camera view in the Outputs window: corners on the camera
picture, Apply), #344 (uncompressed Camera In), in PRs #349, #355, #358 and #362, and the multi-projector scan in #370 and #371. Plan
**about 1½ hours** for this step whatever has
landed: the hardware checks (6.1–6.3) are needed for every later stage.

**The rig**: the Tongveo PTZ, VISCA over IP at **172.16.104.69** (port 52381); its HDMI or SDI
out → the UVC converter → **USB 3** on the show PC → **Camera In**.

### 6.1 Camera, converter and VISCA

- [ ] Add a **PTZ** module, **Address** `172.16.104.69`. **Good**: it says the camera answers,
  and pan, tilt and zoom read back as you move it.
- [ ] Add a **Camera In**, **Device** the converter, and a Viewer on it. Set **format** to
  **uncompressed** (#344) rather than MJPG, since MJPG smears the finest Gray code
  stripes. **Write down** the size, fps and format it got, and the converter's make and model.
- [ ] Aim the camera so it sees **all the projectors' pictures** with a little margin, on the
  screen itself (not the audience area or a reflective surface). Note the PTZ's pan, tilt and
  zoom, and **Store** a preset.

### 6.2 Lock the camera over VISCA

On the PTZ module, so the scan sees a steady picture:
- [ ] **Focus mode** manual, after one **Focus one push** on the test card.
- [ ] **Exposure** manual: set **Gain**, **Shutter** and **Iris** so the test card's white isn't
  clipped in Camera In's Viewer, and its black isn't crushed.
- [ ] **White balance** one push, on a white Blend check, then leave it.

A scan (6.4) holds these in manual itself and restores them afterwards. **Write down** the values.

### 6.3 Latency and stripes

- [ ] **Latency**: turn the Viewport Out's **Blackout** on and off, and film the screen and the
  Camera In Viewer together with the phone (slow motion if it has it): the frames between the
  screen changing and the Viewer changing. If #342 has landed, its scan measures this; compare.
- [ ] **How fine a stripe survives**: Gray code's finest pattern is stripes 1 projector px wide.
  With the Test card on, zoom the PTZ so a projector fills the camera's view, and see which of
  the card's lines are still separate in Camera In's Viewer. **Write down** the finest that
  survives, at the zoom the whole screen needs and at full zoom.

### 6.4 Scan and Apply (needs PRs #349, #355, #358 and #362 merged)

These are the camera mapping session's hand-test steps (#341–#344). Check those four PRs are in
the build you run; without them, stop after 6.3.

**Setup**
- [ ] The camera on a **tripod**, and **not moved** between a scan and its Apply. It sees all of
  the area it maps. The room as dark as the show.
- [ ] Route A (the splitter, no Combine): the quad patch's one 3840 × 2160 Viewport Out, a surface per
  1080p tile. Set each surface's corner pin **roughly** on its own tile first: **Light: this
  surface** lights the box round that pin and keeps the rest black, so only that projector
  shows the patterns. Routes B and C: one Viewport Out per projector, and a scan lights only it.
- [ ] **Camera In**: Device the converter, **format uncompressed**, size 1920 × 1080, and
  receiving (put it in the preview, or on air once).
- [ ] The **PTZ** module (6.1) holds focus, exposure and white balance in manual during a scan
  and restores them after. Without one, set them manual on the camera.

**For each projector (surface)**
1. [ ] Outputs window, **Camera** view. Pick the surface in the list, then the Camera In, the PTZ
   (or none), and **Light: this surface** (**Light: all** with one projector).
2. [ ] **Scan**: about 48 patterns, 20–60 s. The bar shows Timing, Scanning and Decoding. Keep
   people out of the beam.
3. [ ] Check **Scanned: N % decoded**, and that the green tint covers what that projector lights
   in the camera picture. Note N, and any error ("doesn't see the projector", "kept coming
   stale").
4. [ ] Drag corners 1–4 (1 top-left, then clockwise) onto the surface's real corners in the
   picture. Or print **Markers**, stick one on each corner, scan again, and press **Detect**.
5. [ ] **Mesh** 16 × 16, **Apply**. **Good**: the picture lands inside those corners, following
   any curve. Ctrl+Z (or **Undo**) gives the old pin back; flip, turn, soft edges and the
   keystone frame are kept.
6. [ ] The next surface: repeat 1–5. Each keeps its own scan in the settings folder's
   `scans\<Viewport Out>.<surface>.npz`.

**Targets**: a flat rectangular board (or a marked area of the wall) first, then a curved one if
there is one. Then all the projectors, and check the overlaps line up (**Check: white**, Edit).

**Write down**, for each surface: the coverage %, the scan's time, any error, a window shot of
the Camera view, how far off the result lands on the wall (px or cm), and whether the PTZ's
settings came back afterwards. Copy the `scans\` folder into `logs\`.

### 6.5 All the projectors in one go (needs PRs #370 and #371 as well)

The multi-projector scan (the camera mapping session's steps). It scans every projector in turn,
then sets each projector's **share of the picture and its soft edges** from what the camera saw,
and the pins and meshes onto one target. That's 5.1's job too, so with these PRs merged, do 6.5
before the hand recipe in 5.1, and use 5.1 only to check or fix what it set.

**Setup** as in 6.4: the camera still from the first scan to the last, Camera In uncompressed,
the PTZ module optional. A "projector" is a Viewport Out (routes B and C), or, through the splitter
without Combine (route A), one tile surface of the 3840 × 2160 Viewport Out, each surface's pin
roughly on its tile.

1. [ ] Outputs window, **Camera** view: pick the Camera In and the PTZ. On the **Projectors** row,
   tick each projector (the Viewport Outs, or the tile surfaces).
2. [ ] **Scan all**: each projector flashes white, then scans in turn while the others are black,
   about 30–60 s each. Read the message at the end: scanned, kept, "the camera doesn't see X",
   or errors. **Resume** rescans only the ones with no scan; to redo one knocked projector, tick
   only it.
3. [ ] **Coverage**: each projector in its own colour, overlaps striped, and each one's coverage %
   in the legend. Note the overlap % and any gaps.
4. [ ] Type a **target** name (for example "Screen"), then drag the four corners on the
   Coverage picture onto the real screen's corners (1 top-left, then clockwise), or stick the
   printed **Markers** and press **Detect**. **Mesh** 16 × 16, **Apply to all**.
5. [ ] The status lists each projector's share, for example "Left: 0–35 % across, soft 0/22/0/0
   %". **Good**: one continuous picture across the screen, with the overlaps blending evenly.
   Ctrl+Z on a Viewport Out undoes its part.

Then 5.2–5.4 (Blend check, match, Blend parameters) as usual: the scan sets geometry and soft
edges, not brightness or colour.

**Write down**: the overlap %, each projector's share and soft edges as the status gives them,
how far the seams are off on the wall (px or cm), any brightness or colour mismatch in the
overlaps, and a window shot of the Coverage view.

## 7. Corner pins, Keystone and Bend

### 7.1 Corner pins

- [ ] Turn on **Edit** (E) and **Test card**. Drag each surface's corner handles in the
  **Output** view (or nudge, or type them in **Point**) until its grid lands where its
  neighbour's does across the overlap. **Snap** lands a corner on another surface's corner;
  **Weld** joins corners so they move together.
- [ ] Route A: one surface per projector, so a surface's four corners are that projector's
  keystone. Keep every corner inside its tile (5.1).
- [ ] OSC: `/lumensynth/<mapping>/surface/<id>/corner/<1-4> x y` (0–1, +y down), and
  `/lumensynth/<mapping>/surface/<id>/nudge dx dy` (output px). Route A's surfaces are
  `surface1`, `surface2`, `surface3`.

**Good**: in each overlap the projectors' grid lines lie on top of each other: one line, not
two. **Write down**: the worst misalignment left (mm on the wall), and how long pinning took.

### 7.2 Keystone (0.2.17, saved since 0.2.18)

For a projector that sits off-axis, or gets knocked after the blend is set. **Routes B and C**:
in route A, Keystone moves all three projectors at once; use the surface's corners (7.1)
instead.

- [ ] Select the Viewport Out, and press **Keystone** in the Outputs window head, with the **Output**
  view showing: a dashed frame with four handles on the output's corners.
- [ ] Drag a corner (or pick it and nudge with the arrows). **Good**: every surface and mask of
  that Viewport Out follows by one perspective correction, and its soft edges stay where they were
  in the picture. The crosshair marks the picked corner on the wall (in Edit mode).
- [ ] One Ctrl+Z undoes a whole drag. **Reset frame** puts the frame back on the output's corners
  without moving anything else (undoable too).
- [ ] Type a keystone corner in **Point**: a value that would fold the frame is refused.
- [ ] OSC: `/lumensynth/<mapping>/keystone/<1-4> x y`.
- [ ] **Knock test**: nudge a projector a little by hand, then fix it with four drags.

**Write down**: how long the knock fix took (route A: with corner pins), and whether the blend
survived it.

### 7.3 Bend (only if the screen curves)

- [ ] Select the surface. In the **Mesh** section, type **Bend % L R T B** (each field bends as
  you leave it), or press **Cylinder** (top and bottom bow out alike: a screen curved left to
  right) or **Barrel** (every edge out). **Straight** flattens it.
- [ ] A positive bend bows an edge outward, past the pin: pin the corners a little inside
  first. Route A: an outward bow at a tile's edge draws on the neighbour.
- [ ] Bend sets a smooth 8 × 8 mesh. Fine-tune single points by dragging them; **Rows** and
  **Cols** resize it keeping its shape.
- [ ] OSC: `/lumensynth/<mapping>/surface/<id>/bend l r t b` (shares, −0.5 to 0.5).

**Good**: the grid runs straight (or as intended) across the projectors, and the overlaps still
blend. **Write down**: the bend values, the screen's depth of curve, and what the mesh couldn't
do.

## 8. Save, reload, and run for a while

- [ ] **File > Save**. In the Outputs window's **Mapping file** section, type a name for each
  Viewport Out (`splitter 2026-12-xx`) and **Save**: its surfaces, size, keystone and blend
  parameters, kept on their own for any patch. (The match Colors are in the patch, not the
  mapping file.)
- [ ] Close the app and start it again (step 3's command). **Good**: the patch comes back with
  every corner, keystone, blend, match and projector window as you left them.
- [ ] Switch one projector off and on, and pull and replace one extender's cable. **Good**: the
  picture comes back on its own, at the same mode. Route B: **watch for** #350: with projectors
  of the same size, a window whose screen goes missing may open on another projector's screen.
- [ ] Run 30 minutes with content. **Write down** the projector window's Hz at the start and the
  end, the app's frame rate (status bar), and anything that drifted (a projector's colour as it
  warms, the blend as the room warms).

## 9. What to capture, and where

One folder for the session, outside the repo:

```
Documents\MagicLumenSynth projector test\<date, e.g. 2026-12-16>\
  notes.md           this sheet, ticked and written on
  hardware.md        projectors, splitter, extenders, GPU, the pre-flight's output
  photos\            blends, test cards, problems: name them <step>-<what>.jpg
  video\             phone video of moving content across the overlaps, and the latency film
  shots\             window shots of the app (Win+Shift+S)
  patches\           the patch saved at each stage, and the mapping files
  logs\              lumensynth.log, self-test.json, the settings folder's files, the scan's result
```

- **Photos and video**: from the audience position, on a tripod, with the phone's **exposure
  and focus locked** (tap and hold); auto exposure hides banding. One photo per Blend check per
  overlap, before and after 5.3 and 5.4. 10–20 s of video for anything moving.
- **The patch at each stage**: **File > Save as** after steps 3, 5.1, 5.4, 6, 7 and 8, named for
  the step (`… 5.4 blend set`). Copy them, and the mapping files, from the settings folder
  (`%APPDATA%\MagicLumenSynth`) into `patches\`.
- **Logs**: the files in **Help > Show the log folder** (`lumensynth.log` and any
  `lumensynth.log.1`…); `self-test.json`; copies of
  `last_patch.json`, `frame_rate.json` and `ports.json` from the settings folder. Copy any error
  the app shows word for word (a window shot is fine).
- **Frame rates**: the projector window's Hz with content running, at the start and after 30
  minutes.

**Afterwards**: send main dev the folder's path and a short summary. They'll post findings on
the issues they belong to: the splitter and Combine output (#197), the blend helper and
unmatched projectors (#303, #352), Blend check (#304), Keystone (#305), Bend (#307), the
crosshair and typed corners (#317, #318), the projector window (#67, #346, #350), camera mapping
(#309, #341–#344), and the phase plan in #64. One new issue for each new problem, labelled
`needs-triage`, with its photo.

## 10. Fallbacks

**The splitter won't give the 4K mode, or only at 30 Hz** (Windows offers only 1920 × 1080, or
3840 × 2160 at 30 Hz, or the projectors show nothing): check its EDID setting and its 2 × 2 mode;
connect the GPU straight to the splitter with a short HDMI 2.0 cable (no extender, adapter or
switcher on the input); try another GPU port (a DisplayPort output with an active DP-to-HDMI 2.0
adapter). 4K at 30 Hz still works for the blend, the camera scan and pinning; it only judders in
motion, so carry on and note it. If it won't give 4K at all, go to **route B** (separate GPU outputs) with **Mapping: three projectors,
edge-blended**: one Viewport Out per projector, the blend helper (for matched sizes) and Keystone
work there.

**A projector won't take the mode** ("out of range", or no signal): another cable or input
first, then an active adapter, then a direct cable in place of its extender, then 1920 × 1080
at 50 Hz, then its own native mode. Set its Viewport Out's (route B) or tile's size to match.

**The GPU is short of outputs** (route B; a laptop often drives two external screens at most):
- **Two projectors**: **Mapping: two projectors, edge-blended**
  ([guide](patches/mapping_two_projector_blend.md)), or the three-projector patch cut to two
  (its guide says how). Note that a middle projector's two soft sides went untested.
- **One projector and a monitor**: there's no blend to judge, but the test card (4.1), edit
  mode, crosshair and typed corners (4.3), one Blend check on a soft edge, Keystone (7.2), Bend
  (7.3) and save and reload (8) can all be checked.

**The app's window ends up on a projector**: drag it back to the control monitor (make that the
main display), then choose the projector window's screen again from **View > Projector window**.

**A projector window is on the wrong screen** (after a cable or Windows moved the displays):
choose its screen again from **View > Projector window**; **Identify screens** shows which is
which. With identical projectors (route B), a window whose screen is missing can land on
another projector's screen (#350).

**Projector windows don't open at all**: the Viewport Out says why in its Parameters. Projector
windows are Windows only for now. As a last resort, each Viewport Out also sends its picture over
Spout under its **sender** name, for another app to show.

## 11. The checklist of what's never been checked

Everything shipped for Viewport Out and not yet tried on real projectors, from the 0.2.17 and 0.2.18
release notes' "Not checked yet", and #64's phase plan ("show check with two real projectors",
"anything the phase 1 show check turns up in pinning blended projectors"). Each points at its
step.

| Feature | Shipped | Step | Checked? |
|---|---|---|---|
| Projector window on a screen at its refresh (#67); through a splitter, one wide window | 0.2.x | 3, 8 | |
| Test card (#68) | 0.2.x | 4.1 | |
| Edit on the output: outlines and handles (#68) | 0.2.x | 4.3 | |
| **Crosshair** on the output at the selected point (#317) | 0.2.18 | 4.3, 7 | |
| **Typed corners**: the Point section, px (#318) | 0.2.18 | 4.3, 5.1, 7 | |
| Viewports and soft edges set by hand, unmatched projectors | 0.2.x | 5.1 | |
| **Blend helper** in projector px, preview, **Fit overlap**, **Fit canvas** (#303) | 0.2.17 | 5.1 (route B) | |
| **Blend check** white, grey, black (#304) | 0.2.17 | 5.2 | |
| Soft edges: **Blend gamma** (and R G B), **Black level**, luminance, power (#70) | 0.2.x | 5.4 | |
| A middle projector soft on both sides | (these patches) | 5 | |
| A splitter: one Viewport Out, a surface per tile | (this patch) | 2.1, 5, 7 | |
| Combine output: a Viewport Out per tile, Identify, Fit Viewport Outs (#197) | if landed | 3.1 | |
| Camera: PTZ over VISCA, Camera In through the converter, the lock, latency | 0.2.x, #274 | 6.1–6.3 | |
| Camera scan and Apply: Light this surface, Markers, Mesh 16 × 16 (#341–#344) | PRs #349, #355, #358, #362 | 6.4 | |
| Camera: Scan all, Coverage, Apply to all (shares and soft edges) | PRs #370, #371 | 6.5 | |
| **Keystone**: drag, nudge, Ctrl+Z, Reset frame, OSC (#305) | 0.2.17 | 7.2 (route B) | |
| **Keystone saved in the patch** and mapping files (#314) | 0.2.18 | 8 | |
| **Bend**: L R T B, Cylinder, Barrel, Straight, OSC (#307) | 0.2.17 | 7.3 | |
| Corner pins: drag, nudge, snap, weld, OSC (#65, #66, #68) | 0.2.x | 7.1 | |
| Mapping files: Save, Load | 0.2.x | 8 | |
| Projector window comes back after a cable is pulled | 0.2.x | 8 | |

### Known gaps going in

- **Combine output (#197)** may not have landed: without it, through a splitter, the blend helper, Keystone, the test
  card and Blackout work for the whole output, not per projector, and a corner past its tile
  spills onto the neighbour.
- **Unmatched projectors**: the blend helper refuses an overlap in px for Viewport Outs of different
  sizes, and a share stretches each differently (#352): 5.1's recipe by hand.
- **No custom canvas size** in the app (#353): Edit > Canvas size has presets only; 5.1 sets one
  from PowerShell.
- A projector window **stretches a Viewport Out whose size isn't its screen's**, with no warning
  (#346): check sizes with the pre-flight, and look for a soft test card (4.1).
- With identical projectors on separate outputs, a window whose screen goes missing can open
  on **another projector's screen** (#350).
- The **canvas view** (#290), every Viewport Out's parts and overlaps in one pane, isn't built.
