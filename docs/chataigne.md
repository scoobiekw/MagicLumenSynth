# Running a show from Chataigne

MagicLumenSynth has no timeline of its own. To run a timed show, use a show controller: its
sequences and cues drive the app over OSC, and it can read the patch's parameters through
OSCQuery. This page uses [Chataigne](https://benjamin.kuperberg.fr/chataigne/), which is free,
open source (GPL-3.0, like MagicLumenSynth) and runs on Windows, macOS and Linux. Other OSC and
OSCQuery controllers (ossia score, QLab, TouchDesigner) work the same way.

## Start here: the example project

[`MagicLumenSynth-show.noisette`](chataigne/MagicLumenSynth-show.noisette) is a 40-second show for
the Starter rig on the same computer. To try it:

1. In MagicLumenSynth, open **File > Open patch > Routing and outputs > Starter rig**.
2. Open the project in Chataigne 1.10.5 or later (**File > Open**). Its **Show** sequence plays at
   once (Play at Load).

What it does:

| Time | Layer | What it sends |
|---|---|---|
| 0–32 s | **Crossfade** (Mapping) | the Mixer's crossfade 0 → 1 → 0, 50 times a second, to `/lumensynth/mixer/crossfade/norm/now` |
| 0 s | **Cues** (Trigger): Start | `/lumensynth/link 1`, `/lumensynth/transport/play` |
| 8 s | Take | `/lumensynth/routera/take`: Router A's Take, which lands when its Quantize says |
| 16 s | Swap | `/lumensynth/group1/swap "Rings"`: Group 1's inside becomes the library Group *Rings* |
| 24 s | Preset | `/lumensynth/pattern3/preset/recall "Default"` |
| 36 s | End | `/lumensynth/transport/pause` |
| 0–40 s | **Show time** (Mapping, off) | the show time to `/lumensynth/transport/locate`: see "Two computers" |

Every cue also sends `/lumensynth/transport/locate <its time>` first, so the app's Transport (and
any Media following it) agrees with the sequence at each cue. The project also has an **Ableton
Link** module and a **Sound Card** module that the sequence chases for LTC (below).

To run it again, press Stop then Play on the sequence. To get the Starter rig back after the Swap,
open it again. The project is written by `tools/chataigne_show.py`, and a test checks that every
message it sends is one the Starter rig answers. Change the tool and run it again rather than
editing the file by hand.

## The clip show: a timeline chased by LTC

[`MagicLumenSynth-clip-show.noisette`](chataigne/MagicLumenSynth-clip-show.noisette) is a
90-second show with no music: four short clips, cut and crossfaded, through a few Effects that
come and go, on the same computer. Chataigne's sequence chases LTC from
[`clip-show-ltc-25fps.wav`](chataigne/clip-show-ltc-25fps.wav) (25 fps, from 00:00:00:00, 95 s),
as it would follow a lighting desk or the show's audio playback. Its patch is the bundled **Clip
show** ([its guide](patches/clip_show.md)).

To run it:

1. In MagicLumenSynth, open **File > Open patch > Control and timing > Clip show: four clips on a
   Chataigne timeline**. The **Show** Viewer is the show; the two beside it are the decks.
2. Open the project in Chataigne 1.10.5 or later (**File > Open**). In the **Sound Card** module,
   pick the loopback device's input (below). Its LTC section decodes channel 1 at 25 fps.
3. Play the LTC file into the loopback device. The sequence starts when the timecode does, and
   stops when it stops. Start the file from the middle and the show picks up there.

Without LTC, press Play on the sequence instead.

What it does:

| Time | Layer | What it sends |
|---|---|---|
| 0–2 s | | black: the lead-in, while Chataigne locks to the LTC |
| 2 s | **Cues** (Trigger): Start | the Transport plays and the clips follow it; both decks back on their first clip, the second on Preview |
| 14 s | Take A | `/lumensynth/deck_a/take`: Deck A cuts to its second clip |
| 24 s | Kaleidoscope in | nothing new: it only repeats the state of the show, to catch up after a jump (below) |
| 34 s | Take B | `/lumensynth/deck_b/take` |
| 44 s | Twirl in | the state of the show, as at 24 s |
| 46 s | Take A again | `/lumensynth/deck_a/take`: back to the first clip, off air (the crossfade is on B), so the Twirl plays on it |
| 58 s | RGB shift in | the state of the show, as at 24 s |
| 64 s | Geometry preset | `/lumensynth/geometry/preset/recall "Default"`: the zoom and turn snap back, as the Zoom and Rotate curves do (and the edge back to mirror) |
| 73 s | Colour preset | `/lumensynth/colour/preset/recall "Default"`: the hue snaps back, as the Hue curve does |
| 77 s | Blur in | the state of the show, as at 24 s |
| 89 s | End | `/lumensynth/transport/pause`; the clips stop following it, so they loop on their own again |
| 2–5 s, 85–88.5 s | **Fade** (Mapping) | Colour's Value 0 → 1, and back to 0 |
| 20–26, 46–52, 68–74 s | **Crossfade** | the Mixer, Deck A → B → A → B |
| 2–64 s | **Zoom**, **Rotate** | Geometry's rotation (0 → 120°) and scale (1 → 2.06), zoomed always enough for the turned picture to fill the frame; back to 1 and 0° at 64 s |
| 30–73 s | **Hue** | Colour's hue shift, back to 0 at 73 s |
| 24–44 s | **Kaleidoscope**, **Kaleidoscope turn** | its Mix 0 → 1 → 0, and its rotation |
| 44–60 s | **Twirl**, **Twirl angle** | its Mix, and its angle one way then the other |
| 58–72 s | **RGB shift**, **RGB shift turn** | its Mix, and its rotation |
| 76–88.5 s | **Blur** | its Amount |

