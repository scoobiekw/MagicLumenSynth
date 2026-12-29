# Geometry: mirrors, tiles and edges

`patches/geometry.json` · **File > Open patch > Pictures and effects > Geometry: mirrors, tiles and edges** · [All guides](README.md)

## What it teaches

**What the Geometry module does to a picture**: mirrors, tiles, turning round a point, squeezing,
and what fills in past the picture's edge. One source goes into five Geometry modules, each set
to show one thing.

What to look for: the **Source** Viewer, then five Viewers to its right:

| Viewer | What you see |
|---|---|
| **Quad mirror** | the top-left quarter of the source folded into all four corners: symmetric both ways |
| **Tiles, mirrored** | four by four tiles, each the mirror of its neighbor, with no seams |
| **Spin off-center** | the source shrunk and turning round a point up and to the left of the center, the space round it filled with copies |
| **Stretch, clamped edges** | the source squeezed into a narrow band that slides left and right; outside it, its edge columns smear out as stripes |
| **Sliding mirror** | a fold line down the middle; the picture slides through it, so the reflection changes while the fold stays put |

## How it's built

```
Source A (Pattern, circles) ─phase─► Source (Interference, two lines) ──┬──► Quad mirror (Geometry) ──► Viewer
Source B (Pattern, circles) ─phase─►                                    ├──► Tiles, mirrored ──► Viewer
                                                                        ├──► ... (five in all)
```

| Geometry | Settings |
|---|---|
| **Quad mirror** | Mirror quad |
| **Tiles, mirrored** | Tiles 4, Edge mirror |
| **Spin off-center** | Pivot (0.25, 0.3), Scale 0.6, Spin 0.25 turns a bar, Edge repeat |
| **Stretch, clamped edges** | Scale X 0.35, Flip H, Edge clamp; Position X on a sine LFO over 4 bars, Depth 0.2 (−0.4 to 0.4) |
| **Sliding mirror** | Mirror left to right, Edge mirror; Position X on a sine LFO over 8 bars, Depth 0.25 (−0.5 to 0.5) |

The source: two Patterns of circles, centered off to the left (−0.3, −0.12) and (−0.1, 0.15),
into Interference with two spectral lines (532 and 633 nm). Their phases' difference makes
curved fringes across the whole frame.

## Why it's built that way

- **A lopsided source.** A mirror or a tile only shows if the picture isn't already symmetric.
  The two ring centers sit off to the left, at different heights, so the source has no
  symmetry, and every fold or repeat in the Viewers is the Geometry's doing. The fringes also
  fill the whole frame, so there's no empty edge to hide what an edge mode does.
- **Two spectral lines** (green and red) instead of white light: the fringes stay sharp and
  colored right across the frame, where white light would wash out to white away from the
  centers.
- **The Geometry order**: position, then rotate (and spin), then scale, about the pivot; then the
  mirror fold, tiling, flips, the crop, and last the edge mode for whatever falls outside what the
  crop leaves. So:
  - **Spin off-center** turns round its **Pivot** (0.25, 0.3: frame-relative, from the top
    left), not the center. **Scale** 0.6 shrinks the picture so its edges come into view, and
    **Edge repeat** fills the space with copies, so you can see the turning frame.
  - **Sliding mirror** moves Position X *before* the fold, so the picture slides while the fold
    line stays still.
- **The edge modes** say what is shown past the picture's edge: black (the default), clamp (the
  last row or column repeated), repeat (copies) and mirror (reflections). Each Viewer uses the
  one that suits it: mirror for seamless tiles, clamp for the smear, repeat for the copies.
- **Edge zoom**, which no Viewer here uses, never shows an edge: pan or turn past it and the picture
  zooms in as far as it must, and back out again. A full turn of a wide picture zooms in and out twice.
- **Spin is in turns per bar**: Geometry's Spin follows the master clock, so the turn keeps time
  with the music. Position X's LFOs are synced too.

## Try this

- On **Tiles, mirrored**, set Edge to repeat: each tile is now a plain copy, and the seams
  between them show.
- On **Spin off-center**, set Pivot to (0.5, 0.5): the turn moves back to the center. Then try
  Edge black: the turning frame floats on black.
- On **Quad mirror**, set Mirror to quad flipped: the same four-way mirror, each quarter turned
  round, so the source's top-left corner meets at the center and its middle sits in the corners.
- For a kaleidoscope, wire a **Kaleidoscope** after Geometry: it has taken over Geometry's old
  kaleidoscope mirror, with its own center, turn and zoom, and the picture moving under it.
- On any of them, set **Weight** to 1 s, then change Position or Scale by hand: the change
  starts slowly, eases in and keeps its momentum, as if the picture had mass.

## With what's new

- **Presets.** Each of the five is one Geometry's settings, the natural thing to keep as a
  **Preset** and recall onto any Geometry.
- **The built-in Layer FX Group** has a Geometry inside, with Controls for X, Y and Scale already
  chosen: placing it after the source shows how a Group picks the few parameters worth playing.
