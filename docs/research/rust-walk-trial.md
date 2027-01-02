# A frame's bookkeeping in Rust: the trial

2027-01-01, for the maintainer to decide on. Step 1 of a hybrid engine was built as a trial on the branch
`claude/rust-walk-7fa47c`: the parameters moved on (glides, rates, modulators) and what to draw decided (rest, cut,
hold, routing, on air, order, each pass's wiring and uniforms) in Rust, with Python still making every OpenGL call.
It is off by default, and nothing in the release build was changed. The question: is it worth keeping, and worth going
on to step 2 (drawing on a thread of Rust's own)?

It follows [performance-review.md](performance-review.md) and the throwaway Python prototype after it, the
"kept walk", which keeps its answers until something changes them.

## The short answer

**Not decided yet: the timing isn't finished.** The task asked for four rounds on two patches. One round was taken, on
the show patch only, with a slightly older build, before the work stopped at 20:57 on 2027-01-01: Windows Explorer had
4,630 window handles, over the 4,000 at which testing on this PC is to stop.

What the one round suggests: Rust takes about 1.4 to 1.6 ms off today's walk, and about 0.3 ms off the kept Python walk.
The frames it draws are the same as today's on every bundled patch. The show patch has not been compared.

## The figures

The show patch: 119 instances, 2,070 parameters, 1920x1080 at 30 fps, its Full Screen as a Video Out over Spout, two
clips, cameras off. The bundled instrument is `patches/performance_instrument.json`. A Ryzen 7 5800X3D and an
RTX 2080 Ti; the show laptop was not measured. Ms of the frame thread's CPU.

Three walks, all with their Python compiled as the exe has it: **today's** (`graph.py`), the **kept** Python walk
(the prototype, all its steps) and **Rust** (this trial, all its steps).

**Provisional: one round, the show patch only, so there is no spread between rounds.** It was taken before a last
change that skips services with nothing to do off air, which should make Rust a little quicker. "Own work" leaves out
Spout's sends and the uploads.

| ms, the show patch | today's | kept | Rust |
|---|---|---|---|
| own work at rest, median (p95) | 2.63 (3.03) | 1.55 (2.25) | 1.20 (1.46) |
| own work in a fade, median | 3.00 | 1.73 | 1.41 |
| the whole frame's CPU at rest, median (p95) | 3.35 (3.90) | 2.38 (3.22) | 1.65 (2.21) |
| of it, moving the parameters on, at rest / in a fade | 0.36 / 0.37 | 0.17 / 0.17 | 0.07 / 0.06 |
| of it, `Graph.run`, at rest / in a fade | 2.16 / 2.46 | 1.27 / 1.38 | 1.02 / 1.15 |

Not measured: the other three rounds, the bundled instrument, and the scenes in which everything changes at once.

### What is left, and whose it is

With a timer on each part (a small canvas, at rest), `Graph.run` on the Rust walk was about 1.13 ms: about 0.69 ms in
the modules' services, which are Python (18 clips that aren't showing, 0.22; the three Compositors' uniforms, 0.09), and
about 0.43 ms the walk's own, of which the engine's questions are 0.08 and replaying the plan as OpenGL calls 0.12.

The floor, the least any walk could cost while Python makes the OpenGL calls and the services are Python, has no figure
yet. The first measurement (0.41 ms at rest) missed the clips' services, and so is too low; the second (0.52) shared the
PC with a CI job that started as it did, and so can't be relied on.

### The estimate it was given

The trial was given two figures to check: about 5 ms of bookkeeping in a frame mid-fade, and 0.3 to 0.5 ms for it in
Rust. In the one round neither held. Today's own work in the fade was 3.0 ms, not 5. With Rust it was 1.41 ms, not 0.3 to
0.5: the parameters and decisions alone come to about 0.1 to 0.15 ms, but what surrounds them is still Python.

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

On every frame compared, yes; but the show patch has not been compared, and some of this was run before the last changes.

- **The frame comparison** plays today's walk and the trial side by side by hand (faders, modulators, tempo, routers,
  Takes, live edits, undo, renames) and compares every value, uniform sent, hold, order and picture, bit for bit.
  All 29 bundled patches at four seeds, 15,930 frames: no differences. That was before the last change to
  `rust_walk.py`; since then, 24 of them at a fifth seed (3,600 frames; the other five were ended by a memory guard)
  and seven with the Python compiled (1,050 frames): no differences. **The show patch: not compared yet.**
- **The parameters alone**: every bundled module's, 300 frames each of random writes, modulators, Ranges, tempos and
    odd time steps, equal to the last bit and of the same type (`tests/test_rust_walk.py`, 65 tests, all passing when
  last run, which was
  before the last change to `rust_walk.py`).
- **The app's own tests** of the graph, the parameters and what uses them, with the trial switched on and `graph.py`
  asked the same questions on every frame: 3,538 pass in 108 files. Four fail, all in
  `test_lumensynth_frame_log.py`: they slow a module down by patching `Graph._run`, which the Rust walk doesn't pass
  through. With the delay put into the Rust walk's own method they pass. The check reported one answer, for a Matrix,
  that turned out to be the check's own mistake; it is fixed.
- **Nineteen deliberate faults**, one at a time: a fact that stays what it first was (Bypass, Mix at rest, a cut, a
  Router's choice...), a part of a hold key or a uniform that isn't looked at, a value off by its last digit, a write
  from Python that goes unnoticed. The comparison found fifteen. The other four (whether an Output sends, whom a Viewer
  follows, a module that failed, a history over its budget) it can't see, because no bundled patch does them or it
  swaps the module for another; `tests/test_rust_walk.py` has a test for each, and those found them. The first two are
  the ones the prototype's checks never caught.

**What the comparison found in the trial** while it was being built, all fixed: a Matrix's cuts looked up under the
wrong number (a panic); and a staged edit, whose new manifest the running graph's values take on before it takes over,
which first made the engine give the patch up, and then draw held pictures once more than today's walk does.

## How it works

- **The switch.** `LUMENSYNTH_WALK=5`: the parameters in Rust, `graph.py`'s own walk asking for the values.
  `LUMENSYNTH_WALK=6`: all of it. 1 to 4 are the prototype's. Unset or 0: today's walk. Without the built module the
  app says so once in its log and runs today's walk, and so it does for a patch the engine finds something in that it
  doesn't know.
- **Nothing is kept that could go stale.** The kept walk saves time by remembering answers, and its danger is
  forgetting to ask again. Rust is fast enough to answer every question afresh every frame, so it keeps only what was
  last drawn: each pass's hold key and the uniforms it was last given. That also makes its cost the same whether the
  patch is still or everything in it moves.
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
  --into build\compiled\lumensynth || exit /b 1`. PyInstaller's `--collect-submodules lumensynth` then takes it. It
    adds 0.6 MB (before packing) and took about 22 s from nothing, dependencies included, in the one build noted. The
  PC that builds needs Rust (rustup's minimal profile with the MSVC
  toolchain, about 630 MB here, with clippy and rustfmt) and the Visual Studio C++ tools, which Cython needs already.
- **The Mac build.** The same line in `build_lumensynth_mac.sh`. Each of its two jobs runs on its own processor
  (arm64 and x86_64), so nothing is cross-compiled. Not tried: the trial was built on Windows only. `sin`, `exp` and
  the like come from each system's own C library, for Python and Rust alike, so the walks should agree there too, but
  the comparison has to be run there to say so.
- **CI.** The Windows runners are the maintainer's PCs: Rust has to be installed on ROGER as well (this PC has it).
  The Linux jobs build it with the compiled walk's job. A `rust-toolchain.toml` should pin the version, and
  `cargo clippy` and `cargo fmt --check` join the lint job, about a minute uncached.
- **Third-party notices.** What ends up in the module: `pyo3` and `pyo3-ffi` 0.29.3, `libc` 0.2.192, `once_cell` 1.21.4
  (all MIT or Apache-2.0) and Rust's standard library (the same). Each needs its section in `THIRD_PARTY_NOTICES.md`.
  The first four are there already in the section for `cramjam`, itself a PyO3 module, and can be used under the same
  MIT text. The other ten crates in `Cargo.lock` only run while building.
- **Two languages.** 2,540 lines of Rust and 870 of Python, repeating parts of the 3,600 in `graph.py`, `params.py`,
    `modulators.py`, `routers.py` and `on_air.py`. A change to what rests, cuts, holds or goes on air would have to be
  made in Python and
  Rust both for as long as `graph.py` keeps its own walk, and the comparison is what would catch a change made in one.

## What a version to keep still needs

- **A panic in Rust must not reach the show.** PyO3 raises it as an exception that `except Exception` doesn't catch.
  The trial gives the patch to `graph.py` when the engine *says* it can't play it, but not when it panics. One
  such panic was found and fixed in the trial (a Matrix's cuts).
- **The engine and its graph hold each other**, and Python's garbage collector can't see into the engine. The trial
  lets go by hand when a graph is released; a kept version should tell the collector (`__traverse__`).
- **The prototype's own levels 1 to 4 go**, and with them `kept_walk.py` and most of `kept_params.py`.
- **Three things are still drawn by `graph.py`'s code**, asking the engine its questions: a pass with a history, one at
  half size, and a Matrix. They are right, but not as quick as they could be: the show patch's two Matrix Routers cost
  about 0.05 ms between them.

## The tools

- `tools/walk_compare.py --level 6` plays both walks by hand from one seed and compares every frame: what ran, held,
  was sent and why, every value, every uniform and picture. It now fails a run in which the engine gave the patch up;
  before, that compared `graph.py` with itself and said "no differences".
- `LUMENSYNTH_WALK_CHECK=<file>` at level 6 asks `graph.py`'s own questions afresh on every frame too, and writes each
  answer that differs.
- `tools/build_engine.py --faults --into <folder>` builds the engine with faults that `LUMEN_FAULT=<name>` turns on
  (`engine/src/faults.rs`), to see that the checks find them.
- `tools/walk_turns.py --kinds old-c,kept-c,rust-c` is where the figures come from, `tools/walk_floor.py` the floor.
