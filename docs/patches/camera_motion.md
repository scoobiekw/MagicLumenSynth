# Camera: motion and flow

`patches/camera_motion.json` · **File > Open patch > Camera: motion and flow** · [All guides](README.md)

Needs a camera. Without one the patch opens and waits.

## What it teaches

**The motion key and optical flow.** Instead of keying what is bright or what is green, the
Tracker keys **what changed since the frame before**: whatever moves. And it measures *how* it
moved, with optical flow:

| Measurement | Reads | What it plays |
|---|---|---|
| `Motion/flow_x` | movement across, left (−) or right (+) | the Rings' Flow: the rings grow or shrink |
| `Motion/swirl` | movement round in a circle, either way | the Stir's Spin: the kaleidoscope turns |
| `Motion/flow_y` | movement up (−) or down (+) | the Film's Path offset: the rings' colours shift |

Sweep a hand across the camera and the rings flow outwards or inwards; move it up and down and
their colours shift; stir the air in front
of it in a circle and the kaleidoscope spins, and carries on spinning for a moment after you
stop, like a spoon stirred in a cup.

What to look for: **Motion (the Tracker)** tints whatever is moving; hold still and it goes
quiet. **Film** shows white-light rings; **Stir** folds them into an 8-segment kaleidoscope.

## How it's built

```
Camera (Camera In) ──► Motion (Tracker, motion key) ──► Measurements: flow_x, flow_y, swirl ...
Rings (Pattern, zone plate) ─phase─► Path ─► Film (Interference, white) ──► Stir (Geometry, kaleidoscope) ──► Video Out
   ▲ Flow ← Motion/flow_x                       ▲ Path offset ← Motion/flow_y   ▲ Spin ← Motion/swirl
```

| Module | Settings that matter | Followers |
|---|---|---|
| **Camera** (Camera In) | device any, Fit fill | |
| **Motion** (Tracker) | Key motion, Threshold 0.08, Dish radius 2 | |
| **Rings** (Pattern) | zone plate, Spacing 0.06 | `Motion/flow_x` → Flow, gain 4, Depth 0.5 (±4 cycles/s), attack 0.1 s, release 1.5 s |
| **Film** (Interference) | Light white | `Motion/flow_y` → Path offset, gain 4, Depth 0.1 (±1000 nm), attack 0.1 s, release 1.5 s |
| **Stir** (Geometry) | Mirror kaleidoscope, Segments 8, Edge mirror | `Motion/swirl` → Spin, gain 4, Depth 0.5 (±4 turns a bar), attack 0.1 s, release 2 s |

## Why it's built that way

- **The motion key** compares each frame's brightness with the frame before, and keys the
  pixels that changed by more than **Threshold** (0.08 here: enough to ignore a camera's noise,
  little enough to catch a slow hand). It needs no clean plate and no colour, and a still room
  keys nothing.
- **Optical flow** works out, across the dish, which way the picture moved between frames: the
  mean movement across (`flow_x`) and up and down (`flow_y`), and the mean turning (`swirl`).
  They are signed, −1 to 1, so a Follower turns them into movement both ways.
- **Gain 4.** A hand moving across a camera moves only a small share of the picture each frame,
  so the raw flow reads small; gain 4 makes an ordinary gesture read near full.
- **Rate parameters.** The Followers drive **Flow** (cycles a second) and **Spin** (turns a bar),
  which are rates: the host adds them up into a position. So a movement *speeds up* the rings
  or the kaleidoscope, and when it stops they stay where they got to, rather than springing
  back.
- **Long releases** (1.5 to 2 s): motion stops the moment your hand does, but a long release
  lets the rate fall away slowly, so the spin coasts to a stop. That is the stirred-cup feel.
- **A zone plate into Path**, as in [Newton's rings](interference_and_polarization.md): its
  phase grows with the square of the distance, so flowing it makes the coloured rings grow out
  of the centre or shrink into it.
- **Up and down play the Path offset, not the Tilt angle.** Interference draws its own tilt
  fringes only where nothing covers its Path, and the zone plate's Phase covers all of it, so a
  Follower on Tilt angle would change nothing (the patch once did that:
  scoobiekw/MagicLumenSynth#280). Path offset adds to every pixel's path difference, so it
  shifts the rings' colours through the orders, and its Depth 0.1 (±1000 nm) is about two orders
  either way.
- **The kaleidoscope after the Film**, so the swirl you make is turned into a symmetric,
  spinning picture, the clearest thing for a circling gesture to play.

## Try this

- Unplug the Rings from the Film's Path and move the Film's Follower to **Tilt angle**: with
  nothing in Path, the Film draws straight tilt fringes, and up and down now turn them.
- Raise **Threshold** to 0.3: only big, fast movements key. Lower it to 0.03 and the camera's
  own noise starts to count.
- Turn the Tracker's **Invert** on: it keys what stayed *still*. Hold still and see yourself
  keyed; move and you disappear.
- Set the Stir's Follower release to 0.1 s: the spin stops as soon as you do.

## With what's new

- **Feedback after Stir**, in Trails, would leave a fading trace of each turn, so a stir draws a
  spiral of the kaleidoscope's past positions: a natural partner for a motion key, and a first
  look at module History (Feedback keeps its last frame as its loop).
- **A controller Group.** Camera In and the motion Tracker as a Group, with Controls for
  Threshold and Dish radius, would be a "motion controller" for the Group library, placed into
  any patch with Followers of `Motion/...`.
