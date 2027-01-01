# Cutting the time of a frame

Research and recommendation, 2026-12-15. The question:

> Every millisecond counts. At 60fps we only have a 17ms budget. Are there gains in Python
> itself, or from moving all or part of the host to C or C++? What other techniques can cut
> render times on current hardware?

## The short answer

**Python is not where the time goes, and a rewrite in C or C++ is not justified.** On the dev
PC the starter rig's frame costs 1.5 ms of the frame thread at 1080p60 and at 4K60. About
0.85 ms of that is Python (the graph walk, parameter values, routers), 0.6 ms is Spout's send,
and all other GL calls together are 0.06 ms. A perfect native frame loop would save under
0.9 ms of a 16.7 ms budget, at the price of a compiler in every build, a binary per platform
and a second language to maintain.

**The milliseconds are in five places where the frame thread waits**, none of them a
language matter:

1. **Reading a Viewer's pixels back waits for the frame just queued.** With four Viewer panes
   open the frame goes from 1.5 ms to 5.7 ms at 1080p and to 10–12 ms at 4K. Collecting the
   pixels *before* the frame's draws instead of after brings both to 3.7 ms. A few lines.
2. **Projector windows swap on the frame thread, under the host's lock, inside the frame
   meter.** Two windows put 13 ms of vsync wait into a 16.5 ms "frame": the status line goes
   amber, Automatic rate would fall to 50, and the page waits for the lock.
3. **NDI Out copies the whole frame on the frame thread**: 1.7 ms at 1080p, 8.6 ms at 4K.
   Reading into a kept buffer cuts the copy by two thirds; converting to UYVY on the GPU
   halves the bytes again.
4. **The page's state poll holds the GIL.** `/api/state` takes 11 ms of pure Python, eight
   times a second, on another thread. It makes frames start up to 5 ms late and stretches the
   slowest frames. This is the one real Python cost, and the cure is a cheaper poll, not C.
5. **Every node-graph edit recompiles every shader**: adding one module while playing stalls
   the frame thread for 100–320 ms (6 to 19 frames at 60 fps).

Fix 1 to 5 in that order; each is a small change in Python. After them the next gains are
skipping instances whose picture cannot have changed (all 14 passes of the starter rig as it
opens) and running costly modules at half size. Uniform buffers, state caching and texture
formats measured as not worth doing.

**Nothing here was measured on the Zephyrus.** Its GPU is slower, it has hybrid graphics, and
its screens are wired differently, so the order may change there. *What could not be
measured* says what to run on it; issue #503 holds that job.

## How it was measured

- **Computer**: the dev PC. Ryzen 7 5800X3D, GeForce RTX 2080 Ti (driver 617.42), one 4K
  display at 60 Hz, Windows 11, Python 3.12.10, moderngl 5.13.0.
- **The tool**: [`tools/frame_profile.py`](../../tools/frame_profile.py), new with this
  report. It runs the host's own `run_live` on a throwaway settings folder, with its Outputs
  renamed, and wraps the host's functions from outside; no host code is changed. Each kind of
  measurement is a separate pass over the same frames, so one measurement's cost never lands in
  another's numbers:

  | Pass | What it measures | With |
  | --- | --- | --- |
  | `paced` | work per frame (`set_time`, `run_frame`, `each_frame`); the frame thread's CPU time in it; late frames | `time.perf_counter`; `QueryThreadCycleTime` |
  | `stages` | the frame's stages, inclusive | `perf_counter` around each function |
  | `gl` | every moderngl call, timed and counted: time in the GL driver | the same, around each method |
  | `gpu`, `gpu-inst` | the GPU's time for the frame, and per instance | `GL_TIME_ELAPSED` queries, read at the end of the frame (work times of these passes are not used) |
  | `finish` | work with `glFinish` after it: CPU and GPU together | `perf_counter` |
  | `cprofile` | Python's own time by file | `cProfile` (inflates Python about 2×: read as shares) |

- **Frames**: 600 per pass (10 s at 60 fps) after 1 s of warm-up, unless a row says
  otherwise. The whole-app runs are 1,200 frames.
- **The CI runner** was idle before and after every run reported here (`busy: false` both
  times); runs it interrupted were thrown away and repeated.
- **The performer's own copy was running throughout** and used about a quarter of the GPU.
  Frame-thread times repeat within about 10 %. **GPU times do not**: they vary by up to half
  between runs, so read them as "about".
- **Patches**: the starter rig; `mapping_two_projector_blend` (3000×1080, two Outputs) and
  `mapping_three_projector_blend` (5184×1080, three); and a heavy patch made for this,
  `tools/profile_patches/heavy.json` (two
  Patterns, Interference, two Geometry, two Feedback, Edges, Delay, two Color: 12 passes),
  since every bundled patch that needs no device came in under 2.9 ms of work and 5 ms of GPU
  at both sizes.

## The frame, measured

Host only (no page), 60 fps, Quality medium. Milliseconds per frame; work is median / 99th
percentile.

| Patch | Canvas | Work | Thread CPU | GPU (about) | Of the work |
| --- | --- | --- | --- | --- | --- |
| Starter rig | 1920×1080 | 1.48 / 2.06 | 1.48 | 2.4–3.7 | Spout send 0.60; other GL 0.06 (72 calls); Python ≈ 0.85 |
| Starter rig | 3840×2160 | 1.46 / 1.98 | 1.4 | 4.6–7.2 | the same |
| Two-projector mapping | 3000×1080 | 1.90 / 2.64 | 1.9 | 2.2 | Spout 0.47 × 2; Mapping uniforms 0.12 × 2; `copy.deepcopy` 0.14 |
| Three-projector mapping | 5184×1080 | 2.82 / 3.69 | 2.8 | 5.9 | Spout 1.45 for three |
| Heavy | 1920×1080 | 2.07 / 2.95 | 1.98 | 5.1 | with `glFinish`: 7.2 |
| Heavy | 3840×2160 | 2.03 / 3.04 | 2.0 | 11.7 | with `glFinish`: 14.3; Feedback 3.6 + 2.8, Edges 1.9 on the GPU |

What the page, the Outputs and the windows add:

| Added | Canvas | Work | The added part |
| --- | --- | --- | --- |
| 4 Viewers read back at 640×360 every frame | 1080p | 5.7–6.9 / 8.3–8.7 | Viewers 4.2–5.0, of it `Buffer.read` 3.8–4.4 |
| … collected before the frame's draws (experiment) | 1080p | 3.78 / 5.99 | Viewers 2.0, `Buffer.read` 1.25 |
| 4 Viewers | 4K | 10.3–11.8 / 12.2–13.4 | Viewers 8.6–9.8, `Buffer.read` 9.0 |
| … collected before the frame's draws | 4K | 3.65 / 5.7 | `Buffer.read` 1.3 |
| 4 Viewers, heavy patch | 1080p | 7.36 / 9.84 → 3.89 / 5.82 early | |
| 4 Viewers, heavy patch | 4K | 13.3 / 15.1 → no reliable gain early | the GPU is nearly full (12 of 16.7 ms): the wait only moves |
| 4 Viewers, two-projector mapping | 3000×1080 | 3.7 / 6.4 | |
| NDI Out | 1080p | 3.46 / 4.36 | `NdiSender.send` 1.7 |
| NDI Out | 4K | 10.2 / 14.1 | `NdiSender.send` 8.6, of it `Buffer.read` 7.9 |
| Two projector windows (300 frames; ordinary windows on the one display) | 3000×1080 | 16.5 | 13.2 in the two swaps; thread CPU 3.0 |
| Starter + 4 Viewers at **30 fps** | 1080p | 10.6 | Viewers 8.6, GPU 6.9: about double the 60 fps times |

