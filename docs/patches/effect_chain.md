# Effect chain: moire from a turned copy

`patches/effect_chain.json` · **File > Open patch > Pictures and effects > Effect chain: moire from a turned copy** · [All guides](README.md)

## What it teaches

**Moire from one pattern and a copy of it.** You don't need two different patterns: take one
set of fine rings, make a copy turned 2° and scaled 4%, and lay the two over each other. Where
the copy's rings fall between the original's, the overlap is dense; where they fall on top, it
is open. The result is a large, slow pattern, the moire, that moves a long way when the copy
moves a little. It is how a moire is made with two printed transparencies.

It also teaches the **Effect chain**: Geometry, the Mixer and Color each take a picture and give
one back, so they chain in any order, and every Effect has a **Mix** that blends its result
with what came in.

What to look for: the Viewers from left to right are the rings, the turned copy, the moire, and
the moire graded in dark blue and pink. In the third Viewer, the moire's broad rings and curves
slide and change shape while the fine rings themselves hardly move.

## How it's built

```
Lines (Pattern, circles) ──────────────────────► Xor (Mixer, xor) ──► Grade (Color) ──► Video Out
                     └──► Turned copy (Geometry) ──►      (b)
```

| Module | Settings that matter |
|---|---|
| **Lines** (Pattern) | circles, Spacing 0.012 (fine), Weight 0.5 (lines as wide as the gaps) |
| **Turned copy** (Geometry) | Rotate 2°, Scale 1.04, Position X 0.02; LFOs on Position X (8 bars) and Scale (16 bars) |
| **Xor** (Mixer) | mode xor, Crossfade 0.5 |
| **Grade** (Color) | Saturation 0, Tint A `#002244`, Tint B `#ff66aa`, Tint amount 1; an LFO on Mix (4 bars) |

The LFOs:

- **Position X**: a sine over 8 bars, Depth 0.03 of its −1 to 1 range: the copy slides between
  about −0.04 and 0.08.
- **Scale**: a sine over 16 bars, Depth 0.013 along Scale's log curve: about 0.98 to 1.10.
- **Mix**: a sine over 4 bars, Depth 0.5, round Mix's default of 1. The swing is clamped at 1,
  so the grade is full for half the cycle and fades to half (0.5) for the other half.

## Why it's built that way

- **One Pattern, wired twice.** The original goes straight into the Mixer's A, and through
  Geometry into B. A wire can fan out from one output to any number of inputs, so both sides of
  the moire come from the same lines, and any change to Lines (spacing, weight) reaches both.
- **Geometry for the copy** rather than a second Pattern: a second Pattern would have its own
  settings to keep in step; a Geometry copy can't drift away from the original, and Rotate,
  Scale and Position are exactly a transparency laid on another.
- **Small numbers.** Moire magnifies the difference between the layers. A 2° turn of rings 0.012
  apart makes features many times that spacing; at 20° the moire would be as fine as the rings.
- **Xor** keeps where exactly one layer has a line, with a hole where both do. With lines as
  wide as their gaps (Weight 0.5), xor turns "in step" into solid and "out of step" into
  stripes, which shows the moire at full contrast. Alpha would only lay one over the other.
- **Slow, synced LFOs** (8 and 16 bars): the moire moves a long way for a small change, so the
  LFOs are small and slow, and synced so the movement lands with the music.
- **Color's Mix** shows that every Effect has a wet/dry control: 1 is the full grade, 0 the
  plain moire passing through. The LFO on Mix fades the grade in and out without touching the
  grade's own settings.

## Try this

- Set the Turned copy's **Rotate** to 0. Scale and the slide still make a moire, since the
  copy's rings are a little wider apart and off-center. Then take its Scale LFO off and set Scale
  to 1: only the slide is left. Each change to the copy is a different moire.
- Set Grade's **Mix** to 0.5. The LFO then swings it the whole way, from the plain moire (0) to
  the full grade (1), instead of resting at 1 half the time.
- Change the Xor's **mode** to difference and to intersect, and compare which shows the moire
  most clearly.
- Change Lines' **pattern** to lines or square grid: the same turned copy makes a different
  moire for every pattern.

## With what's new

- **A Group**: Lines, Turned copy and Xor make one idea, "a moire from one pattern". As a Group
  with Controls for Rotate, Scale and Lines' spacing, it could be saved to the Group library and
  placed in any patch.
- **Feedback**: a Feedback module after the Xor (Trails, a slow decay) would leave the moire's
  past positions behind it as it slides, a good first look at Feedback and at module History.
