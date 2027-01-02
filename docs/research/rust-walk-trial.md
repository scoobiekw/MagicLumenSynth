# A frame's bookkeeping in Rust: the trial

2027-01-01. Step 1 of a hybrid engine was built as a trial on the branch `claude/rust-walk-7fa47c`: the parameters moved
on (glides, rates, modulators) and what to draw decided (rest, cut, hold, routing, on air, order, each pass's wiring and
uniforms) in Rust, with Python still making every OpenGL call. It is off by default, and nothing in the release build
was changed. The questions: is it worth keeping, and worth going on to step 2 (drawing on a thread of Rust's own)?

**Decided by the maintainer, 2027-01-01: step 1 is kept, as the base for step 2.** It stays on its branch and isn't
merged by itself. Step 2 is to be planned and built next if the show laptop's figures agree with these, on a branch of
its own.

It follows [performance-review.md](performance-review.md) and the throwaway Python prototype after it, the "kept walk",
which keeps its answers until something changes them.

## The short answer

**Step 1 is worth keeping, for the room it makes, and as the base for step 2.** Against today's walk it takes 1.4 to 1.9
ms off a middling frame, 8 to 11% of the 16.7 ms a frame has at 60 fps, and 2.3 to 3.3 ms off the slow ones (p95), 14 to
20%. The kept Python walk has most of that at rest (Rust is 0.3 ms ahead) but loses it when everything moves (0.7 to 1.1
ms ahead). The frames Rust draws are the same as today's, bit for bit, on every patch compared.

**It removes no late frames on this PC, where there were none to remove.** What can make a frame late is Python being
held up, which no faster walk changes: that is step 2's.

**Step 2 is worth building, and before the rest of step 1.** In an experiment a Rust thread that draws for itself began
every one of some 19,700 frames on time, whatever held Python up; drawn from Python, about a quarter of the frames came
late while it was stalled. What can still hold its pictures up is the card and its driver, for which there are three
rules (see "The experiment").

**The show laptop says nearly the same** (see "On the show laptop"). The Rust thread was on time in all 4,784 frames
there, and step 1 saves as much at rest as on this PC, 1.5 ms, but less in a crossfade, 1.70 ms against 1.84. Its late
frames at a show didn't come back in this test, whichever walk drew. Unless it says otherwise, a figure here is a
desktop PC's.

## The figures

The show patch: 119 instances, 2,070 parameters, 1920x1080 at 30 fps, its Full Screen as a Video Out over Spout, two
clips, cameras off. The bundled instrument is `patches/performance_instrument.json`. A Ryzen 7 5800X3D and an RTX 2080
Ti. Ms of the frame thread's CPU. The show laptop's figures are further down.

Three walks, all with their Python compiled as the exe has it: **today's** (`graph.py`), the **kept** Python walk (the
prototype, all its steps) and **Rust** (this trial, all its steps). Four rounds each, turn about, with the PC to
themselves; each figure is the middle of its four rounds, with the spread between them (highest less lowest) in
brackets. "Own work" leaves out Spout's sends and the uploads.

| ms, own work, the show patch | today's | kept | Rust | Rust saves (least to most) | of 16.7 ms |
|---|---|---|---|---|---|
| at rest, median | 2.85 (0.23) | 1.54 (0.05) | 1.22 (0.04) | 1.64 (1.61 to 1.81) | 9.8% |
| in a fade, median | 3.23 (0.09) | 1.79 (0.03) | 1.44 (0.05) | 1.80 (1.76 to 1.83) | 10.8% |
| at rest, p95 | 4.20 (0.69) | 2.18 (0.39) | 1.55 (0.20) | 2.65 (2.57 to 3.08) | 15.9% |
| in a fade, p95 | 4.76 (0.89) | 2.50 (0.46) | 1.94 (0.19) | 2.85 (2.79 to 3.55) | 17.1% |

