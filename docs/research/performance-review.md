# A performance review: fader moves, hot paths and the founding decisions

Research, 2027-01-01, for the maintainer to decide on. Nothing in the app was
changed: the fixes below were tried as throwaway prototypes patched in at run time, to get real
numbers. The code was read at `81eccd6a`. The question:

> last nights performance was a success, however there were noticeable frame drops [...] review
> code for places during crossfades and other fader moves that could cause the performance hits.
> But more generally, look for any code that can be optimized. Many .1ms savings add up. Go back
> to architecture decisions, language, models everything. Decisions made before the Synth evolved
> and grew may not hold up.

The show of 2026-12-31 ran at 1080p30 with only a Full Screen output (no Spout or NDI out), and
during many of the stalls its sources were two UVC cameras, one NDI|HX camera and shaders, with no
clips playing. The show laptop was measured later the same day: "What the laptop showed", below.

## The short answer

This is a review, not a fix list. It was written before the show laptop was measured; the
figures in Parts 1 to 4 are the dev PC's.

**Since then** the laptop has been measured ("What the laptop showed"). Its graphics card is not
the limit, a frame's own work fits its 33 ms three times over, and the missing-camera stall did
not happen at the show. The stutter exists only in the whole app: other threads taking the
interpreter from the frame, or the display showing frames unevenly though none is late, which
nothing in the app measures. Part 5 is about holding the frame rate by design and not cost by
cost.

**A frame has three costs, and each one goes back to an early choice.** The show patch, two
cameras, an NDI source and shaders, mid-crossfade, 1080p30, on the dev PC:

| Cost | How much | The early choice behind it |
|---|---|---|
| Python deciding what to draw | about 5 ms of the frame thread's 8 to 9.6 ms (54 to 63 percent; 68 percent in the bundled instrument) | the walk works everything out again every frame, for all 119 instances and 2,070 parameters |
| The graphics card drawing it | 4.1 ms for 18 passes at full clocks, 8.5 ms at the clocks it falls to at 30 fps | a wire is a canvas-size picture and a module is a full-screen pass; the frame is paced by sleeping, so the card idles |
| Waiting | slow frames (p95) of 18 to 38 ms, worst 40 to 60 | one lock and one interpreter for every thread; pictures leave through Spout, even to the app's own window; sources are read inside the walk |

What the measurements say about each:

1. **Python's share is larger than the earlier research found**, and larger than the first
   version of this report said. It is not the language's speed so much as what the walk does:
   it asks of every instance, every frame, whether it rests, cuts, holds or draws, and builds
   every running instance's parameter values again. Compiling the same code (Cython, as the
   release builds do) saves 0.4 to 0.6 ms of it. A walk that keeps its answers until something
   changes them is estimated to save 3 to 4 ms, and has not been tried.
2. **The card takes two to three times as long for the same passes at 30 fps as at 120**,
   because it clocks down between frames: a pass that only copies its input costs 0.13 ms at
   full clocks and 0.45 to 0.55 ms at 30 fps. Quality (8, 16 or 32 bits) made no measurable
   difference and the canvas size little. The number of passes is the lever: at one end of the
   crossfader 6 of the 11 passes drawn show their input unchanged, 3.9 of the card's 8.1 ms.
3. **The frame drops are waits**: for the Full Screen's second thread (p95 10-12 → 18-30 ms),
   for the card in the Spout send (11 ms median, 26 p95), for a camera that isn't connected
   (20 ms every 2 s; the bundled instrument does this too on a PC without its camera), for the
   garbage collector with a page open (13 to 17 ms), for the page's server to let go of the
   interpreter.

**What holds up**: OpenGL 3.3 through moderngl (about 60 microseconds of CPU a pass), 16-bit
float pictures, CPU decoding as such (no hardware decoder takes HAP or ProRes), one process.

**What does not**: the walk as an every-frame interpreter, a pass for every module whatever it
does, sleep pacing that lets the card idle, every thread under one lock, Spout as the only way
out, and sources copied on the frame thread. Part 3 takes each in turn: what it forced later,
what it costs now, what could replace it, and whether that can be done in steps.

**What is needed from the maintainer**: the laptop measurement below. It says whether the
laptop is short of CPU, of card, or of neither, and that decides which choice to prototype
first.

## How it was measured

- **Where**: the dev PC (Ryzen 7 5800X3D, RTX 2080 Ti, one 1080p60 display), from source, so the
  graph walk ran as plain Python, not the release builds' Cython. The CI runner on this PC was
  idle for every run. One timing ran at a time.
- **What**: a copy of the show patch (`live patch backup 2026-12-31 2.11pm.json`, 119 instances)
  and the bundled Performance instrument, at 1920x1080, 30 fps, Quality Medium.
- **How**: `tools/fader_sweep.py` (new, on this branch) runs a throwaway Host, moves faders by
  their Perform names at a controller's rate (100 messages a second, through the same one batch a
  frame that OSC uses), and reports each part of the move apart: the low end, the sweep, the
  middle, the high end. A frame's time is its work under `Host.lock`. `--stages` times the steps
  inside a frame, in the faster half of the frames and in the slowest tenth, and says which steps
  a worst frame spent longer in than usual. `--full-screen` keeps the Full Screen's own path.
- **The whole app**: an own copy (`tools/own_copy.ps1`) with the same patch, its crossfader moved
  over OSC, with and without the page open in a headless Edge. Frame times came from a logger
  patched into the copy at start-up.
- **Prototypes**: each fix was patched in at run time from a scratch file. None is in the repo.
  "Prototypes", near the end, says what each one did.
- **Repeats**: results here vary by 10 to 20 percent from run to run, and by more when the card
  changes its clocks. Where two runs exist, both are given as a range.

- **Lines and functions**: `fader_sweep --lines N` looks at the frame thread about a thousand
  times a second while it works (`sys._current_frames`) and counts the line it is at and every
  function on its stack. cProfile can't do this: on Python 3.12 it counts every thread. A call
  into C that keeps the interpreter lock is seen at the line after it, so the calls that matter
  (Spout's send, NDI's copy, the upload) were also timed one by one. The looking itself adds
  about 5 to 15 percent to a frame.
- **The card's time by instance**: `fader_sweep --gpu` keeps the timer query the app already
  puts round each instance's passes. An Output's encode is not inside one.
- **Compiled code**: `tools/compile_graph.py` built `graph`, `params`, `routers` and `on_air`
  with Cython 3.3 into a scratch copy, and the same sweep ran from it, turn about with the
  plain one.

Two mixes of sources were used:

- **Clips**: four 1080p30 clips, two a side, and a fifth as the logo. HAP Alpha or ProRes 4444.
  This is the heaviest mix for uploads.
- **The show's mix**: a camera and a shader on Side A, an NDI source and a second camera on Side B,
  no clips. The cameras were virtual cameras and the NDI source was full NDI at 1080p30, not
  NDI|HX: see "What could not be measured".

## Part 1: where a frame's time goes, level by level

The show patch with the show's mix of sources, a Video Out, 1080p30, host alone. "At the ends"
is the crossfader at rest on either side, "in the fade" the sweep and the held middle.

### The frame thread, by kind of work

From 1,028 looks at the ends and 1,503 in the fade. Each row is the lines' own time in that
file, in ms a frame:

| Where | at the ends | in the fade | What it is |
|---|---|---|---|
| `graph.py`, without its draw calls | 1.59 | 2.36 | the walk: which instances run, rest, cut or hold; wires followed; uniforms set |
| `params.py` | 1.59 | 1.64 | every instance's glides, rates and modulators moved on; every running instance's values built |
| `on_air.py` | 0.29 | 0.57 | what feeds an Output that is on air |
| `manifest.py`, `routers.py`, `services.py`, `clock.py`, `host.py`, `cues.py` | 0.69 | 0.65 | lookups |
| **Python deciding what to draw** | **4.2 (63%)** | **5.2 (54%)** | |
| `receives.py` | 0.38 | 1.63 | NDI's copy of a frame out of the NDI library: 1.21 ms a new frame, timed apart |
| `sends.py` | 0.82 | 1.20 | Spout's `sendTexture`: 1.60 ms median timed apart (`setFrameSync` after it: 0.00) |
| `pixel_upload.py`, moderngl | 0.68 | 0.80 | a 1080p frame copied to the card: 0.46 ms; GL calls |
| `graph.py` `_pass` | 0.29 | 0.54 | the draw calls of 11 to 18 passes |
| **Calls that leave Python** | **2.2** | **4.2** | |
| the frame | 6.65 | 9.59 | without the looking, the medians are 3.8 at the low end, 7.4 at the high end and 7.9 to 8.1 in the fade |

