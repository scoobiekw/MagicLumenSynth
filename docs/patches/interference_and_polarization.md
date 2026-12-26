# Interference and polarization

`patches/interference_and_polarization.json` · **File > Open patch > Pictures and effects > Interference and polarization** · [All guides](README.md)

## What it teaches

**Path difference becomes colour.** Four classic optics experiments, one per Viewer, built from
the two light modules: **Interference** (two beams of light meeting) and **Polarizer** (light
through a polarizer, a birefringent sample and an analyser). In every one, a Pattern's **Phase**
describes a shape (a distance, a thickness, a stress), and the light module turns it into the
colours real light would show.

| Viewer | The experiment | What to look for |
|---|---|---|
| **Two sources** | Young's fringes: two point sources of a green laser | curved fringes between the sources (hyperbolae), shifting as Source B slides |
| **Newton's rings** | a curved lens lying on flat glass, in white light | coloured rings, crowded and paler towards the edge; they breathe in and out as the gap changes |
| **Michel-Levy wedge** | a quartz wedge between polarizers | bands of colour, in the order a geologist's Michel-Levy chart has; as the analyser turns from crossed to parallel each colour gives way to its complement |
| **Photoelasticity** | a point load pressing into a clear plastic disc, between crossed polarizers | coloured rings of equal stress, and a dark cross (where the stress lies along a polarizer) turning with the polarizers |

The **Mixer** takes the difference of Newton's rings and the disc, crossfading over 8 bars,
and **Video Out** sends that.

## How it's built

```
Source A (Pattern, circles) ─phase─► beam A ┐
Source B (Pattern, circles) ─phase─► beam B ┴► Two sources (Interference, laser 532 nm) ─► Viewer
Lens on glass (Pattern, zone plate) ─phase─► Path ─► Newton's rings (Interference, white) ─► Mixer A ┐
                                         Quartz wedge (Polarizer, wedge 1600 nm) ─► Viewer      ├► Video Out
Point load (Pattern, circles) ─phase─► Sample ─► Photoelastic disc (Polarizer, stress) ─► Mixer B ┘
```

| Module | Settings that matter |
|---|---|
| **Source A, B** (Pattern) | circles, Spacing 0.025, Offset X −0.09 and 0.09, Flow 0.5 cycles/s each; Source B's Offset X on a free sine LFO, 0.05 Hz, Depth 0.08 (it slides from −0.07 to 0.25) |
| **Two sources** (Interference) | Light laser, 532 nm |
| **Lens on glass** (Pattern) | zone plate (phase grows with the square of the distance from the centre), Spacing 0.008 |
| **Newton's rings** (Interference) | Light white, nm per cycle 280; Path offset on a free sine LFO, 0.07 Hz, Depth 0.12 (±1200 nm) |
| **Quartz wedge** (Polarizer) | Polarizer 0°, Analyser 90° (crossed), Fast axis 45°, Wedge 1600 nm; Analyser on a free triangle LFO, 0.04 Hz, Depth 0.5 (0° to 180°) |
| **Point load** (Pattern) | circles, Spacing 0.5 |
| **Photoelastic disc** (Polarizer) | Reading stress, Stress scale 400, crossed polarizers, Spin 6°/s |
| **Mixer** | mode difference; Crossfade on a synced sine LFO, 8 bars, Depth 0.5 (0 to 1) |

## Why it's built that way

- **Two sources from two circles.** A circles Pattern's Phase counts the rings out from its
  centre: it is the distance from that point, in lines. Two of them, as the two beams, give
  Interference the distance from each source; it subtracts them, and the difference of two
  distances is the path difference, constant along hyperbolae. That is the geometry of Young's
  experiment, and why the fringes curve.
- **Flow on both sources.** Both Patterns flow outwards at the same 0.5 cycles a second, like
  waves leaving the sources. Interference sees only their difference, and equal flows cancel, so
  the fringes stay put while the waves move.
- **A laser for Young**, because a laser is coherent over any path difference: the fringes stay
  sharp right across the frame, as a real two-slit experiment with a laser does.
- **A zone plate into Path for Newton.** Under a lens of radius R the air gap at distance r is
  about r²/2R, so the light's extra path grows with r². The zone plate's phase grows the same
  way, so wired into **Path** (read as a phase, times nm per cycle) it is that air gap. Path,
  not a beam, because here there is one shape, the gap, not two sources.
- **White light for Newton.** White light's colours only last a few orders: as the gap grows
  the colours wash out, which is why real Newton's rings fade outwards. The Path offset LFO is
  the lens lifting and settling, so the rings breathe.
- **No Pattern for the wedge.** The Polarizer's own **Wedge** parameter is a retardance growing
  across the picture (1600 nm across its long side), so the wedge needs no wire. Fast axis 45°
  puts the sample half way between the polarizers, where its colours are strongest.
- **The analyser LFO** swings it from crossed (90°) to parallel (0° and 180°): crossed shows
  the Michel-Levy colours on black, parallel their complements on white, and the triangle shape
  moves at an even speed through both.
- **A Pattern as a stress pattern.** With **Reading stress**, the Polarizer reads its Sample
  field as an Airy stress function and works out the stress from its curvature. A circles
  Pattern's phase grows with the distance from the centre, which is the stress function of a
  point load: the disc shows the rings and cross a real loaded disc does. **Spin** turns both
  polarizers together, so the cross (the isoclinic, where the stress lies along a polarizer)
  turns while the rings (the isochromatics, set by how much stress) stay put.
- **The Mixer in difference** on an 8-bar crossfade: two very different pictures of light,
  each passing into the other, so Video Out has something that moves with the music.

## Try this

- On **Source A**, set Flow to 0. The flows no longer cancel: the path difference now grows by
  about half a fringe a second everywhere, and the fringes creep steadily across, one fringe every
  two seconds.
- On **Two sources**, set Fringe spacing to 1. With nothing in Path, Interference adds its own
  tilt fringes (Fringe spacing of them across the picture); at 1 they all but vanish, and the
  pure two-source hyperbolae are left.
- On **Two sources**, set the Light to white: the fringes stay coloured only near the line half
  way between the sources, where the path difference is small.
- On **Photoelastic disc**, lower Stress scale to 150: less stress, so only the first orders
  show, the brightest colours (yellow, magenta, blue). Then raise it to 800: the higher orders
  wash out to grey, as white light does past a few orders.
- On **Quartz wedge**, take the LFO off and set Analyser to 90: the black band is zero
  retardance, and each band of colour out from it is one more order.

## With what's new

- **Each experiment as a Group.** Young's experiment is three modules (two Patterns and an
  Interference), Newton's two, the disc two. As Groups, with Controls such as wavelength and
  source spacing for Young, or Stress scale and Spin for the disc, the node graph would read as
  four experiments, and each could go into the Group library.
- **The built-in Groups.** **Rings** in the Group library is the same idea as Young's sources:
  two circles Patterns' phases into Interference, centres apart. Placing it beside this patch's
  version shows the same experiment with other settings.
