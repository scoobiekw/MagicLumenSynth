# A frame's bookkeeping in Rust: the trial

2027-01-01, for the maintainer to decide on. Step 1 of a hybrid engine was built as a trial on the branch
`claude/rust-walk-7fa47c`: the parameters moved on (glides, rates, modulators) and what to draw decided (rest, cut,
hold, routing, on air, order, each pass's wiring and uniforms) in Rust, with Python still making every OpenGL call. It
is off by default, and nothing in the release build was changed. The question: is it worth keeping, and worth going on
to step 2 (drawing on a thread of Rust's own)?

It follows [performance-review.md](performance-review.md) and the throwaway Python prototype after it, the "kept walk",
which keeps its answers until something changes them.

## The short answer

**Not decided yet: the timing isn't finished.** The task asked for four rounds on two patches. One round was taken, on
the show patch only, with a slightly older build, before the work stopped at 20:57 on 2027-01-01: Windows Explorer had
4,630 window handles, over the 4,000 at which testing on this PC is to stop.

What the one round suggests: Rust takes about 1.4 to 1.6 ms off today's walk, 9 to 10% of the 16.7 ms a frame has at 60
fps, and about 0.3 ms (2%) off the kept Python walk. What it does to late and uneven frames is not measured yet. The
frames it draws are the same as today's on every bundled patch. The show patch has not been compared.

## The figures

The show patch: 119 instances, 2,070 parameters, 1920x1080 at 30 fps, its Full Screen as a Video Out over Spout, two
clips, cameras off. The bundled instrument is `patches/performance_instrument.json`. A Ryzen 7 5800X3D and an RTX 2080
Ti; the show laptop was not measured. Ms of the frame thread's CPU.

Three walks, all with their Python compiled as the exe has it: **today's** (`graph.py`), the **kept** Python walk (the
prototype, all its steps) and **Rust** (this trial, all its steps).

**Provisional: one round, the show patch only, so there is no spread between rounds.** It was taken before a last change
that skips services with nothing to do off air, which should make Rust a little quicker. "Own work" leaves out Spout's
sends and the uploads.

| ms, the show patch | today's | kept | Rust |
|---|---|---|---|
| own work at rest, median (p95) | 2.63 (3.03) | 1.55 (2.25) | 1.20 (1.46) |
| own work in a fade, median | 3.00 | 1.73 | 1.41 |
| the whole frame's CPU at rest, median (p95) | 3.35 (3.90) | 2.38 (3.22) | 1.65 (2.21) |
| of it, moving the parameters on, at rest / in a fade | 0.36 / 0.37 | 0.17 / 0.17 | 0.07 / 0.06 |
| of it, `Graph.run`, at rest / in a fade | 2.16 / 2.46 | 1.27 / 1.38 | 1.02 / 1.15 |

Not measured: the other three rounds, the bundled instrument, the scenes in which everything changes at once, and late
frames at 60 fps (`tools/walk_late.py`). No Full Screen is opened in any of this, so how evenly a display shows the
frames can't come from it.

### Every saving, as a share of a 60 fps frame

Small savings are listed because they add up. From the same one round, against today's walk, medians:

| what | ms at rest | ms in a fade | share of 16.7 ms |
|---|---|---|---|
| moving the parameters on | 0.29 | 0.31 | 1.7 to 1.9% |
| `Graph.run` | 1.14 | 1.31 | 6.8 to 7.8% |
| all of the frame's own work | 1.43 | 1.59 | 8.6 to 9.5% |
| the same, p95 | 1.57 | not noted | 9.4% |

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

The floor, the least any walk could cost while Python makes the OpenGL calls and the services are Python, has no figure
yet. The first measurement (0.41 ms at rest) missed the clips' services, and so is too low; the second (0.52) shared the
PC with a CI job that started as it did, and so can't be relied on.

### The estimate it was given

The trial was given two figures to check: about 5 ms of bookkeeping in a frame mid-fade, and 0.3 to 0.5 ms for it in
Rust. In the one round neither held. Today's own work in the fade was 3.0 ms, not 5. With Rust it was 1.41 ms, not 0.3
to 0.5: the parameters and decisions alone come to about 0.1 to 0.15 ms, but what surrounds them is still Python.

### Crossing between Python and Rust

On the show patch's own instances, at a small canvas:

| µs, median, plain Python (not compiled) | today's | kept | Rust |
|---|---|---|---|
| move the parameters on, at rest | 424 | 95 | 14 |
| the same with 8 faders moving | 459 | 236 | 75 |

An empty call into the engine and back is 0.06 µs. Inside the engine: moving on, 12; reading every value back, 22; every
question about what to draw, 47. Reading all the parameters from Python again is 309, which is why it only happens for
an instance that was written to. The compiled run of this shared the PC with a CI job, so its figures are left out.

## Is it right?

On every frame compared, yes; but the show patch has not been compared, and some of this was run before the last
changes.

- **The frame comparison** plays today's walk and the trial side by side by hand (faders, modulators, tempo, routers,
  Takes, live edits, undo, renames) and compares every value, uniform sent, hold, order and picture, bit for bit. All 29
  bundled patches at four seeds, 15,930 frames: no differences. That was before the last change to `rust_walk.py`; since
  then, 24 of them at a fifth seed (3,600 frames; the other five were ended by a memory guard) and seven with the Python
  compiled (1,050 frames): no differences. **The show patch: not compared yet.**
- **The parameters alone**: every bundled module's, 300 frames each of random writes, modulators, Ranges, tempos and odd
  time steps, equal to the last bit and of the same type (`tests/test_rust_walk.py`, 65 tests, all passing when last
  run, which was before the last change to `rust_walk.py`).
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

**Try the risk first, in a day or two and apart from the app:** a Rust thread with a shared context draws a fixed plan
of the show patch's size at 60 fps while Python is stopped for 100 ms at a time. No late frame, and the idea holds. If
the driver makes the two contexts wait for each other, it doesn't, and step 2 needs another shape (two processes).

**Should it come sooner than finishing step 1?** That waits for the floor and the late frames. If most of what is left
of `Graph.run` is calls that Rust doesn't remove, step 1 has given most of what it can, and step 2 is where the next
gain is.

## The tools

- `tools/walk_compare.py --level 6` plays both walks by hand from one seed and compares every frame: what ran, held, was
  sent and why, every value, every uniform and picture. It now fails a run in which the engine gave the patch up;
  before, that compared `graph.py` with itself and said "no differences".
- `LUMENSYNTH_WALK_CHECK=<file>` at level 6 asks `graph.py`'s own questions afresh on every frame too, and writes each
  answer that differs.
- `tools/build_engine.py --faults --into <folder>` builds the engine with faults that `LUMEN_FAULT=<name>` turns on
  (`engine/src/faults.rs`), to see that the checks find them.
- `tools/walk_turns.py --kinds old-c,kept-c,rust-c` is where the figures come from, `tools/walk_floor.py` the floor.