The whole app, with its page open in a browser (headless Edge at 1920×1080, four Viewer panes
of 465×307 at the page's 30 fps), 1,200 frames:

| | Work median / p95 / p99 / max | Frame interval, max | `/api/state` |
| --- | --- | --- | --- |
| No page | 1.74 / – / 2.84 / – | 17.0 | – |
| Page, 1080p | 4.7–5.2 / 6.7–8.3 / 8.4–9.6 / 11.8 | 18.5–23.8 | 8.1 a second, 10.8–11.2 ms each, p99 24–26 |
| Page, 4K | 7.9 / 10.6 / 11.2 / – | 21.6 | 12.6 ms each, p99 34 |

Wait for the host's lock on the frame thread: 1.5–3.3 ms at worst, under 0.05 ms a frame on
average. Work figures are from runs with no timers or with the stage timers only, never with
cProfile.

**GIL time lost to other threads** was measured with a second thread running pure Python for
a set share of the time beside the frame thread (600 frames each):

| Frame | Other thread | Result |
| --- | --- | --- |
| 1.4 ms (starter, 1080p) | busy 10 % | work unchanged; frame interval p99 16.67 → 21.1 ms (frames start up to 4.4 ms late) |
| 11 ms (4K + Viewers) | busy 10 % | work p95 12.6 → 16.6, p99 13.2 → 18.0 |
| 11 ms | always busy | median 15.7; 110 of 404 frames late |
| 1.4 ms | busy 10 %, switch interval 0.5 ms | worse: work p99 8.8 |

**Python by file** (cProfile, starter rig, halved for its overhead, so approximate):
`graph.py` 0.4 ms, `params.py` 0.25, `routers.py` 0.1, `on_air.py` 0.07, built-ins 0.2. The
pacing loop spins on `time.perf_counter` for the last 1.5 ms before each frame: 3,600 calls a
frame, 9 % of a core, outside the frame's work.

**Shader compiles** (runner idle; one run each, repeated once with the same result):

| | Load the patch | Programs | First frame after | Add one Feedback while playing |
| --- | --- | --- | --- | --- |
| Starter rig, first time in the process | 153–164 ms | 17 in 85–91 ms (worst one 66–72) | 266–271 ms | 100–107 ms; all 18 programs compiled again |
| Heavy patch | 285–307 ms | 18 in 209–220 ms | 300–317 ms | 317–336 ms; 20 programs, 235–250 ms |
| Starter rig again, same process | 66–78 ms | 17 in 18–21 ms | 247–263 ms | 96–101 ms |

The first frame after a load takes about a quarter of a second whatever was compiled; this
report did not find out why (first use of each program and texture, or the Spout senders
starting, are the candidates).

**The first frame after a load, found (#701, 2026-12-21).** Timed by part (`time.perf_counter`
around the frame's stages, headless Host at 1080p, real Spout), the passes cost what any frame's
do; the rest was what the patch before left behind and the Outputs' senders:

| Part of the first frame | Before | After |
| --- | --- | --- |
| Closing the old patch's camera (OpenCV: `close()` joins its reader) | 215–240 ms | ~0 on the frame: closed on a thread of its own |
| A Spout sender's first send (it opens its own DirectX device and GL interop) | 50–500 ms; 130–190 typical | ~1 ms: a released sender, renamed |
| Releasing the old patch's senders | 12–27 ms | as the patch loads, not in the frame |

A Spout sender that has sent once keeps its DirectX device after `releaseSender()`: given a new
name it sends its first frame in about a millisecond (measured: 470 ms fresh, 1.4 ms renamed).
So `Sends` keeps up to two released Spout senders as spares, the warm-up only reserves an
Output's sender name, a patch load releases what only the old patch sent before the new one's
first frame, and the new patch's senders open from those spares. Slow-closing receivers
(cameras) let go of their textures on the frame thread and close on a thread; opening the same
source again waits for that close on its opening thread.

Before and after, interleaved (unmodified checkout, then this branch, three runs each), loading
the Performance instrument and the starter rig in turn, 18 loads of each per tree after the
first; first frame with `ctx.finish()`. The PC was fully loaded (both CI runners busy on it or
beside it, CPU at 100%): the starter's steady frame was 16–23 ms against about 3 ms idle, so
read the ratios, not the milliseconds:

| First frame after loading | Before: median / worst | After: median / worst |
| --- | --- | --- |
| the starter rig (after the instrument) | 357 / 1,719 ms | 78 / 416 ms |
| the Performance instrument (after the starter) | 741 / 2,049 ms | 123 / 686 ms |

What is left in the first frame is its own draws: the first frame draws every pass, and later
frames hold what hasn't changed (finding 7), so on a loaded GPU it stays several frames long.
Still open: the `load_patch` call itself (building the graph, its framebuffers and Milkdrop
set-up, and opening services: about 70–160 ms for the starter and 500 ms for the instrument
idle) runs on the frame thread in the app too, so a load still costs more than one late frame;
and the very first Spout sender a new name needs, with no spare, still pays its 50–500 ms.

## Findings, ranked by milliseconds saved per unit of effort and risk

### 1. Collect readbacks before the frame's draws, not after

`App.each_frame` runs after `run_frame`, so `GpuReadback.ready` maps last frame's pixel
buffer when this frame's passes have just been queued. Mapping a buffer waits for the GPU to
reach it, and the driver here finishes the queued work first: `Buffer.read` took 3.8–4.4 ms
for four small Viewers at 1080p and 9 ms at 4K, though the copy itself is 1.3 ms. The
extension's own words: "Mapping the buffer waits for outstanding DMA transfers into the buffer
to finish" [1]; what else the driver flushes on the way is its own business, which is why it
has to be measured. Collecting at the top of the next frame, before anything is drawn, took
Viewers from 4.2 to 2.0 ms at 1080p and the whole frame from 10–12 to 3.7 ms at 4K. Issue
#37's 5.8 ms for Viewers on the laptop's 2070 fits this cause.

The same pattern, **inferred from the code and not measured**: `NdiSender.send` (reads
mid-frame), `Previews.collect` (thumbnails) and `readback.Readback.take` (Tracker, Key).

When the GPU is nearly full (heavy patch at 4K) the wait just moves to the top of the frame.
The complete cure is a fence: `glFenceSync` after the readback and `glClientWaitSync` with a
zero timeout, which "does not block" [2], skipping the Viewer that frame if it is not done.
moderngl exposes no fence in 5.x or in the 6 betas, so that is a `ctypes` call into
`opengl32`.

- **Saves**: 2–3 ms a frame at 1080p and 6–8 ms at 4K whenever Viewer panes are open; likely
  more on a slower GPU.
- **Confidence**: high for Viewers (measured with the change in place, both sizes, two
  patches); medium for the others.
- **Cost**: small. Move one call to the start of the frame. The fence is a second, small step.

### 2. Take the projector windows' swaps out of the locked, metered frame

`Projectors.end_frame` draws and swaps every projector window on the frame thread, each with
swap interval 1, inside `sends.end_frame`, so inside `run_frame`: under `Host.lock` and
inside `FrameMeter`'s "work". With two windows, work reads 16.5 ms, 13.2 ms of it waiting in
the swaps, while the thread's CPU time is 3.0 ms. So the status line shows a full frame,
Automatic rate would step down to 50, and anything that needs the lock (most of the page's
API) waits behind a vsync.

On one display the waits do not add: one to four vsynced windows still looped at 60 a second
(one swap waited about 15.5 ms, the rest 0.3 ms). With **two projectors whose refresh is not
in phase**, each swap can wait for its own display, and two waits can exceed one frame. That
case could not be tested here. GLFW's documentation says only that the swap interval belongs
to a context [3]; "interval 1 on one window, 0 on the rest" is community practice, and the
Full Screen windows already do it.

- **Saves**: 13 ms of the lock's hold time and of the reported work, every frame with a
  projector window. Real dropped frames only with displays out of phase (unmeasured).
- **Confidence**: high on what was measured; the multi-display harm is inferred.
- **Cost**: medium. Step one: swap after the lock is released and outside the meter, vsync on
  one window only. Step two if displays of mixed rates need it: a thread per window with a
  shared context, as Full Screen windows have.

### 3. NDI Out: stop copying the frame on the frame thread

`NdiSender.send` reads the previous frame's buffer with `buf.read()`, which builds a new
33 MB `bytes` at 4K. In isolation, `read()` took 2.0 ms at 1080p and 9.4 ms at 4K, and
`read_into` a kept `bytearray` 0.69 and 3.1 ms: most of the time is making the object, not
the copy. After that, NDI's own guidance applies: "Use UYVY or UYVA color, if possible, as
this avoids internal color conversions", "have the GPU perform the color conversion before
downloading it to system memory", and "NDI speed limitations relate more to system memory
bandwidth than CPU processing performance" [4]. UYVY is half the bytes of RGBA, and the row
flip the NDI thread does today can go in the same shader. Last, the buffer can be mapped on
the NDI thread through `ctypes`, which releases the GIL where moderngl does not.

Collecting early (finding 1) did not help NDI at 4K: it is bound by memory, not by the GPU.

- **Saves**: about 1 ms at 1080p and 5–6 ms at 4K from the kept buffer alone; an estimated
  further 1–2 ms at 4K from UYVY on the GPU (not built, so not measured).
- **Confidence**: high for the kept buffer (measured in a bench of the same call); medium for
  the rest.
- **Cost**: small for the kept buffer; medium for UYVY (a shader, a format flag, a test
  against the receiver).

### 4. Make the page's state poll cheap

The page asks for `/api/state` again 100 ms after each answer. Building it took 10.8–11.2 ms
(p99 24–26 ms) of pure Python on an HTTP thread, eight times a second: 9 % of a core that
holds the GIL. CPython hands the GIL over only when the waiting thread has waited the switch
interval, 5 ms by default [5], so a frame can start up to 5 ms late, and a long frame gets
stretched each time it gives the GIL up. The GIL table above shows it: a thread busy 10 % of
the time moved a 1.4 ms frame's interval p99 from 16.67 to 21.1 ms and an 11 ms frame's p99
from 13.2 to 18.0 ms. In the whole app the frame interval's worst case was 18.5–23.8 ms with
the page open against 17.0 without. Shortening the switch interval made it worse.

The cure is less Python per poll: answer "nothing changed" from a version number, build the
state's slow parts (patch, graph) only when they change, send what changed. Moving the web
server to a process of its own would remove the contention altogether but is a much larger
change; see *Python or C* below.

- **Saves**: no median time; up to 5 ms off the slowest frames and off frame-start jitter
  while the page is open.
- **Confidence**: medium. The mechanism is measured with a synthetic thread and the poll's
  cost is measured; the two were not separated inside the app.
- **Cost**: small to medium, all in `App.state` and the page's `poll()`.

### 5. Keep compiled programs across node-graph edits

Adding one Feedback to a playing patch stalled the frame thread for 100 ms (starter rig) to
320 ms (heavy patch): the host builds a new graph and compiles every instance's program
again, 18–20 programs for one new box. Loading a patch costs 150–300 ms the same way, and the
slowest single program 66–82 ms. The driver's own cache helps a second load in the same
process (85 ms → 18 ms) but did not help the edit. Keeping programs in a dictionary keyed by
their source, across rebuilds, makes an edit compile only what is new. `ARB_get_program_binary`
exists to "cache compiled and linked programs to avoid compiling and linking when used again"
[6] across runs, but moderngl does not expose it, and NVIDIA's disk cache already covers that
case.

- **Saves**: about 40–250 ms per edit on this PC: 3 to 15 dropped frames at 60 fps, each time
  the performer changes the graph on stage.
- **Confidence**: high that the compiles are the stall (counted and timed); the saving is
  what was spent in them.
- **Cost**: small to medium: a cache with a lifetime rule, and care that a program is not
  shared by two instances that set different uniforms.

### 6. Reuse the Viewers' pixel buffers

`Previews.request` makes a new `ctx.buffer` for every readback. Four 640×360 readbacks a
frame cost 1.8–2.6 ms with new buffers and 0.65–0.9 ms with reused ones. Usage hints, RGB
against RGBA, a two-frame delay: no difference beyond noise.

- **Saves**: about 1 ms on a frame that reads four Viewers. **Confidence**: high (bench of
  the same calls). **Cost**: small.

### 7. Do not draw what cannot have changed

In the starter rig as it opens, all 14 running passes draw the same picture every frame: no
parameter is moving and the core shaders do not read `time`. In `midi_osc_tour` it is 14 of
14, in the three-projector mapping patch 8 of 16, in the quad splitter 8 of 9, in the other
bundled patches 0 to 5 (90 frames each, comparing each instance's uniforms and inputs frame to
frame). An instance whose uniforms, input textures and size are unchanged, and which holds no
history, can keep last frame's texture. The saving is the instance's GPU time and its share of
the 0.85 ms of Python; on this PC that is the GPU's 2–7 ms for a still rig, which matters
little here and more on a laptop GPU and its fan.

- **Saves**: up to the whole graph's GPU time while nothing moves; nothing while everything
  does. **Confidence**: medium: the count is measured, the saving is inferred, not built.
- **Cost**: medium, and risk of stale pictures: Feedback, Delay, receivers, Shaders that read
  time and Modulators must all count as "changed".
- **Built** (2026-12-17, ticket 12's first half: `graph.may_hold`, `Graph._hold_key`). Measured
  on the Zephyrus (i7-10875H, RTX 2070 Super Max-Q) at 1920x1080 in one process, holding on
  and off in alternate blocks: the starter rig holds 10 of its 12 running instances, frame-thread
  CPU 2.2–2.6 → 1.7–2.1 ms, GPU 2.9 → 0.3 ms. The performance instrument holds 2 of 69: nearly
  everything there is downstream of a Media, Camera In, NDI In or MilkDrop instance, and those
  draw every frame even with no file or no signal, so its CPU and GPU time are unchanged (24.3
  vs 24.5 ms CPU). To hold there, a receiver would have to say when it has no new frame, and a
  Router would have to key only on the inputs it shows.

### 8. Half-size and half-rate modules

In the heavy patch at 4K two Feedback passes and Edges took 8.3 of the GPU's 11.7 ms. A module
drawn at half the width and height shades a quarter of the pixels. Automatic rate already
trades frame rate for headroom; a per-module "half size" switch, or a canvas scale that
follows load as in Intel's dynamic resolution work [7], would trade sharpness instead. Not
built or measured here beyond the per-instance GPU times.

- **Saves**: up to about three quarters of a chosen module's GPU time. **Confidence**: medium.
- **Cost**: medium for the switch (a size per instance, and the page's control for it); the
  dynamic version is large.
- **Built** (2026-12-21, ticket 13, scoobiekw/MagicLumenSynth#705): the host's per-instance
  **Half size** (`half_size`, beside Bypass; GLOSSARY). The instance's inputs are halved, it
  draws, with its pass targets and histories, at half width and height, and its outputs are
  scaled up into canvas-size wires, so nothing downstream changes. Measured with
  `frame_profile --passes gpu-inst --size 3840x2160` on the Zephyrus (RTX 2070 Super Max-Q),
  `tools/profile_patches/heavy.json` against `heavy_half.json` (the same with Half size on both
  Feedbacks and Edges), interleaved full, half, full, half, 10 s each. **The PC was loaded**: CPU
  at 100 % (both CI runners busy, other sessions' test suites), the GPU about 20 % busy before
  the runs, so every frame was late and the second full run spiked; read the numbers as about.
  In both runs Delay's history was refused at 4K (over the 2 GB budget), as before.

  | Run | Feedback 2 + Feedback 7 + Edges, GPU ms | All instances, GPU ms |
  | --- | --- | --- |
  | Full size, 1st | 6.1 + 6.1 + 4.1 = 16.4 | 21.1 |
  | Half size, 1st | 2.3 + 2.5 + 2.2 = 7.0 | 12.8 |
  | Full size, 2nd | 8.1 + 16.0 + 6.0 = 30.0 | 50.9 |
  | Half size, 2nd | 2.9 + 3.4 + 2.7 = 9.0 | 15.7 |

  The three instances' time fell to 43 % (1st pair) and 30 % (2nd) of full size: not a quarter,
  since each still halves its input and scales its outputs up at full size, a full-size read and
  write a wire. Edges gained least (4.1 → 2.2 and 6.0 → 2.7); why was not looked into. Modules whose host service works at the canvas's size
  (MilkDrop, imported shaders, FFGL plugins, Kaleidoscope, receivers, Routers) refuse it.

### 9. The pacing loop's spin

`run_live` sleeps until 1.5 ms before the frame is due, then spins: 9 % of a core for the
whole show, with the GIL held against the page's threads. Since Python 3.11 `time.sleep` uses
a high-resolution waitable timer on Windows, so a shorter spin may hold the same accuracy.
Windows 11 also stops honouring a process's timer resolution when its window is hidden or
minimised unless the process opts out with `SetProcessInformation` and
`PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION` [8]: worth doing for a show app whose
window sits behind others. **Measured since** (addendum, 2026-12-21): a shorter spin made frames
slip more often, and the throttling opt-out changed nothing; neither was kept.

- **Saves**: CPU and heat, perhaps a little jitter; no frame time. **Confidence**: low until
  measured. **Cost**: small.

### 10. Laptop graphics: ask for the fast GPU, and keep copies off the slow one

Neither `MagicLumenSynth.exe`, `python.exe` nor PyInstaller's bootloaders export
`NvOptimusEnablement` (searched in the binaries); the app only warns when it lands on a
renderer that is not discrete. NVIDIA reads that symbol from the EXE, below any driver
profile, and picks the device "when the application starts" [9]. A stock PyInstaller build
cannot export it; the choices are a rebuilt bootloader or writing Windows' per-app graphics
preference at install. On hybrid graphics a frame shown on a panel wired to the integrated
GPU is copied across [10], and Spout falls back to a CPU copy when its GPU sharing is not
available, which its author calls acceptable "up to 1920x1080" [11]. Which of the Zephyrus's
panels and outputs are wired to which GPU is **unverified**.

- **Saves**: unknown here; possibly the largest item on the laptop. **Confidence**: low
  (documents only). **Cost**: small for the preference; the measuring needs the laptop.

### Measured and not worth doing

- **Uniform buffers, state sorting, more caching of GL state.** All moderngl calls other than
  Spout's are 72 a frame and 0.06 ms. `Graph._set` already skips unchanged uniforms. NVIDIA's
  own ranking puts uniform updates as the cheapest state change of all [12].
- **Texture formats.** Quality high (32-bit float) against medium (16-bit) at 4K: GPU 7.6
  against 7.2 ms, inside the noise on this card. 8-bit was not measured; it may matter on the
  laptop, where memory bandwidth is scarcer.
- **Mipmaps and blits.** Nothing shows in the per-instance GPU times or the GL call times.
  Spout's send (0.47–0.60 ms per sender) is Spout's own blit under its lock; the only saving
  is fewer senders.
- **A shorter GIL switch interval.** Made frames worse.
- **NVIDIA's "Threaded optimization".** Not tried. The driver's documentation warns it can
  slow programs that lean on synchronous calls [13], and readbacks are exactly that.

## Python or C?

**Hot Python in the frame.** About 0.85 ms of the starter rig's 1.48 ms: `graph.py` 0.4,
`params.py` 0.25, `routers.py` 0.1, `on_air.py` 0.07 and built-ins. The two-projector patch
adds 0.14 ms of `copy.deepcopy` a frame and 0.12 ms per Mapping for its uniforms; both can be
fixed in Python. Nothing in the frame loop is a tight numeric loop that C would speed up a
hundredfold; it is a few hundred dictionary lookups and calls per instance.

**What an extension would save.** Moving the graph walk and parameter values to Cython, C++
or Rust might take 0.85 ms to 0.2–0.3 ms: about 0.6 ms a frame, 4 % of the budget, and less
than findings 1, 2, 3 and 6 each save. The cost: Cython and pybind11 need MSVC on Windows and
a compiler on the Mac; without the stable ABI that is one binary per Python version, platform
and architecture; the Mac build, which only a tester checks today, gains a compile step;
PyInstaller collects a `.pyd` like any module, so packaging is the easy part. And every
contributor then needs a toolchain to change the frame loop.

**A full native rewrite.** Not justified by these numbers. It would save the same 0.85 ms
plus the GIL jitter of finding 4, and cost the whole host, its 2½-minute test suite's
coverage and its module hosts (Shaders, MilkDrop, FFGL, NDI, Link) again.

**The GIL.** moderngl never releases it, in 5.13 or in the 6 betas (read in its source; the
binary has no `PyEval_SaveThread`), so no GL call lets another thread run, and no other
thread can run Python while the frame thread does. That is fine for the frame thread and bad
only when another thread wants a lot of Python: finding 4.

- **Free-threaded Python.** Supported since 3.14, with "roughly 5-10%" single-thread
  overhead [14]. Blocked here: cyndilib 0.1.4, python-rtmidi 1.5.8, opencv-python-headless
  and pythonnet have no free-threaded Windows wheels (PyPI, 2026-12-15), and an extension that
  does not declare support makes the interpreter "enable the GIL at runtime" [15]; moderngl
  5.13's module is one of those. python-rtmidi's wheels stop at Python 3.12, which holds the
  app there whatever else is decided.
- **A newer Python.** 3.15's Windows binaries use the tail-calling interpreter, 15–20 % on
  pyperformance [16]: perhaps 0.15 ms of the 0.85. Free once python-rtmidi allows it. The JIT
  is still experimental.
- **Subinterpreters.** Each has its own GIL, but "many third-party extension modules on PyPI
  are not yet compatible" [17] and numpy declares itself unsupported. Not usable.
- **Processes.** The one that would pay is the web server: the page's HTTP and state-building
  in a second process, fed changes by the host. It removes finding 4's contention entirely.
  It is a large change to `App`; do finding 4's cheap version first and measure again.

**Where native calls do belong**: small `ctypes` calls into `opengl32` for what moderngl
lacks (fence sync; mapping a pixel buffer on another thread with the GIL released). No
compiler, no new build step.

The answer above came from the dev PC and a small patch. The addendum below measures the
question again on the show laptop with the performance rig.

## Addendum, 2026-12-17: compiled code on the Zephyrus

**The question again.** On the show laptop (Zephyrus, i7-10875H, RTX 2070 Super Max-Q) the
performance rig (`patches/performance_instrument.json`, 105 instances, 69 running) is a much
bigger frame than the starter rig. py-spy on the performer's running copy put the graph walk
(`graph.py`, `params.py`, `routers.py`, `on_air.py`) at about 30–38 % of the frame thread, and
MilkDrop at about a third. So compiled code was prototyped and measured, not estimated.

**The short answer.** Compiling the graph walk saves about **0.9 ms a frame** on the rig (9 % of
its frame thread) on top of plain-Python trimming, which saves **1.5 ms** (15 %) by itself. On the
starter rig each saves under 0.1 ms. Cython and mypyc save the same; Cython costs far less to live
with. **Recommendation: ship the plain-Python trims; don't ship compiled code now.** Revisit
compiling only if the rig is still over budget after the cheaper fixes, and then use Cython,
built only by the release scripts. MilkDrop costs the rig 3–5 times what compiling would save:
taking it off the rig's default path (#626) is the larger gain.

### How it was measured

- **Computer**: the Zephyrus. NVIDIA driver 621.24, Windows 11, Python 3.12.10, moderngl 5.13.0.
  Compilers: Visual Studio 2022 Build Tools (C++ workload, installed for this), Cython 3.3.2,
  mypy/mypyc 2.5.0.
- **Four trees** side by side, as git worktrees: `origin/main`; the plain-Python trims; the
  trims compiled with mypyc; the trims compiled with Cython. Each ran
  `tools/frame_profile.py --passes paced --seconds 20`, the four interleaved, round after round,
  so that each round's four runs saw the same load.
- **Load**: other sessions' test suites and benchmarks shared the laptop, as did the performer's
  own copy, which held part of the GPU. With CPU load at 85–100 %, the same patch read 28–35 ms
  instead of 10 ms, so only interleaved comparisons are reported. Rounds taken while that load
  was 26–29 % are the ones below. One round with a load spike in the middle is left out, and
  noted where it changes the picture.
- **The measure**: the frame thread's CPU time per frame (`QueryThreadCycleTime`), median over
  about 1,200 frames per run. This is the frame thread's own time: the GPU's time is separate.

### Results

Performance rig, 1920×1080, 60 fps, Quality medium. Frame-thread CPU, the median of each run, in
ms; six rounds:

| Round | `origin/main` | Trimmed | Trimmed + mypyc | Trimmed + Cython |
| --- | --- | --- | --- | --- |
| 1 | 9.62 | 7.59 | 6.99 | 6.79 |
| 2 | 9.78 | 8.78 | 8.71 | 9.35 |
| 3 | 12.85 | 10.00 | 7.68 | 8.76 |
| 4 | 9.53 | 8.55 | 7.36 | 7.26 |
| 5 | 9.91 | 7.83 | 7.10 | 7.27 |
| 6 | 9.11 | 7.75 | 7.35 | 7.20 |
| **Median** | **9.70** | **8.19** | **7.35** | **7.27** |

The round left out (a load spike) read 16.8 / 21.4 / 12.4 / 8.4. Each compiled tree was faster
than the trimmed one in every round but round 2, where Cython read 0.6 ms slower.

Starter rig, same settings, four rounds (Cython three: one of its runs died without output):
`origin/main` 0.76–0.93 ms (median 0.88), trimmed 0.75–0.93 (0.80), mypyc 0.70–0.76 (0.72), Cython 0.71–0.79 (0.77). Here the walk is a few
instances; Spout's send and the GL calls dominate, so compiling saves well under 0.1 ms.

Earlier the same day, under some load, the rig's baseline read 14.7 ms, and the performer's
copy (with the page and its Viewers) read 14.6 ms by py-spy. The quiet 9.7 ms is the frame
thread with less competing for it. Under heavy load the trims saved about 9 % in three
interleaved rounds, against 15 % here.

**What MilkDrop costs, for scale.** The rig with its three MilkDrop instances bypassed, run
interleaved with the rig as it is (two rounds, under heavy load): MilkDrop was 30–47 % of the
frame thread, about 3–4.5 ms of the quiet 9.7 ms. PR #622 cut MilkDrop's service time a frame
from 12.8 to 9.2 ms (the `name in prog` lookups below), measured under heavy load, so not on the
quiet scale above, and #626 takes MilkDrop off the
rig's default path, where it now runs only while selected.

### The plain-Python trims (1.5 ms)

On branch `claude/compiled-graph`: commit `1e72359` and the `pass_count` lookup in `7d72145`.
That branch also holds the changes only mypyc needs (the annotations in `7d72145` and `8eff831`,
`2cb6be1`, `cb3f9b8`), which must be left out when the trims ship. The trims change what the
walk works out more than once a frame, not what it decides:

- `through`, `_describe`, `bypassed` and a Router's selection (`Graph.selected`), memoized while
  the frame's values are held (`values_held`), as `values()` and `on_air.reads` already were. A
  failed pass or a newly read output clears them (`Graph._forget`).
- `routers.of` by the manifest's services tuple, a Router's input ids and a manifest's following
  and resting parameters as cached properties, input port names from a table.
- The uniforms every pass sets alike (resolution, time, beat, bpm, beats per bar) built once a
  frame; each sampler's `plug_`/`kind_`/`pair_` names built once per build, not per frame.
- `program.get(name)` instead of `name in program`: moderngl's `Program` has no `__contains__`,
  so `in` walks every uniform name. On the rig this was 8,558 walks a frame, almost all MilkDrop's
  (fixed in #622); `Graph._prepasses` had two of its own.

The full suite and the timing tests pass with them in plain Python (3,981 and 24 tests), and
the full suite passes with them in both compiled forms. #627 (holding unchanged instances)
rewrites the same part of `Graph._pass`, so they need rebasing onto it before a PR.

### What compiling cost, measured

| | mypyc | Cython (pure-Python mode) |
| --- | --- | --- |
| Changes to the source | Annotations mypyc enforces at run time (`str \| None` for four `Instance` fields, property return types, `manifest: Any`); `Graph.ptz_profiles` declared in `__init__` (a native class takes no attribute it wasn't given there: 1,560 tests failed until then); `@mypyc_attr(weakrefs=True)` on `Graph` (app.py's state cache holds a weak reference to it: 120 tests failed until then), with a no-op stand-in where `mypy_extensions` isn't installed | None |
| Full suite against the build | Passes after those three fixes | Passes (one test, a "builds well inside a frame" timing check, failed under load) |
| Build time on the laptop | under a minute | about 80 s |
| What it builds | four 11 KB stubs and a 603 KB shared `<hash>__mypyc.pyd` at the top level, its name a hash of the module set | four modules, 106–539 KB |
| Patching at run time | Replacing a `Graph` method raises nothing, but calls from compiled code never see the replacement: under `frame_profile.py --passes stages` the timers on `_run_these` and `_pass` recorded nothing, while those on methods also called from plain Python (`_set`, `through`, `values`) still counted those calls. A test that patches a method can silently test nothing | Classes stay ordinary Python classes: patching works |
| Tracebacks and debuggers | Line numbers kept; no stepping in a debugger | The same |

**Costs that weren't measured, read from the build scripts and CI:**

- **A compiler for everyone who builds.** Windows: Visual Studio Build Tools, C++ workload
  (3.3 GB on this laptop). The self-hosted CI runner and the dev PC already have it for the FFGL
  test plugins (`tools/build_ffgl.py`), so CI's Windows job needs no new install, only a build
  step. Linux CI: GitHub's runner has gcc. macOS: Xcode's command-line tools, which the Mac
  tester would need to install before running `build_lumensynth_mac.sh`, building for the Mac it
  runs on (Apple Silicon or Intel), as that script does now.
- **One binary per Python version and platform.** `cp312-win_amd64` here. The app is held at 3.12
  by python-rtmidi, so for now that means one binary per platform, but each Python upgrade then
  needs a rebuild. Cython 3 can build, with limits, for the stable ABI (one binary from a
  minimum 3.x up; not tried here); mypyc cannot. A compiled module also leaves out whatever a newer interpreter speeds up: 3.15's
  tail-calling interpreter, 15–20 % faster on pyperformance, speeds up plain Python for free.
- **PyInstaller** (`build_lumensynth.bat`, `build_lumensynth_mac.sh`). Collects a `.pyd` as it
  collects any module, and `--collect-submodules lumensynth` would find Cython's. mypyc's shared
  module is imported from C, where PyInstaller's analysis can't see it, so it would need a
  `--hidden-import` under its hash name. Not tried.
- **The real hazard: a stale build.** Python imports a `.pyd` before the `.py` beside it, so a
  contributor who edits `graph.py` with an old build in the tree runs the old code, and nothing
  says so. Compiled modules should therefore never be built into the working tree. The release
  scripts would compile into the build's staging folder; development and tests would run plain
  Python; CI would run the suite once more against the compiled build. That rules out a
  development setup that needs a compiler, at the price of one more CI job.
- **The test suite.** Running the suite on the compiled build in CI adds one suite run (about
  2½ minutes on the dev PC). Coverage still comes from the plain-Python run.

### What skip-unchanged (#627) changes

#627 lets an instance keep last frame's texture when nothing it draws from has changed, skipping
its pass and the Python that sets the pass up. On the starter rig it holds 10 of 12 instances,
so there the walk's Python mostly goes, and compiling it would save next to nothing. On the
performance rig it holds 2 of 69, so far: nearly everything there is downstream of Media,
Camera In, NDI In or MilkDrop, which draw every frame. #627 names two follow-ups, receivers that
say when no new frame came and Routers keyed only on what they show; as those land and the rig
holds more, the walk's own cost falls and the case for compiling it weakens further. #627 also
adds a per-instance hold key every frame (`Graph._hold_key`): that is the kind of dictionary work
compiling helps, so a future measurement should compile it too.

### Recommendation

1. **Rebase the plain-Python trims onto #627 and ship them** (about 1.5 ms on the rig, no new
   tools). Measure again after.
2. **Don't ship compiled code now.** About 0.9 ms more on the rig, and next to nothing on the
   starter rig, against a compiler in every build, a binary per platform and Python version, a
   Mac build step for the tester, and the stale-build hazard.
3. **If the rig is still over budget** after MilkDrop leaves its default path (#626), #622, the
   other fixes in this report and #627's follow-ups, compile with **Cython in pure-Python mode**,
   built only by the release scripts and tested by one more CI job. Not mypyc: the same gain, but
   it changes what the code does at run time (declared attributes, weak references, silent patch
   bypass), so every later change to `graph.py` has to remember it.

The prototype, and `tools/compiled/build.py` to rebuild it (`mypyc`, `cython` or `clean`), stay on
branch `claude/compiled-graph`.

## Addendum, 2026-12-19: compiled code measured again (#646), and not shipped

**The question.** Since the first addendum, the plain-Python trims (#629), skip-unchanged (#627),
MilkDrop's lookups (#622) and MilkDrop off the rig's default path (#626) have landed. Does
compiling the graph walk with mypyc still save enough to be worth building?

**The short answer.** No. On the Zephyrus it saves **0.34 ms a frame** on the performance rig and
**0.40 ms** on a big user patch, about 8 % of a frame thread that now takes 4–5 ms of the 16.7 ms
a 60 fps frame has. That doesn't pay for a C compiler in both builds, a Mac build step for the
tester, a binary per platform and Python version, the stale-build hazard and mypyc's run-time
differences (above, "What compiling cost"). **Decision: don't ship compiled code.** Revisit only
if a patch the performer plays goes over budget on the frame thread and the walk's Python is
what py-spy finds there; and then still prefer Cython, as the recommendation above says.

**How it was measured.** The Zephyrus (`ROGER`, i7-10875H, RTX 2070 Super Max-Q), with the CI
runner idle and no other suite running. Two worktrees of the same commit: `origin/main` at
65603be with only the annotations mypyc needs (branch `claude/compiled-graph`, main merged in),
one run as plain Python, the other built with `tools/compiled/build.py mypyc` (mypy/mypyc 2.5.0,
Visual Studio 2022 Build Tools; graph, params, routers and on_air). Each ran
`tools/frame_profile.py --passes paced --seconds 20` at 1920×1080, 60 fps, Quality medium, the
four runs of a round interleaved, five rounds. The measure is the frame thread's CPU time per
frame (`QueryThreadCycleTime`), the mean over 1,200 frames of each run, in ms:

| Round | Rig, plain | Rig, mypyc | User patch, plain | User patch, mypyc |
| --- | --- | --- | --- | --- |
| 1 | 4.04 | 3.33 | 4.83 | 4.74 |
| 2 | 3.99 | 3.69 | 4.92 | 4.46 |
| 3 | 4.05 | 3.57 | 4.72 | 4.51 |
| 4 | 4.02 | 3.68 | 4.92 | 4.36 |
| 5 | 3.94 | 3.94 | 5.08 | 4.67 |
| **Median** | **4.02** | **3.68** | **4.92** | **4.51** |

The rig is `patches/performance_instrument.json` (54 of 107 instances running); the user patch
is the performer's `goo.json` (44 of 113 running). The rig's frame thread read 9.7 ms when the
first addendum measured it, with other work loading the laptop; most of the difference is the
fixes that landed since, the walk's own trims among them, so compiling has less left to speed up.

**Checks.** The full suite passes against the compiled build (4,515 tests), and the timing tests
(28) pass on both trees. mypy now reads moderngl's own types, so the compiled branch also needed
`moderngl.Program | None` (and the same for `vao` and `fbo`) on `Instance`.
`tools/page_profile.py` wasn't run: it times the page's own drawing in the browser, which
compiling the graph doesn't touch.

The prototype stays on branch `claude/compiled-graph`, with main merged in as of this addendum.

## Addendum, 2026-12-21: steadier frame starts under load (#703)

**The question.** Candidate tickets 14 and 17: does raising the frame thread, opting out of power
throttling or shortening the pacing spin cut late frames when other work loads the PC? The goal
is fewer late frames, not a lower average.

**The short answer.** Registering the frame thread as an MMCSS "Games" task cuts late frames
from about 1 in 15 to almost none. That is kept: `lumensynth/frame_timing.py`, entered by
`run_live`, falling back to `THREAD_PRIORITY_HIGHEST` where MMCSS isn't available. The
power-throttling opt-out changed nothing measurable, and a shorter spin made frames slip more
often. Neither is kept.

**How it was measured.** The Zephyrus (`ROGER`, i7-10875H, 8 cores / 16 threads, RTX 2070 Super
Max-Q). The PC was not quiet: both CI runners were busy, and other sessions' test suites and
their own copies of the app held the CPU at 100 % and the GPU at 30–100 %. So **"no burner"
below means that background load**. "Burner" adds four processes spinning at normal priority.
A scratch harness ran `run_live` in one process and swapped variants between passes. It
interleaved them, rotating their order each round, and switched the burner on and off by round,
so every variant saw the same drift in load. Passes were 4–6 s at 60 fps. "Late" is
`run_live`'s count (a frame starting more than half a frame late). "Slip" is a frame interval
more than 1 ms over 16.67 ms.

- **The real host**, `tools/frame_profile.py`'s setup (1920×1080, Quality medium, Spout Out
  sending), with and without the MMCSS task, six rounds of 6 s each (about 2,160 frames a cell):

  | Patch | Burner | Late, normal | Late, MMCSS | Interval p99, normal → MMCSS (ms) |
  | --- | --- | --- | --- | --- |
  | Starter rig | no | 112 | **0** | 34.9 → 16.7 |
  | Starter rig | yes | 331 | **1** | 60.7 → 16.7 |
  | Performance instrument | no | 435 | **19** | 65.7 → 21.6 |
  | Performance instrument | yes | 636 | **27** | 120.3 → 32.4 |

  The instrument's remaining late frames come from its own GPU wait: its frames took about 14 ms
  while the GPU was shared.

- **Every variant, on a stand-in host** (1.5 ms of Python a frame, no GPU, so the GPU others
  were using couldn't hide the scheduling). With another Python thread busy 2 ms in every 10, as
  the page's server and OSC are, four rounds of 4 s (about 960 frames a cell):

  | Variant | Late (no burner / burner) | Slips >1 ms | Frame thread, % of a core |
  | --- | --- | --- | --- |
  | Normal priority (today) | 52 / 62 | 174 / 154 | 10.5 |
  | `THREAD_PRIORITY_ABOVE_NORMAL` | 1 / 1 | 39 / 39 | 13.6 |
  | `THREAD_PRIORITY_HIGHEST` | 1 / 0 | 21 / 15 | 14.3 |
  | MMCSS "Games" | 0–1 / 0–3 | 17–19 / 19–25 | 14.5 |
  | MMCSS "Pro Audio" | 0 / 0 | 17 / 24 | 14.5 |
  | Power throttling off, normal priority | 59 / 53 | 182 / 143 | 11.0 |
  | Power throttling off, MMCSS | 1 / 1 | 23 / 15 | 14.5 |
  | Spin 1.0 ms, MMCSS | 0 / 0 | 73 / 55 | 11.9 |
  | Spin 0.5 ms, MMCSS | 3 / 0 | 104 / 107 | 9.6 |
  | No spin (sleep only), MMCSS | 0 / 0 | 130 / 127 | 8.8 |

  Without the second thread (six rounds, about 1,450 frames a cell), normal priority was late on
  521 and 435 frames, `HIGHEST` on 0 and 1 (max interval 24 and 35 ms), and both MMCSS tasks on
  none, with a max interval of 17.2 ms. MMCSS is the only variant with no late frames in every
  condition, and its maximum interval stays within a frame. "Games" was chosen over "Pro Audio"
  since they measured the same, and "Games" is the task meant for frame-paced graphics.

- **The spin's CPU**, the frame thread's CPU time outside the frame's work: 6.1 % of a core at
  today's 1.5 ms (with MMCSS; at normal priority it read 3.5 %, because the thread was kept off
  the CPU), 3.5 % at 1.0 ms, 1.2 % at 0.5 ms and 0.4 % with no spin. Shorter spins save up to
  6 % of a core, but frames slip 1 ms or more four to seven times as often. Late frames didn't
  change. The spin stays at 1.5 ms.

- **Power throttling** (`SetProcessInformation` with `PROCESS_POWER_THROTTLING_EXECUTION_SPEED`
  and `_IGNORE_TIMER_RESOLUTION`) made no measurable difference, even for the harness, which has
  no window. Since Python 3.11 `time.sleep` waits on a high-resolution waitable timer, which
  doesn't depend on the process's timer resolution: that is likely why. A minimised app window
  wasn't tried separately.

**Responsiveness.** The process's priority class is never touched (#718). In the stand-in run,
the other Python thread's 10 ms loop kept its timing with the frame thread as an MMCSS task
(p99 13.0 → 13.1 ms; 16.0 → 15.1 ms with the burner). Another process waking every 1 ms woke a
little later while the MMCSS frame thread ran (p99 overshoot 1.0 → 3.1 ms, 3.8 → 5.5 ms with
the burner; few samples). The real app's page poll, measured with this branch's copy and
`main`'s running side by side and polled in turn, took the same time on both, with and without
the burner (full state of the performance instrument: medians 500–718 ms against 460–703 ms on
this loaded PC). MMCSS keeps a share of every period for normal threads (`SystemResponsiveness`,
20 % by default), and the frame thread sleeps most of each frame. Typing wasn't checked by hand.
**Not measured**: a patch whose frame-thread work overruns every frame, where the MMCSS thread is
busy for most of each period. The heaviest run here, the performance instrument at 67 % of a
core, left the page's poll as it was.

## Addendum, 2026-12-21: Tracker, Key and thumbnail readbacks, and fences (#704)

Candidate tickets 2, 3 and 4, built. Measured on the Zephyrus (RTX 2070 Super Max-Q) with
`tools/frame_profile.py --patch tools/profile_patches/readbacks.json --passes paced,stages`
(the heavy patch with a Key, luma and Auto, before its Video Out, and a Tracker, brightness and
Auto, beside it: both read back every frame), 8 s a pass, before and after in alternate runs
(`--viewers 640x360` on the heavy patch between them). **The GPU was full of other work**: about
forty other test processes from parallel sessions held it at 14–100 % between runs, and the CI
runner was busy throughout. Whole-frame times swung 3–5x from run to run and are not
comparable; the readback's own time is.

| Path | Before | After |
| --- | --- | --- |
| Tracker and Key (`Readback.take`, mapped in the service's `after`, mid-frame) | 8 and 20 ms a frame (two runs while the GPU was less loaded); 270 ms in the most loaded run, 270 of its 284 ms of work | 0.005 ms: `take` hands over what `collect` mapped before the frame's draws |
| `Readback.read` (draw small, start the copy) | 9–14 ms | 9–11 ms: unchanged, a draw queued behind the others' work |
| Thumbnails (`Previews.collect`) | already collected before the frame's draws (#505) | the same, now fenced; at 60 fps a thumbnail is collected 4 frames after it was asked for, so it is always due and the fence rarely matters |
| Viewers (`GpuReadback.ready`) | collected before the draws (#505), mapped whatever the GPU's state | fenced: a Viewer not done is passed over a frame |

What changed:

- **Tracker and Key collect before the frame's draws.** `Graph.run` calls each service
  readback's `collect` before any pass (`Graph.readbacks`), as #505 did for Viewers; `take` in
  the service's `after` only hands the frame over.
- **Fences** (`lumensynth/gl_sync.py`): `glFenceSync` after each readback's copy, and a
  zero-timeout `glClientWaitSync` before mapping it, through `ctypes` (WGL, EGL or GLX, or the
  OpenGL framework on macOS). A readback not done is passed over one frame (`MAX_SKIPS`) and the
  last picture kept; the frame after, it is mapped anyway, so a Measurement lags one frame more
  at most. The Tracker's flow is divided by the frames between the two pictures it compares, so
  a skipped frame doesn't double it. Where no fence functions are found, every readback maps
  when due, as before.
- **Pixel buffers**: the Tracker's and Key's two buffers were already kept (no `ctx.buffer` per
  read), and Viewers and thumbnails reuse theirs since finding 6 was built. While both of a
  `Readback`'s buffers wait for the GPU it starts no third read.

**Not measured**: the gain on a quiet GPU. On this load the frame's waits move to the next GL
call that finds the driver's queue full (the passes' draws, Spout), which is what finding 1
predicted for a full GPU; the fence takes the readbacks out of that wait, but nothing here
can take the others' work off the GPU. Rerun the two commands above on a quiet machine to put
numbers on the whole frame. Feedback's Auto gain (`FeedbackService._take`) still maps its
reduced loop mid-frame, in the next frame's `uniforms`: the same pattern, not covered by #704.

## Addendum, 2026-12-21: a Mapping's per-frame Python (#707)

**What was left.** After #629, profiling `patches/mapping_two_projector_blend.json` still found
the costs candidate ticket 16 names. Every frame, each Mapping ran `mapping.normalize` on its
mapping field (a full check and `copy.deepcopy`: about 100 `deepcopy` calls a frame for the
patch's two Mappings), worked out each surface's flip, turn and soft-edge uniforms again, and
`repr`'d its masks to see whether the coverage needed drawing. Each colour parameter went
through `srgb_to_linear`, which built numpy arrays for three numbers (0.08 ms a call). The
Performance instrument has no Mapping, so it wasn't measured.

**What changed.** `MappingService` checks the field once per value the Host gives it (the Host
replaces the field on every edit, load and undo, never changing one in place, which the surface
geometry's cache already relied on) and keeps each surface's unchanging uniforms with its
geometry. The mask coverage's key is the cached masks themselves, compared with `==`, which is
quick on the same dicts. `srgb_to_linear` is plain Python, remembered per colour.
`tests/test_lumensynth_mapping_frame_cache.py` checks that five frames check the mapping once
after an edit and never without one, and that a surface edit, a mask edit, a surface's opacity, a
blend parameter, the output size, edit mode, a mapping undo and a canvas change each show on the
next frame exactly as a fresh Host draws that patch.

**How it was measured.** The Zephyrus (i7-10875H, RTX 2070 Super Max-Q) with `ROGER` running CI
jobs throughout, so the machine was loaded: a detached worktree of the base commit (37c3ad8)
against the branch, `tools/frame_profile.py --patch patches/mapping_two_projector_blend.json
--passes paced,cprofile --seconds 10`, 3000×1080, 60 fps, Quality medium, before and after
interleaved, three rounds. Thread CPU is the paced pass's mean over 601 frames
(`QueryThreadCycleTime`), the steadiest measure under that load; work's median moved with the
load (2.7–3.4 ms on both sides) and isn't a fair comparison. cProfile's numbers carry the
profiler's own cost and are per frame:

| Round | Thread CPU before | after | cProfile `copy.deepcopy` before | after | built-ins and stdlib before | after |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 2.03 | 1.65 | 0.36 | 0 | 1.25 | 0.60 |
| 2 | 2.61 | 1.76 | 0.45 | 0 | 1.51 | 0.63 |
| 3 | 2.65 | 1.74 | 0.39 | 0 | 1.34 | 0.73 |
| **Median** | **2.61** | **1.74** | **0.39** | **0** | **1.34** | **0.63** |

`mapping.py`'s own time went from 0.14–0.17 ms a frame to nothing, and `srgb_to_linear` from
0.09–0.12 ms to too little to list. The frame thread saves 0.4–0.9 ms a frame here (the spread is
the load), more than the 0.26 ms the first profile put on these two, since `deepcopy`'s helpers
and the numpy calls were counted among the built-ins. What's left in `MappingService.uniforms`
is its GL calls: uniforms set per surface and the draws.

## Addendum, 2026-12-21: Cython in the release builds (#699)

**What changed.** #699 ships what the 2026-12-19 addendum held back: the release builds compile
`graph.py`, `params.py`, `routers.py` and `on_air.py` with Cython 3.3.2 in pure-Python mode, with
no source changes (`tools/compile_graph.py`, run by `build_lumensynth.bat` and
`build_lumensynth_mac.sh`). It builds in a staging copy, `build/compiled`, never in the tree, and
PyInstaller builds from that copy's `lumensynth_app.py`. On Windows it runs as `python -P -m
PyInstaller`, because `python -m` puts the current folder first on `sys.path`, so without `-P` the
tree's plain `lumensynth/` was found before the staging copy, and the first trial build bundled
plain Python. With no compiler the copy stays plain Python, and the build says why. `--self-test`
writes `"graph_walk": "compiled"` or `"python"` to `self-test.json`, and `release.ps1` prints it.
Both forms were built and self-tested here: with MSVC (Visual Studio 2022 Build Tools) the exe
reports `compiled`; with setuptools pointed at an SDK environment that has no `cl.exe` the build
prints "plain Python, not compiled: the compile failed" and the exe reports `python`. Both pass
the self-test. Compiling takes about 1–2 minutes of the build under load. The Mac script change
wasn't tried on a Mac; `host-release.yml`'s Mac jobs now run on changes to the compile step, so
the bundle's pull request builds and self-tests it on GitHub's Mac runners.

**Measured.** The Zephyrus (`ROGER`), `tools/frame_profile.py --passes paced --seconds 20` at
1920×1080, 60 fps, Quality medium, in-process with the graph walk's modules taken from a staging
folder (as CI's compiled run does, `tests/compiled_build.py`). Three forms of one tree: plain,
compiled, and compiled for the stable ABI (`Py_LIMITED_API` 3.12, `abi3`), on the performance rig
(54 of 107 instances running) and the performer's `goo.json` (44 of 113), the six runs of a round
interleaved, five rounds. **Under heavy load**: both CI runners were running jobs and other
sessions' suites shared the laptop all through, so the rig's frame thread read 7.4–11.1 ms
against 4.0 ms on 2026-12-19. The measure is the frame thread's CPU time per frame
(`QueryThreadCycleTime`), the mean over each run, in ms:

| Round | Rig, plain | Rig, Cython | Rig, abi3 | Goo, plain | Goo, Cython | Goo, abi3 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 8.55 | 7.56 | 7.44 | 4.90 | 6.36 | 7.69 |
| 2 | 10.33 | 10.38 | 10.93 | 9.12 | 8.73 | 8.43 |
| 3 | 11.06 | 7.58 | 7.35 | 6.70 | 6.54 | 7.98 |
| 4 | 9.01 | 8.56 | 9.34 | 8.63 | 8.21 | 9.93 |
| 5 | 10.91 | 9.41 | 10.02 | 7.33 | 7.35 | 7.66 |
| **Median** | **10.33** | **8.56** | **9.34** | **7.33** | **7.35** | **7.98** |

Each round's Cython run against its plain run: the rig −0.99, +0.05, −3.48, −0.45, −1.49 ms
(median **−1.0 ms**), goo +1.47, −0.39, −0.16, −0.42, +0.03 (median **−0.2 ms**). The load
swung by more than the difference being measured, so these say only that Cython isn't slower
and saves something on the rig; the quiet figures of 2026-12-19 (0.34 ms on the rig, 0.40 ms on
goo, mypyc, which saved the same as Cython in the first addendum) remain the better estimate of
the size. A quiet re-measure, with the runners idle, would settle it.

**The stable ABI: not used.** The `abi3` build compiles and passes the compiled-form tests, but
ran slower than the ordinary build in most rounds (median 9.34 against 8.56 ms on the rig, 7.98
against 7.35 on goo): Cython's limited-API mode gives up direct access to CPython's internals.
What it would buy, one binary across Python versions, buys little here: the app is held at 3.12
by python-rtmidi, and each build compiles afresh for the Python it runs on anyway.

**CI.** `tests.yml` runs the suite (not the timing tests) against the compiled modules: a new
job on GitHub's Linux runner (`compiled-linux`, gcc, every run, beside `gl-linux`), and on
Windows as steps at the end of the self-hosted job, not a job of its own, so the one-deep queue
gets no second checkout, install and FFGL build, and only when a change touches the compiled
modules, their build or the test hook, and on every push to main. Tests pick the build up through
`LUMENSYNTH_COMPILED` (an import hook in `tests/conftest.py`), so nothing compiled lands in the
tree. Cython is a build tool only: its licence says the C it writes carries no licence terms of
its own, and nothing of Cython ships in the app, so THIRD_PARTY_NOTICES.md needs no section for it.

## Addendum, 2026-12-21: a GPU FFT for Diffraction (#764)

**The question.** How fast is a 2D FFT in this host's pipeline (moderngl, on the frame thread) on
the Zephyrus, and what internal size N, texture format and number of white-light lookups K should
the Diffraction module use? Measured with a throwaway prototype; the module's ticket builds the
real one.

**The short answer.** **N = 512 in RGBA16F, K = 16.** At full clock that costs about 0.4 ms of
GPU at 1080p and 0.7 ms at 4K. In the host's frames, stacked after Pattern, Geometry and Color, it
adds 0.55 ms at 1080p and 1.0 ms at 4K. Paced at 60 fps it never made a frame late. 16-bit is
precise enough for Range compression over up to 6 decades: every Airy ring and sinc fringe stays.
Offer N = 1024 and K = 32 as a high setting (1.5 ms at 1080p, 2.6 ms at 4K alone). Over 8 decades
a 16-bit FFT shows a noise floor; there, a 32-bit FFT with a 16-bit |F|² matches 32-bit for
0.3–0.5 ms more at N = 512.

**What was measured.** [`tools/fft_profile.py`](../../tools/fft_profile.py), new with this
addendum, on the host's own GL context:

- **The FFT:** radix-2 Stockham in fragment passes, rows then columns, 2 log₂N passes ping-ponging
  two N × N RGBA textures. Each texel carries two complex fields, RG and BA, and each pass halves.
- **|F|²:** divided by its DC term (the peak) and scaled by 2¹⁵, into a linearly filtered, repeating
  texture. Without the division, a 16-bit |F|² underflows: a small aperture's peak is about 1.5e-4,
  and most Airy rings fell below fp16's range.
- **The white-light lookups:** K wavelength-scaled reads of |F|² per output pixel, each coloured
  by `spectral.py`'s colour matching of a 5200 K Planck white, then Range compression, a log over
  a set number of decades of luminance.
- **The modes:**
  - `--alone` times each stage with `GL_TIME_ELAPSED` queries.
  - `--stacked` adds the prototype after the graph in `tools/frame_profile.py`'s frames, on
    `tools/profile_patches/diffraction_stack.json` (Pattern → Geometry → Color → Video Out,
    reading what goes into the Video Out), with its `paced` and `gpu` passes, and once without it
    as the baseline.
  - `--precision` checks the transform against numpy in float64.
- **Formats:** "f2" is RGBA16F throughout, "f4" is RGBA32F throughout, and "f4/f2" is a 32-bit
  FFT with a 16-bit |F|².

**How it was measured.** On the Zephyrus (`ROGER`, RTX 2070 Super Max-Q, driver as installed
2026-12-21, plugged in, Turbo), after the Asus hard reset that cleared the GPU's stuck 930 MHz
state:

- **Quiet:** both CI runners idle with nothing queued, no other session's suites or profiling, and
  `lumensynth-heavy.lock` held for the whole run (17:19–18:15).
- **Clocks:** the clock was checked under load before each segment (1695–1800 MHz for a 6 s burst)
  and sampled every 0.5 s with `nvidia-smi` during it.
- **Full clock:** frames are drawn back to back (`--fps 1000`), so the GPU is never idle. Under
  that sustained load it held a median of **1320–1410 MHz at about 65 W**, the 10th to 90th
  percentiles 1110–1770 MHz: NVIDIA's power cap, not a fault. Each full-clock segment ran four
  times, because the runner's 5 % clock gate flagged that spread. The times repeated within a few
  per cent across the four (the 1024 RGBA32F FFT measured 2.33 ms each time), and the tables give
  the last.
- **Paced at 60 fps,** as the app runs: the driver drops the clock to a median of **675–930 MHz**
  (about 23–34 W), so the same work reads 2–6× longer and still fits.
- **Lengths:** 3 s per cell alone, 3 s per pass stacked at full clock and 4 s paced, each after
  1 s of warm-up.

**Each stage alone, at full clock** (GPU ms per frame, median; p95 within 5 % of it):

| N | Format | FFT | \|F\|² | Lookups 1080p, K 8 / 16 / 32 | Lookups 4K, K 8 / 16 / 32 |
| --- | --- | --- | --- | --- | --- |
| 512 | f2 | 0.15–0.24 | 0.01 | 0.11 / 0.17 / 0.24 | 0.26 / 0.51 / 1.10 |
| 512 | f4/f2 | 0.51 | 0.02 | 0.08 / 0.14 / 0.31 | 0.33 / 0.66 / 1.37 |
| 512 | f4 | 0.51 | 0.03 | 0.14 / 0.27 / 0.55 | 0.63 / 1.22 / 2.47 |
| 1024 | f2 | 1.08 | 0.04 | 0.13 / 0.18 / 0.35 | 0.39 / 0.74 / 1.48 |
| 1024 | f4/f2 | 2.33 | 0.07 | 0.10 / 0.18 / 0.34 | 0.41 / 0.77 / 1.58 |
| 1024 | f4 | 2.33 | 0.11 | 0.18 / 0.37 / 0.73 | 0.68 / 1.34 / 2.69 |

The FFT doesn't depend on K or the output size. RGBA32F costs about 2.2× the FFT's time, and
doubling N about 4.5× (more than the 4.4× of N² log N: the 1024² textures no longer fit the
cache). The lookups grow with K and with output pixels, and a 32-bit |F|² doubles them.

**Stacked, in the host's frames** (GPU ms per frame, `frame_profile`'s `gpu` pass, median; the
baseline is Pattern, Geometry, Color and Video Out alone):

| N | Format | K | 1080p full clock | 4K full clock | 1080p paced | 4K paced |
| --- | --- | --- | --- | --- | --- | --- |
| — | baseline | — | 0.40 | 1.47 | 3.2 | 5.0 |
| 512 | f2 | 8 | 0.88 | 1.92 | 4.9 | 6.0 |
| 512 | f2 | 16 | **0.96** | **2.49** | 5.0 | 6.0 |
| 512 | f2 | 32 | 1.07 | 3.17 | 5.6 | 6.4 |
| 512 | f4/f2 | 16 | 1.07 | 2.83 | 4.4 | 3.4 |
| 512 | f4 | 16 | 1.21 | 3.40 | 4.9 | 4.3 |
| 1024 | f2 | 16 | 1.49 | 3.48 | 1.9 | 6.2 |
| 1024 | f2 | 32 | 1.72 | 4.23 | 2.2 | 6.4 |
| 1024 | f4/f2 | 16 | 2.55 | 4.47 | 6.0 | 6.3 |
| 1024 | f4 | 32 | 3.11 | 6.30 | 6.3 | 6.3 |

`fft_profile.py --stacked` prints every combination; the rows left out fall between these. Paced:
**0 late frames** in every configuration, at both sizes (241 frames each). The frame thread's work
went from 1.0 ms to about 1.25 ms: the prototype's 21–23 draw calls. The paced GPU times follow
the clock the driver picked for each run, not the work, which is why they don't rise in order;
the most any run took was 6.4 ms of 16.7.

**Precision.** |F|² over its peak against numpy in float64, on a circular aperture (radius N/16:
Airy rings), a slit (N/64 × N/4: sinc fringes) and a random aperture 30 % open. Range compression
to 8-bit codes, then the pixels more than 2 codes off the true picture, and the side lobes along
the axis that still stand 2 or more codes above their troughs:

| N | Aperture | Decades | Pixels > 2 codes off, f2 / f4/f2 / f4 | Side lobes kept, true: f2 / f4/f2 / f4 |
| --- | --- | --- | --- | --- |
| 512 | Airy | 6 | 0.008 % / 0 / 0 | 28: 28 / 28 / 28 |
| 512 | Airy | 8 | 0.14 % / 0 / 0 | 30: 30 / 30 / 30 |
| 512 | sinc | 8 | 3.0 % / 0 / 0 | 3: 3 / 3 / 3 |
| 1024 | Airy | 6 | 0.004 % / 0 / 0 | 48: 47 / 48 / 48 |
| 1024 | Airy | 8 | 0.18 % / 0 / 0 | 61: 61 / 61 / 61 |
| 1024 | sinc | 6 | 0.012 % / 0 / 0 | 7: 7 / 7 / 7 |
| 1024 | sinc | 8 | 15.4 % / 0 / 0 | 7: 7 / 7 / 7 |
| 1024 | random | 8 | 0.001 % / 0 / 0 | 173: 173 / 173 / 173 |

At 4 decades every format matches exactly. A 16-bit FFT's error is about 8e-3 of the peak at worst
(fp16's rounding through 18–20 passes). That sets a floor near 1e-8 of the peak intensity: below
6 decades it doesn't show; at 8 it speckles the far field of a slit, whose sinc² falls there. A
32-bit FFT with a 16-bit |F|² is off by at most 5e-4 (fp16's last bit) and shows nothing.

**Recommendation for the Diffraction module.**

- **Internal size 512.** It leaves room for three more modules at 1080p60 and runs at 4K60 alone
  with most of the frame to spare. 1024 sharpens the finest fringes for 0.5–1 ms more; offer it at
  Quality high.
- **K = 16 white-light lookups.** K = 32 costs little at 1080p (+0.1 ms) but +0.6 ms at 4K. Make
  K follow Quality: 8, 16, 32. How many lookups the eye needs before the spectral steps in the
  outer rings stop showing wasn't judged here: the module ticket should look.
- **RGBA16F throughout, |F|² divided by its DC term.** If Range compression offers more than about
  6 decades, run the FFT in RGBA32F there and keep |F|² in RGBA16F (+0.3–0.5 ms at N 512).

**Not measured.** A Diffraction module with its own aperture input at the canvas size, whose
downsampling to N × N will cost a little more than this prototype's single `LOAD` pass. A compute
shader FFT. Battery power. The GPU in its stuck 930 MHz low-power state (runs then were thrown
away).

## Addendum, 2026-12-21: the Lens gather on the Zephyrus (#11)

**The question.** How fast is a physically grounded Lens on the show laptop, and which ray
counts fit each Quality step? Time the pupil-sampling gather (#5) at 16, 32 and 64 rays, at
1080p and 4K, alone and stacked after three cheap modules. Also: do 16-bit float textures filter
at full rate, and does the laptop hold its clocks over a long set?

**The short answer.** At 1080p the Lens fits comfortably: 64 rays cost about 2.5–2.9 ms of GPU.
At full 4K, with a random turn of the ray spiral per pixel, 32 rays cost 6–7 ms even at full
clock and 9–12 ms at the clocks the laptop actually holds under load. That turn is the
biggest single cost after the ray count, about half the Lens's time at 4K. Turning it once per
frame and blending over about 8 frames costs what no turn costs and looks cleanest, so that
should be the Lens module's (#761) default: 32 rays then cost about 4.4 ms at full 4K. Half size
at 4K is cheaper still, with 64 rays at about 2.4 ms. 16-bit float textures filter at nearly 8-bit speed.

**How it was measured.** The Zephyrus (`ROGER`, RTX 2070 Super Max-Q, driver 621.24). `nvidia-smi`
reads an 80 W default power limit and a 105 W maximum, and limits of 90–96 W while running.
ROGER was off CI and both runners quiet for every row. The kit is `tools/lens_gather_profile.py`
with a throwaway ISF Lens, `tools/profile_patches/lens_gather.fs`: a golden-angle spiral of rays
over the pupil, each displaced by the gradient of the Seidel wavefront
(W = aρ² + bρ⁴ + cHρ²u + dH²u², plus e·H³ distortion), with per-ray wavelength through a cheap
tabled colour weight. Every case ran `tools/frame_profile.py` for 20 s with frames drawn back to
back, so the GPU held its boost clock. The Lens's own time is the frame's median GPU time less a
baseline with a one-read shader in the Lens's place. "Stacked" puts Pattern, Color and Blur ahead
of it. "Alone" is Pattern alone. ISF modules can't use Half size, so the 1080p rows stand in for
the Lens at Half size on a 4K canvas.

Earlier the same afternoon the GPU was stuck at its 930 MHz base clock with no throttle reason
from NVIDIA. An Asus hard reset (charger out, power button held 40 s) cleared it; the
battery reads 40 % of its design capacity, which may be why the firmware held it there. Under this load the GPU then ran at 1000–1550 MHz, held by its
power cap and, late in the run, a thermal slowdown. That is what a show gets, so the **measured
column is the one to plan with**. The full-clock column (ms × clock ÷ 1875 MHz) is a lower bound.

### Results

Frame GPU ms. "Lens" is the Lens's own time (less the baseline), at the measured clock and at full
clock. The budget is 16.7 ms a frame at 60 fps.

| Case | Size | Rays | Frame, median / p99 | GPU MHz | Lens, measured | Lens, at 1875 MHz |
| --- | --- | --- | --- | --- | --- | --- |
| alone | 1080p | 16 | 1.36 / 1.44 | 1346 | 1.0 | 0.71 |
| alone | 1080p | 32 | 1.85 / 2.12 | 1423 | 1.5 | 1.14 |
| alone | 1080p | 64 | 3.84 / 4.01 | 1344 | 3.5 | 2.49 |
| alone | 4K | 16 | 6.80 / 6.99 | 1313 | 4.9 | 3.42 |
| alone | 4K | 32 | 11.35 / 14.48 | 1236 | 9.3 | 6.14 |
| alone | 4K | 64 | 21.82 / 23.04 | 1229 | 19.8 | 12.96 |
| stacked | 1080p | 16 | 1.74 / 2.15 | 1305 | 1.0 | 0.70 |
| stacked | 1080p | 32 | 2.81 / 3.08 | 1339 | 2.1 | 1.49 |
| stacked | 1080p | 64 | 5.08 / 5.74 | 1244 | 4.3 | 2.86 |
| stacked | 4K | 16 | 8.93 / 9.28 | 1147 | 5.0 | 3.04 |
| stacked | 4K | 32 | 15.65 / 18.22 | 1126 | 11.6 | 6.97 |
| stacked | 4K | 64 | 26.57 / 31.04 | 1126 | 22.5 | 13.53 |
| stacked, 4× the smear | 1080p | 32 | 4.16 / 5.50 | 1261 | 3.4 | 2.29 |
| stacked, 4× the smear | 4K | 32 | 21.02 / 27.04 | 1017 | 16.5 | 8.98 |
| stacked, no per-pixel turn | 1080p | 16 | 1.41 / 1.63 | 1352 | 0.7 | 0.50 |
| stacked, no per-pixel turn | 1080p | 32 | 1.82 / 2.07 | 1342 | 1.1 | 0.80 |
| stacked, no per-pixel turn | 1080p | 64 | 3.22 / 3.36 | 1352 | 2.5 | 1.81 |
| stacked, no per-pixel turn | 4K | 16 | 5.58 / 7.07 | 1259 | 2.0 | 1.32 |
| stacked, no per-pixel turn | 4K | 32 | 7.99 / 10.24 | 1244 | 4.3 | 2.87 |
| stacked, no per-pixel turn | 4K | 64 | 13.45 / 14.99 | 1202 | 9.7 | 6.19 |
| stacked, spectral colour | 1080p | 32 | 3.10 / 3.46 | 1249 | 2.3 | 1.56 |
| stacked, spectral colour | 4K | 32 | 16.18 / 16.51 | 1101 | 12.0 | 7.07 |
| stacked, every smear 0 | 1080p | - | 1.45 / 1.54 | 657 | 0 | 0 |
| stacked, every smear 0 | 4K | - | 2.86 / 3.19 | 1555 | 0 | 0 |

The baselines (one read in the Lens's place), frame ms at full clock: alone 0.27 (1080p) and 1.34
(4K), stacked 0.51 and 2.43.

- **Rays scale linearly**, about 0.2 ms per ray at 4K at full clock.
- **The per-pixel turn of the spiral costs about half the Lens's time at 4K**: 32 rays take 6.97
  ms with it and 2.87 ms without. Neighbouring pixels then read scattered texels, so the texture
  cache stops helping. Without it, the spiral's rays line up as visible streaks.
- **A wide smear costs more**: four times the default smear takes 9 ms against 7 ms at 4K,
  because the reads spread further.
- **Per-pixel spectral colour** (the Wyman–Sloan–Shirley CIE fit) adds little over the tabled
  weights: 7.07 against 6.97 ms at full clock, 12.0 against 11.6 ms measured.
- **With every smear at 0 the Lens costs nothing**: the shader's fast path reads three texels.

**Holding clocks over a set.** Ten minutes of the stacked 4K 32-ray case, a row a minute: the
frame stayed between 15.1 and 16.0 ms (p99 17.5 ms). The clock eased from 1141 to 1057 MHz at
86 °C, with power falling from 65 to 62 W. Throttle reasons seen: power cap (`0x4`), thermal
slowdown (`0x20`), and idle (`0x1`) between cases. No drift beyond that.

**Texture rate.** 32 bilinear reads a pixel at 4K, GPU ms:

| Format | Spread 1 % | Spread 4 % |
| --- | --- | --- |
| RGBA8 | 1.44 | 1.72 |
| RGBA16F | 1.97 | 3.53 |
| RGBA32F | 6.24 | 6.50 |

16-bit float filters at about three quarters of 8-bit speed at a small spread and half at a wide
one. 32-bit float is four times slower: the Lens should never read a 32-bit texture.

### Where the spiral's turn changes

The per-pixel turn costs half the Lens at 4K, so the kit's Lens can also change the turn per 8×8
or 16×16 tile, per tile with blue-ish noise across tiles (interleaved gradient noise), or once
for the whole frame, moved on by the golden ratio every frame (`turn_tile`, `turn_noise`,
`turn_frame`; `--only turn`). The same run, ROGER off CI and CI quiet throughout. The Lens's own
ms at the measured clock (GPU 950–1550 MHz), stacked:

| Turn | 1080p, 32 rays | 1080p, 64 rays | 4K, 32 rays | 4K, 64 rays |
| --- | --- | --- | --- | --- |
| per pixel | 1.8 | 4.3 | 11.9 | 22.2 |
| per 8×8 tile | 1.2 | 2.3 | 4.8 | 10.0 |
| per 16×16 tile | 1.2 | 2.5 | 4.1 | 10.6 |
| per 8×8 tile, blue noise | 1.2 | 2.5 | 4.6 | 11.6 |
| per frame | 1.2 | 2.4 | 4.4 | 9.5 |

Every coherent turn costs the same, within the run's noise, and less than half the per-pixel one
at 4K: about what the Lens with no turn at all costs.

**How each looks.** `python tools/lens_gather_profile.py --pictures <folder>` renders the
Lens's top-left corner at 1080p, 32 rays, zoomed 2×: a still (the source not moving) and a GIF
(moving), every option side by side. A temporal blend is simulated as an exponential average of
8 frames.

- **Per pixel**: fine colour grain. Acceptable, but visibly noisy at 32 rays.
- **Per tile**, 8×8 or 16×16: a clear grid of coloured blocks. Blue-noise angles make the grid
  finer and more even, but don't hide it. Not acceptable alone.
- **Per frame, unblended**: clean streaks like the no-turn rings, but their colours jump every
  frame, about six times the frame-to-frame change of any other option. Not acceptable alone.
- **Per frame, blended over about 8 frames**: the cleanest picture of all, with the least change
  from frame to frame. Its cost is some smearing behind fast motion.
- **Per tile (blue noise) and per frame, blended**: almost as clean.

The blend's own cost wasn't timed: one more read and write a pixel of a 16-bit buffer, well
under the gather's.

### Recommendation for the Lens module (#761)

- **Quality steps**, with the default per-frame turn (measured ms, stacked; the 16-ray figures are
  from the no-turn rows, which cost the same):

  | Quality | Rays | 1080p, or Half size at 4K | Full 4K | Full 4K, per-pixel turn |
  | --- | --- | --- | --- | --- |
  | Draft | 16 | 0.7 ms | 2 ms | 5 ms |
  | Show | 32 | 1.2 ms | 4.4 ms | 12 ms |
  | Best | 64 | 2.4 ms | 9.5 ms | 22 ms |

  With the per-frame turn, Show at full 4K fits in about a quarter of the frame. Half size at 4K
  is still the cheaper way to more rays, and Best at full 4K is for renders rather than a show.
- **Offer where the spiral's turn changes as an option, defaulting to per frame with a temporal
  blend** of about 8 frames: under half the per-pixel cost at 4K, and the cleanest picture. Keep
  per pixel for fast-moving content, where the blend smears; the module could also shorten the
  blend when its input changes a lot.
- **Keep the tabled colour weights** as the default, and the spectral fit for Best.
- **Read the source as RGBA16F**, which the host already converts ISF inputs to.
- **Keep the fast path**: a Lens with every aberration at 0 must cost nothing.

## Addendum, 2026-12-27: a live edit on the instrument (#892, #893)

**The question.** What a Swap and the ordinary edits cost on a patch the size of the show's, and how
much of that was copying the patch.

**The short answer.** #893 takes about a third off at Quality Medium: a Swap on the show patch went
from 217 to 145 ms over two frames, adding a module from 192 to 136 ms. **An edit still drops about
six frames.** What is left is mostly the second graph (docs/research/live-edit-cost.md). At High there
is no clear gain on an 8 GB card: running out of graphics memory costs about 2 s an edit, before and
after.

**What changed.** An edit shares the parts of the patch it leaves alone with the patch before, where it
did the work of three to six copies of the whole patch; `Host.patch()` and `Host._instances` are made once where they
were made two or three times; only the Groups an edit touched are checked; undo keeps patches, not
copies; and a Swap's edits are made without `copy.deepcopy`. What an edit gives is the same: 4,012 results
of the old code and the new, over 31 patches, didn't differ.

**How it was measured.** The Zephyrus (i7-10875H, RTX 2070 Super Max-Q), nothing else running (CPU under
10 %, `ROGER` idle, the app closed), 1920x1080: `tools/swap_bench.py --patch <patch> --group <group>
--switches 8` on the old code (8795b5fc) and the new by turns, two rounds. The show patch is a copy of it
(104 instances, 48 running, 2.12 GB of pictures); the instrument is `patches/performance_instrument.json`
(103, 55 running, 2.01 GB). "In all" is the call and the frames after it, less what those frames take
anyway. Medians, ms, one per round:

| Medium | Show patch, old | new | Instrument, old | new |
| --- | --- | --- | --- | --- |
| Swap (`side_a`; `fx_loop`) | 213, 220 | 146, 145 | 192, 190 | 130, 133 |
| Add a module | 191, 193 | 134, 137 | 175, 173 | 128, 128 |
| Wire it | 207, 210 | 133, 138 | 177, 174 | 125, 125 |
| Move its box | 27, 28 | 8, 8 | 19, 19 | 7, 7 |
| Remove it | 191, 193 | 134, 136 | 184, 183 | 124, 125 |
| A frame with no edit | 5.5, 5.6 | 5.4, 5.6 | 4.3, 4.2 | 4.1, 4.2 |

A Swap on the show patch: the call 35 → 17 ms, the frame that builds the graph 114 → 88, the frame it
lands on 74 → 49.

One run each of the show patch in the two harder cases:

| | Swap, old | new | Add, old | new |
| --- | --- | --- | --- | --- |
| Medium, a controller connected | 243 | 179 | 231 | 174 |
| the frame its layout is made again in | 594 | 555 | 552 | 619 |
| High (3.91 GB of pictures, 0.6 GB free) | 2024 | 2144 | 1840 | 1780 |

**With a controller connected the layout was worse than the edit**: about 0.6 s later in one frame, since it was
made under the Host's lock (`served_touchosc_layout`, 217 ms alone). #893 doesn't touch it; #894 took it off
the lock (the addendum of 2026-12-31). High's numbers are loose (its frames with no edit went between 6 and 50 ms
while the card was that full).

**Not measured**: 4K, any other graphics card, and an edit with real cameras, NDI, projectors and sound.

### Other costs found on the way

A scan of what else runs beside the drawing, on the show patch at Medium, 1920x1080. **Only the first is
built.** It is also the only one known to save dropped frames. The rest dropped none there, and would matter, if at
all, when the frame is nearly full.

| What | Cost now | Tried | Effect |
| --- | --- | --- | --- |
| `gl_pool.LIMIT`: 1 GB of spare pictures, where the patch needs 2.12 GB | over half were freed and made again at every edit | built: a limit that follows the card's free memory (`edit_room.spares`) | on the show patch a Swap 153, 148 → 117, 120 ms and adding a module 137, 140 → 111, 107; on the instrument 130 → 104 and 133 → 105. 1.2 to 1.3 GB less of the card is free between edits. High is as it was |
| The page's poll, up to ten times a second (`App._state`) | 6 ms with nothing changed, 13 ms beside the frames; 4 % of frames start over 2 ms late, the slowest 1 % go from 8 to 12 ms | short labels and Matrix grids kept until the patch or a route changes | the poll 13.5 → 5.6 ms, but the slowest frames stay as slow; 1.5 to 3.4 % start late |
| `last_patch.json`, once a second while anything is changed (`patch.write`) | 20 ms: `json` with an indent is Python's slow writer | no indent | 4 ms. No clear effect on the frames here: 0.5 % started late, and none after |
| A MilkDrop's code, compiled again at every edit (`_setup`) | 4.2 ms a preset, two in the show patch | not tried | at most 8 ms an edit |
| Every value listed for feedback, once a second | 7 ms | (lets frames through already, #683) | under 1 % of frames start late |

Lowercasing names, which the scan began with, is not one of them: a Swap called `lower()` 9,900 times
for about 4 ms with the profiler on, a frame six times. Numbering a Swap's boxes was the part of it that
paid, and is in #893. Drawing the warm-up into one pixel saves 1 to 2 ms: not worth it.

## Addendum, 2026-12-27: pictures only for the modules that run (#893)

**The question.** Whether an edit at Quality High fits an 8 GB card once idle modules hold no pictures (ADR 0018),
and what that costs a cut to a hidden chain.

**The short answer.** It fits: an edit on the show patch at High goes from 1.6 to 2 s down to about 125 ms, and the
frames between edits are steady again. **An edit still drops frames at both qualities**, and at Medium
it is hardly faster. A cut is up to about 1 ms longer while the pool has spares. With none, a whole
hidden side at High takes one frame of 28 ms.

**How it was measured.** As in the addendum above, on a copy of the show patch at 1920x1080: main (8ab0d7c4) and
the new code by turns, two rounds of 6 edits each. "In all" is a median, ms, one per round:

| | Medium, before | after | High, before | after |
| --- | --- | --- | --- | --- |
| Swap `side_a` | 114, 117 | 110, 112 | 1679, 1890 | 127, 127 |
| Add a module | 108, 107 | 106, 102 | 1940, 1951 | 121, 120 |
| Wire it | 107, 108 | 104, 102 | 2050, 1672 | 120, 121 |
| Remove it | 108, 108 | 106, 104 | 1623, 1686 | 122, 125 |
| A frame between edits, 95th percentile | 5.9, 5.9 | 6.2, 6.1 | 85, 115 | 6.6, 6.8 |
| Pictures at most, spares included | 4.46 GB | 2.91 GB | 8.19 GB | 5.23 GB |
| Free on the card between edits | 1.21 GB | 2.9 GB | 0.57 GB | 1.00 GB |

**Cuts.** The longest frame of a cut to what was hidden, ms, the median of 4 cuts at Medium and 2 at High. "No
spares" empties the pool first, which is the worst case; an edit or a cut back fills it again:

| | Medium, before | after | after, no spares | High, before | after | after, no spares |
| --- | --- | --- | --- | --- | --- | --- |
| Program to a hidden source | 5.0 | 5.1 | 6.1 | 6.4 | 6.0 | 9.4 |
| Side A's effects, dry to wet | 4.8 | 5.2 | 7.4 | 5.8 | 5.6 | 17.1 |
| Crossfader to a hidden Side B | 5.5 | 6.1 | 10.1 | 6.6 | 7.2 | 28.1 |
| Another effect on the FX return | 5.4 | 5.5 | 5.9 | 7.2 | 7.3 | 7.5 |

The first pick of the Delay after a patch load takes a frame of 38 to 40 ms, before and after: its frames are made then.

**Not measured**: real cameras, NDI, projectors and sound, 4K, any other graphics card, and a card another program
has filled.

## Addendum, 2026-12-31: the controller layout made off the lock (#894)

**The question.** With a controller connected, an edit that changes the patch makes the controller layout again.
Does the frame thread still wait for it?

**The short answer.** Not for the lock. On the instrument the worst frame while the layout is made went from
282 to 406 ms down to 25 to 61 ms. **That is still over a 16.7 ms frame**, and about twice as many frames as before
run a few ms over, because the work now runs beside them.

**What changed.**

1. What the generator reads is copied under the lock (`touchosc_export.snapshot`, about 3 ms on the instrument),
   and the layout is made of the copies. It is byte for byte the same.
2. The layout's 6 MB of XML is read 64 K characters at a time (`touchosc_wire.tree`). In one call it held the
   interpreter for about 0.1 s, so no other thread ran. Garbage collection waits while it is read: the objects
   made set off full collections, each of which stops every thread.

**How it was measured.** A Ryzen 7 5800X3D with an RTX 2080 Ti (not the Zephyrus of the addendum of 2026-12-27),
both CI runners idle, `patches/performance_instrument.json` at 1920x1080, Medium: `tools/swap_bench.py
--controller --group fx_loop --switches 3`, run through a script that also logged the wait for the lock and
counted the frames over 16.7 ms. The three versions by turns, two rounds. Medians of 3 edits, one per round, so
the exact figures are loose:

| Worst frame until the controller has the layout, ms | Before | Off the lock (1) | And read in pieces (1, 2) |
| --- | --- | --- | --- |
| Swap `fx_loop` | 387, 376 | 109, 70 | 34, 35 |
| Add a module | 403, 406 | 116, 118 | 26, 41 |
| Wire it | 403, 282 | 82, 118 | 36, 61 |
| Remove it | 285, 401 | 111, 124 | 25, 31 |

| The range of those edits' medians | Before | 1 | 1, 2 |
| --- | --- | --- | --- |
| Longest wait for the lock, ms | 263 to 373 | 0 to 6 | 5 to 11 |
| Frames over 16.7 ms | 3 to 12 | 1 to 22 | 7 to 25 |
| Time over 16.7 ms in all those frames, ms | 377 to 522 | 65 to 320 | 61 to 101 |
| The controller has the layout after, s | 1.1 to 1.7 | 1.1 to 2.0 | 1.2 to 1.9 |

**What is left.**

- **Full garbage collections**, 42 to 70 ms each, were in several of the slowest frames: the next thing to look at.
  Two long waits for the lock (75 and 80 ms) each had one inside, made by another thread. Two single waits of 45 and
  48 ms in the rounds above may have too, but collections weren't recorded there. Nothing was tried against them
  beyond the reading.
- **About 20 frames a few ms over**: the layout's thread and the frame's take turns at the interpreter, up to 5 ms
  each. In a prototype the layout's thread waited whenever a frame had the lock (`with host.lock: pass`, as it made
  each control and read each piece). That left 1 to 4 frames over, 15 to 24 ms in all. One run of 3 edits; not built.
- **A patch with an edited Layout document** still has that document's controls made under the lock
  (`layout_builder.Locked`). On a copy of the instrument with 115 labels and 60 kinds changed and 6 Groups added,
  one round: worst frame 255 to 415 ms before, 37 to 70 after, with waits for the lock of 16 to 22. Making those
  controls of the copies too took the waits to 6 to 10 ms but left the worst frame at 62 to 80, so it isn't built.

**Not measured**: the Zephyrus, the show patch, Quality High, the web controller's page, and real senders.

## Candidate tickets

Not filed. Each is a title and two lines.

1. **Collect Viewer readbacks before the frame's draws.**
   Move `GpuReadback.ready`'s collect from after `run_frame` to the start of the next frame;
   measured 5.7 → 3.8 ms at 1080p and 11 → 3.7 ms at 4K with four Viewers. Check with
   `tools/frame_profile.py --viewers 640x360`, which has the experiment as `--viewers-early`.
2. **Collect thumbnail, Tracker and Key readbacks the same way.**
   `Previews.collect` and `readback.Readback.take` map a buffer mid-frame, the pattern that
   costs Viewers 2–8 ms. Measure each first; move the ones that wait.
3. **Skip a readback that is not ready (fence sync).**
   `glFenceSync` and a zero-timeout `glClientWaitSync` through `ctypes`, since moderngl has no
   fence; a Viewer shows its last picture for one more frame instead of stalling the frame.
   Needed when the GPU is nearly full, where ticket 1 alone only moves the wait.
4. **Reuse pixel buffers for Viewer readbacks.**
   `Previews.request` makes a `ctx.buffer` per readback: 1.8–2.6 ms against 0.65–0.9 ms for
   four Viewers. Keep a small pool per size.
5. **Swap projector windows outside the host's lock and the frame meter.**
   Two windows put 13 ms of vsync wait into the measured frame, so the status goes amber and
   Automatic rate would drop. Swap after the lock is released, vsync on one window only.
6. **Projector windows on displays of different rates.**
   Needs two real displays: measure whether swaps add up when the displays are out of phase,
   and if so give each window its own thread and shared context, as Full Screen windows have.
7. **NDI Out: read the frame into a kept buffer.**
   `buf.read()` builds a new 33 MB `bytes` at 4K: 9.4 ms against 3.1 ms for `read_into` a kept
   `bytearray`. No change to what is sent.
8. **NDI Out: convert to UYVY and flip on the GPU.**
   NDI's documentation prefers UYVY and GPU conversion; it halves the bytes read back and
   removes the flip on the NDI thread. Compare the picture with the RGBA path in a test.
9. **Cheaper `/api/state` polling.**
   11 ms of Python eight times a second delays frame starts by up to 5 ms through the GIL.
   Version the state, answer "unchanged" cheaply, rebuild the patch and graph parts only on
   change.
10. **Keep compiled shader programs across node-graph edits.**
    Adding one module recompiles all 18–20 programs: a 100–320 ms stall on stage. Cache
    programs by source for the life of the context.
11. **Find the quarter-second first frame after a patch loads.** Done (#701): old receivers
    close off the frame thread, Spout senders are renamed spares; the `load_patch` call itself
    remains (see "The first frame after a load, found").
12. **Hold instances whose inputs have not changed, and draw identical sources once.**
    All 14 passes of the starter rig as opened redraw an identical picture. Keep the texture
    when uniforms, inputs and size are unchanged and the module has no history or clock
    (built: finding 7; still open: receivers with no new frame, Routers' unshown inputs).
    The same test across instances: two source modules (Camera In, NDI In, Texture In) on the
    same receiver with the same parameter values draw the same picture, so the second can use
    the first's texture and skip its pass. The receiver is shared already; this saves only the
    pass that fits it to the canvas, which was not timed here (no device patches were run).
13. **Half-size option for costly modules.**
    Feedback and Edges were 8.3 of 11.7 GPU ms at 4K. Draw a chosen instance at half width and
    height and let the next module's sampler scale it up. **Built**: Half size (section 8).
14. **Replace the pacing spin; opt out of Windows' timer throttling.**
    `run_live` spins 1.5 ms a frame (9 % of a core). Try a shorter spin, since `time.sleep`
    is a high-resolution timer now, and measure lateness; opt out of timer-resolution and EcoQoS
    throttling so a covered window keeps its timing. *Tried (#703): neither cut late frames;
    not kept (addendum, 2026-12-21).*
15. **Ask for the discrete GPU on hybrid laptops.**
    No `NvOptimusEnablement` export exists in the build. Write Windows' per-app graphics
    preference at install (or rebuild the bootloader with the export), then check on the
    Zephyrus which renderer the app gets.
16. **Trim the frame loop's Python.**
    `copy.deepcopy` every frame in mapping patches (0.14 ms) and `MappingService.uniforms`
    (0.12 ms each) are the visible ones; `graph.py` and `params.py` next. Worth 0.2–0.4 ms in
    total; do it after the tickets above.
    Mapping patches done in #707 (the addendum above): `graph.py` and `params.py` are left.
17. **Run the frame thread at a raised priority.**
    The app sets no thread priority and does not register with MMCSS; a "Pro Audio" or "Games"
    task for the frame thread may cut late frames under load. Measure with a CPU burner first.
    *Done (#703): an MMCSS "Games" task took late frames under load to almost none (addendum,
    2026-12-21).*

## What could not be measured

- **Anything on the Zephyrus.** Every number above is from a desktop RTX 2080 Ti. The
  laptop's 2070 Super Max-Q is slower and shares its heat budget with the CPU, so GPU time,
  and every wait on the GPU (findings 1 and 3), should be larger there. Run, with the CI
  runner out of the picture and the app's own copy closed:

  ```powershell
  python tools/frame_profile.py --viewers 640x360 --fps 30 --seconds 20 --json show-1080p30.json
  python tools/frame_profile.py --patch tools/profile_patches/chain4.json --seconds 20 --json chain4-1080p60.json
  python tools/frame_profile.py --patch tools/profile_patches/one.json --size 3840x2160 --seconds 20 --json one-4k60.json
  python tools/frame_profile.py --patch tools/profile_patches/heavy.json --seconds 20 --json heavy-1080p60.json
  python tools/frame_profile.py --patch tools/profile_patches/heavy.json --size 3840x2160 --seconds 20 --json heavy-4k60.json
  python tools/frame_profile.py --patch patches/mapping_two_projector_blend.json --seconds 20 --json mapping2.json
  python tools/frame_profile.py --patch patches/mapping_two_projector_blend.json --projector-windows --passes paced,stages --json projectors.json
  python tools/frame_profile.py --viewers 640x360 --passes paced,stages,gl --json viewers.json
  python tools/frame_profile.py --viewers 640x360 --viewers-early --passes paced,stages,gl --json viewers-early.json
  python tools/frame_profile.py --ndi --size 3840x2160 --passes paced,stages,gl --json ndi-4k.json
  python tools/frame_profile.py --scan --json scan.json
  python tools/frame_profile.py --app --seconds 20 --json app.json
  python tools/frame_profile.py --viewers 640x360 --fps 30 --seconds 1200 --passes paced --json thermals.json
  ```

  Each results file names the GL renderer (`machine.renderer`), and the tool prints it on its
  last line: check it says NVIDIA before trusting a run. `chain4.json` (Pattern, Geometry,
  Feedback, Color) and `one.json` (a Pattern) are issue #503's two targets.

- **Hybrid graphics**: which GPU the build gets, the cost of the copy to the integrated GPU's
  panel, Spout between two GPUs, and which outputs are wired to the NVIDIA GPU.
- **Several displays**: swaps on projectors of different phase or rate; real projector
  windows over real screens (here they were ordinary windows on one display); Full Screen
  windows' threads.
- **GPU time on a quiet GPU.** The performer's copy was running; GPU numbers are loose.
- **Tracker, Key and thumbnail readbacks**: timed and fenced on 2026-12-21 (the addendum above),
  but only on a GPU full of other work; their gain on a quiet GPU is not measured.
- **Patches that need devices**: Camera In, NDI In, Audio In, media playback.
- **Python 3.13 and later, and free-threaded builds**: the dependencies do not install.
- **macOS.**
- **NVIDIA's threaded optimization and its present-method setting**: described from
  documents, not tried. (A shorter pacing spin and thread priorities were tried since: the
  addendum of 2026-12-21.)

## Sources

Fetched 2026-12-15.

1. `ARB_pixel_buffer_object`, Khronos registry: <https://registry.khronos.org/OpenGL/extensions/ARB/ARB_pixel_buffer_object.txt>
2. `ARB_sync`, Khronos registry: <https://registry.khronos.org/OpenGL/extensions/ARB/ARB_sync.txt>
3. GLFW, context reference (`glfwSwapInterval`): <https://www.glfw.org/docs/latest/group__context.html>
4. NDI SDK, "Performance and implementation": <https://docs.ndi.video/all/developing-with-ndi/sdk/performance-and-implementation>
5. Python, `sys.setswitchinterval`: <https://docs.python.org/3/library/sys.html#sys.setswitchinterval>
6. `ARB_get_program_binary`, Khronos registry: <https://registry.khronos.org/OpenGL/extensions/ARB/ARB_get_program_binary.txt>
7. Binks, "Dynamic Resolution Rendering", Intel, 2011: <https://www.intel.com/content/dam/develop/external/us/en/documents/dynamicresolutionrendering-183334.pdf>
8. Microsoft, `SetProcessInformation`: <https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-setprocessinformation>; `timeBeginPeriod`: <https://learn.microsoft.com/en-us/windows/win32/api/timeapi/nf-timeapi-timebeginperiod>
9. NVIDIA, "Optimus Rendering Policies" (TB-05942-003): <https://developer.download.nvidia.com/devzone/devcenter/gamegraphics/files/OptimusRenderingPolicies.pdf>
10. NVIDIA, Optimus developer guide: <https://docs.nvidia.com/cuda/archive/8.0/optimus-developer-guide/index.html>
11. Spout's author on the CPU fallback: <https://spout.discourse.group/t/does-spout-work-with-intel-gpus/337>; source: <https://github.com/leadedge/Spout2>
12. Everitt and McDonald, "Beyond Porting", Steam Dev Days 2014, slide "Relative costs of state changes": <https://media.steampowered.com/apps/steamdevdays/slides/beyondporting.pdf>
13. NVIDIA driver README, OpenGL environment variables (threaded optimizations): <https://download.nvidia.com/XFree86/Linux-x86_64/550.54.14/README/openglenvvariables.html>
14. Python, "What's new in Python 3.14" (free-threaded build, PEP 779): <https://docs.python.org/3/whatsnew/3.14.html>
15. Python, "C API extension support for free threading": <https://docs.python.org/3/howto/free-threading-extensions.html>
16. Python, "What's new in Python 3.15": <https://docs.python.org/3/whatsnew/3.15.html>
17. PEP 734, "Multiple interpreters in the stdlib": <https://peps.python.org/pep-0734/>

Not confirmed against a primary source: that one vsynced window with the rest at interval 0 is
the right recipe for several windows (community practice); how NVIDIA's driver behaves on a
program's first draw; the Zephyrus's display wiring.
