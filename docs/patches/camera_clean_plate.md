# Camera: clean plate, walk in to cut

`patches/camera_clean_plate.json` · **File > Open patch > Live input > Camera: clean plate, walk in to cut** · [All guides](README.md)

Needs a camera pointed at a space you can walk into and out of. The most involved patch: it
uses ideas from [Camera: your hand](camera_hand.md), [a colour key](camera_colour_key.md) and
[Bus Router](bus_router.md).

## What it teaches

Three things, working together as a small show:

1. **A Clean plate**: keep a picture of the empty scene, and the Tracker keys only what differs
   from it: you, not the room, its lamps or its windows.
2. **The Mask in a Mixer**: the Tracker's Mask (you, cut out) decides *where* laser fringes are
   drawn, so you appear made of light.
3. **A Measurement trigger**: when enough of you is in view, the patch fires the Bus router's
   **Take** by itself, and the lit picture of you goes on air. Walk out and in again to take
   the camera back.

## How to play it

1. Empty the scene. In the **Scene** Tracker's Parameters (under Key), press **Clean plate**.
   The Tracker keeps that frame. (**Clear plate** forgets it.)
2. Walk in. **What's new (Mask)** shows just you. **Preview (next on Take)** shows you filled
   with green laser fringes.
3. When `Scene/area` passes 0.15 (you fill about a sixth of the picture), the Take fires, waits
   for the next beat, and **On air** cuts from the camera to you in light.
4. Walk out: area falls below 0.10 and the trigger re-arms. Walk in again and the next Take
   cuts back to the camera.

Until you keep a plate, the key takes everything brighter than its threshold: most of a lit
room.

## How it's built

```
Camera (Camera In) ──┬──► Scene (Tracker, brightness, clean plate) ── mask ──► You, in light (Mixer, intersect) A
                     │                                       Fringes (Interference, laser 532 nm) ──► B
                     ├──────────────────────────────► Looks (Bus Router) input 1
                     └  You, in light ──────────────► Looks input 2
Looks program ──► Video Out, On air        Looks preview ──► Preview

Measurement trigger: Scene/area rises past 0.15 → /lumensynth/router/take (re-arms below 0.10)
```

| Part | Settings that matter |
|---|---|
| **Camera** (Camera In) | device any, Fit fill |
| **Scene** (Tracker) | Key brightness, Threshold 0.2, Dish radius 2, Soften 0.03 |
| **Fringes** (Interference) | Light laser, 532 nm, Fringe spacing 10, Drift 400 nm/s |
| **You, in light** (Mixer) | mode **intersect**, Crossfade 0.5 |
| **Looks** (Bus Router) | Program 1 (the camera), Preview 2 (you in light), Quantize next beat |
| **Measurement trigger** (the patch's `measure_triggers`) | `Scene/area`, level 0.15, gap 0.05, target `/lumensynth/router/take` |

The trigger shows in the **Measurements** list under `area`; **+ Trigger…** there adds another.

## Why it's built that way

- **A clean plate for a lit room.** A brightness key alone keys everything brighter than its
  threshold, and a lit room is full of bright things. With a plate kept, the brightness key
  measures each pixel's difference from the plate instead: only what is brighter than the empty
  scene was. The room drops out, and what's left is what's new: you.
- **Soften 0.03** feathers the Mask's edge, so the outline of light round you is soft, not
  jagged pixels.
- **Intersect** keeps only where both pictures are, taking its colour from B: the Mask's
  coverage (where you are) with the Fringes' colour. That is what "you, in light" is. At
  Crossfade 0.5 the Mixer shows the intersection at full; at 0 or 1 it would show one picture
  alone.
- **A laser with Drift**, so the fringes inside your outline move steadily, sharp and green.
- **A Bus router** holds two choices, on air (Program) and next (Preview), and **Take** swaps
  them: a hard cut. Quantize next beat makes the cut land on the beat.
- **A Measurement trigger** fires a Trigger when a Measurement crosses a level: here, Take when
  `Scene/area` rises past 0.15. Its **gap** (0.05) is hysteresis: it re-arms only once area has
  fallen below 0.10, so standing at the edge, area wobbling round 0.15, fires one Take, not a
  stream of them.
- **Take swaps, it doesn't set.** Each Take swaps Program and Preview, so the first walk-in puts
  you in light on air and the next one takes the camera back. That is why you walk out and in
  again to return.

## Try this

- Raise the trigger's level to 0.3: you have to come closer (or more of you must be in view)
  before the cut.
- Set the Bus router's **Quantize** to next bar: the cut now waits for the downbeat, which
  feels more deliberate with music.
- Change the Mixer's mode to xor: now the fringes fill everything *except* you, a silhouette
  cut out of light.
- Turn the Tracker's **Invert** on (with a plate kept): it keys what is *darker* than the
  plate, such as a shadow you cast.

## With what's new

- **"Looks" is a retired name.** The Bus router here is named **Looks**, after the retired
  Looks; a name such as **Scenes** would match the glossary. Its OSC address uses its id,
  `router`, which wouldn't change.
- **The Key module** has a difference key that uses a Clean plate in the same way: the built-in
  **Layer FX** Group starts with one. It gives a Matte as a picture, which could replace the
  Tracker's Mask here and leave the Tracker only to measure.
- **Feedback** with an Entry key would let only you into its loop: Trails of you, in light,
  following you across the room.
