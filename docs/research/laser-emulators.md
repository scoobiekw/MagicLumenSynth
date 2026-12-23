# Roadmap: three emulators, with no laser needed

Plan, 2026-12-22, for after the show on 2026-12-30. It builds on [laser-control.md](laser-control.md).
Nothing is built and nothing was measured. Sizes, budgets and risks are estimates. LumenSynth was
read at `3a0f829`. S is one pull request, M is two to four.

## Summary

| | Emulates | What you play | Needs first |
|---|---|---|---|
| **Scope** | An oscilloscope | Music drawn as a glowing line: a waveform, or left against right | Nothing |
| **IDN In** | A laser projector on the network | Another laser app's drawing, arriving as light in the patch | Scope's beam drawing |
| **Laser Look** | The look of a real laser | LumenSynth's own curves, with glowing corners, lag, flicker and haze | The Paths wire |

**All three need the same piece**: something that draws a fast-moving dot as a glowing beam. So
build that once, inside the smallest of them.

**Recommended order: Scope, then IDN In, then Laser Look.** laser-control.md put Laser Look first.
This changes that. Laser Look needs the new Paths wire, which reaches into the graph's core. The
other two take points from outside and give an ordinary picture, so they need no new wire. By the
time Laser Look is built, its beam will already have been played.

None of the three can switch a laser on. They only draw pictures, for projectors and screens.

| Step | What you get | Size | Stop here if |
|---|---|---|---|
| 0. Trial | A still and a short clip of the beam, drawn from recorded music | S | It doesn't look like light |
| 1. Scope | The first module, playable | M | It is never picked in a set |
| 2. Laser character | Lag, scan flicker and haze added to the beam | S to M | |
| 3. IDN In | Laser apps play into LumenSynth | M | Your operators' app can't send IDN |
| 4. Laser Look | Our own curves through the same beam | S, after stage 1 of the laser plan | |

## The shared piece: the beam

A dot moves along a line of points. Three things make it look real:

1. **Light builds up where the dot is slow.** Each short stretch gets the same energy however long
   it is, so slow parts and corners glow and fast parts fade.
2. **A soft, round spot** with a bright core and a wide halo.
3. **Light adds.** Crossing lines get brighter.