The bundled Performance instrument, the same way: 3.8 ms at the ends and 4.7 in the fade, of
which 2.6 and 3.1 ms are the same five Python rows (68 percent).

### By function

In the fade, with what each calls (ms a frame):

| Function | ms | |
|---|---|---|
| `Host.run_frame` | 7.43 | |
| `Graph._run_these` (every instance) | 5.73 | |
| `Graph._hold_key` | 2.56 | 2.08 of it is NDI In and Camera In taking their frame, which they do from inside the walk |
| `Graph._pass` | 2.09 | uniforms, binds, the draw |
| an Output's `after` | 1.14 | 1.04 the Spout send |
| `Host.set_time` | 1.09 | `Graph.advance` 0.95: all 119 instances' parameters move on, drawn or not |
| `Graph.passes_through` and `resting` | 0.97 | asked again for every wire followed |
| `on_air.sent` and `live_outputs` | 1.24 | |
| `Graph.values` (`ParamValues.now`) | 0.60 | a new dict of every parameter for each instance that draws |
| `Graph.through` | 0.60 | |
| `Graph._describe`, `_cut`, `_neutral`, `_copy_loops` | 0.35 to 0.43 each | |

The functions' own time, largest first: `NdiReceiver.latest` 1.28, `SpoutSender.send` 1.20,
`ParamValues.advance` 0.63, `Graph._pass` 0.54, `ParamValues.now` 0.47, the walk's generator
expressions 0.31, `_run_these` 0.26, `PixelUpload.write` 0.24, `ParamValues.modulated` 0.23,
`_through` 0.19, `_set` 0.19.

### Single lines

Lines that are worth a look by themselves (in the fade, ms a frame):

| Line | ms | What it does |
|---|---|---|
| `params.py:671-672` | 0.33 | `advance`: each glide looks its parameter up again to ask whether it runs per bar |
| `params.py:687-695` | 0.40 | `now`: the loop over every parameter of every instance that draws |
| `graph.py:1084` | 0.13 | `_run_these`: rests and bypassed asked once more for each instance |
| `manifest.py:548` | 0.10 to 0.12 | `parameter()`: a miss in the dict falls to a search of every parameter, lowercasing each |
| `receives.py:142` | 0.10 | a source's frame rate: a sum over its last frames' times, every frame |
| `routers.py:35` | 0.07 to 0.12 | `routers.of`, asked of every instance several times a frame |
| `graph.py:371` | 0.05 | an instance's `send`: a search of its services with `isinstance`, at each call |
| `graph.py:907` | 0.09 to 0.19 | `_set`: every uniform written every pass, changed or not |

Each is a tenth of a millisecond. Together the ones above are about 1.3 ms. They are symptoms
of one choice (Part 3, the walk), and fixing them one by one would leave it in place.

### Compiled against plain Python

The same sweep from the Cython build, turn about with the plain one, two runs each:

| Part | plain | compiled | saved |
|---|---|---|---|
| low end | 3.79 to 3.84 | 3.38 to 3.43 | 0.4 |
| sweep | 8.07 to 8.10 | 7.43 to 7.52 | 0.6 |
| middle | 7.87 to 7.97 | 7.25 to 7.34 | 0.6 |

About 10 percent of the Python in those four files. Cython compiles this code as it is written:
dicts, sets and generator expressions stay what they are. (A third plain run lost its NDI source
and is left out.)

### The graphics card, by instance

The card's time for each instance's passes, ms a frame, paced at 30 fps and at 120:

| | 30 fps | 120 fps |
|---|---|---|
| low end | 8.1 in 11 passes | 2.2 to 2.6 |
| in the fade | 8.5 in 17.8 passes | 4.1 in 18.4 |
| high end | 6.1 in 13 passes | 3.0 |
| a Mixer or Geometry that shows its input unchanged (`mirror1_mix`, `side_a_fx`, `comp_geo`) | 0.45 to 0.55 each | 0.12 to 0.14 each |
| the Plasma generator | 1.5 to 2.3 | 0.37 to 0.39 |
| a Compositor with two layers | 0.5 to 0.8 | 0.30 to 0.34 |
| a Geometry that moves its picture | 0.5 to 0.74 | 0.45 to 0.48 |
| an NDI In or Camera In (its conversion pass) | 0.12 to 0.28 | 0.13 to 0.14 |

- **The card is two to three times slower on the same work at 30 fps.** Between frames it has
  nothing to do, and it lowers its clocks. The bundled instrument shows the same: 8.5 ms in the
  fade for 10 passes, 3.2 ms of it one generator.
- **Quality makes no measurable difference**: in the fade at 120 fps, 4.22 ms at Low (8 bits),
  4.13 at Medium (16-bit float), 3.92 at High (32-bit float). At 30 fps the order was even
  reversed (9.0, 8.5, 6.2): the heavier the work, the higher the card keeps its clocks.
- **Canvas size makes little**: 1280x720 has 2.25 times fewer pixels and took 6.2 ms against
  8.5 in the fade at 30 fps.
- **Passes that change nothing.** At the low end, `crossfader`, `mirror1_mix`, `mirror2_mix`,
  `mirror3_mix`, `side_a_fx` and `comp_geo` are drawn and, by the passes audit's reading of
  the patch, show their input unchanged: 3.9 of the card's 8.1 ms at 30 fps, 0.74 of 2.4 at
  120. (Not checked pixel by pixel.)
- On the show laptop's card, taken as half as fast, the fade's passes would be 8 to 17 ms.
  That is an estimate: "One measurement on the show laptop".

### The control path

One call at a time on the loaded patch, with no frames running:

| Call | median | worst | Under `Host.lock` |
|---|---|---|---|
| one MIDI CC mapped to the crossfader (`MidiMap.message`) | 0.67 ms | 2.2 | yes |
| one MIDI CC nothing is mapped to | 0.57 ms | 1.6 | yes: every message lists the patch's Triggers first (`host.py:1895`) |
| `Host.controls()`, the full listing | 9.1 ms | 19.6 | yes |
| `Host.patch()` | 1.3 ms | 2.1 | yes |
| `Host.moving_controls()` | 0.74 ms | 0.9 | yes |
| an OSC message | one batch a frame: 0.5 to 0.9 ms in `set_time` for all of them | | applied by the frame thread |

A MIDI fader sends a hundred or more messages a second: 60 to 70 ms a second of the lock and
the interpreter for each fader moving, about 2 ms a frame, taken from the frame thread at
moments of its choosing. OSC was given its one batch a frame in #329. MIDI was not.

### The page

- **In the browser** (`tools/page_profile.py`, the show patch): 2.6 ms to render a poll, 4.1 at
  worst, 47 polls in 6 s, 9,213 elements, 56 DOM writes for a poll in which nothing changed.
  The browser's side is light.
- **In the app**: each poll's state takes 9 to 20 ms of Python to build (40 to 70 at worst),
  seven or eight times a second: 70 to 160 ms of every second in which the server's thread
  holds the interpreter in 5 ms slices. Part 2, "The page", has what that does to the frames.

## Part 2: what a fader move costs

### The path of one message

