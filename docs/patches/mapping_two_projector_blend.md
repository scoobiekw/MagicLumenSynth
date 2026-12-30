# Mapping: two projectors, edge-blended

`patches/mapping_two_projector_blend.json` · **File > Open patch > Projection mapping > Mapping: two projectors, edge-blended** · [All guides](README.md)

## What it teaches

**An edge blend**: one wide picture across two projectors, the way a two-projector wide screen
is set up. The canvas is 3000 × 1080. Each projector is 1920 × 1080, so side by side they would
be 3840 wide: placed so that they overlap by 840 px in the middle, they cover exactly 3000.
Where they overlap, both throw light on the same part of the wall, so each one fades out across
the overlap (its **soft edge**) and the two fades add up to even light.

What to look for: **Left projector** and **Right projector** each show their part of the canvas,
dark towards their inner edge. **Wall: both projectors added** puts the two back side by side
and adds them, as the wall does with two projectors' light: it is the **Canvas** again, with no
seam and no bright band in the middle. Young's fringes sweep back and forth across the overlap,
so you can watch them cross from one projector to the other.

The **Outputs** window opens on **All outputs**, which shows both projectors' viewports over the
Fringes picture at once, each outlined in its Viewport Out's color: the band where they overlap is
the blend, striped (an **Overlap**); a part no projector shows would be dimmed (a gap).
Click one to pick that Viewport Out; double-click it to open it and fit it.

## How it's built

```
Source A ┐                       ┌► Left projector (Viewport Out)  ─► Left on the wall (Geometry)  ┐
Source B ┴► Fringes (Interference)┤                                                                ├► Wall (Mixer, add)
                                 └► Right projector (Viewport Out) ─► Right on the wall (Geometry) ┘
```

| Module | Settings that matter |
|---|---|
| **Source A, Source B** (Pattern) | circles, Spacing 0.02, either side of the center; an LFO swings Source B's Offset X, so the fringes sweep across the overlap |
| **Fringes** (Interference) | laser, 532 nm, Exposure -1.5, so the brightest fringe stays below full white |
| **Left projector** (Viewport Out) | Width 1920, Height 1080, sender "Left projector"; one surface: Viewport 0 to 0.64 of the canvas across, the whole of the output, Soft right 43.75 % |
| **Right projector** (Viewport Out) | the same, sender "Right projector"; Viewport 0.36 to 1, Soft left 43.75 % |
| **Left / Right on the wall** (Geometry) | Position X -0.18 and +0.18: each Viewport Out's 1920 px picture, centered on the canvas, moved 540 px to its side |
| **Wall** (Mixer) | Mode add, Crossfade 0.5 (both at full) |

The numbers: 0.64 × 3000 = 1920, so each Viewport Out shows its 1920 px of canvas one to one, with no
scaling. The overlap is 0.64 − 0.36 = 0.28 of the canvas, 840 px, and a soft edge is a share of
the surface's viewport: 840 ÷ 1920 = 43.75 %.

## Why it's built that way

- **One Viewport Out per projector.** A Viewport Out drives one projector, at the projector's own size
  (Width, Height): the canvas can be any size, and each Viewport Out takes its part of it. Each sends
  its own Spout or Syphon picture, or opens a **Projector window** on a screen of its own (View
  > Projector window).
- **The blend helper made the surfaces.** In the Outputs window, **Blend helper** with both
  Viewport Outs checked, Across 2, Down 1 and **Fit overlap** finds the 840 px overlap that keeps the
  picture's shape on this canvas; **Blend** sets each one's viewport and soft edges. Only
  the sides they share are soft; the outer edges stay hard. The helper's preview draws each
  Viewport Out's part of the canvas, and says when an overlap would stretch the picture.
- **Soft edges dim the light, not the picture's coverage.** Across the overlap the left
  projector's light falls from all of it to none, through the **blend curve**, and the right's
  rises the same way. At the default curve (Blend luminance 0.5, Blend power 1) the two always
  add to 1: halfway across, each throws half.
- **Exposure below white.** A projector can't send more than full white. If the canvas were
  brighter than that, each projector would clip its own half, and in the overlap the two
  clipped halves would add to more light than the canvas has. Keeping the fringes under white
  means the overlap matches.
- **A Wall you can see without projectors.** Two Geometries put each Viewport Out's picture where
  its projector lands, and a Mixer in add sums the light, as the wall would. Without it, the
  patch would only show two dimmed halves; with it you can check the blend on one screen. On a
  real rig, the wall itself does this: you don't need these three modules. The Wall is set up
  for the patch's own 3000 × 1080 canvas: at another Canvas size (Edit > Canvas size) its
  Geometries no longer line up, and it shows a seam the projectors wouldn't.
