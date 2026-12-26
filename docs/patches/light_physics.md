# Light: thin film, beats and stacked retarders

`patches/light_physics.json` · **File > Open patch > Pictures and effects > Light: thin film, beats and stacked retarders** · [All guides](README.md)

## What it teaches

Three ideas about light that follow on from [Interference and
polarization](interference_and_polarization.md):

- **Coherence**: white light's interference colours only last a few orders, so a thin film is
  coloured where it is thin and pale where it is thick.
- **Beats**: two spectral lines each make their own fringes; where the fringes are in step they
  add, where they are out of step they blur together, and the pattern of in and out repeats.
- **Retardances add**: birefringent plates stacked along the same axis add their retardances, so
  a wedge and the same wedge turned round cancel.

| Viewer | What to look for |
|---|---|
| **Thin film** | a draining soap film: grey and white where it is thinnest at the top, then the orders' colours, fading to pastel where it is thick at the bottom; the bands swirl slowly |
| **Two-line beats** | fine fringes, sharp in some places and blurred into each other's colours in others; the sharp and blurred zones slide across |
| **One wedge** | a black band at the centre (zero retardance) and the same orders of colour either side |
| **Wedge, plate, reversed wedge** | mostly one flat colour, the plate's alone; as an LFO changes the reversed wedge's thickness, bands sweep in and out across it |

**Video Out** sends the Thin film.

## How it's built

```
Soap film (Thin film) ─path─► Path ─► Thin film (Interference, white, Reflected) ──► Viewer, Video Out
                                      Two-line beats (Interference, two lines) ──► Viewer
                                      One wedge (Polarizer) ──► Viewer
One wedge ─polarization─► Sample ─► Plate (Polarizer) ─polarization─► Sample ─► Reversed wedge (Polarizer) ──► Viewer
```

| Module | Settings that matter | LFO |
|---|---|---|
| **Soap film** (Thin film) | Thickness 450 nm, Drain 0.85, Swirl 0.25, Scale 0.4, Speed 2 loops/min | |
| **Thin film** (Interference) | Light white, Reflected on, Exposure −1 | |
| **Two-line beats** (Interference) | Light two lines, 532 and 600 nm, Fringe spacing 40, Tilt 0 | Path offset, synced triangle, 8 bars, Depth 0.4 (±4000 nm) |
| **One wedge** (Polarizer) | Wedge 1500 nm, Fast axis 45°, crossed polarizers (the defaults) | |
| **Plate** (Polarizer) | Retardance 450 nm, Fast axis 45° | |
| **Reversed wedge** (Polarizer) | Wedge 1500 nm, Wedge angle 180°, Fast axis 45° | Wedge, synced sine, 8 bars, Depth 0.1 (1000 to 2000 nm) |

## Why it's built that way

- **A Thin film module for the film.** It drains the film under gravity (thin at the top, Drain
  0.85) and swirls it, and sends the path difference its thickness makes, which Interference's
  **Path** reads in nm as it is. White light then gives it the colours of the orders, washing out
  where the path passes white light's coherence length, as a real thick film's colours do. The
  [Soap film](soap_film.md) patch shows the module on its own, stirred.
- **Reflected**, because a soap film is seen by the light it reflects: its front surface turns
  the light over, so the thinnest film is dark, not white. **Exposure −1** keeps the brightest
  orders from clipping to white.
- **Two lines, 532 and 600 nm.** Each line makes fringes of its own spacing. Where they are in
  step, they look like one sharp set; where they are out of step, a bright fringe of one sits on
  a dark fringe of the other, and the colours blur. They come back into step every λ₁λ₂/Δλ of
  path: 532 × 600 / 68, about 4700 nm. **Fringe spacing 40** (with nothing in Path, Interference
  draws straight tilt fringes, 40 of them across) gives enough path across the picture to show
  several beats, and the **Path offset** LFO slides them.
- **Chained through Polarization.** A Polarizer's **Polarization** output is its sample as it
  used it: the retardance and the fast axis. Wired into the next Polarizer's **Sample**, it is
  that one's sample, and the next one's own retardance or wedge adds to it. Three Polarizers in
  a row are three plates stacked in the light.
- **All fast axes at 45°.** Retardances add only along the same axis. Turned the same way, the
  wedge and the reversed wedge (Wedge angle 180: the same slope, the other way) cancel exactly,
  leaving the 450 nm plate, which shows one flat colour: orange, in the Michel-Levy order. (The
  model adds retardances along the sample's axis: a later Polarizer's own Fast axis counts only
  where nothing is wired into its Sample, so the stack is set up with all three at 45°.)
- **The LFO on the reversed wedge** makes it thicker and thinner than the first, so their
  slopes stop cancelling and the leftover wedge sweeps bands across the plate's colour. This is
  how a compensator in a polarizing microscope is used to measure a sample: add a known
  retardance until the colours cancel.

## Try this

- On **Two-line beats**, set Wavelength 2 to 545 nm: the lines are closer together, so the beat
  is longer (about 22 000 nm), and only about one beat fits across.
- On **Reversed wedge**, take the LFO off and set Wedge to 1500: the stack shows the plate's flat
  colour. Set the Plate's Retardance to 0: the wedges cancel to nothing, and crossed polarizers
  show black. Then set it to 550: the "sensitive tint", a magenta purple, which changes colour the most
  for the smallest extra retardance.
- On **Soap film**, set Thickness to 150 nm: a thinner film. Most of it is now in the first
  order, black through grey and white to pale yellow, with only a little orange where it is
  thickest. Thickness, not the light, decides how many colours a film shows.

## With what's new

- **A Group for the stack.** The three Polarizers are one idea, "a stack of retarders". As a
  Group with Controls for the plate's Retardance and the reversed wedge's Wedge, the stack
  would be one box with the two numbers that matter, and could be saved to the Group library
  as a compensator.
- **Swap between films.** The Soap film and the Thin film Interference are the kind of two-box
  source a Group library could hold several of (soap film, oil on water, a wedge of air),
  Swapped live under the same Video Out.