[woscope](https://github.com/m1el/woscope) does the first two with an exact formula, in a shader of
about 20 lines. It is MIT ("Copyright (c) 2015 Igor Null, Chad von Nau"), so the formula can be
adapted with that notice.

**What is new for us.** Nearly every module's pass is one full-screen drawing. The beam is hundreds
or thousands of small quads added together, which a host service has to draw. MilkDrop's waves and
Mapping's surfaces already draw their own shapes in the host, so there is a pattern to follow.
MilkDrop's own lines are plain and thin, and don't glow with speed.

**Laser character** (step 2) is a set of controls on the beam, so all three modules get it:

| Control | Does |
|---|---|
| **Lag** | The dot follows its path like a mirror with weight: corners round off, small shapes shrink |
| **Scan** | Draws only the part a real laser would reach in this frame, so heavy drawings flicker |
| **Haze** | Fans of light from a movable source point to the line |
| **Glow**, **Trail** | Halo size; how long the light lingers |

Speckle needs nothing new at first: the Laser speckle patch makes it from Interference, and it can be
multiplied over the beam.

## Scope

**Plays:** an audio input, or what the computer is playing.

**Controls for the tablet:** size, turn, gain, glow, trail, colour, and a mode:

- **Wave**: the sound across the screen, held steady by starting at the same point of each wave.
- **Left/Right**: left moves the dot sideways and right moves it up. This is oscilloscope music.
- **Ring**: the wave wrapped round a circle.
- **Delay**: one channel against itself a moment later. It works with mono sound, and MilkDrop's
  waves here already use the trick.

**The one real change** is stereo. The device is already opened with two channels, but `audio.py`
mixes them to mono as they arrive. Scope needs left and right kept as well, without disturbing the
Measurements, MilkDrop or FFGL that use the mono sound.

**Done when**

- A 1 kHz sine on left and the same a quarter wave later on right draws a clean circle.
- Swapping left and right mirrors it as expected, and silence shows a single dot.
- Existing audio patches play exactly as before.
- It holds 60 fps at 4K on the show PC, for at most about 1.5 ms of GPU time (a target).

**Risks:** ordinary music in Left/Right looks like a fuzzy ball; music written for oscilloscopes
looks like drawings. Sound frames and picture frames don't line up, so a line can break at the join.

**Free extra:** [osci-render](https://github.com/jameshball/osci-render) (GPL-3) turns shapes and
text into such sound. Run it beside LumenSynth and Scope draws them.

## IDN In

LumenSynth appears on the network as a laser. Another app finds it, plays to it, and the drawing
arrives as a picture to fold, feed back and project.

**Who can send to it.** [MadMapper](https://madmapper.com/madlaser/extension),
[Liberation](https://liberationlaser.com/) and [Modulaser](https://modulaser.app/) all list IDN
among the lasers they drive. Whether each accepts a pretend one is untested. Liberation needs its
paid licence for any laser output, and MadLaser's trial pauses every 2 minutes. I found nothing
saying BEYOND or QuickShow can send IDN, so **question 1 to the operators decides this step**.

**What it does:** answers the network search, takes the points, keeps the newest frame, and goes dark
[after 1 second of silence](https://ilda.com/resources/StandardsDocs/IDN-Hello-2022-03-27-draft.pdf),
as the standard asks. It is ordinary Python networking, much like DMX In.

**Controls:** its name on the network, size, position, turn, colour and brightness, plus the beam's own.

**Done when**

- Each app we support finds it, plays for ten minutes, and can be stopped and restarted.
- Up is up and left is left, checked with a letter F. The standard
  [fixes both directions](https://ilda.com/resources/StandardsDocs/ILDA-IDN-Stream-rev002.pdf), but
  laser-dac-rs has an open question about its own.
- Lost, late and broken packets never stop a frame or crash it.
- CI plays a recorded stream into it, with no network or laser.

**Risks**

- **Confusion with a real laser.** An operator arming "all lasers" would arm the real ones too. Its
  name must say it is a screen, such as "LumenSynth (picture only)". It is on the network only while
  the module is in the patch. Try it first with no real laser connected.
- One program per computer can hold the IDN port, so it can clash with a simulator or a bridge.
- Windows asks about the firewall on first use.
- The points include dark moves and extra corner points. The beam draws those correctly, but they
  are not clean curves, so turning them into Paths is a later job.

## Laser Look

Our own Laser Shape and Laser Geometry curves, or the moiré's fringes, drawn as if by a laser.

**What it adds to the beam** is the step from curve to moving dot: a point rate, a speed limit, and
dark moves between shapes. That is a simple version of what direct laser output would need, so the
work is not wasted if stage 3 of the laser plan is ever built.

**Controls:** the beam's, and one called **Strain**. At 0 the drawing is ideal. Turned up, the laser
struggles: corners round, detail blurs, it flickers. That is a look, and a playable one.

**Done when**

- It stands beside a video of a real laser drawing a circle, a square and a line of text, and you
  accept the likeness. Question 9 asks the operators for that video.
- A shape that is too much for a real scanner visibly struggles here too.

**Risks:** filmed lasers flicker differently from what the eye sees, so judge it by eye with an
operator as well. And it must say plainly that **it can't judge safety**: a drawing that looks fine
here may still be dangerous on a laser.

## What decides the next step

1. **Step 0 needs no decision** beyond your go-ahead, after the show.
2. **IDN In waits on the operators' answer** about their software. If it is BEYOND or QuickShow,
   skip it and go on to Laser Look.
3. **Laser Look waits on the Paths wire**, which is your decision 6 in laser-control.md.

Each module also needs a GLOSSARY entry, a bundled patch with its guide, and woscope's notice in
`THIRD_PARTY_NOTICES.md`.