Every Mapping sends to its parameter's `/now` address, so its curve lands as drawn.

Every cue but the last starts by sending the state of the whole show at that moment:

- `/lumensynth/transport/locate <its time>` and `play`;
- `follow 1` to each clip;
- each deck's Program and Preview, and Geometry's edge;
- every Mapping's value.

Then it does its own job. This is what puts the app right after a jump in the timecode. A jump skips
the cues it passes, and Chataigne sends a Mapping only when its value changes. The next cue, at most
12 s later, puts everything where it should be, however the patch was left. (Tested: started at
30 s, the clips looped on their own until the cue at 34 s, then followed the show.)

Effects at Mix 0 cost nothing, so the patch stays light on a laptop.

The project, the patch, the clips and the LTC file are written by `tools/chataigne_clip_show.py`
(`--clips` makes the clips too, with ffmpeg), and a test checks that every message the project
sends is one the patch answers. Change the tool and run it again rather than editing the files.

### Playing LTC into Chataigne on one computer

Chataigne reads LTC from an audio input, so the file must be played into a device whose output
comes back as an input: a loopback device.

- **Windows**: [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) (free). Play the file to
  **CABLE Input** (in the player, or as the default output while it plays) and pick **CABLE
  Output** in the Sound Card module. With **Voicemeeter** instead: play it to **Voicemeeter AUX
  Input**, send that strip to bus **B2** only, and pick **Voicemeeter Out B2**.
