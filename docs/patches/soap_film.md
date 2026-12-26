# Soap film: a draining, swirling thin film

`patches/soap_film.json` · **File > Open patch > Pictures and effects > Soap film: a draining, swirling thin film** · [All guides](README.md)

## What it teaches

**A field made for Interference's Path.** The **Thin film** module draws no colour of its own: it
works out how thick a soap film is at each pixel, and passes on the optical path difference that
thickness makes. Interference turns that into the colours, from its white Light, so the colours
are physics, not a palette.

It also shows a module that moves **without a memory**: the film drains, swirls and is stirred,
yet each frame is worked out afresh from the clock, so it loops seamlessly and can be stopped,
reversed in time or jumped anywhere without anything to reset.

| Viewer | What to look for |
|---|---|
| **Soap film** | a black band at the top, where the film has drained to nothing; under it white, gold, magenta and blue, then greens and pinks fading to pastel towards the thick bottom; the bands swirl, and a vortex near the middle wanders left and right |
| **Thin film's path** | the same film as a grey picture, its path difference in micrometres: black where the film has drained away, white wherever the path passes 1000 nm (most of the film; the Viewer shows a picture's values above 1 as white). This is all Interference is given |

**Video Out** sends the Soap film.

## How it's built

```
Thin film (Thin film) ─path─► Path ─► Soap film (Interference, white) ──► Viewer, Video Out
                     └──────────────────────────────────────────────────► Viewer
```

| Module | Settings that matter | LFO |
|---|---|---|
| **Thin film** (Thin film) | Thickness 420 nm, Drain 1, Swirl 0.3, Scale 0.35, Speed 2 loops/min, Stir X 0.5, Stir Y 0.55, Stir strength 0.3, Stir size 0.15 | Stir X, synced sine, 16 bars, Depth 0.25 (0.25 to 0.75) |
| **Soap film** (Interference) | Light white, Reflected on, Exposure −1 | |

The Perform view holds Thin film's Thickness, Drain, Swirl, Speed, Stir X, Stir Y and Stir
strength, so the patch's TouchOSC layout has them, Stir X and Stir Y as one XY pad.

## Why it's built that way

- **Path difference, not thickness.** Light reflected from the film's back surface travels
  twice through it, slowed by soapy water's index, 1.33: 2 × 1.33 × thickness further than the
  light from the front. That is what Thin film sends, as a grey picture in micrometres (1.0 is
  1000 nm), and Interference's **Path** reads a picture at its **Path scale**, 1000 nm by
  default: so it gets nanometres with nothing to set.
- **Reflected on**, for the half wave the front surface adds: light reflecting off water from air
  turns over, at every wavelength, so where the film is thinnest the two reflections cancel and
  the film is black. A film looked at through, not reflected, has no half wave: its thinnest part
  is white. (A Path offset of 275 nm, half of 550 nm, would come close, but only near 550 nm: the
  thinnest film would be a dark purple, not black.)
- **Drain 1** thins the top edge to nothing and doubles the thickness at the bottom, so the
  whole sequence of a draining film shows from top to bottom: black, the first orders' bright
  colours, then the thick film's pastels, where the path passes white light's coherence length.
- **Swirl at the Scale of the vortices.** Swirl carries the film along a flow that turns slowly
  as Speed goes round its loop, so bands curl and drift; Scale is the eddies' size.
- **Exposure −1.** Two equal beams in step are twice the mean, so at Exposure 0 the brightest
  colours would clip to white. One stop down keeps them coloured, as a soap film looks against
  a dark background.
- **The stir point on an LFO**, so the vortex wanders across the film as a finger stirring it
  would; on a tablet it is one XY pad.

## Try this

- Set **Drain** to 0: the film is the same thickness all over, one colour, stirred into patches
  of its neighbours. Then lower **Thickness** towards 100 nm: it goes white, then black, as a
  bubble does just before it bursts.
- Set **Swirl** and **Stir strength** to 0: the plain wedge, horizontal bands of the orders'
  colours. Turn **Gravity angle** to 90°: the bands stand on end, thin at the right.
- Set **Stir strength** to 1 and move **Stir X/Y** on the XY pad: the vortex follows your finger,
  and leaves no wake where it was (the film has no memory).
- Wire a Pattern's Picture (radial, or circles) into **Swirl** with Depth 1: the film swirls
  only where the Pattern is bright. A Tracker's picture or an audio-driven Pattern works the
  same way.
- Turn Interference's **Reflected** off: the film as seen through, white at the thinnest, each
  colour the complement of the one it was.
- Set **Speed** to 0 and the film stands still; at 12 it loops every 5 s.

## With what's new

- **A Group with Controls.** Thin film and its Interference are one idea, "a soap film". As a
  Group with Controls for Thickness, Drain and the stir point, it could go into the Group library
  and be Swapped with other films.