| ms, own work, the bundled instrument | today's | kept | Rust | Rust saves (least to most) | of 16.7 ms |
|---|---|---|---|---|---|
| at rest, median | 2.24 (0.07) | 1.11 (0.02) | 0.86 (0.08) | 1.36 (1.33 to 1.39) | 8.1% |
| in a fade, median | 2.74 (0.16) | 1.39 (0.02) | 1.05 (0.02) | 1.68 (1.66 to 1.82) | 10.1% |
| at rest, p95 | 3.60 (0.36) | 1.62 (0.18) | 1.22 (0.30) | 2.31 (2.22 to 2.48) | 13.8% |
| in a fade, p95 | 4.30 (0.65) | 2.39 (0.04) | 1.51 (0.16) | 2.82 (2.65 to 3.19) | 16.9% |

The whole frame's CPU, sends and uploads included, medians, today's / kept / Rust: the show patch 3.77 / 2.45 / 2.14 at
rest and 4.66 / 3.18 / 2.86 in the fade; the instrument 2.72 / 1.59 / 1.34 and 3.30 / 1.93 / 1.60. (In one round the
kept walk's was about 0.5 ms lower with its own work unchanged, so that came from Spout's sends or the uploads.)

Of Rust's saving, the kept Python walk has most: Rust takes another 0.25 to 0.35 ms off the median (1.5 to 2.1%) and
0.4 to 0.9 ms off p95 (2.4 to 5.3%).

### When everything changes at once

The kept walk saves by remembering answers, so the scenes that change most are the hard ones for it. The show patch, two
rounds each: a sine modulator on 60 parameters, and a module's Bypass switched before every frame.

| ms, own work | today's | kept | Rust | Rust saves (least to most) | of 16.7 ms |
|---|---|---|---|---|---|
| modulators, median | 3.24 (0.01) | 2.06 (0.03) | 1.33 (0.03) | 1.91 (1.89 to 1.93) | 11.4% |
| modulators, p95 | 5.30 (0.27) | 3.46 (0.12) | 1.97 (0.09) | 3.32 (3.14 to 3.51) | 19.9% |
| flips, median | 3.10 (0.35) | 2.48 (0.05) | 1.40 (0.09) | 1.69 (1.47 to 1.91) | 10.1% |
| flips, p95 | 4.98 (0.07) | 3.65 (0.07) | 2.03 (0.40) | 2.95 (2.78 to 3.11) | 17.7% |

Rust costs about the same whatever moves (1.22 at rest, 1.33 to 1.44 here and in the fade); the kept walk goes from 1.54
to 2.48. So Rust's lead over the kept walk, 0.3 ms at rest, is 0.7 to 1.1 ms here (4.4 to 6.5%).

### Late frames

