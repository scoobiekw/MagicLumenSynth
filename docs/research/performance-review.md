# A performance review: fader moves, hot paths and the founding decisions

Research and recommendation, 2027-01-01, for the maintainer to decide on. Nothing in the app was
changed: the fixes below were tried as throwaway prototypes patched in at run time, to get real
numbers. The code was read at `81eccd6a`. The question:

> last nights performance was a success, however there were noticeable frame drops [...] review
> code for places during crossfades and other fader moves that could cause the performance hits.
> But more generally, look for any code that can be optimized. Many .1ms savings add up. Go back
> to architecture decisions, language, models everything. Decisions made before the Synth evolved
> and grew may not hold up.

The show of 2026-12-31 ran at 1080p30 with only a Full Screen output (no Spout or NDI out), and
during many of the stalls its sources were two UVC cameras, one NDI|HX camera and shaders, with no
clips playing. The show laptop has not been measured yet ("One measurement on the show laptop",
below).

## The short answer

**The frame's own work is small. The frame drops come from the frame thread waiting for something
else**: the graphics card, another thread, a camera that isn't there, the garbage collector. With
those waits taken out, the show patch's frame is 5 to 10 ms at 1080p on the dev PC, in a fade or
out of one. With them in, the same frame has a p95 of 18 to 38 ms and a worst of 40 to 60.

What was measured, in the order it matters for a show like that night's:

1. **The Full Screen output doubles the slow frames.** Its picture goes to its window over Spout,
   and the window is drawn by a second thread with a GL context of its own. Mid-fade on the show's
   mix of sources, p95 is 18 to 30 ms with the Full Screen as it is, against 10 to 12 ms with a
   plain Video Out. Drawn on the frame thread in a window that shares the host's context (the way a
   Mapping's projector window is drawn already), p95 is 11 to 13 ms.
2. **A fade doubles the work, and the first step of it is a hitch.** Both sides draw in full from
   the first step to the last: 31 instances draw at either end and 48 in between. The step that
   wakes a side is one frame of 22 to 25 ms.
3. **A camera that isn't connected stops the frame for about 20 ms every 2 seconds.** Each retry
   makes the frame thread wait for the camera list.
4. **The Spout send waits for the card to finish the frame**: 11 ms at the median and 26 ms at p95
   at 30 fps, where the card has clocked itself down. Sending last frame's picture at the start of
   the next frame took a crossfade over four clips from 15-21 ms to 7 ms at the median and from
   29-38 ms to 12 ms at p95. (This helps Video Out. It does not help the Full Screen as it is.)
5. **With the page open, the garbage collector pauses every thread for 13 to 17 ms** once or twice
   every few seconds. Freezing the loaded patch's objects (one call) cut the pause to 2 to 4 ms.
6. **ProRes 4444 costs 50 to 76 ms of CPU a frame to decode**, HAP Alpha 6 to 8. Five ProRes clips
   mid-fade overload eight cores, with frames of 55 to 118 ms. HAP frames handed to the card as
   the compressed textures they already are took the same crossfade from 21 ms to 7.

**The decisions.** Python, OpenGL 3.3 through moderngl, one pass per module, CPU decoding and the
data model all hold up: a rewrite of any of them would save 1 to 3 ms a frame and none of the
stalls. The decision that does not hold up is the **threading model as it has grown**: the frame
thread shares the interpreter and the card with the Full Screen's thread, the page's server,
decoders and device opens, and it waits for each of them. The rule to adopt is that nothing the
frame thread does may wait for another thread or for the card. It can be reached in small steps,
listed under "Proposed order of work".

**The one decision needed**: whether to rebuild the Full Screen output on the projector-window
path (ticket 1 below). It is the largest single gain for a show that uses only the Full Screen,
it is a medium-sized change, and it touches the one output the show depends on.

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

Two mixes of sources were used:

- **Clips**: four 1080p30 clips, two a side, and a fifth as the logo. HAP Alpha or ProRes 4444.
  This is the heaviest mix for uploads.
- **The show's mix**: a camera and a shader on Side A, an NDI source and a second camera on Side B,
  no clips. The cameras were virtual cameras and the NDI source was full NDI at 1080p30, not
  NDI|HX: see "What could not be measured".

## Part 1: what a fader move costs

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
(p95 5.6), 3.7 with four faders at once. Its frames show the same single spikes of 20 to 26 ms,
which were not traced in that patch.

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

## Part 2: the hot paths, by group

