# Projector test session: run sheet

The first session with real projectors, building towards a show with three. Mapping shipped
phase by phase (0.2.17, 0.2.18), and none of it has been checked on real projectors. Use this
sheet so the time with projectors goes to testing, not setup or guessing.

Work down it in order: each step builds on the one before. Each step says **what to do**, what
**good** looks like, and what to **write down**. Tick the boxes as you go, and write numbers
down, not just "fine": the next build sessions will work from your notes.

**Assumptions** (until the user says otherwise): three projectors in one row, all the same
model, each **1920 × 1080**, on a **flat** screen, driven by one Windows PC with an output per
projector plus the control monitor. Where yours differ, the [fallbacks](#9-fallbacks) say what
changes.

**Words**: the app's own words are in **bold**, as [GLOSSARY.md](../GLOSSARY.md) defines them.
A **Mapping** is one projector's output; a **surface** is one corner-pinned picture in it; the
**Mapping pane** is where they're edited (Window menu, or the patch's layout).

## Contents

0. [Before the day](#0-before-the-day)
1. [Hardware and Windows setup](#1-hardware-and-windows-setup)
2. [Start the app and open the patch](#2-start-the-app-and-open-the-patch)
3. [One projector at a time](#3-one-projector-at-a-time)
4. [The three-projector blend](#4-the-three-projector-blend)
5. [Keystone, corner pins and Bend](#5-keystone-corner-pins-and-bend)
6. [Save, reload, and run for a while](#6-save-reload-and-run-for-a-while)
7. [Optional: camera-assisted mapping](#7-optional-camera-assisted-mapping-309)
8. [What to capture, and where](#8-what-to-capture-and-where)
9. [Fallbacks](#9-fallbacks)
10. [The checklist of what's never been checked](#10-the-checklist-of-whats-never-been-checked)

---

## 0. Before the day

- [ ] **Which build.** Run from source at `main` (it has the three-projector patch, and its log
  reaches the terminal), or a release that includes this sheet. The released exe keeps no log
  (#347), so prefer source for this session:
  ```powershell
  git pull; git submodule update --init
  ```
- [ ] **Pre-flight on the show PC**, with at least one projector or spare monitor connected:
  ```powershell
  .venv\Scripts\python.exe tools\list_displays.py --expect 1920x1080 --projectors 3
  ```
  It lists the displays as **View > Projector window** numbers them, each with its size,
  refresh rate and Windows scaling, and warns about scaling that isn't 100 %, refresh rates
  that differ, a projector not at 1920 × 1080, and too few displays. It takes display 1
  (Windows' main display) to be the control monitor; if the control monitor is another, add
  `--app <its number>`. Run it again on the day with everything connected.
- [ ] **Self-test** the window and preview on that PC:
  ```powershell
  .venv\Scripts\python.exe -m lumensynth --self-test
  ```
  It exits 0 when the page started and the preview got frames, and writes `self-test.json` to
  the settings folder (`%APPDATA%\MagicLumenSynth`). Keep the file (step 8).
- [ ] **Open the patch once** (step 2) on the show PC with no projectors: the three projector
  Viewers and the Wall should run, and the Parameters pane shows no error on any module.
- [ ] **Make the session folder** (step 8), and copy this sheet into it to write on.
- [ ] **Answers to collect** (send them to main dev if you can, before the day): the projector
  models and native resolution, the screen's shape and size, the GPU and its outputs, the
  cable runs and adapters, and whether the PTZ camera will be there.

**Bring**: a spare known-good cable per projector; **active** DP → HDMI adapters (passive ones
often stop at 1080p30 or hand over the wrong mode); a tape measure; masking tape to mark where
each projector's picture lands; a phone on a small tripod; and the PTZ camera with its HDMI/SDI →
UVC converter if you'll try step 7.

## 1. Hardware and Windows setup

### 1.1 Projectors

- [ ] Note each projector's **make, model, native resolution, lens (throw ratio, zoom), and
  lamp/laser hours**. Label them **L**, **M** and **R**, left to right as seen from the
  audience.
- [ ] Set every projector to the **same picture mode** (a "standard" or "sRGB" mode, not
  dynamic or presentation), the same brightness or eco mode, and the same colour temperature.
- [ ] **Turn off** in each projector's menu: its own keystone and warping (use lens shift and
  zoom for the rough fit, and leave the fine fit to the app), **dynamic contrast / auto iris**
  (it changes black and white from moment to moment, and a blend can't match that), any
  built-in edge blend, noise reduction and overscan. Set the input range to **full** (0–255)
  if the menu has it.
- [ ] Let them **warm up 15–30 minutes** before judging colour or brightness.

**Write down**: the table of projectors, with the settings you used.

### 1.2 Cables and GPU outputs

- [ ] Note the **GPU** (the model, and the driver version from the NVIDIA, AMD or Intel panel)
  and **which physical output feeds which projector**: for example "DP1 → L, DP2 → M, HDMI → R,
  USB-C → control monitor".
- [ ] In the GPU's panel, set each projector's output to **RGB, full range** (HDMI often
  defaults to "limited" 16–235, which lifts black and flattens contrast, and shows as a grey
  band in a blend's black). On NVIDIA: Display > Change resolution > Output colour format RGB,
  Output dynamic range Full.

**Write down**: the output → projector map, the GPU and driver, and any adapter in each run.

### 1.3 Windows display settings

Settings > System > Display:

- [ ] **Multiple displays**: **Extend these displays** (never duplicate).
- [ ] **Identify**, then drag the displays in the arrangement so L, M, R sit **left to right in
  order**, top edges aligned. The order doesn't change the picture (each Mapping's window finds
  its own screen), but it keeps the numbers readable.
- [ ] Each projector: **Scale 100 %**, **Display resolution** its native (1920 × 1080),
  **Display orientation** landscape. (A ceiling-mounted projector flips the picture in its own
  menu, not in Windows.)
- [ ] Advanced display: the **same refresh rate** on every projector (60 Hz). Different rates
  make the windows swap at different times, which shows as judder across a blend.
- [ ] Run `tools\list_displays.py --expect 1920x1080 --projectors 3` again: it should say
  **OK: nothing in the way**.

**Good**: the pre-flight says OK. **Write down**: its output (paste it into the notes).

## 2. Start the app and open the patch

- [ ] Start it from a terminal in the checkout, keeping the log in the session folder (step 8;
  put the day's date in the first line):
  ```powershell
  $logs = "$env:USERPROFILE\Documents\MagicLumenSynth projector test\<date>\logs"; New-Item -ItemType Directory -Force $logs | Out-Null; cmd /c ".venv\Scripts\python.exe -m lumensynth 2>&1" | Tee-Object -FilePath "$logs\lumensynth.log"
  ```
- [ ] Put the app's own window on the control monitor (display 1, Windows' main display: make
  the control monitor the main display in Settings > System > Display, so the pre-flight's
  checks apply to the projectors).
- [ ] **File > Open patch > Mapping: three projectors, edge-blended**
  ([its guide](patches/mapping_three_projector_blend.md)). The canvas is 5184 × 1080: three
  1920 × 1080 Mappings, **Left projector**, **Middle projector** and **Right projector**,
  overlapping by 288 px (15 %). The picture is a grey ramp (white at the top, black at the
  bottom), a cyan grid and magenta circles.
- [ ] **File > Save as** with a name of your own (for example `projector test 1 opened`), so
  the bundled patch stays as it is.
- [ ] **View > Projector window > Identify screens**: each screen shows its number for 3 s.
  The numbers match the menu's list and `list_displays.py`'s.
- [ ] **View > Projector window > Left projector > `<n>: <L's name> (1920 × 1080)`**, and the
  same for Middle and Right on their screens. Esc on a projector window closes it (and only
  it), as the menu's **Close** does.

**Good**: three borderless full-screen windows, each on its own projector, and the app's window
untouched on the control monitor. Each Mapping's Parameters show `… · projector window on
<screen> at 60.0 Hz` (the rate the window presents at).
**Write down**: which screen number is which projector, and each window's Hz. If a Mapping
says **showing in a window**, the screen it remembered isn't connected (or is the app's own):
note it, and choose the screen again from the menu.

## 3. One projector at a time

Check each projector on its own before blending. Select the Mapping in the node graph (or in
the Mapping pane's head) to work on it.

### 3.1 Test card and size

- [ ] On **Left projector**, press **Test card** in the Mapping pane head (or T): a grid,
  circles, colour bars, and its name and size, in place of the picture.
- [ ] Do the same for Middle and Right.

**Good**: each projector shows its own name and **1920 × 1080**; the circles are round and the
grid's squares square on the wall (or square once the projector's own lens geometry is
allowed for); every edge of the card reaches the edge of the picture (no overscan cuts it off);
the text and lines are sharp (a soft card means the mode isn't native: the window stretches a
Mapping whose size isn't its screen's, with no warning yet, #346).
**Write down**: anything cut off, soft or stretched, and on which projector.

### 3.2 Rough placement with the lenses

- [ ] With all three test cards on, use each projector's **lens shift and zoom** (not its
  keystone) to land the pictures side by side, each overlapping the next by about **15 % of
  its width** (288 / 1920). On a 3 m wide picture per projector, that's about 45 cm of overlap.
- [ ] Mark each picture's corners on the screen with masking tape.

**Write down**: the screen's width and height, each projector's picture size on the wall, and
the **measured overlap** in cm, then in projector px: overlap px = 1920 × overlap cm ÷ the
projector's picture width in cm. You'll type that number into the blend helper in step 4.

### 3.3 Edit mode, crosshair and typed corners (0.2.18)

- [ ] Test card off (T). On **Left projector**, press **Edit** (E): each surface's outline and
  corner handles are drawn into the output, on the wall.
- [ ] Click a corner handle in the Mapping pane's **Output** view. **Good**: an **amber
  crosshair** marks that corner on the wall, so you can see which corner a nudge moves.
- [ ] Nudge it with the arrows (1 px; Shift 10 px; Alt 0.1 px). **Good**: the crosshair and the
  picture's corner move together on the wall, by the step you expect, with no lag you'd mind.
- [ ] In the **Point** section, type an **X** and **Y** (px of the output): the corner moves
  exactly there. Ctrl+Z puts it back.
- [ ] Step through the corners with **Tab**: the crosshair follows.

**Write down**: whether the crosshair is easy to see on the wall (size, colour, at your
brightness), how a 1 px nudge looks from the audience distance, and whether typed corners land
where the pane says. Put every corner back (Ctrl+Z, or retype 0 / 1920 / 1080) before step 4.

## 4. The three-projector blend

Order: **blend helper → Blend check → Blend parameters → content**. The patch already has the
blend for a 288 px overlap; redo it with the overlap you measured.

### 4.1 Blend helper (0.2.17: px, Fit overlap, Fit canvas)

In the Mapping pane's **Blend helper** section:

- [ ] Check **Left projector**, **Middle projector** and **Right projector**, in that order.
- [ ] **Across** 3, **Down** 1. **Overlap px ↔**: your measured overlap (for example 288).
- [ ] Read the preview: each projector's part of the canvas, overlaps darker. If it says the
  picture would be **stretched**, press **Fit canvas**: it sets the canvas to the size that
  keeps the pixels square at this overlap (3 × 1920 − 2 × overlap wide, 1080 high), at once.
  (Edit > Canvas size only has presets: leave it alone.) **Fit overlap** goes the other way: the
  overlap that fits the canvas you have.
- [ ] Press **Blend**. Every surface of each Mapping takes its part of the canvas, soft across
  the sides it shares: the middle on both sides, the outer two on their inner side only.

**Good**: the preview shows no stretch; on the wall, the grid lines run straight through both
overlaps, and the circles are round across all three projectors.
**Write down**: the overlap you typed, the canvas size you ended with, and the Fit numbers the
preview gave. A note if the helper's px overlap didn't match what you see on the wall.

The patch's **Wall** Viewer only lines up at its own 5184 × 1080 canvas: at another canvas
size, ignore it (the real wall replaces it).

### 4.2 Blend check: white, grey, black (0.2.17)

- [ ] On all three Mappings, set **Check: white** in the Mapping pane head (or OSC
  `/lumensynth/left/blend_check white`, and the same for `middle` and `right`).
  **Good**: one even white field across the screen, with no bright or dark band at either
  overlap. Look from the audience position, not close to the screen.
- [ ] **Check: grey**. **Good**: one even grey. A band that shows on grey but not on white
  means the projectors don't add in linear light: that's what **Blend gamma** is for (4.3).
- [ ] **Check: black**, with the room as dark as the show. You'll see the overlaps brighter
  than the rest: two projectors' black adds up. That's what **Black level** is for (4.3).
- [ ] Put **Check: off** on all three when done (a Blend check left on is saved in the patch).

**Write down**, for each overlap (L|M and M|R) and each check: even, bright band or dark band,
and how wide. Photos (step 8), with the phone's exposure locked.

### 4.3 Blend parameters: gamma and black level

The Blend parameters are on each Mapping, in the Parameters pane (group **Blend**). Set the same
values on all three Mappings unless one projector differs.

- [ ] **Blend gamma** (default 1): with **Check: grey**, raise it if the overlaps look **dark**,
  lower it if they look bright. Try 1.0, 1.2, 1.4, 1.8, 2.2. Then check white again.
- [ ] **Blend gamma R / G / B**: only if an overlap has a **colour cast** on grey.
- [ ] **Black level** (0–0.25, default 0): with **Check: black**, raise it until the black
  outside the overlaps matches the overlaps' black. Small values first (0.005, 0.01, 0.02).
  It lifts the black of the whole picture outside the soft edges, so use as little as matches.
- [ ] **Blend luminance** (default 0.5) and **Blend power** (default 1): leave them, unless the
  middle of the overlap is off while its ends are right. Blend power above 1 keeps the
  overlap's middle nearer the centre luminance.
- [ ] Blend check off: look down the patch's **grey ramp** at each overlap. **Good**: no band at
  any grey, from white at the top to black at the bottom. A band at some greys only means
  the projectors' response isn't sRGB: note at which height (grey level) it shows.

**Write down**: the final Blend gamma (and per channel, if used), Black level, and Blend
luminance and power for each Mapping, and what each change did on the wall.

### 4.4 Content

- [ ] Wire the show's content (or any patch's picture) into each Mapping's **picture1** in place
  of **Test picture** (the same wire into all three), at the canvas size from 4.1.

**Good**: the content crosses both overlaps with no seam, no band, and no doubled edges in
motion. **Write down**: anything you see only with moving content (judder in the overlap,
tearing, one projector a frame behind).

## 5. Keystone, corner pins and Bend

### 5.1 Corner pins

- [ ] Turn on **Edit** (E) and **Test card** on the projector to fix. Drag each surface's corner
  handles in the **Output** view (or nudge, or type them in **Point**) until its grid lands
  where its neighbour's does across the overlap. **Snap** helps land a corner on another
  surface's corner; **Weld** joins corners so they move together.
- [ ] OSC does the same: `/lumensynth/<mapping>/surface/surface1/corner/<1-4> x y` (0–1, +y
  down), and `/lumensynth/<mapping>/surface/surface1/nudge dx dy` (output px).

**Good**: in each overlap, the two projectors' grid lines lie on top of each other: one line,
not two. **Write down**: the worst misalignment left (in mm on the wall, or in px), and how
long the pinning took.

### 5.2 Keystone (0.2.17, saved since 0.2.18)

For a projector that sits off-axis, or gets knocked after the blend is set.

- [ ] Select the Mapping, and press **Keystone** in the Mapping pane head (with the **Output**
  view showing): a dashed frame with four handles sits on the output's corners.
- [ ] Drag a corner (or pick it and nudge with the arrows). **Good**: every surface and mask of
  that Mapping follows by one perspective correction, and its soft edges stay where they were
  relative to the picture. The crosshair marks the picked corner on the wall (in Edit mode).
- [ ] Ctrl+Z undoes a whole drag in one step. **Reset frame** puts the frame back on the
  output's corners without moving anything else (and it's undoable too).
- [ ] Type a keystone corner's place in **Point**. A value that would fold the frame is
  refused, and the corner stays put.
- [ ] Over OSC: `/lumensynth/<mapping>/keystone/<1-4> x y`.
- [ ] **Knock test**: nudge one projector a little by hand, then fix it with Keystone alone, in
  four drags, without touching its surfaces.

**Write down**: how long the knock fix took, and whether the blend survived it.

### 5.3 Bend (only if the screen curves)

- [ ] Select the surface. In the Mapping pane's **Mesh** section, type **Bend % L R T B** (each
  field bends as you leave it), or press **Cylinder** (top and bottom bow out alike: a screen
  curved left to right) or **Barrel** (every edge bows out). **Straight** flattens it.
- [ ] A positive bend bows an edge outward, past the output's edge, where it's cut off: on a
  curved screen, pin the corners a little inside the output first.
- [ ] Bend sets a smooth 8 × 8 mesh (**Mesh**, **Smooth**). Fine-tune single points by dragging
  them; **Rows** and **Cols** resize the mesh keeping its shape.
- [ ] Over OSC: `/lumensynth/<mapping>/surface/surface1/bend l r t b` (shares, -0.5 to 0.5).

**Good**: the grid lines run straight (or follow the screen as intended) across all three
projectors, and the overlaps still blend. **Write down**: the bend values for each surface, the
screen's depth of curve, and what the mesh couldn't do (for example where you needed handles
on mesh edges).

## 6. Save, reload, and run for a while

- [ ] **File > Save** the patch. In the Mapping pane's **Mapping file** section, type a name
  for each Mapping (for example `L 2026-12-xx`) and **Save**: each Mapping's surfaces, size,
  keystone and blend parameters, kept on their own for any patch.
- [ ] Close the app, and start it again (step 2's command). **Good**: the patch comes back
  with every corner, keystone frame (saved in the patch since 0.2.18), blend and projector
  window as you left them, on the same screens.
- [ ] Unplug **Middle**'s cable for 10 s and plug it back. **Good**: its window comes back
  on its own screen. **Watch for** (#350): while it's out, with identical projectors, its window
  may open **on another projector's screen** (the first one of the same size), over that
  projector's own window. Note what each projector shows while it's out, and after.
- [ ] Let it run 30 minutes with content. **Write down** each projector window's Hz (in its
  Mapping's Parameters) at the start and the end, and anything that drifted (the app's rate,
  a projector's colour as it warms).

## 7. Optional: camera-assisted mapping (#309)

**Optional**: camera-assisted mapping stage 1 (#341 patterns and decode, #342 capture loop and
camera lock, #343 calibration pane, #344 uncompressed Camera In) is being built now. Do this
only if those have landed by the day, and only after steps 1–6. If they haven't, the hardware
check at the end of this section is still worth 15 minutes.

**The rig**: the Tongveo PTZ, VISCA over IP at **172.16.104.69** (port 52381), its HDMI or SDI
out → the UVC converter → USB 3 on the show PC → **Camera In**.

- [ ] Add a **PTZ** module, **Address** `172.16.104.69`. **Good**: it says the camera answers,
  and pan, tilt and zoom read back.
- [ ] Aim at the screen so the camera sees **all three projectors' pictures**, with a little
  margin. Aim at the flat screen itself, not at the audience area or a reflective surface.
- [ ] Lock the camera over VISCA, so the scan sees a steady picture: **Focus mode** manual
  (after a **Focus one push** on the test card), **Exposure** manual (set Gain, Shutter and
  Iris so white isn't clipped), **White balance** one push (then leave it). #342's scan locks
  and restores these itself once it has landed; without it, set them by hand.
- [ ] Add a **Camera In**, **Device** the converter. If #344 has landed, ask for uncompressed
  (YUY2/UYVY) rather than MJPG, since MJPG smears the finest Gray code stripes. **Write down**
  the size, fps and format it got.
- [ ] If #342/#343 have landed: run the **Scan** for one Mapping, drag the surface's four
  corners on the camera view (or **Detect markers**), and **Apply**. **Good**: the pin and
  mesh land the test card's grid on the target, within a few px; Undo puts it back.

**Hardware check either way** (#342's hand test): the camera's **latency** (flash a Mapping's
**Blackout** on and off, and film both the screen and the app with the phone), and how fine a
stripe survives (Test card's grid at a distance, seen in Camera In's Viewer). **Write down**
both, and the converter's make and model.

## 8. What to capture, and where

Make one folder for the session, outside the repo:

```
Documents\MagicLumenSynth projector test\<date, e.g. 2026-12-16>\
  notes.md           this sheet, ticked and written on
  hardware.md        projectors, GPU, outputs, cables, list_displays.py's output
  photos\            blends, test cards, problems: name them <step>-<what>.jpg
  video\             phone video of moving content across the overlaps
  shots\             window shots of the app (Win+Shift+S, or tools\window_shot.ps1)
  patches\           the patch saved at each stage, and the mapping files
  logs\              lumensynth.log, self-test.json, the settings folder's files
```

- **Photos and video**: from the audience position, on a tripod, with the phone's **exposure
  and focus locked** (tap and hold); auto exposure hides banding. One photo per Blend check
  colour per overlap, before and after the Blend parameters. 10–20 s of video for anything
  moving.
- **The patch at each stage**: **File > Save as** after steps 2, 4.1, 4.3, 5 and 6, named for
  the step (`… 4.3 blend set`). Copy them, and the mapping files, from the settings folder into
  `patches\`.
- **Logs**: `lumensynth.log` from step 2's command; `self-test.json` (step 0); and copies of
  `last_patch.json`, `frame_rate.json` and `ports.json` from `%APPDATA%\MagicLumenSynth`.
  Copy any error the app shows word for word (a window shot is fine).
- **Frame rates**: each projector window's Hz (Parameters), with content running, at the start
  and after 30 minutes.

**Afterwards**, so the next build sessions can use it: send main dev the folder's path and a
short summary. They'll post findings on the issues they belong to: the blend helper and Blend
check (#303, #304), Keystone (#305), Bend (#307), the crosshair and typed corners (#317, #318),
the projector window (#67, #346, #350), camera mapping (#309, #342), and the phase plan in #64. One
new issue for each new problem, labelled `needs-triage`, with its photo.

## 9. Fallbacks

**A projector won't take the mode** (no signal, or "out of range"):
- Try another cable or input on the projector first, then an active adapter, then 1920 × 1080
  at 50 Hz, then the projector's own native mode (often 1280 × 800 or 1920 × 1200).
- At a different native size, set every Mapping's **Width** and **Height** to it. The blend
  helper's **Overlap px** needs every checked Mapping the same size; with mixed sizes, it
  refuses px, so use the projectors that match, or give the overlap as a share.

**The GPU is short of outputs** (a laptop often drives two external screens at most):
- **Two projectors**: open **Mapping: two projectors, edge-blended**
  ([guide](patches/mapping_two_projector_blend.md)), or delete **Right projector** from the
  three-projector patch and redo the blend helper with Across 2. Every step above still
  applies, with one overlap instead of two. The middle projector's two soft sides are then
  untested: note it.
- **One projector and a monitor**: there's no blend to judge, but everything else can be checked: test card and size (3.1), edit mode,
  crosshair and typed corners (3.3), Blend check on one projector's soft edge (each check
  should show the soft edge's ramp, and black only Black level), Keystone (5.2), Bend (5.3),
  and save and reload (6).
- A splitter (a Datapath FX4 or a 4K-to-2×2 box) needs **Combine output** (#197), which isn't
  built yet: don't plan on one for this session.

**The app's window ends up on a projector**: drag it back to the control monitor, or start
it with only the control monitor connected and then plug the projectors in. Then choose each
Mapping's screen again from **View > Projector window**.

**A projector window is on the wrong projector** (after a cable or Windows moved the displays):
choose its screen again from **View > Projector window**; **Identify screens** shows which is
which. With identical projectors, a window whose screen is missing can land on another
projector's screen (#350).

**Projector windows don't open at all**: the Mapping says why in its Parameters. Headless runs
and macOS have no projector windows (Windows only for now). As a last resort, each Mapping
also sends its picture over Spout under its **sender** name, for another app to show.

## 10. The checklist of what's never been checked

Everything shipped for Mapping and not yet tried on real projectors, from the 0.2.17 and 0.2.18
release notes' "Not checked yet", and #64's phase plan ("show check with two real projectors",
"anything the phase 1 show check turns up in pinning blended projectors"). Each points at its
step above.

| Feature | Shipped | Step | Checked? |
|---|---|---|---|
| Projector window per Mapping, on its own screen, at the screen's refresh (#67) | 0.2.x | 2, 6 | |
| Test card per Mapping: name and size (#68) | 0.2.x | 3.1 | |
| Edit on the output: outlines and handles (#68) | 0.2.x | 3.3 | |
| **Crosshair** on the output at the selected point (#317) | 0.2.18 | 3.3, 5.2 | |
| **Typed corners**: the Point section, px (#318) | 0.2.18 | 3.3, 5.2 | |
| **Blend helper** in projector px, preview, **Fit overlap**, **Fit canvas** (#303) | 0.2.17 | 4.1 | |
| **Blend check** white, grey, black (#304) | 0.2.17 | 4.2 | |
| Soft edges: **Blend gamma** (and R G B), **Black level**, luminance, power (#70) | 0.2.x | 4.3 | |
| Three projectors: a middle projector soft on both sides | (this patch) | 4 | |
| **Keystone**: drag, nudge, Ctrl+Z, Reset frame, OSC (#305) | 0.2.17 | 5.2 | |
| **Keystone saved in the patch** and mapping files (#314) | 0.2.18 | 6 | |
| **Bend**: L R T B, Cylinder, Barrel, Straight, OSC (#307) | 0.2.17 | 5.3 | |
| Corner pins: drag, nudge, snap, weld, OSC (#65, #66, #68) | 0.2.x | 5.1 | |
| Mapping files: Save, Load | 0.2.x | 6 | |
| Projector window comes back after a cable is unplugged | 0.2.x | 6 | |
| Camera-assisted mapping, stage 1 (#341–#344), optional | not yet | 7 | |

### Known gaps going in

- The released exe keeps **no log file** (#347): run from source with step 2's command.
- A projector window **stretches a Mapping whose size isn't its screen's**, with no warning
  (#346): check sizes with `tools\list_displays.py --expect …`, and look for soft text on the
  test card (3.1).
- With identical projectors, a window whose screen goes missing can open on **another
  projector's screen** (#350): step 6's unplug test checks it.
- The **canvas view** (#290), every Mapping's parts and overlaps in one pane, isn't built: the
  blend helper's preview and the patch's Wall Viewer stand in.
