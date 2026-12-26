# DMX In: a console's pixel map as light

`patches/dmx_pixel_map.json` · **File > Open patch > Live input > DMX In: a console's pixel map as light** · [All guides](README.md)

## What it teaches

**DMX In**: a lighting console's pixel map, read as a picture. Lighting desks drive LED walls and
pixel bars by sending each pixel's red, green and blue as three DMX channels. DMX In reads those
channels from the network (Art-Net or sACN) and draws them as a grid of coloured blocks, so the
lighting operator's effects become a picture you can put through anything else.

What to look for: the **Console pixel map** Viewer shows an 8 × 8 grid of the console's colours.
**Pixels on the rings** paints a Pattern's rings in those colours, and **Through a strained disc**
uses them as the light shining through a photoelastic disc. With no console sending, all three are
black.

## How it's built

```
Console pixel map (DMX In) ─┬─► Pixels on the rings (Mixer, intersect) ◄── Rings (Pattern)
                            │            │
                            └─► Through a strained disc (Polarizer: Light) ◄── Point load (Pattern: Phase)
                                         │
                           Show (Mixer, 8-bar LFO) ──► Video Out
```

| Module | Settings that matter |
|---|---|
| **Console pixel map** (DMX In) | Art-Net, universe 0, start channel 1, RGB, 8 columns × 8 rows, rows from the top |
| **Rings** (Pattern) | circles, Spacing 0.04; Zoom on a 2-bar triangle LFO |
| **Pixels on the rings** (Mixer) | intersect, crossfade 0.5: the rings' shape in the map's colours |
| **Through a strained disc** (Polarizer) | Reading stress, Stress scale 400, parallel polarizers (Analyser 0°), Spin 6°/s; the map wired into **Light** |
| **Show** (Mixer) | alpha; crossfade on an 8-bar sine LFO, so the two take turns |

## Why it's built that way

- **The universe is a setting of the host, not the patch.** Which universes MagicLumenSynth
  listens to is in the **DMX** pane (shown below the Master clock when this patch opens; Window
  menu otherwise). Nothing listens until a universe is watched, so a show with no console never
  opens a network port. Watch **Art-Net, universe 0** there.
- **8 × 8 RGB is 192 channels**: one universe holds it, from channel 1. Larger maps run on into the
  next universe, never splitting a pixel.
- **Intersect at the middle** keeps the rings' shape and takes the map's colour: the console
  colours the pattern rather than covering it.
- **The map as light.** A Polarizer's Light input is what shines through the sample. Parallel
  polarizers pass the light where the stress adds no retardance, so the console's colours show
  through, tinted by the stress colours round the load.

## Try this

- Stand in for a console: `python tools/dmx_send.py map --size 8` sends an 8 × 8 hue sweep to this
  computer. Watch the blocks move.
- In DMX In, turn on **Smoothing**: the blocks blend into each other, like a diffused LED wall.
- Set **Order** to snake if your console's map runs back and forth row by row.
- Set **Channels** to mono and **Columns** to 64, **Rows** to 1: a pixel bar's 64 dimmers as one
  row of light.
- On the Polarizer, set Analyser to 90° (crossed): now only the stress colours pass, lit by the
  console.