- **macOS**: [BlackHole 2ch](https://existential.audio/blackhole/) (free). Set the Mac's output
  to **BlackHole 2ch** while the file plays (or play it from an app that picks its output), and
  pick **BlackHole 2ch** in the Sound Card module.

Keep the LTC out of the speakers: it is a loud, harsh buzz. With two computers, play the file on one
into the line input of the other.

## What goes where

| Chataigne does | MagicLumenSynth does |
|---|---|
| the timeline: sequences, automation curves, cues | everything that must land on a frame or a beat |
| Go, hold, jumps and show logic | Quantize: a cue fires a Take or Trigger, and the app lands it on the beat or bar |
| LTC: chase and send | glides, Autos (fades) and Modulators |
| other gear (DMX, MIDI, audio playback, ...) | Media play heads: Chataigne sends play and locate, and the app runs each one frame-accurately |

A message from Chataigne lands on the app's next frame. If it must land exactly on a beat, fire
a Trigger that has a Quantize (a Router's `take`, or set `program` on a Router whose Quantize is on)
and let the app time it.

## Ports, and where feedback goes

| | Port | |
|---|---|---|
| OSC in (Chataigne → app) | UDP **9010** | every parameter, Trigger and command (**Help > OSC addresses**) |
| Feedback (app → Chataigne) | UDP **9011** | values that changed, at most 30 bundles a second |
| OSCQuery | TCP **9109** | the parameter tree, with types, ranges and choices |

**File > Settings > Connections** changes them. With Chataigne on another computer, set the OSC module's
remote host to the app's computer.

**Feedback goes to the last 8 devices that sent OSC**, so Chataigne and a TouchOSC tablet can both
follow the app. A device gets feedback only once it has sent something. An OSCQuery module's
**Listen** gets its values over its own WebSocket instead, so it doesn't depend on this.

## Building your own

### The module

Add an **OSCQuery** module (**Protocol > OSCQuery** in the Modules panel's add menu) and pick
*MagicLumenSynth on <computer>*, or set its remote host to the app's computer and its port to
**9109**. (Until MagicLumenSynth 0.3.22 the port was 9012. A module given that port by hand needs the
new one.) The module builds the patch's parameters as Chataigne values with their ranges. Choices
become drop-downs and Triggers become buttons; [the README](../README.md#chataigne-and-other-oscquery-clients)
has more. Turn on an instance's **Listen** to see its values follow the app.

For messages the tree doesn't list (`/now`, the Transport, `patch/load`), add a generic **OSC**
module too (**Protocol > OSC**). Under **Output**, set the remote host (127.0.0.1 on the same
computer) and remote port **9010**. Under **Input**, set the local port **9011** for feedback;
**Auto Add** (on by default) lists every value the app feeds back under the module's Values. The
example project uses this module alone.

### Automation

A plain address glides to each new value over the parameter's glide time, so a curve sent 50
times a second would arrive smoothed and late. Two ways to have it land as drawn:

- **With the OSCQuery module: set the parameter's glide to 0.** Each instance has a **Glide
  times** container with every float's glide time in seconds (`/lumensynth/<instance>/glide/<param>`).
  Set the parameter's to 0 there; it is saved with the patch, so once is enough. Then add a
  **Mapping** layer, draw its curve, and in its Outputs set that parameter's value on the OSCQuery
  module.
- **With the OSC module: send to the parameter's `/now` address**, `/lumensynth/<instance>/<param>/now`,
  or `/norm/now` for 0..1 across the parameter's range. In the Mapping layer's Outputs, add a
  **Custom Message** with the address and one Float argument linked to the mapping's value. `/now`
  skips the glide for that message only, so the parameter still glides when moved by hand or by
  TouchOSC. The example project does this.

Over OSC, a glide time is `/lumensynth/<instance>/<param>/glide <s>` (no argument: back to the
module's).

The app takes several hundred messages a second without losing any (tested at 500 a second from
ten Mapping layers).

### Cues

Add a **Trigger** layer and a cue at each moment. In each cue's consequences, add commands on the
OSC module, **Custom Message**, with the address and its arguments:

| To | Address | Arguments |
|---|---|---|
| take a Router | `/lumensynth/<router>/take` | none |
| swap a Group | `/lumensynth/<group>/swap` | the library Group's name (String) |
| recall a Preset | `/lumensynth/<instance>/preset/recall` | the Preset's name (String) |
| fire any Trigger | `/lumensynth/<instance>/<trigger>` | none |
| set a value | `/lumensynth/<instance>/<param>` (or `/now`) | the value |
| run the Transport | `/lumensynth/transport/play`, `pause`, `stop`, `locate <s>` | |
| open a patch | `/lumensynth/patch/load` | the patch file's path (String) |

With the OSCQuery module, a cue can set the same things as values instead: a Router's `take` is a
button, and `swap` and `preset/recall` are drop-downs of the names there are.

Put a `locate <cue time>` on cues as well when Media follow the Transport: it costs nothing and
keeps the two in step (see "Two computers").

### Link

Add an **Ableton Link** module (**Protocol > Ableton Link**) and turn on Link in the app (send
`/lumensynth/link 1`, as the example's first cue does). Both then share one tempo and bar
phase with every other Link app on the network, and the app's Quantize lands cues on that bar.

### LTC

To follow timecode from a lighting desk or audio playback, feed LTC (timecode carried as sound) into
Chataigne. Chataigne chases it and drives the app, which needs no timecode input of its own. Add a **Sound Card** module
(**Hardware > Sound Card**), pick the input that carries LTC, and turn on its **LTC** section (the
channel and frame rate are there). In the sequence, set **LTC Sync Module** to that module, **LTC
Mode** to *Receive* and **LTC Sync Tolerance** to 0.05 s. The example project has this set up; only
the input device needs choosing. This was tested with LTC only, not MTC (timecode over MIDI).

The sequence then follows the timecode: it plays when the timecode runs, and jumps when the
timecode jumps by more than the tolerance. Its cues fire as it passes them. A jump skips the cues
in between, so put a `locate` on each cue, or turn on the **Show time** layer, to bring the app's
Transport along.

## On the show computer

- **Start Chataigne without its window**: `Chataigne.exe "C:\Shows\MyShow.noisette" -headless`.
  The path must be absolute and must come **before** `-headless`; after it, Chataigne doesn't load
  the file.
- **Or load the project when Chataigne starts**: in Chataigne's preferences, under *Startup and Update*, turn on
  *Load specific .noisette on startup* and pick the file. It applies only when no file is given on
  the command line and *Load last .noisette on startup* is off.
- **Play at Load**, in the sequence's settings, starts the show as soon as the project loads.
- Start MagicLumenSynth with the show's patch: `python -m lumensynth --patch show.json` (or the
  app, which opens the patch it had last). `--headless` runs it without a window or page.

Chataigne opens only one copy of itself. Opening a project while it runs replaces the project it
has open.

## Two computers

On one computer, Chataigne's sequence and the app's Transport run from the same clock, so they
don't drift apart: a 10-minute test measured no drift. With Chataigne on a **second computer**, the
two clocks differ slightly, by about 0.04–0.2 s an hour, so a long show slowly slips. There are three
fixes, simplest first:

1. **A `locate` on each cue** (the example does this). Tested with a clock running 0.05 % off and a
   `locate` every 30 s: the Transport stayed within about 50 ms of the sequence.
2. **Stream the show time**: turn on the example's **Show time** layer, a Mapping layer whose
   curve is the sequence's own time, sent to `/lumensynth/transport/locate` 50 times a second.
   Untested: each locate places the Transport where Chataigne was a moment ago, so a video
   following it may show a frame twice now and then. Audio rides through it (it resyncs only past
   80 ms).
3. **Timecode**: Chataigne chases LTC from the show's timecode source (above) and drives
   the app with cues. For a show locked to other gear: LTC, Tolerance 0.05, and a `locate` on
   each cue.
