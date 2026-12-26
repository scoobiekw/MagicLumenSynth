# Fields: wires into parameters

`patches/fields.json` · **File > Open patch > Control and timing > Fields: wires into parameters** · [All guides](README.md)

## What it teaches

**Field-driven parameters.** Some parameters have a round port under the box's inputs. A wire
into one makes the parameter vary across the picture: at each pixel its value is the
parameter's own value, plus its **Depth** times what the wire carries there. One number becomes
a **field**: a fast axis that turns round the centre, a coherence that is high in some places
and zero in others.

It also teaches two other ways of wiring light: a **Picture as the light** a Polarizer shines
through, and the **Polarization** kind, which carries one Polarizer's sample into the next.

| Viewer | What to look for |
|---|---|
| **Vortex plate** | purple light with four dark brushes meeting at the centre, turning slowly |
| **Coherence** | yellow light with fringes only inside twelve spokes, which turn; between the spokes, plain colour |
| **Laser through a sheet** | red laser fringes with a strained sheet's bands of light and dark laid over them |
| **Two plates** | the vortex plate's brushes, still, over a wedge's bands of colour from top to bottom |

## How it's built

```
Angle round the centre (Pattern, radial 2) ─phase─► (Fast axis) Vortex plate (Polarizer) ──► Viewer
                                                    Vortex plate ─polarization─► Sample ─► Second plate (Polarizer) ──► Viewer
Spokes (Pattern, radial 12) ─picture─► (Coherence) Coherence from a picture (Interference) ──► Viewer
Laser fringes (Interference) ─picture─► Light ┐
Strain (Pattern, hyperbolic) ─phase─► Sample  ┴► Strained sheet (Polarizer) ──► Viewer
```

A name in brackets is a field-driven parameter's round port.

| Module | Settings that matter |
|---|---|
| **Angle round the centre** (Pattern) | radial, Count 2 |
| **Vortex plate** (Polarizer) | Retardance 1100 nm, Fast axis 0° with **Depth 180°** on its wire, crossed polarizers, Spin 10°/s |
| **Spokes** (Pattern) | radial, Count 12, Spin 6°/s |
| **Coherence from a picture** (Interference) | Light band (590 nm, 60 nm wide), Fringe spacing 40, Coherence 0 with **Depth 1**; Path offset on a free sine LFO, 0.1 Hz, Depth 0.3 |
| **Laser fringes** (Interference) | Light laser, 650 nm, Fringe spacing 12, Tilt 30°, Drift 300 nm/s |
| **Strain** (Pattern) | hyperbolic, Spacing 0.2 |
| **Strained sheet** (Polarizer) | Reading thickness, nm per wave 400, Fast axis 30°, crossed; Polarizer angle on a free sine LFO, 0.05 Hz |
| **Second plate** (Polarizer) | Wedge 1200 nm at Wedge angle 90° (top to bottom), crossed; Retardance on a free sine LFO, 0.03 Hz |

## Why it's built that way

- **A vortex plate from an angle.** A radial Pattern's phase counts the lines round the centre:
  with Count 2 it rises from 0 to 2 as you go once round. Into the Fast axis port with Depth
  180°, that is a fast axis of 0° to 360°: the axis turns once as you go round the centre.
  That is a q-plate (a vortex retarder, used to make light with a twist). Between crossed
  polarizers a retarder goes dark wherever its axis lies along either polarizer, which for this
  axis is four directions: four dark brushes. Spin turns the polarizers, so the brushes turn.
- **Depth is what scales the wire.** The wire carries the phase (0 to 2 cycles); Depth says how
  many degrees one unit of it is. Fast axis 0 plus Depth 180 × phase. Change Depth and the same
  wire makes a different field.
- **Coherence from a picture.** Interference's **Coherence** says how strongly the two beams
  interfere: 1 is full fringes, 0 none. Set to 0 with Depth 1, it is zero except where the wire
  brings brightness: inside the spokes, where the fringes show. A Picture works as a field
  (its brightness is the value), so any picture can be a mask for where fringes appear.
- **A band of light** (60 nm wide round 590 nm) for the coherence view: its fringes are yellow
  and stay visible over Fringe spacing 40, but fade with path difference like real narrow-band
  light; the Path offset LFO moves them so you can see they are fringes, not stripes.
- **Light into light.** A Polarizer's **Light** input takes a picture to shine through its
  sample. Here it is Interference's laser fringes: the sheet's transmission (its own bands,
  from the hyperbolic Strain pattern read as a thickness) multiplies them. Real light can be
  both: laser fringes passing through stressed plastic.
- **Drift** moves the laser fringes steadily (300 nm of path a second). Drift is for lasers:
  white or band light washes out a few orders from zero, so drifting it would fade the fringes.
  (A test checks no bundled patch drifts any other light.)
- **Two plates through Polarization.** The Vortex plate's **Polarization** output is its sample
  as used: retardance and fast axis at each pixel. Into the Second plate's **Sample**, it is
  that plate's sample, and the Second plate adds its own wedge's retardance to it. Its own
  polarizers don't spin, so its brushes stay still while the Vortex plate's turn: each
  Polarizer has its own polarizer and analyser; only the sample passes down the wire.

## Try this

- On **Vortex plate**, set the Fast axis wire's **Depth** to 90°: the axis now turns half as
  fast round the centre, and there are two brushes instead of four.
- Change **Angle round the centre**'s Count to 4: twice as many turns of the axis, eight
  brushes.
- Wire **Spokes**' Picture into the Vortex plate's **Retardance** port too, and set Retardance's
  Depth to 500 nm: the retardance, and so the colour, changes spoke by spoke. Until you set a
  Depth the wire changes nothing, since a field-driven parameter's Depth starts at 0.
- On **Coherence from a picture**, set Coherence to 1: fringes everywhere. The wire's field adds
  to the value, so there is nothing left for the spokes to switch.
- Unplug the Laser fringes from the **Strained sheet**'s Light: it shines the Light it models
  (white) through the sheet instead, and the sheet's own colours show.

## With what's new

- **Groups with field Controls.** The Vortex plate is two modules; as a Group with Controls for
  Count, Depth and Retardance it would be one box, "a q-plate", ready for the Group library,
  and its Polarization could be a Group port so it stacks with other plates.
- **Pictures from anywhere.** The Coherence view takes any picture as its mask: placing a Group
  from the Group library (such as **Grid**) into that port shows how any source can drive a
  field.