One table, ranked by the time saved in the frames that were slow. "Measured" means a prototype or
a timing in this review; "estimated" means code reading, mostly by the audits, with no timing.
Sizes: S a day or less, M a few days, L a week or more.

| # | Change | Saves | Where | Basis | Size, risk |
|---|---|---|---|---|---|
| 1 | Full Screen drawn on the frame thread in a window sharing the host's context, no Spout hop | show's mix mid-fade: p95 18-30 → 11-13 ms, median 1 ms | waiting (card, other thread) | measured, small window | M, medium: its window, keys, start-up guard and display handling move |
| 2 | Spout sends deferred: last frame's picture sent at the start of the next, this frame's work flushed at its end | clips mix: sweep median 15-21 → 7.3, p95 29-38 → 12.5, worst 42-59 → 29-34 | waiting (card) | measured, 3 runs | S, low: up to one frame more delay to Spout receivers (none if sent once a fence says the card is done) |
| 3 | Never wait on the frame thread for a source to open | a 19-25 ms frame every 2 s, per missing camera | waiting (device) | measured | S, low |
| 4 | HAP frames uploaded as the BC3 textures they are | clips mix: sweep median 20.8 → 7.3, p95 29 → 9; the copy a frame 0.53 → 0.16 ms a clip; 8.3 → 2.1 MB a frame | CPU and card | measured, on files without Snappy | M, medium: a Snappy decoder (cramjam), HAP and HAP Q too |
| 5 | `gc.freeze()` after a patch loads and after an edit lands | each full collection 13-17 → 2.5-3.9 ms, with a page open | CPU, every thread | measured | S, low |
| 6 | Viewers slowed or hidden on air; one readback for all that are due | a page with ten Viewers: median 6.9 → 13.0 ms on the fixed app; 22-29 → 30-42 ms on 2026-12-31 | CPU and card | measured | S for a setting, M to share readbacks |
| 7 | Clip decoders: threads capped, below normal priority; HAP advised over ProRes 4444 for shows | five ProRes clips mid-fade: p95 35-38, worst 67-118 ms; a decode costs 50-76 ms of CPU a frame against 6.5-7.7 | CPU | measured (decoders in another process: median 29 → 9 ms at below normal priority) | S, low |
| 8 | Waking a side: pictures only for the instances that will draw, and sources pre-rolled | the first step of a fade: 22-25 ms → an estimated 10-12 | CPU, card | the hitch is measured, the saving estimated | M, low |
| 9 | Thread switch interval 0.5 ms | late frame starts with the page open: worst 38-50 → 35-38 ms | waiting (interpreter) | measured, 1 run | S, low: the page's own work slows |
| 10 | The card kept at full clocks for the app (NVIDIA "Prefer maximum performance") | unknown; frames at the low memory clock took 30 ms against 18 | card | the effect is measured, the setting was not tried | none to try by hand |
| 11 | NDI In: the capture off the frame thread, one copy not two | 1.0 ms a new NDI frame here, of it 0.25 the upload; estimated 0.5-0.9 saved | CPU | the cost is measured, the saving estimated | M, low |
| 12 | Fewer passes: mixers repinned to 0.4.0 (a landed Mixer cuts: 4 passes), looped instances rest when neutral (2), no clear before an opaque full-screen draw, an ISF's result at Quality's depth | estimated 0.3-0.6 ms of card here, 0.6-1.2 on the laptop, and 250 MB a frame less memory traffic | card | estimated | S to M; landing zones change a fader's feel |
| 13 | Per-frame Python: no tick for the 20 Media with no file, owners cached, `_instance` without its linear search, Compositor lists not re-sent | estimated 0.2-0.5 ms | CPU | estimated | S, low |
| 14 | Control path: a MIDI message without the patch walk; no full listing for a Range, glide or clock message; a fader move that doesn't reopen the poll's slow parts; `last_patch.json` without indent | estimated 0.4-1 ms a MIDI message; 7 ms a full listing; 12-15 ms a poll against 6 | CPU, other threads | estimated | S to M, low |
| 15 | Shaders: Edges 53 reads a pixel (8 would do at width 2), Feedback 23, RGB shift's per-frame constants | estimated 0.02-0.2 ms each while up | card | estimated | M; not bit-exact |
| 16 | A frame log: every frame over its budget written down with what was different about it | nothing; it answers "what were the stalls" after a show | | | S, low |

Totals by group, mid-fade on the show patch on this PC:

