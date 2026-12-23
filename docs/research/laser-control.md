# Lasers as part of the instrument: how to drive them, play them and keep people safe

Research and a recommended plan, 2026-12-22, for after the show on 2026-12-30. The question:

> Looking for ways to integrate laser control into an instrument. Look at this MIT licensed
> project for inspiration as well as broader research. Learn lessons from existing controllers
> (pangolin and others) as well. Both to be used with existing LumenSynth features and expansions.

The project is [laser-dac-rs](https://github.com/ModulaserApp/laser-dac-rs). Nothing was built,
run or tried on a laser, and no code here has changed. LumenSynth was read at `3a0f829`.

**How sure each claim is.** A linked claim was read in that source, unless it is marked:

- **[vendor]**: a maker's claim about its own product.
- **[second-hand]**: a forum, a retailer, another developer's code, or a search excerpt.
- **[inference]**: my reasoning or arithmetic. The plan, sizes and risks are all inference.

Many web pages were read through a tool that summarises them, so check a figure at its link before
relying on it. Section 8 lists what could not be found or opened. Nothing here is legal advice.

## Summary

**Lasers fit LumenSynth if it sends them paths, not pictures.** A laser draws one moving dot, so
it can show about 5 to 10 rings at once, not a moiré of two hundred lines. But the *fringes* of
that moiré are only a few curves, and LumenSynth already works in the phase they come from. So
projectors can draw the fine patterns while the laser draws the fringes between them, on the same
surface and moved by the same faders. I found no laser tool that offers this.

**Recommended first version.** Three new modules and one new kind of wire:

- **Laser Shape** makes a few curves: line, ring, spiral, polygon, rose, wave.
- **Laser Geometry** places, turns, copies and mirrors them.
- **Laser Out** shows the beam and sends the paths over **PONK**, an open network protocol that
  Liberation 2 and MadMapper receive. That app does the arming, zones, scanner tuning and output.

This tests whether a laser is worth playing here before we write any laser driver. Fringes come
next, then direct output.

**How it is played.** A Laser page on the tablet whose controls mean the same for every shape:
position pad, size, turn and spin, shape, copies, colour, draw-on, brightness, and a large **Laser
off**. LFOs, audio Followers, MIDI, OSC and Presets work on these as on any parameter. Arming is
done at the computer, never from the tablet and never by loading a patch.

**Hardware.** None for the first version: [Beam](https://github.com/dinther/Beam), a free viewer,
receives PONK. After that:

| | What | Cost seen 2026-12-22 |
|---|---|---|
| Borrow | A show laser with an ILDA input, its own scan-fail protection, key, interlock and a wired E-stop, **with someone qualified to run it** | |
| Rent | Liberation 2, two lasers | [$150 a year](https://liberationlaser.com/shop), or $15 a month |
| Buy, only for stage 3 | HeliosPRO, an Ethernet box that speaks the open IDN standard | [$229](https://bitlasers.com/heliospro-laser-dac/) |

**Staged plan.** S is one pull request, M is two to four, L is five or more.

| Stage | What you get | Size | Main risk |
|---|---|---|---|
| 1. Paths and PONK | Playable laser shapes, seen in a preview and sent to Liberation or MadMapper | M | A new wire kind touches the core of the graph |
| 1b. Laser Look | A beam emulator: laser looks on the projectors, with no laser | S to M | Looking real enough to be worth playing |
| 2. Fringes and outlines | The laser draws moiré and Interference fringes, or a dancer's outline | M | Curves that jump or flicker between frames |
| 3. Direct output | LumenSynth drives a HeliosPRO itself, with no second app | L | Output quality and stopping safely become our job |
| 4. One surface | Laser lined up and in time with the projectors; one gesture spread over several lasers | M | Lining up by camera can destroy the camera |
| 5. More sources | Scope, `.ild` files, text, and other apps' lasers coming in (PONK In, IDN In) | S each | Few, as none of them drives a laser |
| Any time: DMX Out | Plays the built-in patterns of a venue's own lasers, and lights | S to M | Every model has its own channel map |

I would stop after stage 2 and play it before deciding on stage 3. Since a second app is fine at a
show, stage 3 may never be needed.

**Safety.** The app must never be relied on to keep anyone safe. It cannot see a stuck mirror, and
one video frame (16.7 ms) is already longer than the slowest setting of a hardware scan-fail unit.
A tablet button is not an E-stop. Aim only overhead or at a surface, with an operator present. No
audience scanning. In the US, a show using a Class 3B or 4 laser needs its own FDA variance.

**Decisions only you can make**

1. ~~Which laser hardware do you have or can you borrow, and is there a qualified operator?~~
   **Settled 2026-12-22:** plan for lasers owned and run by licensed operators, not for buying one.
   Still open: which software and interfaces to support first (see "Ask the operators").
2. What is it for: drawing on the projection surface, beams in haze, or both? This plan assumes
   the surface first.
3. ~~Is a second app (Liberation or MadMapper) acceptable at a show, or only for trying it out?~~
   **Answered 2026-12-22: yes, at a show too.** Direct output (stage 3) is therefore optional.
4. Where would it be shown? Country and venue decide the paperwork, which can take months.
5. Should laser output ever ship to other people, or stay a private option? Get legal advice
   before shipping it.
6. Is a new wire kind, **Paths**, acceptable? It deserves an ADR.

### Ask the operators

Their setup decides how LumenSynth reaches their lasers, so ask before stage 1 is built:

1. **Which software runs the show?** Liberation or MadMapper take PONK, so stage 1 works as planned.
   I found no PONK input for BEYOND or QuickShow.
2. **Which interface is in each laser, and is its ILDA input free?** With a free ILDA input, a
   HeliosPRO can feed the laser whatever is built in, with Liberation or MadMapper driving it.
3. **If it is BEYOND, which edition?** Advanced and Ultimate can
   [trace NDI video into lines](https://wiki.pangolin.com/beyond:pangolin_media_tracer), so our beam
   picture could go in with no new protocol. Tracing loses the exact curves, so it is a trial route.
4. **Would they run content made live by another app?** In the US, also ask whether their FDA
   variance covers it.
5. **What protection does each laser have?** Scan-fail unit, wired E-stop, interlock, masks.
6. **What are the scanners rated at, and at what angle?** That sets the point budget.

The operator keeps control of arming, zones, power and the E-stop. LumenSynth only supplies content.

## 1. The project you linked, and its rival

**laser-dac-rs** (read at `7bdc925`, v0.14.3) is the hardware layer of the Modulaser app. It finds
laser interfaces ("DACs") and feeds them points: Helios, Ether Dream, LaserCube, IDN and AVB
audio. It does not turn shapes into good points; that is left to the app.

**Licence.** [`Cargo.toml`](https://github.com/ModulaserApp/laser-dac-rs/blob/main/Cargo.toml) and
the README say MIT, but the repo has **no licence file**, though the README links to one. Before
using any code, ask them to add it. MIT code used here needs its copyright line and licence text in
`THIRD_PARTY_NOTICES.md`.

| Idea | Use here |
|---|---|
| Paths end at a "final filter" that sees exactly what is sent, after blanking and delays ([README](https://github.com/ModulaserApp/laser-dac-rs#final-output-filter)) | Copy the idea: our limits and masks go last |
| Newest frame wins; nothing queues up | Same as our Tracker and Viewers |
| Sessions start disarmed; the first 1 ms after arming is dark | Copy the idea |
| Dark travel between shapes: 100 µs hold, eased move, 400 µs hold | Starting values for stage 3 |
| Three pacing models: whole frames, a buffer that reports its level, and timed packets | A good map for stage 3 |
| [IDN sender](https://github.com/ModulaserApp/laser-dac-rs/tree/main/src/protocols/idn): resends its set-up every 200 ms, so one lost packet can't leave the output black | A reference for writing ours |
| Simulators and recorded hardware traffic used as tests | Copy the approach |

Two cautions. Its own [open issue 45](https://github.com/ModulaserApp/laser-dac-rs/issues/45) says
its backends disagree about which way is up, and that its IDN output looks rotated by 180° against
the standard. A flipped axis is a safety matter. And it leaves deciding when a stalled app should
go dark to the app.

**[libera-laser](https://github.com/sebleedelisle/libera-laser)** (read at `4f12bd4`) is the C++
equivalent from Liberation's author. It has a proper MIT licence file, covers the same hardware,
and [goes dark by default when no frame arrives for 100 ms](https://github.com/sebleedelisle/libera-laser/blob/main/docs/integration.md).
It calls itself work in progress. **If we ever need a native helper, I would start with this one.**
Neither has a Python interface, so either needs a wrapper.

**Our own licence.** LumenSynth is GPL, version 3 or later. MIT, BSD (3-clause), Apache 2.0 and
LGPL code can be combined with it, and so can GPL-3 code, which is freer than the usual "no
copyleft" rule [inference]. These cannot be used:

- [ofxLaser](https://github.com/sebleedelisle/ofxLaser), which is for non-commercial use only.
- SDKs under a non-disclosure agreement, such as ShowNET's.

## 2. How lasers are driven

### The signal

Show lasers share an analogue connector, [ILDA's ISP-DB25](https://ilda.com/resources/StandardsDocs/ILDA_ISP99_rev002.pdf):
X and Y for the mirrors, red, green, blue and intensity for the light, plus a shutter line and an
interlock loop. A **DAC** turns points from a computer into those signals. A point is a position
and a colour, and 30,000 a second is a common rate.

[`.ild` files](https://ilda.com/resources/StandardsDocs/ILDA_IDTF14_rev011.pdf) hold frames of
points. They store no speed or timing, so they are for exchanging still frames and loops. Reading
and writing them is a small job.

### What we could drive

| Interface | Open? | How it is fed | If the app stops | Price seen |
|---|---|---|---|---|
| **PONK** to MadMapper or Liberation | [Yes, Apache 2.0](https://github.com/madmappersoftware/Ponk) | Coloured paths over UDP 5583 | The receiving app decides | App licence |
| **IDN** (HeliosPRO, newer LaserCubes) | [Yes, an ILDA standard](https://ilda.com/idn.htm); its discovery part is still a draft | Frames or a stream, UDP 7255 | [Output stops after 1 s](https://ilda.com/resources/StandardsDocs/IDN-Hello-2022-03-27-draft.pdf) | [$229](https://bitlasers.com/heliospro-laser-dac/) |
| **Ether Dream** | [Protocol is public](https://ether-dream.com/protocol.html); its sample code is GPL/LGPL | A stream over TCP 7765 | Stream ends when its buffer empties | $289 [second-hand] |
| **Helios USB** | [MIT library](https://github.com/Grix/helios_dac) | Whole frames, up to 4,095 points | **[Repeats the last frame for ever](https://github.com/Grix/helios_dac/blob/master/sdk/README.md)** unless told otherwise | $114 |
| **LaserCube** (network) | [Published October 2026](https://wiki.laseros.com/developers/udp-streaming-protocol.pdf) | A stream over UDP, up to 35,000 points/s | **[Reported to stay lit](https://forum.liberationlaser.com/t/important-notice-about-lasercube-network-protocol/847)** in January 2025 [second-hand] | $2,700 and up, laser included [second-hand] |
| **AVB / audio interface** | It is an audio device | Audio channels | Depends on the device | not found |
| **ShowNET** | [No: agreement and keys, commercial partners only](https://www.laserworld.com/en/software/more-shownet-compatible-software/shownet-api-sdk.html) | | | £193 [second-hand] |
| **Pangolin FB3/FB4** | No public SDK found | Through BEYOND | | FB4 from about $437 |

All the open ones work on Windows and macOS. The network ones need no driver.

LaserCube has one trap: [a data packet switches the output on by itself](https://wiki.laseros.com/developers/udp-streaming-protocol.pdf),
with no arm command. Newer cubes also [accept IDN and Ether Dream](https://wiki.laseros.com/docs/guides/ultra-mk2-pro-manual/).

**Pangolin.** BEYOND can be *controlled* [over OSC](https://wiki.pangolin.com/beyond:osc_commands)
(cues, zones, size, blackout), but that documents no way to send it shapes. TouchDesigner
[does send it shapes](https://docs.derivative.ca/Pangolin_CHOP), on Windows. MadMapper needs
[a BEYOND licence to use FB3 or FB4](https://docs.madmapper.com/madmapper/6/7.-laser-madlaser/getting-started-with-madlaser).
An FB4 laser is best reached through its ILDA input or as a DMX fixture [inference].

### Can Python do it?

**Yes, probably, and in pure Python for the network protocols** [inference]. The DAC has its own
clock and buffer, so Python only has to keep the buffer from running dry. The data is small, 0.2 to
0.6 MB/s, and LaserCube's own published sender is written in Python.

The cost is delay. A safe buffer is 20 to 60 ms. LaserCube recommends 1,500 points, which is 50 ms
at 30,000 a second. One developer quotes [about 100 ms for LaserCube over Wi-Fi, 30 ms for Ether
Dream and 10 ms for USB](https://oscilloscopemusic.com/software/laserfromsound) [vendor].

The sender should be **a small process of its own**, not a thread. It then keeps time when the main
app is busy, and can go dark by itself when the main app freezes. It cannot help if the PC dies, so
the DAC's own behaviour still matters. Two present mechanisms are too slow to reuse for this: the
freeze watchdog (`stall.py`) waits 5 seconds, and Blackout fades over 4 beats by default.

### The simple route: DMX

Many lasers hold their own patterns and take a few slow channels: on/off, pattern, size, position,
rotation, colour. LumenSynth receives DMX but cannot send it. A **DMX Out** over Art-Net or sACN
would play such lasers, and stage lights too. LaserCube's
[16-channel layout](https://wiki.laseros.com/docs/guides/ultra-mk2-pro-manual/#dmxart-net-channel-layout)
says it matches Pangolin's, so one profile could cover both. This plays the laser's patterns, not
ours.

## 3. What makes good laser output

**Everything shares one budget.** At 30,000 points a second, a 1,000-point frame repeats 30 times a
second. At 2,000 points it is 15, which flickers. Modulaser
[warns below 35 a second and marks red below 20](https://modulaser.app/docs/guides/improve-laser-output).
Those are its own limits, not a study's.

**The number of separate shapes matters as much as their length.** Before and after each jump the
mirrors must settle in the dark. With Modulaser's default holds that costs 765 µs, or 23 points,
per shape. A worked example, for evenly spaced rings filling the field [inference]:

| Spacing between points | Points per ring, with its jump | Rings in a 1,000-point frame |
|---|---|---|
| Coarse (0.05 of a field 2 wide) | about 97 | 10 |
| Fine (0.02, [OpenLase's example](https://github.com/marcan/openlase/blob/master/examples/simple.c)) | about 200 | 5 |

A spiral is one path with a single jump per frame. That makes spirals, roses, waves and Lissajous
figures the cheapest shapes a laser can draw, and Pattern's grids and dots the dearest.

What a good converter from paths to points does (stage 3; until then the other app does it):

- **Speed.** Space points by how fast mirrors can speed up and slow down, not evenly.
  [ofxLaser](https://github.com/sebleedelisle/ofxLaser/blob/main/src/core/ofxLaserScannerSettings.cpp)
  and Modulaser both do.
- **Corners.** Wait longer at sharp corners and not at all on a straight run. In a
  [2008 paper](https://iwate-u.repo.nii.ac.jp/record/10222/files/jsas-v7n4p155-169.pdf) that raised
  one drawing from 12.2 to 18.5 frames a second, against one fixed wait.
- **Colour delay.** Mirrors lag the light, so colour is sent 50 to 200 µs late, set per laser.
- **Order.** Visit shapes in a short order, **but keep that order from frame to frame**. In a
  [Disney Research study](https://la.disneyresearch.com/wp-content/uploads/Spatio-Temporal-Point-Path-Analysis-and-Optimization-of-a-Galvanoscopic-Scanning-Laser-Projector-Paper.pdf)
  most viewers preferred the steadier order even though it was slightly slower.
- **Joined lines.** Where lines share corners, as in grids and letters, draw them in one stroke
  (an Euler path). [lasy](https://github.com/nannou-org/lasy) does this under MIT or Apache 2.0.
- **Brightness.** A short path is brighter than a long one, because the beam passes it more often.
  Dim to match, or a shrinking shape gets hotter as it shrinks.
- **Warp first, then space the points.** A four-corner pin keeps straight lines straight. The
  curved error of the two mirrors needs a grid warp.

**"30K" is not a speed limit.** It is a tuning made on a small image,
[about 8° or less](https://www.ilda.com/resources/StandardsDocs/ILDA_TestPattern95_rev002.pdf). The
same scanner is slower on a wide one, so making the image smaller is the first cure for flicker.

**Turning things into paths**

| From | How | Verdict |
|---|---|---|
| Parameters (rings, spirals, waves) | Work out the curve directly | Best: smooth, cheap, steady |
| A phase field | Trace where the phase crosses each whole cycle | The LumenSynth speciality; stage 2 |
| Audio | Draw the waveform, or left against right as an oscilloscope does | Cheap: one continuous line |
| Text | Single-line fonts, not outlines | A few words at most |
| Pictures, camera | Threshold or edge, trace, drop short pieces, simplify, cap the count | Fair for one clear silhouette; poor for textures |

## 4. Lessons from existing controllers

| Tool | How it is played | Worth taking |
|---|---|---|
| **BEYOND** ([$1,024 to $4,407](https://pangolin.com/products/beyond-license.json)) | [Pages of 100 cues](https://wiki.pangolin.com/beyond:workspace_grids_and_pages), then live size, position, colour and speed over whatever runs | [Springy sliders with mass and friction](https://wiki.pangolin.com/beyond:livecontrol). Geometry's Weight already does this |
| **QuickShow** (comes with FB3QS or FB4) | A smaller cue grid with a fixed MIDI map | Little: [no OSC](https://www.pangolin.com/compare) |
| **Liberation 2** (from $15 a month) | An 8×5 clip grid on an APC40; [faders set how much of each effect](https://docs.liberationlaser.com/en-US/reference/apc40-reference.html) | [Zone delay](https://docs.liberationlaser.com/en-US/clips/zone-delay-chase.html): one move, offset in musical time across lasers |
| **Modulaser 2** ([$199 or $499](https://modulaser.app/)) | Clips, each with [six macros](https://modulaser.app/docs/guides/macros); node graph, TouchOSC, web remote | Macros that mean the same on every clip; [morphing](https://modulaser.app/docs/guides/cues) one shape into the next |
| **MadMapper + MadLaser** | You map your own controls onto surfaces and laser materials | Limits still beams below full power by default |
| **LaserOS** (free, for LaserCube) | Content apps with one effect on top | Shows points used as a percentage |

User opinion was thin: a few forum threads, some of them old, and Liberation's praise comes from its
own forum. The complaints were about price, QuickShow's limited MIDI and beat sync, and needing an
APC40. **Modulaser 2 is the nearest rival** to this idea. What it lacks is LumenSynth's pictures
and fields in the same patch.

**What suits an instrument** [inference]

1. The same few controls for every shape, so hands learn them once.
2. Faders for *how much*, not only buttons for on and off.
3. Morph shapes; don't crossfade. Two pictures mix for free, but two laser drawings cost both
   budgets. An A/B crossfader on lasers should blend the *shapes*.
4. Copies and lasers offset by a fraction of a beat, from one gesture.
5. Hold-to-play as well as latch.
6. The budget shown while playing, and detail dropped predictably when it runs out.

**What suits a cue player, and we should skip**: hundreds of cues, timelines, timecode shows and
stored point streams. Presets and Group Swap cover a handful of recallable states.

## 5. Fit with LumenSynth

### What exists

| Feature | For a laser |
|---|---|
| Modulators, audio Followers, Master clock, Link | **Works as it is** on any new laser parameter |
| MIDI, OSC, OSCQuery, DMX In, gamepad | **Works as it is** |
| Presets, Groups, Swap (what Looks became) | **Works as it is**, except that arming must never be stored in them |
| Controller layouts and the layout editor | **Works as it is**: controls come from the manifest, and Performance marks pick the ones played |
| Tracker | **Works as it is**: a shape can follow a dancer or liquid by its x, y and area |
| Mapping's corner pin and mesh (`regions.py`, `mesh.py`) | **Maths can be reused** on points: it is NumPy already |
| Geometry (with its mirrors), Kaleidoscope | **Need a path form.** Moving and turning are simple. Every mirror or wedge multiplies the paths, so 6 wedges cost 6 times the budget |
| Pattern | **Needs a path form.** Its 17 patterns are short formulas (`patternField` in `shaders/MoireField.glsl`). Rings, spirals and lines are easy; grids and dots cost too much |
| Phase wires, Interference, the moiré beat | **Need tracing.** Edges already draws a phase wire's exact contours in a shader; a laser needs them as lists of points |
| Matrix and Bus routers | **Pictures only today.** Routing several lasers would need them to carry paths; not in the first version |
| Mixer, Compositor, Feedback, Blur, shaders, MilkDrop | **Stay with projectors.** They have no path form; only an outline of the result could be traced |
| Blackout | **Needs a laser rule**: cut at once, whatever the fade is set to |
| Canvas wizard | **Doesn't apply**: a laser has no pixels, and doesn't change the canvas size |
| Primary and Backup (ADR 0015) | **Needs a rule**: Backup's laser output stays disarmed, also after it takes over, until someone arms it |

### The one design decision: a Paths wire

I recommend a fifth **kind**, beside Picture, Phase, Coordinates and Polarization: **Paths**, a
short list of coloured curves.

GLOSSARY.md says every kind can be read as a picture. So a Paths output would draw its beam into an
ordinary texture as well, with the curves carried alongside. Viewers, the Mixer, Feedback and every
Output could then use the laser's drawing as they use any picture. The preview comes free, and the
modules are useful **even with no laser**.

The alternatives are weaker. Tracing the final picture needs no new wire, but it is unsteady and
loses the smooth curve we started from. One large laser module with everything inside avoids the
wire too, but gives up patching.

### New modules

| Module | Does | Stage |
|---|---|---|
| **Laser Shape** | Line, ring, spiral, polygon, rose, wave; morphs between them; **draw-on** (how much of the curve is drawn) | 1 |
| **Laser Geometry** | Position, size, turn, spin, copies, mirrors, and **spread**: each copy a little later in the beat | 1 |
| **Laser Out** | Corner pin, brightness, limits, mask, arming, budget meter; sends PONK, later IDN | 1, 3 |
| **Contours** | Curves from a Phase wire, or from the difference of two (the fringes); also outlines from a picture | 2 |
| **Laser Look** | The beam emulator: what a laser would look like, as a picture | 1b |
| **Scope**, **Laser Text**, **ILDA file**, **PONK In**, **IDN In** | Audio drawn as a line; single-line text; `.ild` files; other apps' lasers coming in | 5 |

**Contours in two steps.** Two Patterns' fringes can be worked out on the CPU from the same
formulas, on a coarse grid, with no wait for the GPU. Other phase wires, such as Interference's,
need a small copy read back from the GPU, as the Tracker does (`readback.py`), so they arrive a
frame or more late. That readback keeps 8 bits a channel, too coarse for phase, so it needs a float
version. The speed of either is unmeasured.

### Connecting to other laser apps

**Out of LumenSynth**

| Route | Reaches | What crosses | State |
|---|---|---|---|
| **PONK Out** | Liberation, MadMapper, TouchDesigner (by plugin) | Exact coloured curves | Stage 1. The best route |
| **NDI or Spout** | BEYOND Advanced or Ultimate, Modulaser, MadMapper; Liberation's Video Laser (NDI) | A picture, which they trace into lines | **Possible today**: send a few bright lines on black from Edges or Pattern |
| **OSC through Chataigne** | BEYOND: [cues, zones, size, position, tempo, blackout](https://wiki.pangolin.com/beyond:osc_commands) | Control only; the laser plays *their* content | **Possible today**: our Measurements go out over OSC, and Chataigne renames them for BEYOND |
| **Ableton Link** | Liberation, MadMapper, BEYOND | Tempo and bars | **Possible today** |
| **IDN Out** | HeliosPRO and newer LaserCubes, and through Libera Link most others | Finished points | Stage 3 |

- **Never send BEYOND's `EnableLaserOutput`.** It is in the same OSC list as the harmless commands.
  Leave it out of any mapping: arming belongs to the operator.
- **[Libera Link](https://github.com/sebleedelisle/libera-link)** is a free bridge (GPL-3) that
  makes Ether Dream, Helios USB, LaserCube and AVB devices look like IDN ones. So if we ever drive
  hardware ourselves, **one protocol, IDN, is enough**, and separate drivers are not needed.

**Into LumenSynth**

| Route | From | What you gain |
|---|---|---|
| **PONK In** | MadMapper, Liberation, TouchDesigner, openFrameworks | Their laser drawing as Paths, to fold, copy, feed back and project |
| **IDN In**, a pretend laser | Any app that outputs to IDN, such as MadMapper | The same, from apps with no PONK. The app believes it is driving a laser |
| **`.ild` files** | Existing laser artwork, the operators' libraries included | Ready-made drawings and loops |

IDN In is the most interesting of these. The operators could play their usual app with no laser
switched on, and it would arrive here as light to play with. An IDN stream is points already
prepared for mirrors, with the dark moves included, so it needs tidying before it is a clean curve.
laser-dac-rs has a [receiver](https://github.com/ModulaserApp/laser-dac-rs/tree/main/src/receiver)
to learn from.

### What we can bring in as emulators and modules

**Laser Look, a beam emulator.** Laser Out's preview draws clean lines. Laser Look would draw what
a real laser does, as a picture for the projectors:

- **Brightness from speed.** The dot is brighter where it moves slowly, so corners glow.
- **Scanner lag.** Corners round off as the speed rises, turned up as far as you like.
- **Flicker and scan.** Too many shapes and it starts to strobe, like the real thing.
- **Haze.** Beams fan out from a movable source point, as in a smoky room.
- **Speckle and wavelength.** The grain and colours come from what the optics modules already do.

It needs no laser, no operator and no variance, and it plays on the rig you have now. It also shows
roughly when a drawing is too much for a real laser. It is a guide only: it can't judge safety.

**Other candidates, by what they add**

| Candidate | What it is | Where it could come from | Licence | View |
|---|---|---|---|---|
| **Scope** | Audio drawn as a glowing line: a waveform, or left against right | Our own; [woscope](https://github.com/m1el/woscope) for the beam drawing | MIT | **Yes.** Audio In has mono only, so left against right needs stereo first |
| **Drawing with sound** | Shapes and text turned into oscilloscope sound | [osci-render](https://github.com/jameshball/osci-render) | GPL-3, usable here with credit | Run it beside us and play it into Scope, rather than copy it in |
| **Laser Text** | Single-line lettering | [Hershey fonts](https://github.com/techninja/hersheytextjs) | public domain data, MIT code | Yes, small |
| **`.ild` player** | Laser artwork files | Our own, from the ILDA standard | none needed | Yes, small |
| **Path joining** | Fewer jumps where lines meet | [lasy](https://github.com/nannou-org/lasy) | MIT or Apache 2.0 | Only for stage 3 |
| **3D room preview** | The rig with beams in haze | [Beam](https://github.com/dinther/Beam) | GPL-3 | Run beside us; don't rebuild |
| **Pretend laser for tests** | Checks an IDN stream against the standard | [idn-mock-receiver](https://github.com/zbear0808/idn-mock-receiver) | GPL-3 | Run beside us |

**In what order.** Scope, IDN In, then Laser Look: see the [emulator roadmap](laser-emulators.md).
All three share one way of drawing a beam, and the first two don't need the Paths wire. The `.ild`
player, Laser Text and PONK In follow as wanted.

### Laser and projectors on one surface

- **In place.** Give Laser Out the same corner pin and mesh as a Mapping's surface, and draw a
  low-power test shape over the projected grid. Line it up by eye first.
- **In time.** Both are drawn from the same frame but arrive at different moments: the laser after
  its buffer, the projector after its own delay. Laser Out needs a delay setting. If the laser is
  the later one, the picture must wait, which costs responsiveness.
- **In brightness.** A laser only adds light, and black draws nothing. Dim the projected picture
  where the laser draws, or use the laser in dark areas.
- **Near cameras and projectors.** A laser that is safe for eyes can still destroy a
  [camera sensor](https://ilda.com/camera-sensor-damage.htm) or a
  [projector's imaging chip](https://ilda.com/audiencescanningtips.htm) [both second-hand]. This rig
  uses both. Don't use the camera scan to line up a laser until that risk has been worked through.

### Playing it

A page for the main and backup tablets:

| Control | Notes |
|---|---|
| XY pad: position | Stops at the mask's edge |
| Size, Turn, Spin | Size has a floor above zero: a shape shrunk to a dot is a parked beam |
| Shape, Copies, Spread | Copies show their cost on the budget meter |
| Colour, Draw-on, Brightness | Brightness only works below the limit set at the computer |
| Status: armed, refresh rate | Display only |
| **Laser off** | Large, always in the same place. It disarms, and only the computer can arm again |

## 6. Safety

### Never rely on the app

1. **As scan-fail protection.** FDA's variance form asks for a safeguard that
   ["directly senses scanner motion"](https://www.fda.gov/media/72256/download). We only know what we
   asked the mirrors to do.
2. **As an emergency stop**, on a screen, key, MIDI pad or tablet. IEC guidance says the stop should
   [work independently of the control signal, and discourages wireless control](https://cdn.standards.iteh.ai/samples/103204/82ee2f0d6cc44336a899fb36b5371e7d/IEC-TR-60825-3-2022.pdf).
3. **As an interlock, key switch or shutter.**
4. **To say that an exposure is safe.** It must never show a "safe" mark or calculate exposure
   limits. The sources disagree on the rule for repeated pulses.
5. **As the only thing keeping a beam** off people, aircraft, cameras or projectors.
6. **To go dark** if the app, PC, cable, network or DAC fails.
7. **Instead of a trained operator** watching every beam path.

### Why

- For an accidental look of 0.25 s, the limit is [1 mW into the eye](https://sfrp.asso.fr/wp-content/uploads/2023/07/ROA5-HP201040-271.295.pdf).
  A parked 1 W beam is about a thousand times that [inference].
- A hardware scan-fail unit such as [Pangolin's PASS](https://cdn.shopify.com/s/files/1/2706/3278/files/PASSmanual_6a15574e-205c-4c4c-90bf-9c9ffb3e7f4a.pdf)
  reacts in 0.1 to 10 ms [vendor]. Even its makers say it cannot make a show safe on its own.
- **I found no recorded injury caused by a software crash or a scan failure.** The closest match to
  our risk is [South Africa, April 2026](https://lasershowsafety.info/incidents.html) [second-hand]:
  a changed zone setting inverted the aim, and beams crossed the audience for about 30 seconds.
  Changing a pin, flip or zone must therefore disarm.

### What must be hardware

| In the projector or room | In the app, as a convenience only |
|---|---|
| Scan-fail unit that senses the mirrors | Checks for parked or slow beams and tiny shapes |
| Wired E-stop, interlock, key, shutter | Laser off, arming at the computer |
| Metal masks and beam stops | A mask, applied last, after every warp |
| A power limit set on the projector | A lower brightness limit |

### Rules for the app's own design

- It starts disarmed. No patch, Preset, Swap, MIDI, OSC, modulator or restart can arm it.
- It never re-arms by itself after a crash, sleep or reconnection.
- Points outside the mask go dark. They are not pushed to its edge, which would draw a bright line.
- It refuses unusable numbers, and goes dark when frames stop for about 100 ms.
- Each DAC is tested into a beam stop by killing the app, sleeping the PC and pulling the cable,
  before it is listed as supported.

### Rules a show has to follow

**United States**

- Class 3B and 4 light shows [need a variance from FDA](https://www.fda.gov/radiation-emitting-products/home-business-and-entertainment-products/laser-light-shows).
  The show's producer needs one, and buying a certified projector does not provide it.
- Beams stay [3 m above and 2.5 m to the side of the public](https://www.fda.gov/media/72256/download),
  or [6 m above when nobody is in constant control](https://www.fda.gov/media/72658/download).
- The operator must see all beam paths and stop at once.
- Effects not in the application need an amendment. That sits badly with visuals made up on the
  spot, and I found nothing from FDA about it. **Ask before planning a US show.**
- Outdoor beams also need notice to the FAA. Some states add rules of their own.

**United Kingdom and Europe**

- In the UK, venues, organisers and operators all [hold duties](https://www.hse.gov.uk/pubns/indg224.htm).
  HSE points to a PLASA guide, which I could not get.
- Europe has no single rule. [Switzerland](https://www.bag.admin.ch/en/events-involving-laser-radiation)
  wants a certified person and 14 days' notice.
  [Sweden](https://www.stralsakerhetsmyndigheten.se/en/areas/lasers/permits-for-lasers/) wants a permit.
- The laser product standard is IEC 60825-1. Its guidance for shows is IEC TR 60825-3.

**Whether a software maker has duties is unclear.** I found no FDA statement on control software
alone. A new EU liability law counts software as a product, with an exemption for non-commercial
open source [second-hand].

## 7. The plan in more detail

**Before stage 1.** You read this and settle decisions 1 to 3. An ADR records the Paths kind.

**Stage 1: Paths and PONK (M).**

- Build: the Paths kind, Laser Shape, Laser Geometry, Laser Out with preview and budget meter, a
  PONK sender, the tablet page.
- PONK is small: [a header, then paths of floating-point x, y and 8-bit colour](https://github.com/madmappersoftware/Ponk/blob/main/Common/Cpp/PonkDefs.h).
  Its README and header disagree on packet size, so use the smaller, 1,472 bytes.
- Done when: a patch plays from the tablet for ten minutes in Beam, and then in Liberation's free
  design mode (check first that it accepts PONK without a licence), with steady shapes.
- Risks: the wire kind reaches into the graph's core. A second app shares the show PC's GPU, so
  measure frame times with both running. PONK sends nothing back, so we cannot tell that the other
  app has stopped, and arming in Laser Out only means "sending".

**Stage 1b: Laser Look (S to M).** The beam emulator, right after the Paths wire. Done when a shape
through it looks like a laser, judged beside a photo or video of one of the operators' lasers. The
risk is GPU cost at 4K, so measure it on the show PC.

**Stage 2: Fringes and outlines (M).**

- Build: Contours, with curves that keep their identity from frame to frame.
- Prototype this first, on its own and with no new wire: draw traced fringes over two Patterns and
  look. It is the most original part and the cheapest to disprove.
- Done when: the fringes of two moving Patterns stay smooth and lie on the projected moiré.
- Risks: fringes merge and split as they move, which can flicker. Near-equal patterns make a few
  wide fringes, but very different ones make too many.

**Try it on a real laser**, borrowed, with its operator and through Liberation or MadMapper. Then
decide whether stage 3 is worth it.

**Stage 3: Direct output (L).**

- Build: paths to points (section 3), scanner settings per laser, a separate sender process, IDN,
  arming and limits.
- Test against [idn-mock-receiver](https://github.com/zbear0808/idn-mock-receiver), which checks a
  stream against the standard, and a small stand-in for CI. It is GPL-3: run it, don't bundle it.
- Done when: the output looks as good as Liberation's on the same laser, and every stop test in
  section 6 passes.
- Risks: this is the largest piece, and the established tools have had years at it. If Python can't
  keep the buffer full, fall back to a helper built on libera-laser.

**Stage 4: One surface (M).** Mesh, delay matching, several lasers, spread across them. The risk is
cameras and projectors in the beam.

**Stage 5: More sources (S each).** Scope, the `.ild` player, Laser Text, PONK In and IDN In, as
wanted. Other laser hardware is reached through Libera Link, not drivers of our own.

**DMX Out (S to M)** is independent and useful for lights as well. Build it first if the venue's
own lasers are what you would play.

## 8. Not found, not checked

- **No laser, simulator or library was run.** Python's timing, contour speed and delay figures are
  estimates.
- Whether LaserCubes still stay lit when data stops, and Ether Dream 3 and 4's real buffer sizes.
- MadMapper's own manual page for *receiving* PONK. Its PONK repo documents it, and Liberation's
  developer notes confirm theirs.
- MadMapper and MadLaser prices, a BEYOND Lite price, and independent reviews of Modulaser 2 or
  Liberation 2.
- Pangolin's SDK terms, and whether FB4 accepts IDN.
- PLASA's current guide, IEC 60825-1 and most of IEC TR 60825-3 (only its free preview was read).
  FAA pages could not be opened.
- What FDA thinks of improvised content, home use or control software.
