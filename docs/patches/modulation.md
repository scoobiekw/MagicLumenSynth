# Modulation: LFOs and a Tracker

`patches/modulation.json` · **File > Open patch > Control and timing > Modulation: LFOs and a Tracker** · [All guides](README.md)

## What it teaches

**Modulators**: the moving sources the host attaches to parameters. There are two kinds here:

- **LFOs**, which swing a parameter by themselves, synced to the clock or free;
- **Followers**, which follow a **Measurement**: here, where a **Tracker** sees a spot.

It is the camera patches' idea without a camera: an LFO-driven spot stands in for your hand, so
you can see the whole chain (picture → Tracker → Measurement → Follower → parameter) working
before you plug a camera in.

What to look for: in **Tracker**, a pink spot circling inside a cyan ring (the Tracker's dish),
tinted where the Tracker keys it. As the spot goes round, **Fringes** tilts and shifts, and
**Wedge** turns. **Output** is the difference of the two.

## How it's built

```
Moving spot (Pattern, dots) ──► Tracker ──► (Measurements: Tracker/x, Tracker/y, ...)
                                                 │ Followers
Fringes (Interference, white) ◄── x: Path offset, y: Tilt angle ──► Mixer A ┐
Wedge (Polarizer) ◄────────────── x: Wedge angle ──────────────────► Mixer B ┴► Output (Mixer, difference) ──► Video Out
```

| Module | Settings that matter | Modulators |
|---|---|---|
| **Moving spot** (Pattern) | dots (square), Spacing 0.5, Weight 0.12, Zoom 2.5: one round spot | LFOs on Offset X and Offset Y, both synced sines over 2 bars, Depth 0.08; Offset Y's Phase 0.25 |
| **Tracker** | Key brightness, Threshold 0.5, Dish radius 1 | publishes `Tracker/x`, `Tracker/y`, `Tracker/area` and more |
| **Fringes** (Interference) | Light white, Fringe spacing 6 | Followers: `Tracker/x` → Path offset (Depth 0.3), `Tracker/y` → Tilt angle (Depth 0.25); attack 0.05 s, release 0.3 s |
| **Wedge** (Polarizer) | Wedge 2000 nm, crossed | Follower: `Tracker/x` → Wedge angle (Depth 0.5); attack 0.1 s, release 0.5 s |
| **Mixer** | mode difference, Crossfade 0.5 | |

## Why it's built that way

- **Two LFOs a quarter cycle apart make a circle.** Offset X and Offset Y both follow a sine
  over 2 bars, but Offset Y's LFO has Phase 0.25: a quarter cycle behind. A sine and the same
  sine a quarter behind are a cosine and a sine: x and y round a circle. Depth 0.08 of their
  −1 to 1 range is a circle of radius 0.16 (of the canvas's long side).
- **Synced LFOs**, so the spot goes round once every 2 bars, in time with the music, and the
  Followers move the optics in time too.
- **A Tracker measures a picture**, and publishes what it finds as Measurements: `x` and `y`
  (where the keyed area's centre is, −1 to 1 across the canvas), `area`, `blobs` and more.
  **Key brightness** with Threshold 0.5 keys anything brighter than half: the white spot on
  black. The Measurements are named after the Tracker (rename it and its Followers follow).
- **Followers** turn a Measurement into movement. Each takes one Measurement, multiplies it by
  its **gain**, smooths it (**attack** going up, **release** coming down) and applies it with a
  **Depth**, like an LFO's. Short attacks (0.05 s) follow the spot closely; the longer releases
  stop jitter.
- **One Measurement, several parameters.** `Tracker/x` drives both the Fringes' Path offset and
  the Wedge's angle: one movement plays two things, as a hand would. Its Depth on Wedge angle
  (0.5 of 0 to 360°) turns the wedge half a turn either way.
- **Difference in the Mixer**: the two pictures' colours subtract, so the Output changes when
  either moves, and their colours combine into new ones.

## Try this

- Set the Tracker's **Dish radius** to 0.1: the dish (the cyan ring) shrinks to the centre, the
  spot circles outside it, and the Tracker sees nothing. Its **Lost** is hold, so the
  Measurements keep their last values and the optics stop where they were; set Lost to centre
  and they drift back to rest instead.
- On the Moving spot's Offset Y LFO, set Phase to 0: x and y now move together, and the spot
  goes back and forth on a diagonal line instead of a circle. Watch the Fringes: tilt and shift
  now move as one.
- Change the Fringes' Follower on Path offset to a **Depth** of −0.3: the fringes move the other
  way for the same movement of the spot.
- Replace the Moving spot with a **Camera In** (add it from the add menu and wire its Picture
  into the Tracker). Move a bright thing in front of the camera: that is
  [Camera: your hand as a controller](camera_hand.md).

## With what's new

- **A Group as the controller.** The Moving spot and the Tracker together are "a stand-in
  controller". As a Group saved to the Group library, it could be Swapped for a Group holding a
  Camera In and a Tracker of the same name: the Followers, which follow Measurements by name,
  would carry on playing the optics.