| Group | Items | Now | After |
|---|---|---|---|
| Waiting on the card or another thread | 1, 2, 3, 9, 10 | p95 18-38 ms, worst 40-60 | p95 11-13, worst 12-30 |
| Media and sources | 4, 7, 8, 11 | 2.2-3.3 ms of uploads a frame with clips; a 22-25 ms first step; 55-118 ms frames with ProRes | under 1 ms of uploads for HAP; a first step of about 10 |
| The page and its Viewers | 5, 6, 14 | 6 ms a frame and a 13-17 ms pause every few seconds | an estimated 2-3 ms and 3 ms pauses |
| Passes and shaders | 12, 15 | 0.6 ms of CPU for 18 passes; the card's share is not known apart from the waits | an estimated 0.5-1 ms less on the laptop |
| Python in the frame | 13 | about 3 to 4 ms a frame of Python and driver calls | an estimated 0.2-0.5 ms less |

The small savings do add up, to about 1 to 2 ms a frame (groups four and five, and the control
path). The waits are ten times that, and only in the frames that drop.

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

## Part 3: the decisions

| Decision | Verdict | Gain a frame | Cost to move | In steps? |
|---|---|---|---|---|
| Python for the frame loop | **Keep** | a rewrite: 1 to 3 ms, no stall removed | months, and every module's service | not needed |
| OpenGL 3.3 through moderngl | **Keep**, and call newer GL through ctypes where it pays | Vulkan or wgpu: none measurable | a rewrite of every pass and service | yes: one call at a time, as fences are done |
| One shader pass per module | **Keep**; cut the passes that copy first, then **prototype** fusing | 0.5 to 1 ms on the laptop, estimated | L for fusing, S for the cuts | yes |
| Threading and process model | **Change** | the stalls: p95 from 18-38 ms to 11-13 | S to M a step | yes: tickets 1 to 5 |
| The data model (patch, graph, parameters) | **Keep** | known hot spots only: under 1 ms | | |
| CPU video decoding | **Keep** for decoding; **change** how HAP reaches the card | HAP: 13 ms mid-fade with four clips; ProRes: none to be had | M | yes |
| The page and its polling | **Change**, smallest step first | 3 to 6 ms a frame and the pauses, with a page open | S for the first steps, L to stop polling | yes |

### Python for the frame loop: keep

- With the waits taken out, the frame thread uses 4.6 ms of CPU at rest and 6.2 mid-fade on the
  show patch. 1.4 to 2.1 ms of that is copying clip frames, which no language makes faster. The
  rest, 3 to 4 ms, is the walk, the services and the GL calls.
