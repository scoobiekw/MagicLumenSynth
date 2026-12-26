# Bus Router: Program, Preview and Take

`patches/bus_router.json` · **File > Open patch > Routing and outputs > Bus Router: Program, Preview and Take** · [All guides](README.md)

## What it teaches

**How a live show switches**: what is on air, what is next, and the cut between them. A **Bus
Router** has two outputs, its buses:

- **Program**: the input on air;
- **Preview**: the input lined up next, which you can look at before anyone else sees it.

**Take** swaps them: Preview goes on air, and what was on air becomes the Preview. The cut waits
for the next bar, so it lands on the downbeat.

It also teaches a second use of a Bus router: **an effect in or out**. A second Router has the
clean Program on one input and a kaleidoscoped copy on the other; its Take switches the effect
in or out, whichever source is on air.

What to look for: **Program** shows the Fringes; **Preview (next on Take)** shows the Disc.
**Effect preview** shows the kaleidoscoped Program (what the effect Take would bring), and **On
air** is what Video Out sends.

## How it's built

```
Fringes  ──► input 1 ┐
Wedge    ──► input 2 │                 ┌──────────────────────────► Effect in or out (Bus Router) input 1
Disc     ──► input 3 ├► Looks (Bus Router) ── program ──► Kaleidoscope (Kaleidoscope) ──► input 2
Spiral   ──► input 4 ┘          └─ preview ──► Viewer          Effect in or out ── program ──► Video Out, On air
                                                                               └─ preview ──► Effect preview
```

| Module | Settings that matter |
|---|---|
| **Fringes, Wedge, Disc, Spiral** | the same four sources as [Matrix router](matrix_router.md) |
| **Looks** (Bus Router) | Program 1 (Fringes), Preview 3 (Disc), **Quantize next bar** |
| **Kaleidoscope** (Kaleidoscope) | Segments 6, Spin 0.05 turns a bar, Edge reflect |
| **Effect in or out** (Bus Router) | Program 1 (clean), Preview 2 (kaleidoscoped), **Quantize next beat** |

Over OSC: `/lumensynth/router/take` and `/lumensynth/fx/take` fire the Takes;
`/lumensynth/router/preview 4` lines up the Spiral.

## Why it's built that way

- **Program and Preview, not just a switch.** A performer chooses the next source while the
  current one is on air, checks it on the Preview Viewer, then Takes. Nothing reaches the
  audience until it has been seen. That is how vision mixers and lighting desks work.
- **Take swaps.** After a Take, the old Program is the new Preview, so pressing Take again goes
  back: two sources can be cut between with one button.
- **Quantize next bar** for the sources: a change of source is a big change, so it waits for the
  downbeat. **Next beat** for the effect: a smaller change, it may land on any beat.
- **A second Router as an effect switch.** Program feeds both the second Router's input 1
  directly and the Kaleidoscope, whose output is input 2. Its Take puts the effect in or takes
  it out without touching which source is on air. Two Takes, two separate decisions.
- **Viewers on both Previews**, so you can always see what each Take will bring.
- **Keep Preview** (on here, as by default) keeps each Preview input running even with no Viewer
  on it, so a Take cuts to a picture already moving. Turn it off on a Router whose inputs are
  costly chains: its Preview then only selects, and what it lines up runs only while a Viewer
  shows it (as here) or once a Take puts it on air. The performance instrument turns it off on
  every Bus router.
- **The same four sources as the Matrix patch**, so the two routers can be compared directly:
  the Matrix sends any input to any of several outputs; the Bus router chooses one input for air
  and one for next.

## Try this

- Press **Take** on Looks: on the next bar the Disc goes on air and the Fringes become the
  Preview. Press it again to go back.
- Set Looks' **Preview** to 4, then Take: the Spiral goes on air. You can line up any input
  while another is on air.
- Press **Take** on Effect in or out: the kaleidoscope comes in on the next beat; Take Looks now
  and the new source arrives kaleidoscoped.
- Set Looks' **Quantize** to immediate and Take: the cut happens at once, off the beat.

## With what's new

- **Swap instead of rewiring.** The starter rig (**File > Open patch > Routing and outputs > Starter rig**) is the
  same idea rebuilt with Groups: each Router input is a Group from the Group library, and a
  **Swap** replaces what an input is, live, without touching the Router. Here, the four sources
  could each be a Group, and the Preview input Swapped for any Group in the library before the
  Take.
- **"Looks" is a retired name.** The first Router is named **Looks**, after the retired Looks
  (now Groups); a name such as **Sources** would match the glossary. Its OSC address uses its
  id, `router`, which wouldn't change.