`tools/walk_late.py`: the show patch paced at 60 fps as the app paces it, its crossfader at each end, in the middle and
swept between them. A frame is late if it starts more than half a period (8.3 ms) after it was due. Two rounds each,
4,802 frames a version. (A third is left out for all three: another session's test ran during part of it.)

| | today's | kept | Rust |
|---|---|---|---|
| late frames | 0 | 0 | 0 |
| longest from one frame's start to the next | 16.81 ms | 16.78 ms | 16.72 ms |
| a frame's work in the sweep, median | 4.10 to 4.33 ms | 2.92 to 3.00 ms | 2.37 to 2.38 ms |
| the same, p99 | 6.90 to 6.97 ms | 4.17 to 4.87 ms | 3.41 to 4.65 ms |
| the longest of any frame | 12.9 ms | 11.2 ms | 11.3 ms |

(Work here is wall time, with Spout's sends and the uploads.) **Step 1 removes no late frames here, because there are
none to remove**: on this PC, with no page open, no MIDI and nothing else running, today's walk holds 60 fps too. What
step 1 adds is room, about 1.8 ms in a middling frame of the sweep, 11% of a frame. Its slowest frame is hardly shorter,
so what makes that one slow isn't the walk. How evenly a display shows the frames can't come from this, as no Full
Screen was opened.

### On the show laptop

An RTX 2070 Super Max-Q, 2027-01-01, through `tools/laptop.py` (run 53268848622): the laptop's own patch, 122 instances
at 1920x1080, its cameras off, its Full Screens as Video Outs and one FFGL plugin not found. `tools/walk_late.py` again,
two rounds of each walk, turn about, 2,402 frames a version at 60 fps and 1,202 at 30.

| 60 fps | today's | kept | Rust |
|---|---|---|---|
| late frames | 0 | 0 | 0 |
| longest from one frame's start to the next | 16.87 ms | 16.74 ms | 16.77 ms |
| a frame's work in the sweep, median | 4.62 to 4.84 ms | 3.35 to 3.53 ms | 3.01 to 3.05 ms |
| the same, p99 | 5.60 to 6.18 ms | 4.64 to 5.13 ms | 3.60 to 4.17 ms |
| the longest of any frame | 7.3 ms | 5.5 ms | 4.7 ms |

What Rust saves against today's walk, ms of wall time, the mean of two rounds (and each):

| | laptop, median | this PC, median | laptop, p95 | this PC, p95 |
|---|---|---|---|---|
| crossfader at its low end | 1.52 (1.47, 1.58) | 1.53 (1.61, 1.44) | 1.70 | 2.22 |
| swept | 1.70 (1.61, 1.79) | 1.84 (1.94, 1.73) | 2.00 | 2.31 |
| in the middle | 1.70 (1.62, 1.78) | 1.85 (2.00, 1.71) | 1.95 | 2.33 |
| at its high end | 1.57 (1.46, 1.68) | 1.62 (1.62, 1.61) | 1.89 | 2.49 |

So 9 to 10% of a 60 fps frame, and the same at 30 fps (1.50 to 1.74 ms). The maintainer was told that "agree" would mean
at least this PC's saving: at rest it is, in a crossfade it is 0.14 ms short, less than two rounds differ by. The two
patches aren't the same, so the comparison is a rough one.

The card went from 59 to 87 C in the 11 minutes, and in the last rounds it slowed itself down for the heat. No frame was
late then either. So this test doesn't bring back what was seen at the show: no Full Screen window, page or MIDI was
there.

### Every saving, as a share of a 60 fps frame

Small savings are listed because they add up. Against today's walk, medians of the four rounds:

| what | show patch, at rest / in a fade | instrument, at rest / in a fade | share of 16.7 ms |
|---|---|---|---|
| moving the parameters on | 0.32 / 0.33 ms | 0.32 / 0.32 ms | 1.9 to 2.0% |
| `Graph.run` | 1.31 / 1.47 ms | 1.06 / 1.37 ms | 6.3 to 8.8% |
| all of the frame's own work | 1.64 / 1.80 ms | 1.36 / 1.68 ms | 8.1 to 10.8% |
| the same, p95 | 2.65 / 2.85 ms | 2.31 / 2.82 ms | 13.8 to 17.1% |

Seen and left alone, timed on the Rust walk at rest. All are Python that runs every frame, and most can be had without
any more Rust:

| what | ms | share of 16.7 ms |
|---|---|---|
| `MediaService.idle` of 18 clips that aren't showing | 0.22 | 1.3% |
| three Compositors' uniforms | 0.09 | 0.5% |
| an Output's `after` | 0.08 | 0.5% |
| `PtzService.idle` | 0.06 | 0.4% |
| `CountdownService.idle` | 0.06 | 0.4% |
| copying the feedback loops' last frame (in part the card's own calls) | 0.06 | 0.4% |
| an imported shader's service | 0.05 | 0.3% |
| the two Matrix Routers asking the same question several times | 0.05 | 0.3% |
| NDI's `idle` | 0.04 | 0.2% |
| a clip's `hold_key` | 0.03 | 0.2% |

Together up to 0.74 ms, 4.4%. Two more are not timed: `Host.run_frame` goes through every instance for the last Preview,
the fades and the Viewports, whatever moves.

### What is left, and whose it is

With a timer on each part (a small canvas, at rest), `Graph.run` on the Rust walk was about 1.13 ms: about 0.69 ms in
the modules' services, which are Python (18 clips that aren't showing, 0.22; the three Compositors' uniforms, 0.09), and
about 0.43 ms the walk's own, of which the engine's questions are 0.08 and replaying the plan as OpenGL calls 0.12.

**The floor**, the least any walk could cost while Python makes the OpenGL calls and the services are Python
(`tools/walk_floor.py`, 312 frames each, the PC to itself, the Python not compiled):

| ms, median (p95) | OpenGL calls | services | readbacks, loop copies, end of frame | all | of 16.7 ms |
|---|---|---|---|---|---|
| show patch at rest | 0.06 (0.06) | 0.17 (0.21) | 0.19 (0.28) | 0.40 (0.52) | 2.4% |
| show patch in a fade | 0.07 (0.09) | 0.20 (0.24) | 0.19 (0.25) | 0.46 (0.55) | 2.8% |
| instrument at rest | 0.04 (0.05) | 0.16 (0.21) | 0.18 (0.27) | 0.39 (0.50) | 2.3% |
| instrument in a fade | 0.06 (0.07) | 0.19 (0.28) | 0.18 (0.28) | 0.44 (0.55) | 2.6% |

So the Rust walk still costs 0.8 to 1.0 ms more than it has to on the show patch (4.9 to 5.9% of a frame) and 0.5 to 0.6
ms on the instrument (2.8 to 3.7%): the Python that goes round the passes and asks the services. The OpenGL calls
themselves are a small part, 0.04 to 0.07 ms, so making them from Rust costs next to nothing.

### The estimate it was given

The trial was given two figures to check: about 5 ms of bookkeeping in a frame mid-fade, and 0.3 to 0.5 ms for it in
Rust. Neither held. Today's own work in the show patch's fade is 3.23 ms, not 5 (4.76 at p95). With Rust it is 1.44 ms,
not 0.3 to 0.5: the parameters and decisions alone come to about 0.1 to 0.15 ms, but what surrounds them is still
Python.

### Crossing between Python and Rust

On the show patch's own instances, at a small canvas:

| µs, median, compiled (plain Python) | today's | kept | Rust |
|---|---|---|---|
| move the parameters on, at rest | 308 (424) | 75 (95) | 14 (14) |
| the same with 8 faders moving | 328 (459) | 169 (236) | 68 (75) |

An empty call into the engine and back is 0.05 µs. Inside the engine: moving on, 12; reading every value back, 21; every
question about what to draw, 47. Reading all the parameters from Python again is 308, which is why it only happens for
an instance that was written to.

## Is it right?

On every frame compared, yes.

- **The frame comparison** plays today's walk and the trial side by side by hand (faders, modulators, tempo, routers,
  Takes, live edits, undo, renames) and compares every value, uniform sent, hold, order and picture, bit for bit. All 29
  bundled patches at four seeds, 15,930 frames: no differences. That was before the last change to `rust_walk.py`; since
  then, all 29 at a fifth seed (4,350 frames) and seven with the Python compiled (1,050 frames): no differences. The
  show patch at two seeds (300 frames), with the check on: no differences. Five of the 29 and the show patch were compared
  (again) with `main` of 2027-01-01 merged in, and 284 of the app's tests were run on the trial there: all pass.
