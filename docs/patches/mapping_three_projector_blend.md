# Mapping: three projectors, edge-blended

`patches/mapping_three_projector_blend.json` · **File > Open patch > Projection mapping > Mapping: three projectors, edge-blended** · [All guides](README.md)

## What it teaches

**A three-projector edge blend**: one wide canvas across three projectors in a row. The patch is
the starting point for a session with real projectors ([the run sheet](../projector-test-plan.md)).
The canvas is 5184 × 1080. Each projector is 1920 × 1080, and neighbors overlap by 288 px (15 %
of a projector, a usual overlap): 3 × 1920 − 2 × 288 = 5184. So every projector shows its part of
the canvas one to one, with square pixels. The **middle projector** is the new case beside the
[two-projector patch](mapping_two_projector_blend.md): it is soft on both sides, and hard at the
top and bottom.

The picture is made to judge a blend by:

- a **gray ramp**, white at the top to black at the bottom: every overlap crosses every gray.
  A blend that is right at white but wrong in the grays (a projector that doesn't follow sRGB)
  shows as a band that comes and goes down the ramp;
- a **grid** in cyan, 108 canvas px square: its lines must run straight through each overlap,
  with no doubled or broken line, where two projectors draw the same line;
- **circles** in magenta, centered: they stay round across all three projectors only if the
  pixels are square. An oval means the canvas, the overlap or a projector's mode is off.

What to look for: **Left**, **Middle** and **Right projector** each show their part, fading
towards each shared edge. **Wall: three projectors added** puts the three back where they land
and adds them, as the wall does: it is the **Canvas** again, with no band at either overlap.

## How it's built

```
Ramp (Pattern) ─► Gray ramp (Color) ┐                ┌► Left match   ─► Left projector   ─► Left on the wall   ┐
Grid (Pattern) ─────────────────────┼► Test picture ─┼► Middle match ─► Middle projector ─► Middle on the wall ├► Left + middle, Wall (Mixers, add)
Circles (Pattern) ──────────────────┘  (Compositor)  └► Right match  ─► Right projector  ─► Right on the wall  ┘
```

| Module | Settings that matter |
|---|---|
| **Ramp** (Pattern) | lines, Angle 90, Spacing 0.416667 (two canvas heights), Offset Y -0.104167 (half a canvas height): half of one line's profile runs from the top edge to the bottom |
| **Gray ramp** (Color) | Gain G 0, Gain B 0, Saturation 0: the Ramp's Phase, as gray |
| **Grid** (Pattern) | square grid, Spacing 0.020833 (108 px), Weight 0.06, color #00c8ff |
| **Circles** (Pattern) | circles, Spacing 0.104167 (540 px), Weight 0.04, color #ff40c0 |
| **Test picture** (Compositor) | the three in alpha, the ramp at the bottom |
| **Left / Middle / Right match** (Color) | neutral: one per projector, to match its brightness (Value) and color (Gain R G B, Gamma) to the others |
| **Left / Middle / Right projector** (Viewport Out) | Width 1920, Height 1080, sender its name; one surface: Viewport 0–0.37037, 0.314815–0.685185 and 0.62963–1 of the canvas across, the whole output; Soft right 15 % (left), Soft left and right 15 % (middle), Soft left 15 % (right) |
| **… on the wall** (Geometry) | Position X -0.314815, 0 and +0.314815: each Viewport Out's 1920 px picture, centered on the canvas, moved 1632 px to its side |
| **Left + middle**, **Wall** (Mixer) | Mode add, Crossfade 0.5 (both at full) |

The numbers: each projector takes 1920 ÷ 5184 = 0.37037 of the canvas, and starts 1632 px
(1920 − 288) after the last. The overlap, 288 px, is 15 % of a projector, and a soft edge is a
share of the surface's viewport: 288 ÷ 1920 = 15 %.

## Why it's built that way

- **The blend helper made it.** In the Outputs window, **Blend helper** with the three Viewport Outs
  checked, **Across** 3, **Down** 1, **Overlap px ↔** 288 and **Blend** gives these surfaces.
  On this canvas **Fit overlap** finds 288 px, and at 288 px **Fit canvas** finds 5184 × 1080:
  the preview shows no stretch. On a real rig, measure the overlap the projectors actually
  have, type it, press **Fit canvas** (it sets the canvas to that size at once), then **Blend**.
- **15 %, not the two-projector patch's 44 %.** 10 to 20 % is usual. A wider overlap hides
  differences between projectors better; a narrower one keeps more of each projector's pixels.
  Here the canvas was picked to fit the overlap, not the overlap to fit the canvas.
- **A ramp, not only flat fields.** **Blend check** (Check in the Outputs window head) gives the
  flat white, gray and black a blend is set on. The ramp shows every gray at once, for the
  case Blend check's one gray can miss: **Blend gamma** set for white but wrong for the grays.
- **Color lines.** Cyan and magenta lines in an overlap come from two projectors at once. If
  they line up but show color fringes, one projector's convergence is off, not the pin.
- **A match Color per projector.** Real projectors differ in brightness and color, unmatched
  ones most of all. Match them in each projector's own menu first (picture mode, color
  temperature, brightness), then fine-tune here: lower the brighter projectors' **Value** to
  the dimmest one's, and trim **Gain R G B** for a color cast. A Color before the Viewport Out
  changes only that projector's picture, so the soft edges still add up.