| Step | Where | Cost |
|---|---|---|
| OSC arrives | the OSC server's thread; waits for the next frame and is applied at its start, all of a frame's messages as one batch (`Host.at_next_frame`, #329) | the sender's call takes one frame (33 ms at 30 fps); the frame pays about 0.5 to 0.9 ms in `set_time` for the batch and the glides |
| Web controller, page | their own threads, under `Host.lock` | not measured apart |
| MIDI | its thread, one message at a time under `Host.lock`; each walks the patch for triggers (`midi.py:473`, `host.py:2799`) | estimated 0.4 to 1 ms a message, not measured |
| The value changes | the next frame draws with it | nothing by itself |
| A level leaves 0 | the instances behind it wake | one frame of 15 to 25 ms, below |
| Every move | `host.revision` goes up: the page's poll rebuilds its slow parts, feedback goes out to controllers | on other threads, but they hold the interpreter: "The page", below |

### What changes in the frame during a fade

The crossfader at either end: 31 instances draw. Anywhere between: 48. Nothing else changes
mid-fade: no programs compile, no textures are made, and the garbage collector is idle (with no
page open).

**The first step** of a fade wakes the other side. On that one frame (clips mix):

- 12 or more instances wake, and 32 to 43 textures and framebuffers are made or taken: 8 to 10 ms
  in `Graph._give_pictures`. It gives pictures to every instance of the side, 20 of them, though
  5 are drawn into.
- The side's sources start: 11 ms in the two clips' first uploads, or 6 ms for an NDI source and a
  camera.
- The frame takes 22 to 25 ms, against 8 the frame before.

The same happens when Master leaves 0 (36 instances wake) and, smaller, for Logo (4) and a Mirror.

### The crossfader, clips mix, Video Out

Show patch, four HAP Alpha clips and a logo clip, host alone, ms a frame:

| Part | median | p95 | p99 | worst | over 33.3 ms |
|---|---|---|---|---|---|
| low end | 8.7 to 11.4 | 10 to 25 | 15 to 27 | 15 to 30 | 0 |
| sweep | 15.2 to 20.8 | 29 to 38 | 39 to 59 | 42 to 59 | 4 of 150, 4 of 90, 14 of 90 |
| middle, held | 12.9 to 19.6 | 29 to 37 | 34 to 52 | 41 to 52 | 2 of 120, 3 of 60, 11 of 60 |
| high end | 8.3 to 9.4 | 10 to 17 | 18 to 28 | 18 to 28 | 0 |

Three runs. So a fade nearly doubles the median and triples p95, and a few frames in a hundred
miss 33 ms, on a PC about twice as fast as the show laptop.

**Where the slow frames spend it** (`--stages`, the sweep, faster half of the frames against the
slowest tenth):

| Step | usual | slowest tenth |
|---|---|---|
| the whole frame | 10.9 | 24.8 |
| the Spout send | 4.9 | 14.6 |
| the clips' uploads (4.4 a frame) | 2.2 | 3.3 |
| glides and modulators (`set_time`) | 0.6 | 0.6 |
| every module's pass, without the send (18 passes) | 0.6 | 0.7 |
| feedback copies | 0.2 | 0.2 |

The send is where the time goes, and it is all waiting: with a `glFinish` put just before it, the
finish took 11.4 ms at the median, 26.5 at p95 and 34.6 at p99, and the send itself 0.3 ms. Spout
locks the shared texture for Direct3D, and that lock waits until the card has drawn everything
queued.

**Why the card takes that long.** At 30 fps this patch loads the card lightly, so it clocks down.
Frames drawn while its memory clock read 810 MHz took 29.9 ms at the median (75 frames); frames at
7000 MHz took 17.9 (71 frames), in the same sweep. Paced at 60 fps the same patch took less time a
frame than at 30: 15.9 ms against 20.8 in the sweep, 6.6 against 9.0 at rest. A fade doubles the
load, the card changes state, and the frames on either side of the change are the slow ones.

The other spike in these runs came every 2.03 s and is the camera retry, below.

### The other faders

Same mix. "As it is" against three prototypes together (send deferred, uploads through mapped
buffers, no wait for a camera that failed before):

| Move | as it is: median, p95, worst | with the three: median, p95, worst |
|---|---|---|
| Master, sweep | 9.2, 21.3, 37.9 | 6.7, 11.8, 11.9 |
| Logo, sweep | 9.0, 18.5, 39.0 | 6.9, 8.0, 8.1 |
| Mirrors, sweep | 7.4, 9.4, 9.5 (28.8 at rest) | 6.8, 8.5, 8.5 |
| A FX, sweep | 8.0, 9.8, 32.5 | 6.8, 7.3, 8.2 |
| A Kaleido, sweep | 7.5, 9.2, 29.5 | 6.7, 9.1, 9.3 |
| Crossfader, Master, Logo, Mirrors and A FX at once, sweep | 14.1, 21.8, 22.3 | 9.9, 17.0, 22.0 |
| the same, held in the middle | 13.0, 19.2, 20.0 | 9.6, 11.5, 12.9 |

One run each. An effect's Mix or a Mirror costs a pass or two, under 1 ms. The levels that wake a
side (Crossfader, Master) are the ones that cost.

The bundled instrument at 1080p, with its own pattern sources: 3.0 ms at rest, 3.6 in a crossfade
(p95 5.6), 3.7 with four faders at once. Its frames show the same single spikes of 20 to 26 ms:
its Camera In names a camera too, and on a PC without it the retry below stops a frame every 2 s.

### The show's mix, and the Full Screen

Two cameras, an NDI source and shaders, host alone, the crossfader swept. Two runs each:

| Output | sweep: median, p95, worst | middle: median, p95 | high end: median, p95 |
|---|---|---|---|
| Video Out (no window) | 7.9 to 8.1, 10.0 to 11.7, 22 to 29 | 7.7 to 7.8, 9.8 to 10.6 | 7.3 to 7.4, 7.8 to 9.3 |
| Full Screen as it is | 9.6 to 11.1, 18.8 to 24.1, 25 to 31 | 9.8 to 10.4, 18.1 to 30.5 | 9.1 to 9.7, 17.5 |
| Full Screen drawn on the frame thread, no Spout (prototype) | 9.1 to 10.2, 12.3 to 13.3, 25 to 27 | 8.9 to 9.6, 11.3 to 12.0 | 8.4 to 9.1, 11.0 |

The Full Screen's window was 480x270 px in a corner of the display, not covering it, so the
window's own drawing is understated. Two more runs of "as it is" got no frames from the sources
and are left out.

How the Full Screen works now (`screens.py`, `services.py:622`): the frame thread encodes the
picture and sends it over Spout, as a Video Out does. A second thread owns the window, with a GL
context of its own. At every refresh of the display it takes the shared texture from Spout, draws
it and swaps. Both threads' Spout calls hold Python's interpreter lock while they wait for the
card, so each can stop the other, and the frame thread stops at whatever line it is on. With the
send deferred (which fixes a plain Video Out) the Full Screen's p95 stayed at 17 to 18 ms: the
waiting moved out of the send into the rest of the frame.

A Mapping's projector window takes the other path (`projectors.py`): its context shares objects
with the host's, the frame thread draws it after the frame's sends, and swaps it after it has let
`Host.lock` go. The prototype gave the Full Screen that path.

### A source that isn't there

`uvc2_cam` in the show patch names a camera this PC doesn't have. `Receives._receiver` tries a
failed source again every 2 s (`RETRY_AFTER`), and each try waits up to 50 ms on the frame thread
for the open to answer (`OPEN_GRACE`, `receives.py:1230`). Listing the cameras takes about 20 ms,
so every 2.03 s one frame is 19 to 25 ms longer: seven times in 14 s, each in
`SourceService.idle`. Mid-fade that is a frame of 26 to 31 ms on this PC.

With no wait for a source that has failed before (prototype), the spikes were gone.

A missing NDI source costs nothing: its poll took 0.01 ms.

Whether this happened at the show depends on whether a Camera In named a camera that wasn't
plugged in. The log on the laptop will say ("One measurement", below).

### The whole app

An own copy, the show patch, the crossfader moved over OSC. Clips mix:

| | holding still: median, p95, worst | sweep: median, p95, worst | over 33.3 ms, of all frames |
|---|---|---|---|
| no page, as it is | 16.0, 23.0, 41.9 | 25.9, 28.9, 50.2 | 6 of 423 |
| no page, three prototypes | 6.9, 7.7, 8.6 | 10.0, 11.0, 12.3 | 0 |
| page open, as it is | 21.4, 37.5, 58.2 | 16.4, 20.1, 40.0 | 33 of 418 |
| page open, three prototypes | 13.0, 15.8, 17.3 | 15.4, 19.4, 24.0 | 0 |

The page was a headless Edge showing the patch's own layout, which has ten Viewers. With the page
open both sides always run, because Viewers show them, so a fade changes little. "Holding still,
page open, as it is" includes the page's first seconds.

### The page

With the page open and the show's mix (11 ms of work a frame, no frame over 17 ms):

- **Frames start late.** The gap between frame starts had a p95 of 36 ms and a worst of 44 to 50,
  against a p95 of 33.3 to 34.1 with no page. The frame thread was waiting to run, not working.
- **The garbage collector** ran a full collection one to three times in 4 s, 13 to 17 ms each. It
  stops every thread. With no page: once a run.
- **The page's poll** built its state seven or eight times a second, 9 to 20 ms of Python at the
  median and 40 to 70 at worst, on the server's thread. Python runs one thread at a time, so that
  is time the frame thread can be kept waiting in 5 ms slices.

Two prototypes:

| | full collections | gaps between frame starts: p95, worst |
|---|---|---|
| as it is | 13.1 to 15.7 ms | 35.5 to 36.0, 38 to 45 |
| `gc.freeze()` once the patch has loaded | 2.5 to 3.9 ms | 35.7 to 37.8, 39 to 46 |
| and a thread switch interval of 0.5 ms (Python's default is 5) | 2.4 to 4.6 ms | 33.3 to 33.9, 35 to 38 |

With the shorter interval the page's state took twice as long to build (19 to 34 ms at the
median): the frames got steadier at the page's expense. One run each.

## Part 3: the early choices, and what each one forced

Each of these was right, or cheap, when it was made. Each then shaped what was built on it.
In the order of what they cost a frame now:

| Choice | What it forced later | Costs now | Verdict |
|---|---|---|---|
| A. The walk works everything out every frame | rest, cut, hold and on-air rules asked per instance per frame; parameters as Python objects moved on one by one | about 5 ms a frame of Python | **Change the walk, keep the language**: prototype a walk that keeps its answers |
| B. A wire is a canvas-size picture, a module is a full-screen pass | a pass to show an input unchanged; the texture pool; pictures handed out when a side wakes; the rules in A, which exist to skip passes | 4 to 8.5 ms of card for 18 passes here; a 22-25 ms first step of a fade | **Keep the model, stop drawing passes that change nothing, prototype fusing** |
| C. The frame is paced by sleeping | the card idles and clocks down; every wait for the card is two to three times longer | the card's 4.1 ms becomes 8.5 | **Check the driver's setting on the laptop first** |
| D. One lock and one interpreter for every thread | the page, MIDI, decoders and device opens can each stop the frame | late frames; 13-17 ms collections; 0.67 ms a MIDI message | **Change**, in steps |
| E. Pictures leave through Spout | the Full Screen got a second thread and GL context to receive its own picture; the send waits for the card | p95 10-12 → 18-30 ms with a Full Screen; 11 ms median in the send | **Change** for the app's own windows; defer the send for the rest |
| F. Sources are read inside the walk | the frame thread copies every camera and NDI frame twice and waits for opens | 1.7 ms a 1080p source frame; 20 ms every 2 s for a missing camera | **Change**: the source's own thread fills the upload |
| G. Clips are decoded on the CPU to RGBA | 8.3 MB a frame a clip across the bus; decoders compete with the frame for cores | 2.2-3.3 ms of uploads with four clips; ProRes overloads eight cores | **Keep** the decoding, **change** what is uploaded (HAP as BC3) |
| H. The page asks for the whole state, often | a full build 7-8 times a second; Viewers read back from the card | 6 ms a frame and the pauses in D, with a page open | **Change**, smallest step first |
| I. A patch pins its modules' versions | a fix to a module doesn't reach a saved patch: the show patch's Mixers are 0.1.0, which draw when landed | part of B's unchanged passes | **Keep** pinning; tell the performer when a pinned module has a cheaper version |
| J. OpenGL 3.3 through moderngl | nothing that costs | 60 microseconds of CPU a pass | **Keep** |
| K. 16-bit float pictures | 16.6 MB a wire | no measurable time | **Keep** |
| L. One process | D | | **Keep** until D's steps are done, then measure again |

### A. The walk works everything out every frame

- **Then**: a dozen instances. Asking each "do you draw?" every frame was the simplest thing
  that is always right.
- **What it forced**: as patches grew, drawing everything became too slow for the card (B), so
  the walk learned to skip: bypassed, resting, cuts, holds, what is on air (ADRs 0017 and
  0018). Every one of those is a question asked again each frame of each instance, in Python,
  with a memo that lasts one frame. Parameters are objects with a glide, a rate and a modulator
  each, and all 2,070 are visited every frame.
- **Now**: 5.2 ms of a 9.6 ms frame in the fade, 4.2 of 6.65 at rest, 2.6 to 3.1 of the bundled
  instrument's 3.8 to 4.7. Almost none of the answers change from one frame to the next: in a
  held fade nothing about the patch's shape changes at all.
- **Options**:
  1. *A walk that keeps its answers.* Work out the frame's plan (which instances draw, from
     which pictures, with which uniforms) when a value crosses a point that changes it, a patch
     edit lands or a source starts. Each frame: move on only the parameters that are moving,
     write only the uniforms that changed, replay the plan. Estimated 3 to 4 ms saved in the
     fade. In Python, and in steps (parameters first, then rest and cut, then on air). The
     risk is the one ADR 0017 already names: an answer kept too long shows a stale picture.
  2. *Compile what there is* (shipped, #699): 0.4 to 0.6 ms. Typed Cython for `params.py`
     alone, which is arithmetic: perhaps 1 ms more, estimated.
  3. *Rewrite the host's core* in Rust or C++: the same 4 to 5 ms ceiling as option 1, months
     of work, and every module's service to carry across. Not before option 1 is tried.
  4. *A newer Python*: 3.15's interpreter is 15 to 20 percent faster on its own benchmark,
     about 0.7 ms here. Blocked by python-rtmidi (no wheel past 3.12) and glcontext.
- **Verdict**: the earlier research (#646, #699) measured the starter rig, where this was 1 ms,
  and concluded Python was not where the time goes. On a 119-instance patch it is more than
  half the frame. Prototype option 1 on the bundled instrument before deciding anything about
  the language.

### B. A wire is a canvas-size picture, a module is a full-screen pass

- **Then**: the simplest model a module author can hold, and the one ISF and the Resolume
  plugins share.
- **What it forced**: a module that has nothing to do still needs its output to exist, so it
  either draws a copy or the walk routes around it (A's rules). A fade's first step hands out
  32 to 43 pictures at once. Feedback, Delay and Viewers each keep more.
- **Now**: the card's time is the number of passes, not their format or size. 18 passes mid-
  fade; 6 of the 11 at rest change nothing. Loading this patch makes 155 pictures.
- **Options**:
  1. *Never draw a pass that changes nothing*: the newer Mixer and Compositor cut when landed
     (I); an instance on a Re-entry wire can't rest (`graph.py:1630`). 0.7 ms of card at full
     clocks, 3.9 at 30 fps clocks, at the low end here.
  2. *Fuse runs of one-pixel-at-a-time modules* (colour, mix, key, level) into one shader built
     when the plan is: up to 13 fewer passes mid-fade by the audit's count. Large, and it
     wants A's plan first: a plan is where a fused shader would be built.
  3. *Smaller pictures where nothing reads the full one*: little to gain, by the 720p run.
- **Verdict**: keep the model. Do option 1 as fixes, prototype option 2 after A's.

### C. The frame is paced by sleeping

- **Then**: `run_live` sleeps until the next frame is due. It is simple and it doesn't depend
  on a display.
- **What it forced**: at 30 fps a frame's work is 8 ms in 33, so the card has nothing to do
  three quarters of the time and lowers its clocks. Then everything that waits for the card
  (E's send, a Viewer's readback, a Full Screen's swap) waits two to three times longer, and
  the frames around a change of clocks are the slow ones: 29.9 ms at the median with the memory
  clock at 810 MHz against 17.9 at 7000, in one sweep.
- **Options**: the driver's "Prefer maximum performance" for the app (free, not tried here: a
  driver setting of the maintainer's). Or the app keeps the card awake itself. Or frames paced
  by the Full Screen's display. Only the first is cheap.
- **Verdict**: measure the first on the laptop. If it steadies the frames it goes in the show
  checklist and the release notes, and the app can set it for itself later (NVAPI).

### D. One lock and one interpreter for every thread

- **Then**: one frame thread and a page. A lock round the host was enough.
- **What it forced**: every later thread (the OSC and MIDI inputs, the web controller, the
  page's server, decoders, device opens, the Full Screen's window) shares the interpreter, and
  most take the lock. OSC got one batch a frame (#329). The others didn't.
- **Now**: frame starts up to 17 ms late with a page open; a full collection stops every
  thread for 13 to 17 ms; a MIDI message holds the lock 0.67 ms; the page's state is 70 to
  160 ms a second of interpreter.
- **Options**, each a small step: MIDI applied as OSC is, one batch a frame. The collector
  frozen after a load (13-17 → 2.5-3.9 ms, measured). A shorter switch interval (worst late
  start 38-50 → 35-38 ms, measured). The page's state built from a snapshot the frame thread
  hands over. Last, the page's server in a process of its own, which is L.
- **Verdict**: change, in that order. The rule to write into CODING_STANDARDS.md: nothing the
  frame thread does may wait for another thread.

### E. Pictures leave through Spout

- **Then**: Spout was the first output, and the Full Screen was built on it: a window that
  receives the app's own sender needs no shared GL context.
- **What it forced**: a second thread and context, both holding the interpreter while they
  wait for the card; and a send that locks a Direct3D texture, which waits for everything the
  card has queued.
- **Now and options**: Part 2, "The show's mix, and the Full Screen". A Mapping's projector
  window already does it the other way (`projectors.py`).
- **Verdict**: change for the app's own windows. For Spout receivers, send a frame later or on
  a fence, and decide the extra delay with the maintainer.

### F. Sources are read inside the walk

- **Then**: a source is a service of an instance, so it is asked for its frame when the walk
  reaches it (`Service.hold_key`).
- **What it forced**: the frame thread copies each NDI frame out of the NDI library (1.21 ms at
  1080p), copies it again to the card (0.46 ms), and waits up to 50 ms for a device to open.
- **Now**: 1.7 ms a new 1080p frame a source. Three 1080p sources at 30 fps would be 5 ms a
  frame (the cameras here were 640x480, so that is an estimate).
- **Options**: each source's own thread copies its frame straight into a buffer the card reads
  (one copy, off the frame thread); the walk only asks "is there a new one?".
- **Verdict**: change. It also removes the wait for an open.

### G. Clips are decoded on the CPU to RGBA

- No hardware decoder takes HAP or ProRes on an NVIDIA card; NVDEC's HEVC path drops alpha.
  FFmpeg has a ProRes decoder on Vulkan compute since 8.1, of unknown speed on this generation
  of card: watch it.
- **HAP is a GPU texture format.** FFmpeg's decoder un-Snappies it and then decompresses BC3 to
  RGBA on the CPU, and the app uploads 8.3 MB. Handing the card the BC3 blocks took the sweep's
  median from 20.8 to 7.3 ms with no other change; the picture differs from FFmpeg's by 0.0006
  on average (0.03 at most). The prototype read files without Snappy; the real thing needs a
  Snappy decoder (cramjam has wheels and releases the interpreter lock).
- **ProRes 4444 is the wrong codec for five clips at once**: 50 to 76 ms of CPU a 1080p frame
  against 6.5 to 7.7 for HAP Alpha. `to_hap` is reported to have failed on the show laptop on
  2026-12-31: if that pushed clips to ProRes, fixing it is a performance fix.
- **NDI|HX** is decoded by the NDI runtime, on NVDEC where there is an NVIDIA card, so it shares
  the card with the frame. Not measured: no HX source here.

### H. The page asks for the whole state, often

- The browser's side is light (2.6 ms a poll). The app's side is not: D.
- A page costs frames even when nobody touches it: 6 ms a frame with ten Viewers.
- Steps, in order: Viewers at 10 to 15 fps, or hidden, while an Output is on air. A fader move
  that doesn't reopen the poll's slow parts. One readback for all the Viewers due on a frame.
  Last, changes pushed over the socket the Viewer feed already has.

### I. A patch pins its modules' versions

- Pinning keeps a saved patch looking as it did. It also keeps it as slow as it was: the show
  patch's Mixers and Compositors are 0.1.0 and the bundled instrument's are not.
- Keep pinning. The page could say "a newer version of this module draws less" and offer it.

### J, K, L. What holds

- **OpenGL 3.3 through moderngl.** 1.1 ms of CPU for a frame's 18 passes and uploads. The waits
  are in Direct3D's lock and the card's clocks, which Vulkan and wgpu share; wgpu cannot import
  a shared Direct3D texture, so Spout would lose its zero-copy path. Newer GL calls are
  reachable through ctypes on the same context, as `gl_sync.py` and the BC3 prototype do.
  moderngl 6 is an incompatible beta that nothing here needs.
- **16-bit float pictures.** No measurable time against 8 bits.
- **One process.** Every wait in D has a cheaper cure than a second process. Measure again
  after those.

## Part 4: every change, ranked

One table, ranked by time saved. "Measured" means a prototype or a timing in this review;
"estimated" means worked out from a measured cost, or from code reading by the audits. Sizes:
S a day or less, M a few days, L a week or more. Letters are Part 3's choices.

| # | Change | Saves | Where | Basis | Size, risk |
|---|---|---|---|---|---|
| 1 | A walk that keeps its answers (A) | 3 to 4 ms of every frame on the show patch, 2 on the bundled instrument | CPU | the cost is measured, the saving estimated | L, medium: stale pictures if an answer is kept too long |
| 2 | Full Screen drawn on the frame thread in a window sharing the host's context (E) | show's mix mid-fade: p95 18-30 → 11-13 ms, median 1 ms | waiting | measured, small window | M, medium |
| 3 | Spout sends that don't wait for the card (E) | clips mix: sweep median 15-21 → 7.3, p95 29-38 → 12.5, worst 42-59 → 29-34 | waiting | measured, 3 runs | S, low: up to one frame more delay to receivers |
| 4 | The card kept at full clocks (C) | the same passes in 4.1 ms against 8.5; every wait for the card shorter | card | the effect is measured, the driver's setting was not tried | none to try by hand |
| 5 | No pass that changes nothing (B, I) | 3.9 of the card's 8.1 ms at rest at 30 fps, 0.7 of 2.4 at full clocks | card | measured by instance; "changes nothing" is the audit's reading | S to M; landing zones change a fader's feel |
| 6 | Never wait on the frame thread for a source to open (F) | a 19-25 ms frame every 2 s, per missing camera; in the bundled instrument too | waiting | measured | S, low |
| 7 | HAP frames uploaded as the BC3 textures they are (G) | clips mix: sweep median 20.8 → 7.3, p95 29 → 9 | CPU and card | measured, on files without Snappy | M, medium |
| 8 | Sources copied once, on their own threads (F) | 1.2 to 1.7 ms a new 1080p frame a source | CPU | the cost is measured, the saving estimated | M, low |
| 9 | `gc.freeze()` after a patch loads (D) | each full collection 13-17 → 2.5-3.9 ms, with a page open | every thread | measured | S, low |
| 10 | Viewers slowed or hidden on air; one readback for all that are due (H) | a page with ten Viewers: median 6.9 → 13.0 ms | CPU and card | measured | S for a setting, M to share readbacks |
| 11 | Clip decoders capped and below normal priority; HAP advised over ProRes 4444 (G) | five ProRes clips mid-fade: p95 35-38, worst 67-118 ms | CPU | measured | S, low |
| 12 | Waking a side: pictures only for the instances that will draw, sources pre-rolled (B) | the first step of a fade: 22-25 ms → an estimated 10-12 | CPU, card | the hitch is measured, the saving estimated | M, low |
| 13 | MIDI applied once a frame, as OSC is (D) | 0.67 ms of the lock a message; about 2 ms a frame a moving fader | waiting | measured a message | S, low |
| 14 | Fused one-pixel-at-a-time passes (B) | up to 13 passes mid-fade: an estimated 1.5 to 5 ms of card | card | estimated | L, high; after 1 |
| 15 | Typed Cython for `params.py` (A) | an estimated 1 ms; nothing if 1 is done | CPU | estimated | M, low |
| 16 | Thread switch interval 0.5 ms (D) | late frame starts with the page open: worst 38-50 → 35-38 ms | waiting | measured, 1 run | S, low: the page's own work slows |
| 17 | The hot single lines of Part 1 | about 1.3 ms together; most of it gone if 1 is done | CPU | measured by line | S each, low |
| 18 | The page's state from a snapshot; a fader move that doesn't reopen the poll's slow parts (D, H) | 70-160 ms a second of interpreter on another thread | waiting | the cost is measured | M, low |
| 19 | Shaders: Edges 53 reads a pixel, Feedback 23, RGB shift's per-frame constants | estimated 0.02-0.2 ms each while up | card | estimated | M; not bit-exact |
| 20 | A frame log: every frame over its budget written down with what was different about it | nothing; it answers "what were the stalls" after a show | | | S, low |

Totals by group, mid-fade on the show patch on this PC:

| Group | Items | Now | After |
|---|---|---|---|
| Python deciding what to draw | 1, 15, 17 | 5.2 ms a frame | an estimated 1.5 to 2 |
| The card | 4, 5, 14, 19 | 8.5 ms for 18 passes at 30 fps | 4.1 at full clocks; an estimated 2.5 to 3.5 with fewer passes |
| Waiting | 2, 3, 6, 9, 13, 16, 18 | p95 18-38 ms, worst 40-60 | p95 11-13, worst 12-30 |
| Sources and clips | 7, 8, 11, 12 | 1.7 ms a 1080p source frame; 2.2-3.3 ms of uploads with clips; a 22-25 ms first step | under 1 ms a frame; a first step of about 10 |
| The page and its Viewers | 10, 18 | 6 ms a frame with a page open | an estimated 2-3 |

The first two groups are the frame's own work: together about 13.7 ms now, and an estimated 4 to
5.5 after. The third is what made the drops.

### Ruled out

- **The per-pass GPU timers the app always runs** (`FrameCost`, `app.py:1050`): switched off, the
  whole app's frames were the same (16.3 against 16.0 ms).
- **The garbage collector with no page open**: collections of 0.1 to 0.4 ms, and one full one a
  run.
- **Compiles or new textures mid-fade**: none after the first step.
- **A missing NDI source**: 0.01 ms a poll.
- **Uploads through persistently mapped buffers**, once sends are deferred: alone they took the
  sweep from 20.8 to 10.4 ms, but with the send deferred the frame was slower with them than
  without (9.7 against 7.3), because a copy into mapped memory took 0.85 ms against 0.53.
- **Flushing the card's queue every few passes**: no gain (19.2 and 21.3 ms against 19.4 and 13.8).
- **FFmpeg's threads at lower priority inside the app**: little change with ProRes (sweep p95 25.5
  against 30.3, worst 68 against 61). The decode of five ProRes clips is more than the CPU has.
- **ProRes uploaded as its own YUVA planes**: 16.6 MB a frame against 8.3 for RGBA.
- **A hardware decoder for clips**: none on an NVIDIA card decodes HAP or ProRes, and NVDEC's
  HEVC path drops alpha.
- **`tools/frame_profile.py`'s cProfile pass** as evidence: on Python 3.12 cProfile counts every
  thread, so its "4.1 ms in `_video_frame`" and "4.1 ms in `lock.acquire`" are the decode threads'
  time, not the frame's.

## One measurement on the show laptop

It needs nothing from this branch. In a PowerShell window, start this:

```powershell
nvidia-smi --query-gpu=timestamp,pstate,clocks.gr,clocks.mem,utilization.gpu,power.draw,temperature.gpu --format=csv -lms 250 -f "$env:USERPROFILE\Desktop\gpu.csv"
```

Then run the show's exe with the show patch, the Full Screen on and the page as it was that
night. Hold still for 20 seconds, crossfade back and forth for 40, and stop the command with
Ctrl+C. Then run this, which reads the app's log for sources that didn't open:

```powershell
Select-String -Path "$env:APPDATA\MagicLumenSynth\logs\lumensynth.log*" -Pattern "no camera|isn't answering|couldn't open" | Select-Object -Last 30
```

What each outcome would mean:

| In `gpu.csv` or the log | Conclusion |
|---|---|
| `pstate` at P5 to P8 and the memory clock low while holding still, both jumping when the fade starts | the card idles at 30 fps and changes state mid-fade. Set "Prefer maximum performance" for the exe in the NVIDIA Control Panel and run it again: if the hitches go, that setting belongs in the show checklist, and choices C and E matter more |
| clocks high and steady, utilization under about 60 percent | the card is not the limit. The stalls are the waits inside the app: choices D, E and F |
| utilization near 100 percent, or the temperature over about 85 °C with the clocks falling | the laptop is at its limit or throttling: a smaller canvas or lower Quality, and check its power mode and that it is plugged in |
| the log has "no camera called" or "isn't answering" lines from the show | the 2-second stall (choice F) happened that night |
| none of the above, and it still hitches | run `python tools/fader_sweep.py --patch <the patch> --size 1920x1080 --fps 30 --full-screen <the display's name> --stages` from a checkout of this branch: it names the step the slow frames are in |

With the branch on the laptop, `python tools/fader_sweep.py --patch <the patch> --size 1920x1080 --fps 30 --gpu --lines 40`
gives the laptop's own version of Part 1: Python's share, the card's time by instance, and the
lines. If the card's time in the fade is near 15 ms, the card is the laptop's limit and B and C
come first. If the frame thread's CPU time is, A does.

### What the laptop showed (2027-01-01)

The maintainer ran `tools/laptop_test.ps1` (branch `claude/laptop-test`: the two checks above
plus the sweeps) on the show laptop: i7-10875H, RTX 2070 Super Max-Q, plugged in, a 300 Hz
panel and a 60 Hz display on HDMI for the Full Screen.

| Measured | Result |
|---|---|
| The card while the show's exe ran and the maintainer saw stutter, holding still and fading | 17 to 18 percent busy, top power state throughout, 1260 MHz steady, 32 W, 63 to 68 °C. Nothing changed when the fade began |
| The app's processor use in that run | 1.38 cores holding still, 1.36 fading. A frame's own work needs about a quarter of one |
| The host alone, the patch last open, 1080p30 (`fader_sweep`) | 7.3 to 8.5 ms a frame at the median, 13.5 at worst, none late |
| The same with the Full Screen covering the 60 Hz display | 6.3 to 7.6 ms at the median, 13.8 at worst, none late; the maintainer saw it smooth. With the Viewers read back too, about 10 ms, 18.5 at worst |
| The card's time by instance in the fade | 15.3 ms, of which two generators are 11: Cosmic Worms 6.6 to 6.9, Bubbles With Light 4.6 to 6.0. A pass that shows its input costs 0.15 to 0.25 |
| Python on the frame thread (with the sampler, in the run that also timed the card, which adds to it) | `graph.py` 4.7 to 5.8 ms, `params.py` 2.3 to 2.5, against 1.6 to 2.4 and 1.6 on the dev PC: two to three times slower at most |
| The show's log, 18:35 to 01:26 | all five sources opened at the start; no missing-camera line during the show. 548 slow touches from the web controller; 72 spent over 150 ms inside the app, most of them in a cluster at 300 to 400 ms. The process had numbered about 277,000 threads by the end |

By the table above: the card is not the laptop's limit, a frame's own work fits its 33 ms three
times over, and the missing-camera stall did not happen that night. What stutters is the whole
app and not the host alone. That leaves two things, and nothing yet tells them apart:

- **Other threads taking the interpreter from the frame** (choice D): the page's polls, the web
  controller and MIDI. The 1.4 cores and the slow touches fit it.
- **The display showing frames unevenly though none is late**, which no part of the app
  measures: "Part 5", first section.

Not covered by the laptop's run: the patch was measured as saved, with one source uploading a
frame, so the cameras and NDI were probably not in the picture; one FFGL plugin did not load;
and the run that stuttered left no log, since the script copied the logs before it.

## Part 5: protecting the frame, by design

Parts 1 to 4 find costs and remove them. This part asks a different question: what makes the
app hold its frame rate when something goes wrong that nobody measured? The app already has
several pieces: the frame thread's raised priority (`frame_timing.py`), 1 ms timers, a frame
meter with headroom and an automatic rate (`live.py`, `app.py`), the canvas wizard, Quality's
`preview_every`, a cap on the Viewers' rate, `Host.breathe`, OSC applied once a frame. Each was
added for one problem. None of them is a rule the whole app keeps, and every one acts before
the show or on one path. The sections are in the order I would take them.

### 1. Judge the picture where it is shown

`run_live` counts a frame late by when it starts. The Full Screen's window runs on a thread of
its own, swaps at its display's refresh and shows "the newest frame each time"
(`screens.py:369`, `503`). Nothing ties the two clocks together and nothing counts how many
refreshes each frame stays up. At 30 fps on a 60 Hz display every frame should be shown twice.
A frame that is ready just after a refresh is shown once and the one before it three times:
a hitch, with no frame late and the card idle.

A model of it, not a measurement: frames started every 33.33 ms, ready after the laptop's own
work times (median 7.3 ms, p95 9.6), ten minutes each.

| Display | Frames not shown exactly twice | Seconds with at least one |
|---|---|---|
| exactly twice the frame rate, at a lucky phase | 0 | 0 |
| 60.003 Hz (a clock 50 parts in a million off) | 9 percent | 34 percent |
| 59.94 or 59.95 Hz, as many projectors run | 8 to 9 percent | 30 to 32 percent |
| 50 Hz | 33 percent | every second |

It comes and goes as the two clocks drift, which is how the stutter was described, and it
would not show in a one-minute test on a display that happens to sit at a good phase. It is
unproven: it needs counting on the real output.

- **Step 1, built on `claude/present-log`:** the window's thread notes which of the sender's
  frames each swap showed, and `logs\present.log` gets a line every ten seconds: the frames
  counted, how many were up some other number of refreshes than usual, and how many were never
  shown. That settles whether it happens. Its first reading, on the dev PC's own 60 Hz display
  with a small window and the show's patch: 550 frames, 3 uneven and 6 never shown, with no
  frame late. That is one display at one phase for 18 seconds; the show's display is the one
  that matters.
  On the laptop's Dell, at a fixed 30 fps with none of 3,600 frames late, 45 percent were up
  once or three times (2027-01-01, `tools/laptop_test.ps1 -Only 7`).
- **First fix:** the window holds each frame for its share of refreshes before it takes the next
  (`screens.py`, `Hold`), which leaves the frame loop alone. The same model, with the laptop's
  late turns, gives 1 percent in place of 15. On the laptop's Dell, the same test as above gave
  32 uneven of 3,625 frames (0.9 percent, from 45) and 37 never shown (from 2). What is left is a
  slip when the window's thread is late, and one as the two clocks drift, every 15 seconds or more
  at 59.94 Hz. Only step 2 would end those.
- **Step 2:** the display is the clock. The frame loop waits for the window's refresh, every
  second one at 30 fps on 60 Hz, and a finished frame waits for its own refresh. A frame that
  misses is repeated once, on purpose, and logged. The delay to the screen becomes constant.
- **Step 3:** File > Settings offers the rates that divide the display's refresh and says so
  when the rate chosen doesn't (30 fps on a 50 Hz projector can never be even).

This decides the shape of the Full Screen rebuild (choice E): a window drawn on the frame
thread with a swap that waits is one way to make the display the clock, and it is also a way
to make the frame thread wait for a display that went to sleep. That choice should be made on
purpose, not as a side effect of removing Spout.

### 2. Nothing else can make the frame wait

Raising the frame thread's priority tells Windows which thread to run. It does not apply to
the interpreter's lock: a thread building the page's state keeps it until the switch interval
ends, whatever its priority. The fixes under way (MIDI once a frame, background work that
gives way, changes that name what they touched) each remove one thing the frame waits for.
The next new feature can add another, and only a rule that is checked keeps them out.

- **The rule,** for CODING_STANDARDS.md: the frame thread never waits for another thread, a
  device, the disk or the network; other threads hand it finished work, and take their copy of
  the state from what it hands out.
- **The check:** a test that runs the whole app with a page, a web controller, a MIDI flood
  and two cameras for a minute, and fails on a late frame whose cause is a wait ("6", below).
- **The end state, weeks of work, not started:** two processes. The engine draws frames, reads
  sources, sends outputs and takes MIDI and OSC. The front serves the page and the web
  controller, builds layouts, lists values, saves patches, converts clips, checks for updates.
  The front keeps its own copy of the state, fed by named changes, and sends commands the
  engine applies at the next frame. A collection, a stall, a crash or 277,000 request threads
  in the front then cannot reach a frame, and the picture stays up if the page dies. "Changes
  name what they touched" is the first half of this, whether or not the split is ever made.
- **To look up before judging:** a Python built without the interpreter lock. Every native
  package the app uses would have to support it, and that was not checked here.

### 3. A budget, and an order for giving things up

The headroom, the automatic rate and the canvas wizard choose a setting before playing. During
a show nothing reacts: a frame that runs over is late, and so is the next. A governor would
watch the frame's work against its budget and give things up in the order the audience
notices least, with a margin so it doesn't flap, a line in the log for each step, and a light
on the page:

1. **Viewers and previews read back less often.** 6 ms a frame for ten Viewers with the page
   open on the dev PC, and the audience sees none of it.
2. **The page and the controllers updated less often.**
3. **The side that is off air drawn every second or third frame.** Quality's `preview_every`
   does this already, as a fixed setting.
4. **The heaviest generators drawn at half size.** Every instance has the switch already
   (Half size, `graph.py:1477`); a pass at half size costs about a quarter.
5. **The canvas's Quality, then its size.**

It never gives up the output's rhythm. All five exist as settings or code today; the governor
is the part that turns them while playing.

### 4. Good enough by default

The maintainer's rule: a picture 5 percent better is not worth a performance hit. What the
measurements say about where quality costs:

- **Bit depth is not a lever.** 8, 16 or 32 bits made no measurable difference (Part 1).
- **Two generators are most of the card's time** on the laptop, 11 of 15.3 ms. Both are soft,
  moving shapes, the kind of picture that loses least at half size, and every instance already
  has a Half size switch (#705: "about a quarter of the GPU's time"). In the patch measured it
  is off on both, and on only for the three Delays. Switching it on for these two needs no
  code. Not tried: the saving (to about 3 ms) is the switch's own estimate.
- **Passes that change nothing** are still drawn (choice B): 3.9 of 8.1 ms at one end of the
  crossfader on the dev PC.
- **A clip's codec** decides more than any setting: ProRes 4444 took 50 to 76 ms of CPU a
  frame against 6.5 to 7.7 for HAP Alpha, and 1.6 once HAP goes to the card compressed.

So the setting exists and what is missing is knowing where to use it: the card's time by
instance, which `fader_sweep --gpu` prints, shown on each node in the app; Half size suggested,
or on by default, for an imported shader that costs more than a few ms at the canvas's size;
and the governor of section 3 switching it while playing.

### 5. Know before the show

Every cause found this week was found after the show, by hand. Most could have been read off
the patch on the show computer in a minute: two generators at 11 ms, clips in a slow codec, a
plugin that isn't installed, two Triggers addressed to routers that are not in the patch, a
frame rate that doesn't divide the display's refresh, a source that doesn't answer. The laptop
script did exactly this, from outside the app.

A "Check this patch for a show" in the app: it sweeps every Perform fader for a minute on a
throwaway copy (what `fader_sweep` does), then lists the worst frame, the card's time by
instance, and what is missing or slow, each with the one change that would fix it.

### 6. Know during, and keep it that way

- **A flight recorder.** The late-frame log with each frame's cause (on `fix-frame-waits`'s
  branch) and the count of uneven frames from section 1. Always on, a few lines a minute at
  most, so the next show explains itself.
- **A health light** on the page and the web controller: steady, giving things up, or late.
- **A whole-app timing test.** Every tool and timing test today measures the host alone, and
  the show's stutter exists only in the whole app. That is why it reached a show. One test in
  CI's timing run: the app with a page, a web controller, a MIDI flood and two cameras for a
  minute, failing on late frames and on uneven ones.

### What I would not spend on

A rewrite in another language (Part 3, A: the walk is the cost, not Python). A newer graphics
API (J). Lower bit depth (K). Chasing single lines before the walk is decided (they are
1.3 ms together, and the walk's 3 to 4 would take most of them with it).

## Where the fixes stand (2027-01-01, early afternoon)

The maintainer asked for the fixes that are worth making whatever the laptop showed, while the
laptop test was set up. Five sessions built them, each on its own branch from this one, and each
branch was then read by a reviewer that had not seen it (read only, nothing run). The reviews in
full are in the sessions' shared notes, `branch-reviews-2027-01-01.md`. Nothing is merged.

| Branch | What it does | State | What the review found |
|---|---|---|---|
| `claude/perf-hap-92ed40` | HAP clips go to the card compressed (choice G) | pushed; full suite passed; sweep median 13.0-15.9 → 6.8-7.3 ms on the dev PC | sound. A damaged frame falls back to FFmpeg one frame at a time, which rebuilds the texture mid-clip; a missing `cramjam` falls back silently |
| `claude/perf-sources-f7b451` | no frame waits for a source to open; cameras copy their pictures on their own thread (F) | committed, full suite running | no blocking bug. The new path hands the interpreter over two or three times a picture; the tests run at a wait the show never uses |
| `claude/perf-frame-waits-c9a015` | MIDI once a frame; shorter collector pauses; a late-frame log; page and controller work gives way to frames; changes name what they touched (D, H) | committed; the last four commits had only lint when reviewed | the right targets, and the most to check: diagnostics that have never run sit unguarded on the frame thread, where an exception stops the Output; work that gives way also sleeps through the swap; MIDI lights can go stale |
| `claude/perf-full-screen-f69112` | the Full Screen drawn on the frame thread (E) | work in progress | park it: it moves every display fault (a handshake, a lid, a sleep) onto the frame thread, with no fallback, for a gain the laptop did not show |
| `claude/try-graph-walk-a225e1` | a throwaway walk that keeps its answers (A) | pictures match over 14,000 frames; no timing yet; two unexplained crashes in its test programs | not reviewed: it is a trial |
| `claude/present-log` | counts how many refreshes each frame of a Full Screen stays up (Part 5, 1) | pushed; its tests pass and it counts through a real window; reviewed, four findings fixed | a count that fails stops counting and never costs the picture; not yet run on the laptop |

Read against what the laptop showed:

- **The HAP and sources fixes are real savings that did not cause the show's stutter.** No clips
  played during many of the stalls and no source failed to open.
- **The frame-waits branch is the one aimed at the show's stutter**, if the stutter is other
  threads taking the interpreter. It is also the least tested and the one that adds most to the
  frame thread. Its late-frame log is what would say whether it is.
- **Nothing on any branch touches the other suspect**, frames shown unevenly. The present log
  counts it.
- **Not on any branch:** a thread for every page request, the page's state built from a copy of
  the whole patch under the host's lock, and the Viewers' cost.

## Proposed order of work

This list was written before the laptop was measured. "Where the fixes stand" says what has
been built since; no ticket is published, since issues in this repository are public and the
maintainer decides which to open. With the laptop's results the order I would take now is:

1. **Count the uneven frames** on the laptop with the real app (`claude/present-log`, step 6 of
   its `tools/laptop_test.ps1`), and get the late-frame log onto the laptop. Between them they
   say which of the two remaining suspects the stutter is, or that it is both.
2. **Switch Half size on** for Cosmic Worms and Bubbles With Light in the show patch. No code.
3. **Land HAP and sources** once their checks pass; **finish frame-waits** with its diagnostics
   guarded and a run of the whole app behind it.
4. **The whole-app timing test** (Part 5, 6), so the next change is judged where the show runs.
5. **The display as the clock** (Part 5, 1), if step 1 finds uneven frames; the Full Screen
   rebuild is decided there and not before.
6. **The governor's first two rungs** (Viewers, the page), then the walk (A), then the split
   into two processes.

The earlier list follows, unchanged.

**First, measure.**

1. The laptop measurement above.
2. `fader_sweep --gpu --lines 40` on the laptop, once this branch is on it: the laptop's own
   split between Python, the card and waiting. Everything after this depends on that split.

**Then prototype the choices that cascade**, each as a throwaway that returns a number, the way
the fixes in this review were tried:

3. **A walk that keeps its answers** (A), on the bundled instrument: the parameters first
   (move on only what moves, build values only when one changed), then rest and cut. It is the
   largest item, and B's fusing and much of D sit on top of it.
4. **Sources on their own threads** (F): an NDI In that fills the upload buffer from its
   receiver's thread.
5. **MIDI once a frame** (D).
6. **The card's clocks** (C), if the laptop shows them moving: the driver's setting by hand.

**Then the fixes**, as draft tickets, none before the steps above say which matter:

7. Full Screen draws on the frame thread (E). Done when `fader_sweep --full-screen` shows p95
   within 2 ms of a Video Out's.
8. The frame thread never waits for a source to open (F).
9. Freeze the collector after a patch loads (D).
10. A frame log: each frame over its budget, with its time, its CPU time, what woke, what was
    made, a collection if one ran, and the slowest step.
11. Spout sends that don't wait (E), with the extra delay decided first.
12. No pass that changes nothing (B, I): Mixers repinned in the show patch, looped instances
    allowed to rest, the page saying when a pinned module has a cheaper version.
13. Viewers on air (H).
14. HAP as compressed textures (G).
15. Clip decoders that leave room; `to_hap` on the show laptop (G).
16. Waking a side (B).
17. The walk, for real, if 3 earned it (A). Fused passes prototyped after it (B).

## Prototypes

Each was a few lines patched over the running code. They are kept outside the repository, in the
sessions' shared notes folder (`performance-review-prototypes`), with the scripts that ran them.

| Name | What it did |
|---|---|
| deferred send | `SpoutSender.send` kept the texture; the next `Host.set_time` sent it; `glFlush` after `run_frame` |
| finish before send | `glFinish` before each send, both timed |
| frame-thread window | `FullScreenService.after` encoded and called `Projectors.show` with a 480x270 window, no Spout |
| no wait on a retry | `OPEN_GRACE` 0 for a source that had failed before |
| mapped buffers | `PixelUpload.write` through four `glBufferStorage` buffers mapped once |
| BC3 | `Media._video_frame` read the packet from the file; `PixelUpload.write` called `glCompressedTexSubImage2D` through a pixel buffer |
| freeze | `gc.collect(); gc.freeze()` a few seconds after start |
| switch interval | `sys.setswitchinterval(0.0005)` |
| decoders elsewhere | five ProRes clips decoded in a second process, at normal and below normal priority |
| calls apart | `sendTexture`, `setFrameSync`, NDI's `capture_video` and `get_array`, and the upload's two writes, each timed by itself |
| control calls | `MidiMap.message`, `Host.controls`, `patch`, `triggers` and `moving_controls` timed on the loaded patch |
| compiled copy | `tools/compile_graph.py` into a scratch folder, with Cython installed beside it, not in the project's environment |

## What could not be measured

- **The show laptop.** Every figure is the dev PC's. "About twice as slow" for the laptop's card
  is an estimate that has never been measured, and a Max-Q card's power states differ.
- **NDI|HX.** The NDI source here was full NDI. HX is decoded on the card.
- **Real UVC cameras.** The cameras here were virtual ones. Real ones decode MJPEG on threads.
- **The Full Screen covering a display.** Its window was 480x270 px, on a 60 Hz display.
- **The release build.** Everything but the compiled comparison ran from source, so the walk
  was plain Python: 0.4 to 0.6 ms more than a release build's.
- **A walk that keeps its answers.** Its saving is an estimate: what is left of the Python
  when the questions it asks every frame are asked only on a change. No prototype yet.
- **Pixel-exact checks** that the passes called unchanged in Part 1 are.
- **The card's power setting.** The driver's setting was not changed on this PC.
- **MIDI from a device.** No controller was attached: the message's cost was timed by calling
  the mapping directly.
- **The bundled instrument with the prototypes.**
- **The whole app with the real Full Screen.** The Full Screen was measured on the host alone.

## Follow-ups noticed, not part of this

- `tools/frame_profile.py`'s cProfile pass counts every thread on Python 3.12: its per-function
  times include the decode threads.
- Seven headless Edge browsers from page tests (`page-probe-*` profiles) were still running on the
  dev PC, the oldest from the evening before. Something that starts them doesn't always stop them.
- GLFW warns "WGL: Failed to clear current context" when a Full Screen window closes.
- A live edit reopens and re-indexes every clip, and leaves a parked thread and an open file for
  each Media (`media_host.py:305`), by the media audit's reading. Not verified here.
- `Mass.advance` (`params.py:228`) never reaches 0, so a Geometry with Weight moved and returned
  never rests (bundled instrument), by the passes audit's reading. Not verified here.

## Sources

- Python releases and wheels: python.org downloads; PyPI pages of python-rtmidi, moderngl,
  glcontext, av, cyndilib, numpy, opencv-python-headless, SpoutGL; "What's New in Python 3.14"
  and "3.15"; PEP 779.
- Spout: `SpoutGL.cpp` and `SpoutFrameCount.cpp` in leadedge/Spout2; `PySpoutGL.cpp` in
  jlai/Python-SpoutGL (its `sendTexture` keeps the interpreter lock); the
  `WGL_NV_DX_interop` extension text.
- HAP: "HapVideoDRAFT.md" in Vidvox/hap; `hapdec.c` in FFmpeg; cramjam.
- NVIDIA: the NVDEC application note of Video Codec SDK 13.1; "Manage 3D Settings" in the Control
  Panel help; `PREFERRED_PSTATE` in NVAPI.
- NDI: "Decoding with NDI", "NDI-Recv" and "Performance and Implementation" at docs.ndi.video.
- This repository: `docs/research/render-performance.md`, `live-edit-cost.md`,
  `performance-patch-routing.md`, ADRs 0013, 0017 and 0018.
