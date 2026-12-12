# Magic Moire Studio

`patches/magic_moire_studio.json` · **File > Open patch > Magic Moire Studio** · [All guides](README.md)

## What it teaches

**Moire from two pattern layers**, the idea Magic Moire Studio is built on: two sets of lines,
each simple, drawn over each other, make a third, larger pattern that neither has. That third
pattern is the beat between the two: where their lines fall in step it is light, where they fall
out of step it is dark. The smallest change to one layer (a degree of turn, a percent of
spacing) moves the beat a long way.

It is also the shortest patch, so it's the place to learn the node graph: two sources, one
Mixer, an Output and a Viewer.

What to look for: Viewer 1 shows a radial fan (Layer A) and wavy lines (Layer B), both white,
turning in opposite directions. Watch the larger shapes that sweep across where they overlap:
those are the moire.

## How it's built

```
Layer A (Pattern, radial) ──► Blend (Mixer, alpha) ──► Live output (Video Out, "Magic Moire Studio")
Layer B (Pattern, wavy)   ──►                     └──► Viewer 1
```

| Module | Settings that matter |
|---|---|
| **Layer A** (Pattern) | radial, 36 lines round the centre, Spin 4°/s, white |
| **Layer B** (Pattern) | wavy lines, Spin −6°/s, Offset X 0.056, white |
| **Blend** (Mixer) | mode alpha, Crossfade 0.5 |
| **Live output** (Video Out) | sender "Magic Moire Studio" |

The canvas is 1920 × 1080. Spacing (0.0389) is in units of the canvas's long side, so the
lines are the same share of the picture at any canvas size.

## Why it's built that way

- **Two Patterns into a Mixer, and nothing else**, because that is what Magic Moire Studio's
  default screen is: two pattern layers blended. The patch is drawn frame for frame like the
  Studio (a test compares them), so it doubles as the map from the Studio to MagicLumenSynth.
  `patches/README.md` has the table from each Studio setting to its parameter here.
- **The Mixer's Crossfade at 0.5.** The Mixer's crossfade follows Resolume's curve: 0 is A
  alone, 1 is B alone, and the middle shows both at full. Moire needs both at full.
- **Spins in opposite directions** (4 and −6°/s): the angle between the layers changes all the
  time, so the moire never stands still. Spin is a rate parameter: the host adds it up into a
  position, so changing it never makes the picture jump.
- **White lines on a dark Viewer.** The Studio draws black lines on white; a Viewer's background
  is dark, so the patch draws white. Layer B draws wavy lines instead of the Studio's radial
  ones, so the two layers are different shapes and the moire is easier to see.
- **Video Out** sends the Blend to other apps (Resolume, OBS) under the Studio's sender name, so
  a setup that took the Studio's picture takes this one unchanged.

## Try this

- Set Layer B's **Spin** to 0. The angle between the layers now changes at 4°/s instead of 10°/s,
  and the moire slows to match: the moire's speed is the difference between the spins.
- Change Layer B's **spacing** from 0.0389 to 0.040. A 3% change makes a moire several times
  coarser.
- Change the Blend's **mode** to xor, then intersect. Xor keeps where exactly one layer has a
  line, with holes where both do; intersect keeps only where both do. Each shows the moire as a
  different shape of the same overlap.
- Set Layer B's **pattern** to radial, and its colour and Layer A's to `#000000`: that is the
  Studio's own default look (the Studio's canvas is 2160 × 2160: start the app with
  `--size 2160x2160`, or set the patch file's `canvas`).

## With what's new

The two Patterns and the Mixer could be one Group with Controls for each layer's spin and
spacing and the Blend's mode: the Studio's whole screen as one box, saved to the Group library
and placed into any patch.