- **Keystone and Bend are left flat.** The patch's projectors are imaginary, so nothing needs
  correcting: each surface fills its output, with no keystone and no mesh. On a real rig, reach
  for them in this order. **Keystone** (Keystone in the Outputs window's Output view) is for a whole
  projector that sits off-axis or gets knocked: drag the four corners of its frame, and every
  surface and mask on that Viewport Out follows by one perspective correction, so the blend between
  them stays where it was. **Bend** (Bend % L R T B in the Mesh section, with the Cylinder and
  Barrel presets) is for a screen that isn't flat: it bows a surface's edges into arcs and lays a
  smooth mesh across it, which you can fine-tune point by point. Corner pins come first, then
  Keystone for a projector that moves, then Bend for the curve of the screen.
- **A large overlap.** 840 px is more than most rigs use (10 to 20 % is usual), because it is
  what fits two 1920 projectors onto 3000 px. A wider overlap hides small differences between
  the projectors better; a narrower one keeps more of each projector's pixels.

## Try this

- Select **Left projector**, and in its Parameters turn **Blend luminance** up to 0.7: the
  Wall's middle gets brighter than the rest, a bright band. Turn it down to 0.3: a dark band.
  Put it back to 0.5.
- Raise **Blend power** to 3 on both Viewport Outs: the fades get steeper in the middle and flatter
  at the ends. The Wall stays even (the two still add up), but on real projectors that don't
  line up perfectly, a steeper curve can make the misalignment easier or harder to see. On one Viewport Out alone
  the two fades no longer match, and the Wall shows a band.
- Set **Blend check** to white on both Viewport Outs (Check in the Outputs window head): each shows
  flat white through its soft edges, and the Wall shows one even field. Now turn Blend luminance
  up again: the band shows plainly, with nothing else in the way.
- Turn on **Test card** on both Viewport Outs (T in the Outputs window): each projector shows a grid,
  circles and its name and size, for lining the two up on a wall.
- Turn on **Edit** (E): each surface's outline and corner handles are drawn into its output.
  Drag a corner of the right projector's surface in the Outputs window: on a real rig, this is
  how you pin the picture to where the projector actually lands.
- Select **Left projector** and, in the Outputs window's **Output** view, press **Keystone**: a
  dashed frame with four handles sits on the output's corners. Drag its top-left handle right and
  down, as if the projector had been knocked: the surface's corner pin follows, and the Left
  projector's picture leans with it (the Wall shows the seam it would make). Ctrl+Z undoes the
  whole drag; **Reset frame** puts the frame back on the corners without moving anything.
- Still on **Left projector**, in the Mesh section type **Bend % L R T B** of -10 -10 -15 -15 (each
  field bends as you leave it): the picture's edges bow inward, its corners stay put, and a smooth 8 × 8 mesh
  appears in the pane, ready to fine-tune. A positive bend bows the edges outward, past the
  output's edge, where they are cut off: on a curved screen, pin the corners a little inside the
  output first. **Straight** flattens it again.
- With two projectors connected, open **View > Projector window** for each Viewport Out on its own
  screen. Point them so their pictures overlap by about 840 / 1920 of their width, and fine-tune
  with the corner pins. If the overlap looks darker than the rest, raise **Blend gamma**; if
  it looks gray where the picture is black, raise **Black level**.
- In the blend helper, type an overlap of 384 px (20 % of a projector): the preview says each
  Viewport Out now takes 1667 px of the canvas and stretches it to its 1920, so on the wall the
  picture shows 115 % as wide as it is. **Fit canvas** offers the canvas that would keep its shape
  (3456 × 1080: two 1920 projectors overlapping by 384 px); Fit overlap goes back to 840 px. If
  you press Blend at 384 px anyway, the Wall no longer lines up either: its Geometries are set for
  an 840 px overlap. **Undo** in the Outputs window (Ctrl+Z), once with each Viewport Out shown, brings its surfaces back.

## With what's new

- **Mapping files.** Once the corner pins match a real wall, **Save** in the Outputs window keeps
  the calibration (and its blend parameters) as a mapping file, so another patch can load the
  same projector setup.
- **A Group for the Wall.** The two Geometries and the Mixer could be one Group, "Wall preview",
  in the Group library, to drop after any pair of Viewport Outs.