- **Nothing passes white.** Each layer is drawn over the last (alpha), so no pixel is brighter
  than white, and each projector's half of the overlap adds back to the canvas exactly.
- **A Wall you can see without projectors**, as in the two-projector patch: three Geometries and
  two add Mixers sum the light as the wall would. It is set up for this 5184 × 1080 canvas only;
  at another Canvas size its Geometries no longer line up. On a real rig you don't need it.
- **Flat, and no keystone.** The projectors are imaginary, so each surface fills its output. On
  real projectors: corner pins first, then **Keystone** for a projector that sits off-axis or
  gets knocked, then **Bend** for a curved screen (the two-projector guide says how each works).

## Changing it for your projectors

- **Two projectors**: delete **Right projector**, **Right match**, **Right on the wall** and
  **Right projector (1920 x 1080)** (the Viewer). In the blend helper, check Left and Middle,
  set Across 2, and type your overlap. Press **Fit canvas**, then **Blend**. The Wall no
  longer lines up (ignore it, or delete it).
- **Another resolution, all three the same**: set every Viewport Out's **Width** and **Height** to
  the projectors' native size, then redo the blend helper with your overlap: **Fit canvas**,
  then **Blend**.
- **Unmatched projectors** (different resolutions): set each Viewport Out's Width and Height to its
  own projector's. In a single row or column, the blend helper then sizes each projector's part of
  the canvas by its own pixels, so the picture keeps its shape. If their pixels aren't the same size
  on the wall, type each picture's measured size in **On the wall**, in one unit such as cm; the
  overlap is then in that unit too.
- **A splitter** (a 4K-to-quad-1080p wall controller, or a Datapath FX4 or Matrox
  TripleHead2Go): use [Mapping: three projectors through a 4K quad
  splitter](mapping_quad_splitter_three_projectors.md).

## Try this

- Turn on **Test card** (T in the Outputs window) on each Viewport Out: each shows a grid, circles and
  its own name and size, to tell the three apart on the wall.
- Set **Blend check** to gray on all three: the Wall is one even gray. Select **Middle
  projector** and raise **Blend luminance** to 0.6: two bright bands, one at each of its edges,
  since it shares both. Put it back to 0.5.
- Raise **Blend gamma** to 1.4 on the middle projector only, with Blend check off: on the Wall
  both its overlaps darken, from the top of the ramp down to where it is too dark to see. Here
  the patch's imaginary projectors follow sRGB exactly, so the band is the same share at every
  gray. Real projectors often don't, and then a band shows at some grays and not at others.
  That's what the ramp is for. Put it back to 1.
- In the blend helper, type an overlap of 384 px (20 %): the preview says each Viewport Out now
  stretches its part, and reads **Fit canvas: 4992 × 1080**. Don't press Fit canvas or Blend
  here: Fit canvas would resize the canvas at once, and the Wall only lines up at 5184 × 1080.
  Type 288 again (or press **Fit overlap**) to go back.
- Select **Right projector**, press **Keystone** in the Output view, and drag a corner as if the
  projector were knocked: the Wall shows the seam it makes at the right overlap. **Reset frame**
  and Ctrl+Z put it back.
- With projectors connected, open **View > Output on a screen** for each Viewport Out on its own screen
  (**Identify screens** numbers them), and follow [the run sheet](../projector-test-plan.md).

## With what's new

- **A Group for the Wall.** The three Geometries and two Mixers could be one Group, "Wall preview
  (three)", in the Group library.
- **All outputs**, which the **Outputs** window opens with, draws every Viewport Out's part of the canvas and
  each overlap, with no extra modules.
