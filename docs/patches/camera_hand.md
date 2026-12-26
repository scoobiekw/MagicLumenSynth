# Camera: your hand as a controller

`patches/camera_hand.json` · **File > Open patch > Live input > Camera: your hand as a controller** · [All guides](README.md)

Needs a camera (the first one found). Without one the patch opens and waits, the optics at rest.

## What it teaches

**A camera as a controller.** A Tracker follows the brightest thing in front of the camera (a
hand lit against a dark background, or a phone's torch) and publishes where it is and how big
it looks. Followers turn those Measurements into movement of the optics. Your hand plays three
things at once:

| Move | Measurement | What it plays |
|---|---|---|
| left and right | `Hand/x` | the Fringes' Path offset: the fringes slide |
| up and down | `Hand/y` | the Fringes' Tilt angle: the fringes turn |
| nearer and further | `Hand/area` | the Wedge's analyser, from crossed towards parallel: its colours swap for their complements |

It is [Modulation](modulation.md) with a real hand in place of the moving spot.

What to look for: **Hand (the Tracker)** shows the camera's picture with the keyed area tinted
and a crosshair where its centre is. Move and watch **Fringes** and **Wedge** follow; take
your hand away and they drift back to rest.

## How it's built

```
Camera (Camera In) ──► Hand (Tracker, brightness, Auto) ──► Measurements: Hand/x, Hand/y, Hand/area
Fringes (Interference, white) ◄── Followers of x and y ──► Mixer A ┐
Wedge (Polarizer, 2000 nm) ◄───── Follower of area ──────► Mixer B ┴► Mixer (difference) ──► Video Out
```

| Module | Settings that matter | Followers |
|---|---|---|
| **Camera** (Camera In) | device any (the first camera), Fit fill | |
| **Hand** (Tracker) | Key brightness, **Auto** on, Dish radius 2, **Lost** centre | |
| **Fringes** (Interference) | Light white, Fringe spacing 6 | `Hand/x` → Path offset, Depth 0.3 (±3000 nm); `Hand/y` → Tilt angle, Depth 0.25 (±90°); attack 0.05 s, release 0.3 s |
| **Wedge** (Polarizer) | Wedge 2000 nm, crossed | `Hand/area` → Analyser, gain 3, Depth −0.5; attack 0.1 s, release 0.6 s |
| **Mixer** | mode difference, Crossfade 0.5 | |

## Why it's built that way

- **Auto threshold.** Auto sets the brightness key's threshold for you (Otsu's method: the level
  that best splits the picture into two groups), so you don't have to set it for the room's
  light. It always keys the brighter part of the picture: against a dark background, that is
  your hand.
- **Dish radius 2.** The Tracker only looks inside its dish, a circle whose radius is in half
  the picture's height. At 1 it would leave out the sides of a 16:9 camera picture; at 2 it
  takes in all of it.
- **Lost: centre.** With nothing keyed, x and y drift back to 0 (halving every quarter second),
  so when your hand leaves, the fringes come back to rest rather than staying where you left
  them.
- **Area with gain 3, Depth −0.5.** A hand rarely fills more than a third of the picture, so
  gain 3 makes a third read as full. The negative Depth turns the analyser *down* from 90°
  (crossed) as the hand comes nearer, towards 0° (parallel), where each colour of the wedge
  gives way to its complement.
- **Short attacks, longer releases.** The Followers rise quickly (0.05 to 0.1 s), so the optics
  answer at once, and fall more slowly (0.3 to 0.6 s), so a flicker in the key doesn't make
  them jump.
- **One hand, three parameters**, on two modules: so the output changes in more than one way
  at once, which is what makes a gesture feel like playing rather than steering.

## Try this

- In front of a lamp or a window, Auto keys the light instead of you. Turn Auto off and set
  **Threshold** above the brightest thing behind you (watch the tint in the Tracker's Viewer).
- Set **Lost** to hold: take your hand away and the fringes stay where you left them, like a
  fader you let go.
- Change the area Follower's gain to 1: you now have to fill the picture to swap the wedge's
  colours all the way.
- Turn on the Tracker's **Invert**: it keys what is *darker* than the threshold. With a lit
  background, a dark hand works the same way.

## With what's new

- **A controller Group.** Camera In and the Tracker as a Group, with Controls for Threshold,
  Auto and Dish radius, would be a reusable "hand controller" for the Group library; any patch
  with Followers of `Hand/...` could place it.
- **The same optics as [Modulation](modulation.md).** The two patches build the same Fringes,
  Wedge and Mixer, played by different Followers. Saved once as a Group, they could be placed
  in both, and Swapped for other optics under the same controller.
