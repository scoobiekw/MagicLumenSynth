# Matrix router: sources to screens

`patches/matrix_router.json` · **File > Open patch > Routing and outputs > Matrix router: sources to screens** · [All guides](README.md)

## What it teaches

**The Matrix router**: any input to any output. Four sources go into one Matrix; its three
outputs stand for three screens (left, centre, right). Each output shows one input (or none),
set by its **Crosspoint**, and one input can feed as many outputs as you like.

What to look for: the **Left** and **Right** Viewers both show input 1, the Fringes: one
source on two screens. The **Centre** steps through inputs 1, 2 and 3 (Fringes, Wedge, Disc)
over 4 bars, each change landing on a beat.

## How it's built

```
Fringes (Interference)  ──► input 1 ┐
Wedge (Polarizer)       ──► input 2 │              output 1 ──► Left screen (input 1)
Point load ─► Disc (Polarizer) ─► input 3 ├► Matrix ─ output 2 ──► Centre (steps 1, 2, 3) ──► Video Out
Spiral (Pattern)        ──► input 4 ┘              output 3 ──► Right screen (input 1 too)
```

| Module | Settings that matter |
|---|---|
| **Fringes** (Interference) | white light, Fringe spacing 8, Tilt 20°; Path offset on a free sine LFO, 0.1 Hz, Depth 0.06 (±600 nm) |
| **Wedge** (Polarizer) | Wedge 1600 nm, crossed; Analyser on a synced triangle LFO, 4 bars, Depth 0.5 |
| **Disc** (Polarizer) | the photoelastic disc: Reading stress, Stress scale 400, crossed, Spin 6°/s |
| **Spiral** (Pattern) | spiral, 5 arms, Spacing 0.04, Spin 12°/s, light blue |
| **Matrix** | Output 1 = 1, Output 2 = 2, Output 3 = 1; Quantize next beat; an LFO on Output 2 |

The LFO on Output 2's crosspoint is a synced rising saw over 4 bars, Depth 0.021875. The
crosspoint's range is 0 to 64 and it takes whole numbers, so the saw sweeps it from about 0.6
to 3.4 round its value of 2, which rounds to 1, 2 and 3 in turn.

## Why it's built that way

- **Crosspoints are numbers.** Each output has one parameter: the number of the input it shows
  (0 for none). That makes routing an ordinary parameter, so anything that moves a parameter
  can route: the Matrix's grid in the Parameters pane, OSC (`/lumensynth/matrix/output3 2`), a
  MIDI control, or, as here, an LFO.
- **Two outputs on one input.** Left and right both show input 1, which a switcher with one
  output per input couldn't do: a Matrix is for sending sources to screens, where one source on
  several screens is normal.
- **Quantize next beat.** A change to a crosspoint waits for the next beat, so even the LFO's
  steps (or a hand on a controller, a little early) land in time.
- **A saw for stepping.** A rising saw climbs evenly then drops back, so with the crosspoint
  rounding to whole numbers it steps 1, 2, 3, then back to 1: a sequencer made of a
  modulator. Input 4 (the Spiral) is left for you to route by hand.
- **Four different sources.** Fringes, a wedge, a disc and a spiral look nothing alike, so you
  can always tell which input a screen is showing.
- **Video Out takes output 2**, the centre screen: the one that changes.

## Try this

- In the Matrix's grid (Parameters pane), click the cell that joins input 4 to output 3: the
  right screen shows the Spiral, and the change waits for the next beat.
- Send `/lumensynth/matrix/output1 0` over OSC (or set Output 1 to 0): the left screen goes
  black. 0 means no input.
- Turn on **Use take**: crosspoint changes are now held until you press **Take**, which lands
  them all together. Set two outputs, then Take: both screens change on the same beat.
- With Use take on, save a **Salvo** (a named set of crosspoints, kept in the patch) for "all
  screens on the Disc", and another for the starting routing. Load one, then Take: every
  screen changes at once.

## With what's new

- **Groups for the sources.** The four sources are the same as in [Bus Router](bus_router.md).
  Saved as Groups in the Group library and placed into both patches, each input could be
  changed with a **Swap**, live, without touching the Matrix.
- **A Group per screen's effect.** A Group placed after each output (the built-in **Layer FX**,
  say) would give each screen its own colour and position, with the routing still the
  Matrix's.
