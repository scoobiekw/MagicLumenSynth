# Color: six grades of one picture

`patches/color_grades.json` · **File > Open patch > Pictures and effects > Color: six grades of one picture** · [All guides](README.md)

## What it teaches

**What the Color module does**, one technique at a time. One picture, a photoelastic disc in
white light (coloured rings and a dark cross), goes into six Color modules side by side. Each
is set to show one technique; compare each Viewer with the others, and with what the disc
looks like ungraded (any Color's Mix at 0 shows it).

What to look for:

| Viewer | What you see |
|---|---|
| **Duotone** | the disc in two colours only: its darks dark purple, its lights gold |
| **Posterize** | flat bands of colour with hard edges, like a screen print |
| **Threshold** | pure black and white; the white shapes grow and shrink, and vanish for part of each 2 bars |
| **Channel swap** | the same light and dark, the colours changed places |
| **Levels** | a harder, darker picture: the dark cross wider, the colours deeper |
| **Hue cycle** | the disc's colours turning round the colour wheel once every 4 bars |

## How it's built

```
Point load (Pattern) ─phase─► Photoelastic disc (Polarizer) ──┬──► Duotone (Color) ──► Viewer
                                                              ├──► Posterize (Color) ──► Viewer
                                                              ├──► ... (six in all)
```

| Color | Settings |
|---|---|
| **Duotone** | Saturation 0, Tint A `#1a0033`, Tint B `#ffcc66`, Tint amount 1 |
| **Posterize** | Posterize 4 (four levels per channel), Saturation 1.4 |
| **Threshold** | Threshold on, Threshold level 0.7, with a sine LFO over 2 bars, Depth 0.15: the level swings 0.55 to 0.85 |
| **Channel swap** | Channel swap brg |
| **Levels** | In black 0.25, In white 0.75, Levels gamma 0.6, Out black 0.05 |
| **Hue cycle** | Saturation 1.5, Hue shift on a rising-saw LFO over 4 bars, Depth 0.5 (once round the wheel) |

The disc is the one from [Interference and polarization](interference_and_polarization.md): a
Pattern's phase read as a stress pattern by a Polarizer between crossed polarizers, turning at
6°/s.

## Why it's built that way

- **One source, six wires out.** A picture output can feed any number of inputs, so all six
  grades start from exactly the same pixels, at the same moment. Differences between the Viewers
  are the grades' alone.
- **A photoelastic disc as the source**, because it has everything a grade needs to show: a
  full range from black (the cross) to bright, saturated colours, smooth gradients and sharp
  rings, and it turns, so every grade is seen on moving material.
- **Color works in a fixed order**: levels, then RGB gain and offset, then hue, saturation and
  value, then brightness, contrast and gamma, then tint, posterize, threshold, invert and channel
  swap. Two consequences show here:
  - **Duotone** sets Saturation 0 first, so the tint sees only how light each pixel is, then
    maps dark to Tint A and light to Tint B. Without Saturation 0 the tint would mix with the
    disc's own colours.
  - **Posterize** comes after Saturation 1.4, so it cuts already-saturated colours into its four
    levels, which makes the bands bolder.
- **Threshold on an LFO**: a threshold is all or nothing, so a still level shows a still mask.
  Swinging the level, synced to 2 bars, shows the mask as a shape that breathes with the music;
  above about 0.8 almost nothing is light enough, so the Viewer goes black for a moment.
- **Hue shift on a rising saw** with Depth 0.5: a saw rises steadily then jumps back, and with
  Depth 0.5 it covers the whole 360° once, so the jump is from one end of the wheel to
  the other, the same colour. The cycle has no visible seam.
- **Levels** shows the in and out points: In black 0.25 makes everything darker than a quarter
  black, In white 0.75 makes everything above three quarters white, and Levels gamma 0.6 darkens
  the middle.

## Try this

- On **Duotone**, swap the two tints: the darks turn gold and the lights purple, a negative.
- On **Posterize**, set Posterize to 2: each channel on or off, eight colours in all.
- On **Threshold**, turn **Invert** on as well: the mask's black and white swap, and you have a
  matte of the darks.
- On any of them, set **Mix** to 0.5: half graded, half the disc as it comes. Mix is the same
  wet/dry control on every Effect.
- Wire a different source into all six: a Pattern's Picture, or (with a camera) a Camera In.
  Grades that suit the disc may not suit a photograph.

## With what's new

- **Presets, one module.** A performer would keep these six as **Presets** of one Color (Preset
  > Save), and recall them in turn on the same instance, rather than six modules. The patch
  uses six only so you can see them side by side.
- **Controls on a Group.** A Group of the disc and one Color, with Controls for Hue shift,
  Saturation and Tint amount, would make a playable "graded disc" for the Group library.
