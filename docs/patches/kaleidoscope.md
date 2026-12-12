# Kaleidoscope

`patches/kaleidoscope.json` · **File > Open patch > Kaleidoscope** · [All guides](README.md)

## What it teaches

**A chain of Effects, one stage at a time**, and **Phase into Interference**. Two Patterns make
white-light fringes; Color turns them; Geometry folds them into a kaleidoscope. A Viewer on each
stage shows what that stage adds, so you can read the chain from left to right.

It also teaches **LFOs synced to the master clock**: each of the four LFOs lasts a number of
bars, so tap a tempo (or let Link lead) and the whole patch speeds up or slows down with it.

What to look for: **Fringes** shows soft, pastel interference colours where the two patterns
differ slowly, fading to white where they differ fast. **Colour** shows the same fringes
saturated, their hues turning once round the colour wheel every 8 bars. **Kaleidoscope** folds
them into a turning star whose number of segments drifts up and down over 16 bars.

## How it's built

```
Spiral (Pattern, wavy lines) ─phase─► Fringes (Interference, white) ──► Colour (Color) ──► Kaleidoscope (Geometry) ──► Video Out
Rings (Pattern, circles)     ─phase─►       beam A, beam B
```

| Module | Settings that matter | LFO |
|---|---|---|
| **Spiral** (Pattern) | wavy lines (despite its name), Spacing 0.03, Spin 4°/s | |
| **Rings** (Pattern) | circles, Spacing 0.03, Offset X 0.1 | Offset X, sine, 2 bars, Depth 0.1: the rings' centre slides between −0.1 and 0.3 |
| **Fringes** (Interference) | Light white, nm per cycle 300 | |
| **Colour** (Color) | Saturation 1.8, Contrast 1.2 | Hue shift, rising saw, 8 bars, Depth 1: once round the wheel |
| **Kaleidoscope** (Geometry) | Mirror kaleidoscope, Segments 8, Spin 0.05 turns/bar, Scale 0.9, Edge mirror | Segments, triangle, 16 bars, Depth 0.4: between about 2 and 14 |

## Why it's built that way

- **Phase into the beams, not the picture.** Interference makes fringes from the *difference*
  between two phases: at each pixel, Phase A minus Phase B, times nm per cycle, is a path
  difference in nanometres, and the Light gives that path difference a colour. A Pattern's
  Picture carries brightness only (its phase is 0), so it would light a beam without moving
  any fringe. The Phase output carries the pattern's count of lines at each pixel, which is
  what makes the fringes follow the shapes.
- **White light** shows the interference colours (the ones a soap film or oil on water has):
  bright where the path difference is small, then the colours' orders, washing out to white
  where the path difference passes the light's coherence length. A laser would give endless
  black and green fringes instead.
- **nm per cycle 300.** Each line of difference between the patterns counts as 300 nm of path.
  Smaller, and more of the picture stays in the first, most coloured orders; larger, and the
  fringes crowd and wash out sooner.
- **Color after Interference**: interference colours are pale by nature, so Color saturates
  them (1.8) and adds contrast before they are mirrored, and its Hue shift moves through colours
  the physics alone wouldn't give.
- **Geometry last**, because a kaleidoscope multiplies whatever comes in: mirror the finished
  picture, and every change upstream shows in every segment.
- **Edge mirror** on the Kaleidoscope, so where Scale 0.9 shows past the picture's edge it is
  filled with a reflection, not black.
- **Synced LFOs.** The hue walk (8 bars), the segments (16 bars) and the rings' slide (2 bars)
  are musical lengths, so each change lands on a bar line, and the patch follows the tempo.

## Try this

- Tap a tempo in the **Master clock** pane (or press its tap button in time) twice as fast, and
  watch every LFO double its speed.
- Wire **Rings' Picture** (not its Phase) into Fringes' beam B instead. The fringes now follow
  Spiral's lines alone, and only where Rings draws a line: a picture gives the beam brightness
  and coverage, but no phase.
- Set the Fringes' **Light** to laser: the soft colours become sharp, high-contrast fringes of
  one colour, all the way out.
- Unplug both beams. With nothing in Path or the beams, Interference draws straight tilt
  fringes (Fringe spacing of them across the picture): what the patterns were bending.
- Rewire the chain as Fringes → Kaleidoscope → Colour. The picture is the same: Color works on
  each pixel alone and Geometry only moves pixels, so these two can go in either order. A
  Mixer or a Feedback can't swap places so freely.

## With what's new

- **A Group per stage, or one for the chain.** Spiral, Rings and Fringes are the same shape as
  the built-in **Fringes** Group (two Patterns' phases into Interference): place that from the
  Group library and Swap it for **Rings** or **Spirals** to change the source under the same
  Colour and Kaleidoscope.
- **Feedback** after the Kaleidoscope, in Copies, would repeat the star inside itself, zoomed,
  a natural next step for a kaleidoscope.
