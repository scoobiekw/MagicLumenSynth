# Camera: a colour key

`patches/camera_colour_key.json` · **File > Open patch > Live input > Camera: a colour key** · [All guides](README.md)

Needs a camera, and something green: cards, sticky notes, a green pen. Without a camera the
patch opens and waits.

## What it teaches

**The colour key**, and **counting** with it. A Tracker keys every pixel whose hue is close to
green, and measures:

- `Dye/blobs`: how many separate green patches it sees;
- `Dye/x`, `Dye/y`: where their centre is.

Followers turn the count into the kaleidoscope's number of segments, and x into its turn. Hold
up one green card, then two, then three: each one adds segments. Move them sideways and the
kaleidoscope turns.

It also shows the Tracker's **Mask** output: the camera's picture where the colour is, and
transparent everywhere else.

What to look for: **Dye (the Tracker)** shows the camera with the keyed green tinted. **Mask**
shows only the green things, on black. **Kaleidoscope** shows two-line light folded into 3
segments with nothing green in view, more as you add green.

## How it's built

```
Camera (Camera In) ──► Dye (Tracker, colour key) ──► Measurements: Dye/blobs, Dye/x ...
                                            └─ mask ──► Viewer
Source A, Source B (Patterns, circles) ─phase─► Light (Interference, two lines) ──► Kaleidoscope (Kaleidoscope) ──► Video Out
                                                     Followers: Dye/blobs → Segments, Dye/x → Rotate
```

| Module | Settings that matter | Followers |
|---|---|---|
| **Camera** (Camera In) | device any, Fit fill | |
| **Dye** (Tracker) | Key colour, **Hue 0.333** (green), **Tolerance 0.06**, **Most 6**, Dish radius 2 | |
| **Source A, B** (Patterns) | circles, Spacing 0.04, centres at (−0.3, −0.12) and (−0.1, 0.15) | |
| **Light** (Interference) | Light two lines, 532 and 633 nm | |
| **Kaleidoscope** (Kaleidoscope) | **Segments 3**, Edge reflect | `Dye/blobs` → Segments, Depth 0.48 (about 10 segments at full), attack 0.2 s, release 1 s; `Dye/x` → Rotate, Depth 0.25 (±180°), attack 0.1 s, release 0.5 s |

## Why it's built that way

- **Hue, not brightness.** A colour key picks pixels by where their hue lies round the colour
  wheel, within **Tolerance** of **Hue** (0 to 1 round the wheel; 0.333 is green, and 0.06 is
  about ±22°). It ignores how bright they are, so it keys a green card in shadow and in light
  alike. Greys, black and white have no hue to speak of, so they never match.
- **Green**, because skin and warm room light are rarely green: the key finds your cards, not
  your hands or the lamp. (Click a colour in the Tracker's Viewer to pick another hue.)
- **Blobs over Most.** `blobs` counts separate patches (tiny specks don't count), divided by
  **Most**: with Most 6, one card reads 1/6, six cards read 1. It reads as a share, like every
  Measurement, so a Follower can scale it with Depth.
- **Segments 3 + Depth 0.48.** Depth 0.48 of Segments' 2 to 24 range is 10.5 segments at a
  full count. With one card that is about 5 segments, two about 6 or 7, six about 13: each card
  visibly adds a step. Segments 3 is the fewest that still reads as a kaleidoscope.
- **A slow release on blobs** (1 s): a card that flickers in and out of the key doesn't make
  the segments flicker.
- **Two spectral lines** for the light: sharp, coloured fringes across the whole frame, so
  every segment of the kaleidoscope has detail in it.
- **The Mask on its own Viewer**: it isn't wired onwards here, but it is the colour key as a
  picture, ready for a Mixer (see [clean plate](camera_clean_plate.md), which uses one).

## Try this

- Click a colour on something you're holding in the Tracker's Viewer to set **Hue** to it.
- Widen **Tolerance** to 0.15: more shades count as green, and more of the room may creep in.
  Narrow it to 0.03 for one exact colour.
- Set **Most** to 2: two cards now give the full count, and each adds many segments.
- Wire the **Mask** into a Mixer's B over the Kaleidoscope (mode alpha): your green cards, cut
  out of the camera's picture, float over the light.

## With what's new

- **Key and Tracker share definitions.** The **Key** module keys with the same definitions as
  the Tracker (the same Hue and Tolerance key the same pixels). The built-in **Layer FX** Group
  starts with a Key: placed on the camera, it would show the same key as a picture effect, with
  its Matte, beside the Tracker's measurement.
- **A Group for the source.** Source A, Source B and Light are the shape of the built-in
  **Rings** Group (two circles' phases into Interference); placing Rings and Swapping it for
  Spirals or Grid would change what the cards fold.