- The graph walk is compiled already in the release builds (Cython, #699): 1.0 ms less on the rig
  under load, 0.2 on a heavier patch. That measurement was not repeated on a quiet PC here. It no
  longer decides anything: the ceiling for compiling or rewriting more is the 3 to 4 ms above,
  and a realistic share of it is 1 to 2.
- #646 found compiling not worth shipping and #699 shipped it. Both were right about the size: a
  millisecond or less. Neither could see the waits, because both measured the frame's own work.
- What Python does cost is the **interpreter lock**. Another thread that holds it (the page's
  state build, a full collection, the Full Screen's Spout call) stops the frame thread. moderngl
  and SpoutGL's send hold it through their calls, so a wait for the card is a wait for every
  thread. That is an argument about threads, not about the language: next decision but two.
- **Newer Python**: 3.15's Windows builds have a faster interpreter, 15 to 20 percent on its own
  benchmark. That would be about half a millisecond here. python-rtmidi has no wheel past 3.12,
  and glcontext none for 3.15. The free-threaded build also lacks cyndilib and OpenCV wheels. Not
  now; replacing python-rtmidi is the step that would unblock it. Newer Python brings no shorter
  GC pauses: the incremental collector was withdrawn after 3.14.4.

### OpenGL 3.3 through moderngl: keep

- A pass costs 35 microseconds of CPU (0.64 ms for 18). There is nothing for a thinner API to
  save.
- The waits are in the Direct3D lock Spout takes and in the card's clocks. Vulkan and wgpu have
  the same card and a worse road to Spout: wgpu's C API cannot import a shared Direct3D texture.
- What newer GL would give (persistent mapping, compressed uploads, fences) is reachable through
  ctypes on the same context, as `gl_sync.py` does for fences. The BC3 prototype did exactly that.
  macOS stops at GL 4.1, so each such call needs its 3.3 fallback.
- moderngl 6 is a beta and an incompatible rewrite. Nothing here needs it.

### One pass per module: keep, cut the copies, prototype fusing

- Mid-fade the show patch makes 20 full-screen draws: 6 do real work, 8 work on one pixel at a
  time, 6 copy their input unchanged (the audit's count, from the code). About 800 MB a frame
  moves through the card's memory, 250 MB of it in the copies.
- The CPU side of a pass is small. The card's side is memory traffic, and it matters most exactly
  when the card has clocked its memory down, which is when frames were slow.
- First the cheap cuts, none of which changes the model: the show patch pins Mixer 0.1.0 and
  Compositor 0.1.0, which draw even when landed (0.4.0 cuts); an instance on a Re-entry wire can't
  rest or cut (`graph.py:1630`, `1667`); a clear before every opaque draw; an ISF's last pass is
  32-bit float whatever Quality says.
- Fusing runs of pixel-at-a-time modules into one shader would remove up to 13 passes and 515 MB.
  It is a large change with a high risk (every Viewer tap and hold rule crosses it). Prototype it
  on the instrument's fixed chain before deciding.

### Threading and process model: change

Every stall measured was the frame thread waiting:

| It waits for | How long | Seen in |
|---|---|---|
| the card, in the Spout send | 11 ms median, 26 p95, 35 p99 at 30 fps | every frame with a Spout sender |
| the Full Screen's thread | p95 up from 10-12 to 18-30 ms | every frame with a Full Screen |
| a camera's open | 19-25 ms every 2 s | a Camera In whose camera is missing |
| a full collection | 13-17 ms | a page open |
| the interpreter, held by the page's server | frame starts up to 17 ms late | a page open |
| the decoders, for the CPU | frames of 55-118 ms | five ProRes clips |

The rule: **the frame thread never waits for another thread or for the card.** Each step is small:

1. Full Screen on the frame thread's own path (ticket 1).
2. Opens never waited for (ticket 2).
3. Sends deferred (ticket 5).
4. The collector frozen after load (ticket 3).
5. Decoders capped and below normal priority (ticket 8).
6. Then, as a prototype: the page's state built from a snapshot the frame thread hands over, so
   the server's thread never holds `Host.lock` or long stretches of the interpreter. A second
   process for the page's server is the larger form of the same idea; measure the snapshot first.

### The data model: keep

- 119 instances, 48 running, cost about 1.5 ms of walk a frame. The model (instances, wires,
  parameters, bare instances with no pictures, ADR 0017 and 0018) is what makes 71 of them free.
- Its hot spots are lookups, not structure: `Host._instance` lowercases every id to find one
  (`host.py:1823`), `moving_controls` walks 1,912 parameters 30 times a second for each adapter,
  and any change that isn't a plain value makes a full listing (7 ms, documented). All are
  estimates from reading; none was timed here.
- Nested cue lists (#994) will add work per frame in `cues.py` and `host.py`: time
  `_step_cues` in `fader_sweep --stages` when they land.

### CPU decoding: keep it, change the upload

- No hardware decoder takes HAP or ProRes on an NVIDIA card. FFmpeg has a ProRes decoder on Vulkan
  compute since 8.1; its speed on this generation of card is unknown and PyAV's wheels may not
  carry it. Watch it, don't build on it.
- **HAP is a GPU texture format.** FFmpeg's decoder un-Snappies it and then decompresses BC3 to
  RGBA on the CPU, and the app uploads 8.3 MB. Handing the card the BC3 blocks skips the second
  half of the decode and three quarters of the upload. Measured: the sweep's median 20.8 → 7.3 ms
  without any other fix; the picture differs from FFmpeg's by 0.0006 on average (0.03 at most).
  The prototype read files encoded without Snappy; the real thing needs a Snappy decoder
  (cramjam has wheels and releases the interpreter lock).
- **ProRes 4444 is the wrong codec for five clips at once.** 50 to 76 ms of CPU a 1080p frame,
  against 6.5 to 7.7 for HAP Alpha. Mid-fade with four clips and a logo that is 7 to 11 cores.
  `to_hap` is reported to have failed on the show laptop on 2026-12-31: if that pushed clips to
  ProRes, fixing it is a performance fix.
- **NDI|HX** is decoded by the NDI runtime, on NVDEC where there is an NVIDIA card. It then
  shares the card with the frame. Not measured: no HX source here.

### The page and its polling: change, smallest step first

- A page costs the show frames even when nobody touches it: 6 ms a frame with ten Viewers, a
  13-17 ms pause every few seconds, and late frame starts.
- Steps, in order: freeze the collector (S). Viewers at 10 to 15 fps, or hidden, while an Output
  is on air, as a setting (S). A fader move that doesn't reopen the poll's slow parts (S to M).
  One readback for all the Viewers due on a frame (M). Last, pushing changes over the socket the
  Viewer feed already has, in place of the poll (L): only if the steps before it leave a cost
  worth it.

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
| `pstate` at P5 to P8 and the memory clock low while holding still, both jumping when the fade starts | the card idles at 30 fps and changes state mid-fade. Set "Prefer maximum performance" for the exe in the NVIDIA Control Panel and run it again: if the hitches go, that setting belongs in the show checklist, and ticket 5 matters more |
| clocks high and steady, utilization under about 60 percent | the card is not the limit. The stalls are the waits inside the app: tickets 1, 2 and 3 |
| utilization near 100 percent, or the temperature over about 85 °C with the clocks falling | the laptop is at its limit or throttling: a smaller canvas or lower Quality, and check its power mode and that it is plugged in |
| the log has "no camera called" or "isn't answering" lines from the show | the 2-second stall (ticket 2) happened that night |
| none of the above, and it still hitches | run `python tools/fader_sweep.py --patch <the patch> --size 1920x1080 --fps 30 --full-screen <the display's name> --stages` from a checkout of this branch: it names the step the slow frames are in |

## Proposed order of work

Draft tickets. None is published: issues in this repository are public, and the maintainer decides
which to open.

1. **Full Screen draws on the frame thread.** Give `fullscreen_out` the projector-window path
   (`projectors.py`): a window whose context shares the host's, drawn after the frame's sends,
   swapped after `Host.lock` is let go. No Spout sender, no second thread. Keep its keys, its
   start-up guard and its display names. Done when `fader_sweep --full-screen` shows p95 within
   2 ms of a Video Out's.
2. **The frame thread never waits for a source to open.** `Receives._receiver` waits
   `OPEN_GRACE` only for a source's first open, never for a retry; better, not at all. Done when
   a patch naming a missing camera has no frame longer for it.
3. **Freeze the collector after a patch loads.** `gc.collect()` then `gc.freeze()` after a load
   and after a live edit lands, off the frame's path. Done when a full collection with the page
   open is under 5 ms.
4. **A frame log.** Each frame over its budget is logged with its time, its CPU time, what woke,
   what was made, a collection if one ran, and the slowest step. Cheap enough to leave on.
5. **Spout sends that don't wait.** Send last frame's encoded texture at the start of the next
   frame and flush at the end of this one; or send as soon as a fence says the card is done.
   Decide the extra delay (up to one frame) with the maintainer.
6. **Viewers on air.** A setting for the Viewers' rate while an Output is on air (or none), and a
   fader move that doesn't reopen the poll's slow parts.
7. **HAP as compressed textures.** Read HAP, HAP Alpha and HAP Q packets, un-Snappy them off the
   frame thread, upload with `glCompressedTexSubImage2D`. Fall back to FFmpeg's decode where the
   card has no BC3.
8. **Clip decoders that leave room.** Cap FFmpeg's threads per clip, run them below normal
   priority, and say in the Media docs that ProRes 4444 costs eight times HAP's CPU. Look at
   `to_hap` on the show laptop.
9. **Waking a side.** Pictures only for the instances that will draw (`graph.py:1071`), spares
   reserved for a side, clips pre-rolled when a fader starts to move.
10. **Fewer passes.** Mixers repinned in the show patch, looped instances allowed to rest, the
    redundant clears, ISF depth.
11. **NDI In off the frame thread.** Capture on the receiver's own thread, one copy into the
    upload.
12. **The control path, measured first.** Time a MIDI message, a full listing and a poll under a
    fader sweep, then fix what is over 0.5 ms.
13. **Prototypes, to decide on**: fused pixel-at-a-time passes; the page's state from a snapshot.

Tickets 1 to 4 are the ones to have before the next show. 2, 3 and 4 are a day each.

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

## What could not be measured

- **The show laptop.** Every figure is the dev PC's. "About twice as slow" for the laptop's card
  is an estimate that has never been measured, and a Max-Q card's power states differ.
- **NDI|HX.** The NDI source here was full NDI. HX is decoded on the card.
- **Real UVC cameras.** The cameras here were virtual ones. Real ones decode MJPEG on threads.
- **The Full Screen covering a display.** Its window was 480x270 px, on a 60 Hz display.
- **The release build.** Everything ran from source, so the walk was plain Python.
- **The card's power setting.** The driver's setting was not changed on this PC.
- **MIDI.** No controller was attached; its per-message cost is an estimate.
- **The bundled instrument with the prototypes**, and its 20 to 26 ms spikes.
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