- **The parameters alone**: every bundled module's, 300 frames each of random writes, modulators, Ranges, tempos and odd
  time steps, equal to the last bit and of the same type (`tests/test_rust_walk.py`, 65 tests, all
  passing).
- **The app's own tests** of the graph, the parameters and what uses them, with the trial switched on and `graph.py`
  asked the same questions on every frame: 3,538 pass in 108 files. Four fail, all in `test_lumensynth_frame_log.py`:
  they slow a module down by patching `Graph._run`, which the Rust walk doesn't pass through. With the delay put into
  the Rust walk's own method they pass. The check reported one answer, for a Matrix, that turned out to be the check's
  own mistake; it is fixed.
- **Nineteen deliberate faults**, one at a time: a fact that stays what it first was (Bypass, Mix at rest, a cut, a
  Router's choice...), a part of a hold key or a uniform that isn't looked at, a value off by its last digit, a write
  from Python that goes unnoticed. The comparison found fifteen. The other four (whether an Output sends, whom a Viewer
  follows, a module that failed, a history over its budget) it can't see, because no bundled patch does them or it swaps
  the module for another; `tests/test_rust_walk.py` has a test for each, and those found them. The first two are the
  ones the prototype's checks never caught.

**What the comparison found in the trial** while it was being built, all fixed: a Matrix's cuts looked up under the
wrong number (a panic); and a staged edit, whose new manifest the running graph's values take on before it takes over,
which first made the engine give the patch up, and then draw held pictures once more than today's walk does.

## How it works

- **The switch.** `LUMENSYNTH_WALK=5`: the parameters in Rust, `graph.py`'s own walk asking for the values.
  `LUMENSYNTH_WALK=6`: all of it. 1 to 4 are the prototype's. Unset or 0: today's walk. Without the built module the app
  says so once in its log and runs today's walk, and so it does for a patch the engine finds something in that it
  doesn't know.
- **Nothing is kept that could go stale.** The kept walk saves time by remembering answers, and its danger is forgetting
  to ask again. Rust is fast enough to answer every question afresh every frame, so it keeps only what was last drawn:
  each pass's hold key and the uniforms it was last given. That also makes its cost the same whether the patch is still
  or everything in it moves.
- **Who holds the parameters** is the one place where something can be forgotten. What is *set* (targets, Ranges,
  modulators) stays Python's. Its dicts say when they are written, whoever writes (a control message, a Preset, a fade,
  an FFGL plugin), and the engine reads that instance again before its next frame. What *moves* (a glide's place, an
  LFO's phase) is Rust's while a graph runs, and is written back into the Python objects when anything asks for it.
- **Five crossings a frame, and a few more for each pass**: what Followers follow, move on, look (every question at
  once), the plan where it changed, and for each pass whether it holds, what to set and that it drew.

`engine/` is the crate (`params.rs` the parameters, `walk.rs` the decisions, `lib.rs` what Python sees),
`lumensynth/rust_walk.py` the Python side, `tools/build_engine.py` builds it.

## What building it would add

Nothing here has been done: each needs the maintainer's yes.

- **The Windows build.** One line in `build_lumensynth.bat` after `compile_graph.py`: `%PYTHON% tools\build_engine.py
  --into build\compiled\lumensynth || exit /b 1`. PyInstaller's `--collect-submodules lumensynth` then takes it. It adds
  0.6 MB (before packing) and took about 22 s from nothing, dependencies included, in the one build noted. The PC that
  builds needs Rust (rustup's minimal profile with the MSVC toolchain, about 630 MB here, with clippy and rustfmt) and
  the Visual Studio C++ tools, which Cython needs already.
- **The Mac build.** The same line in `build_lumensynth_mac.sh`. Each of its two jobs runs on its own processor (arm64
  and x86_64), so nothing is cross-compiled. Not tried: the trial was built on Windows only. `sin`, `exp` and the like
  come from each system's own C library, for Python and Rust alike, so the walks should agree there too, but the
  comparison has to be run there to say so.
- **CI.** The Windows runners are the maintainer's PCs: Rust has to be installed on ROGER as well (this PC has it). The
  Linux jobs build it with the compiled walk's job. A `rust-toolchain.toml` should pin the version, and `cargo clippy`
  and `cargo fmt --check` join the lint job, about a minute uncached.
- **Third-party notices.** What ends up in the module: `pyo3` and `pyo3-ffi` 0.29.3, `libc` 0.2.192, `once_cell` 1.21.4
  (all MIT or Apache-2.0) and Rust's standard library (the same). Each needs its section in `THIRD_PARTY_NOTICES.md`.
  The first four are there already in the section for `cramjam`, itself a PyO3 module, and can be used under the same
  MIT text. The other ten crates in `Cargo.lock` only run while building.
- **Two languages.** 2,540 lines of Rust and 870 of Python, repeating parts of the 3,600 in `graph.py`, `params.py`,
  `modulators.py`, `routers.py` and `on_air.py`. A change to what rests, cuts, holds or goes on air would have to be
  made in Python and Rust both for as long as `graph.py` keeps its own walk, and the comparison is what would catch a
  change made in one.

## What a version to keep still needs

- **A panic in Rust must not reach the show.** PyO3 raises it as an exception that `except Exception` doesn't catch. The
  trial gives the patch to `graph.py` when the engine *says* it can't play it, but not when it panics. One such panic
  was found and fixed in the trial (a Matrix's cuts).
- **The engine and its graph hold each other**, and Python's garbage collector can't see into the engine. The trial lets
  go by hand when a graph is released; a kept version should tell the collector (`__traverse__`).
- **The prototype's own levels 1 to 4 go**, and with them `kept_walk.py` and most of `kept_params.py`.
- **Three things are still drawn by `graph.py`'s code**, asking the engine its questions: a pass with a history, one at
  half size, and a Matrix. They are right, but not as quick as they could be: the show patch's two Matrix Routers cost
  about 0.05 ms between them.

## A proposed cut for step 2

Step 2 is drawing on a thread of Rust's own, which Python can't hold up. **This is a proposal: nothing of it is built,
and it isn't approved.** Its gain would be in late frames more than in milliseconds. The performance review found frames
starting up to 17 ms late with the page open, and a full garbage collection stopping every thread for 13 to 17 ms: a
whole frame at 60 fps, which no faster walk can win back.

**What moves to Rust**

| now | what of it |
|---|---|
| `rust_walk.py`: `_replay`, `_draw`, `_round` | the loop over the passes, and their OpenGL calls |
| `graph.py`: `_pass`, `_bind_targets`, `_copy_loops`, half size, a Matrix's pass per output | the passes step 1 leaves to Python |
| `history.py`: `Writer`, `Ring` | writing and binding the histories |
| `gl_sync.py` | the fences |
| `live.py`: `run_live`'s pacing, `frame_timing.py` | when a frame starts, and the thread's priority |
| `services.py`: the Router's, Matrix's, Compositor's, Feedback's, Frame Step's, Delay's, Strobe's and Kaleidoscope's uniforms | sums over parameters, which the engine has already |

**What stays in Python**: building a graph (compiling programs, taking textures from the pool), edits, Presets, cues,
MIDI and OSC, the page, the files, and opening devices.

**The hard part is the modules that draw for themselves from Python.** Both patches measured here have seven: three
MilkDrop presets and four imported shaders. FFGL, Text+, Key, Mapping and Combine are others. They would go on drawing
on Python's thread, into a picture of their own with a fence after it, and Rust would show the newest one that is
finished. If Python stalls, such a picture stands still while everything else moves. One that only makes a picture can
do that. One that takes another module's picture as its input would need a trip there and back within the frame, so a
patch with one of those on air would stay on step 1 to begin with. Clips, cameras and NDI hand over pictures the same
way until step 3 moves them.

**How the two sides meet**

- Rust's thread has an OpenGL context of its own that shares the host's, as a Mapping's projector window does already
  (`projectors.py`, `wglShareLists`). Textures, programs, buffers and fences are shared. Framebuffers and vertex arrays
  are not, so Rust makes its own over the same textures.
- Python hands over what was *set* as a list of changes, taken whole at the start of a frame. `Host.lock` and Python's
  interpreter lock are never waited for on Rust's thread. That is the rule to test for.
- A live edit's new graph is built and warmed up by Python and handed over between two frames, with a fence. The old one
  goes back to the pool only once Rust says it has let go.
- What was drawn and every value go back as a snapshot, for the page, the Viewers and the Measurements.
- A Spout send belongs to the context that makes it, and another session is changing that code. Where it goes is open.

**How old and new would be compared**

1. In step with each other: Rust waits for Python on every frame, so nothing depends on timing, and
   `tools/walk_compare.py` compares values, uniforms and pictures bit for bit, as it does now. The deliberate faults
   again, with new ones for the handover (a change dropped, a picture taken before its fence, an old graph drawn once
   more).
2. Running free: pictures can't be compared frame by frame, so late and uneven frames are counted in turns, with the
   page open, a full collection every few seconds and a flood of MIDI.

### The experiment

`tools/thread_trial.py`, apart from the app: a fixed plan of 20 passes at 1920x1080, 2.5 ms on the card, drawn at 60 fps
from a Rust thread whose context shares Python's textures and programs, and the same plan drawn from Python's own
thread. Meanwhile something holds Python up, or its context gives the driver work. Four rounds, turn about, with the PC
to themselves: 1,196 frames a scene. A frame is **late** if it began more than 8.3 ms after it was due; a picture is
**overdue** if the card finished it after the next frame was due.

| meanwhile | Python: late | overdue | Rust: late | overdue | Rust's worst picture, after due |
|---|---|---|---|---|---|
| nothing | 0 | 0 | 0 | 0 | 6 ms |
| Python held for 100 ms at a time | 300 | 300 | 0 | 0 | 16 ms |
| full garbage collections, 28 to 60 ms | 278 | 212 | 0 | 0 | 11 ms |
| a heavy pass (1.4 ms) every frame, in Python's context | 0 | 0 | 0 | 0 | 16 ms |
| a 20 ms pass ten times a second | 0 | 216 | 0 | 209 | 40 ms |
| three 1080p uploads a frame, as the app does them | 0 | 31 | 0 | **331** | 92 ms |
| the same through buffers that stay mapped | 0 | 0 | 0 | 0 | 6 ms |
| compiling a program of the usual size (7 ms) | 0 | 0 | 0 | 0 | 17 ms |
| compiling a slow one (27 ms) | 60 | 116 | 0 | 52 | 42 ms |
| the same, compiled before the scene began | 0 | 0 | 0 | 0 | 9 ms |
| all of it at once, as the app does it | 300 | 586 | 0 | 155 | 180 ms |
| all of it, mapped, compiled by another process | 349 | 894 | 0 | 141 | 192 ms |

(Left out of the third round: "nothing", as another session's test ran in its first seconds, and the slow compile, whose
shaders the driver turned out to have stored. Those two rows have 897 frames for Rust.)

**Python can't hold the thread up.** Not one frame began late, and `wglShareLists` works between the two contexts. **The
card and its driver can**, in three ways, each with a way round:

1. **An upload through the driver** makes the thread's drawing wait, more than it does Python's. Through buffers that
   stay mapped, it doesn't: step 2 needs those for clips, cameras and NDI from its first day.
2. **A slow compile** holds the thread's pictures for about as long as it lasts, in whichever context or process (see
   "Compiling shaders ahead" below). Programs made before they are needed cost nothing.
3. **A long pass in Python's context**: the card draws one thing at a time, so a 20 ms pass makes any picture wait,
   whoever asked for it. Played in pairs, every mix with that pass had overdue pictures (15 to 25 of 149), and the mixes
   of a held Python with a heavy pass, with uploads or with another process's compiling had none, but for 2 in one
   round. A shader as slow as that is over budget at 60 fps on any engine. Imported shaders, which would stay in
   Python's context, have to stay short.

In the last two rows some 10 to 18 pictures in a row are overdue as the scene starts, by up to 180 or 192 ms. The long
pass is in them. Why it lasts so much longer there isn't established: the card's clock, low after a pause, and passes
that Python had asked for but not sent on before it was held are the likely causes.

**On the show laptop**, eight of the scenes, two rounds, 598 frames a scene. The same plan takes its card 4.4 ms, and
the long pass 39 ms in place of 20:

| meanwhile | Python: late | overdue | Rust: late | overdue | Rust's worst picture, after due |
|---|---|---|---|---|---|
| nothing | 0 | 0 | 0 | 0 | 6 ms |
| Python held for 100 ms at a time | 150 | 150 | 0 | 0 | 6 ms |
| full garbage collections | 150 | 150 | 0 | 0 | 6 ms |
| a 39 ms pass ten times a second | 0 | 208 | 0 | **307** | 67 ms |
| three 1080p uploads a frame, through mapped buffers | 0 | 0 | 0 | 0 | 6 ms |
| compiling a slow program | 0 | 18 | 0 | 13 | 29 ms |
| the same, compiled before the scene began | 0 | 0 | 0 | 0 | 6 ms |
| all of it at once, as the app does it | 150 | 348 | 0 | **363** | 85 ms |

Nothing that holds Python up reaches the Rust thread there either, and mapped uploads and programs made ahead cost it
nothing. The long pass is worse than on this PC: with one on air, more of Rust's pictures were overdue than of Python's.
A shader that slow fills more than two frames by itself, so step 2 doesn't help a patch that has one.

What it doesn't show: no display was there, the plan isn't the app, and the plan's size comes from card times taken with
no window open, which may read too high (that would make the plan heavier than the patch, a harder test). It ran on two
cards, both NVIDIA's.

### Should it come sooner than finishing step 1?

**Yes.** Step 1's walk still costs 0.8 to 1.0 ms more on the show patch than the floor, 5 to 6% of a frame, and that is
nearly all Python round the passes and services. Step 2 moves those loops to Rust anyway, so making them faster in
Python first would be work to throw away. Mapped uploads and programs made ahead come before the thread: they help
today's engine too and can land by themselves.

## Compiling shaders ahead, and storing them

Asked by the maintainer on 2027-01-01, because a compile is what still holds up a Rust thread: the two contexts share a
driver, and drawing waits for as long as it compiles for either. The
figures are from runs with the PC to themselves, except where a range is given: that includes earlier tries beside a CI
job.

**What the app does already.** A patch load compiles and draws with every program once (`Graph.warm_up`), and at launch
`Host.precompile` does so for the Group library. Programs that MilkDrop presets, imported shaders, Keys and Mappings
compile for themselves aren't in the second. A scan or an import compiles nothing: an imported shader is compiled when
the Shader manager draws its thumbnail (on demand, never on air) or when it is added. A pasted one is compiled at once.

**What is left after a load** (`tools/compile_ahead.py`, the bundled instrument, programs the driver had seen before):
in 200 frames of random play, one program in 1 ms. Adding a module live: the worst compiled for 97 ms (Edges; 213 ms
beside a CI job), and 2 of 53 had a program that took longer than a 60 fps frame. With every module compiled ahead (68
more programs, 0.2 to 0.4 s, 45 MB of the card's memory): none for more than 1.4 ms. The first load of all, with nothing
stored, compiled for 13.3 s, 5.5 s of it one program.

**Programs made ahead are ready for a Rust thread too** (`tools/thread_trial.py`, scenes `ready` and `undrawn`): drawn
with for the first time mid-show in the thread's own context, none of its frames was overdue. The driver's own
background compiling (`GL_KHR_parallel_shader_compile`) doesn't help: frames still waited, by about 30 ms.

**Storing them** (`tools/store_programs.py`, the 106 programs of the instrument and of every module, each made and drawn
with once; the range is over the tries):

| made | all 106 | worst one |
|---|---|---|
| from source, never seen by the driver | 14.4 to 21.6 s | 5.4 to 8.4 s |
| from source, after another process compiled them, in an app already running | 13.9 to 14.6 s | 5.4 to 5.7 s |
| from source, in a process started later (the driver's own store) | 0.3 to 0.4 s three times, **13.7 s once** | 67 to 105 ms, 5.3 s |
| from a stored binary, in a process started later | 0.2 to 0.4 s | 67 to 105 ms |
| from a stored binary, in an app already running | 0.3 to 0.4 s | 68 to 70 ms |

- The driver's own store can't be relied on: it doesn't reach an app that is running, and once it had nothing for a
  process started later. Why isn't known.
- Binaries of the app's own worked each time, 3.7 MB for the 106. Each is good for one card and one driver version, so
  they have to be made again after a driver update or a change to a shader, and the source stays the fallback.
- A helper process can make them while the show runs. In the experiment the Rust thread's frames didn't wait for the
  other process's compiling, only, for up to about 33 ms, for the finished program being taken in.
- moderngl can't make its `Program` from a binary, so today's engine needs a way round that first. An engine in Rust
  makes its own OpenGL calls and doesn't have that problem. It doesn't compile any faster: that is the driver's work.
- Not tried: storing them on the show laptop, another make of card, a Mac.

## The tools

- `tools/walk_compare.py --level 6` plays both walks by hand from one seed and compares every frame: what ran, held, was
  sent and why, every value, every uniform and picture. It now fails a run in which the engine gave the patch up;
  before, that compared `graph.py` with itself and said "no differences".
- `LUMENSYNTH_WALK_CHECK=<file>` at level 6 asks `graph.py`'s own questions afresh on every frame too, and writes each
  answer that differs.
- `tools/build_engine.py --faults --into <folder>` builds the engine with faults that `LUMEN_FAULT=<name>` turns on
  (`engine/src/faults.rs`), to see that the checks find them.
- `tools/thread_trial.py` is the step 2 experiment, `tools/compile_ahead.py` and `tools/store_programs.py` the
  compiling.
- `tools/walk_turns.py --kinds old-c,kept-c,rust-c` is where the figures come from, `tools/walk_floor.py` the floor.
