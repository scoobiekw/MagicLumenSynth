# Camera: the camera as the light

`patches/camera_light.json` · **File > Open patch > Live input > Camera: the camera as the light** · [All guides](README.md)

Needs a camera. Without one, the Film shows plain white-light tilt fringes and the sheet stays
black (see below for why).

## What it teaches

**A picture used as light**, not as something to measure. The other camera patches feed a
Tracker; this one feeds the camera's picture straight into the light modules, two ways:

| Viewer | The camera as... | What you see |
|---|---|---|
| **Through a strained sheet** | the light shining through a Polarizer | the room, tinted by a stressed sheet's colours, which turn |
| **Camera as the path** | a path difference for Interference | the room in thin-film colours: its darkest things pale, brighter things through orange, purple, blue and on round the orders |

An 8-bar LFO crossfades the two into **Output** and Video Out.

## How it's built

```
Camera (Camera In) ──┬──► Light ┐
Point load (Pattern) ─phase─► Sample ┴► Strained sheet (Polarizer, stress) ──► Mixer A ┐
                     └──► Path ──► Camera as the path (Interference, white) ──► Mixer B ┴► Mixer (alpha) ──► Video Out
```

| Module | Settings that matter |
|---|---|
| **Camera** (Camera In) | device any, Fit fill |
| **Point load** (Pattern) | circles, Spacing 0.5 |
| **Strained sheet** (Polarizer) | Light white, Reading stress, Stress scale 300, **Analyser 0°** (parallel), Spin 4°/s |
| **Camera as the path** (Interference) | Light white, **Path scale 1200 nm**, Path offset 200 nm |
| **Mixer** | mode alpha; Crossfade on a synced triangle LFO, 8 bars, Depth 0.5 (0 to 1) |

## Why it's built that way

- **A Picture into a Polarizer's Light.** Unplugged, a Polarizer shines the Light it models
  (here white) through its sample. Plug a picture into **Light** and that picture is what
  shines through: each pixel's colour times the sample's transmission there. The camera's
  picture is the light, and the stressed sheet colours it.
- **Parallel polarizers** (Analyser 0°, the same as the polarizer). Crossed polarizers are
  black where there is no stress, which would black out most of the room; parallel ones pass
  the light where there is no stress, so you still see the room, with the stress's colours
  laid over it (the complements of the crossed colours).
- **The point load** is the stress pattern from [Interference and
  polarization](interference_and_polarization.md)'s disc. Stress scale 300 is lower than the
  disc's 400, keeping to the brighter first orders so the room isn't washed out. Spin turns the
  polarizers, so the pattern of colour turns over the room.
- **A Picture into Interference's Path.** Read as a picture, Path is the pixel's brightness
  times **Path scale**: black is 0 nm, white 1200 nm. White light gives each path difference
  its interference colour, so the camera's light and dark become the orders of a thin film.
  Zero path in white light is white (every colour in step), and the first order stays pale
  until about 250 nm; Path offset 200 nm starts black there, so the room's darkest things come
  out pale and its midtones bring in the first strong colours.
- **Coverage falls back to the parameters.** Without a camera, Camera In's picture has no
  coverage: the Path's reading then gives way to the module's own tilt fringes, and the
  Polarizer gets no light at all. That is why, without a camera, one Viewer shows fringes and
  the other black.
- **Alpha on a triangle LFO**: the crossfade travels at an even pace from the sheet (0) through
  half of each (0.5) to the film (1) and back, every 8 bars.

## Try this

- Set **Path scale** to 3000: the brightest things go through more orders of colour, and wash
  out to pastel past the light's coherence.
- On the **Strained sheet**, set Analyser to 90° (crossed): the room goes dark except where the
  stress is, a picture made only of stress colours.
- Set the Sheet's **Light** to laser: the camera's picture is still the light, but the sheet's
  transmission is now one colour's, so the stress shows as bands of light and dark.
- Point the camera at a screen showing one of the other patches: light through light.

## With what's new

- **Swap the light's source.** The camera is one picture; the Group library could hold several
  "light sources" (a camera, a Media file, a Pattern) as Groups with one output, and Swap them
  under the same sheet and film.
- **History**: a Feedback module after the film (Trails, slow decay) would smear the thin-film
  colours of whatever moves, the light leaving traces of the room's movement.
