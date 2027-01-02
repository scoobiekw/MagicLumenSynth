# A frame's bookkeeping in Rust: the trial

2027-01-01, for the maintainer to decide on. Step 1 of a hybrid engine was built as a trial on the branch
`claude/rust-walk-7fa47c`: the parameters moved on (glides, rates, modulators) and what to draw decided (rest, cut,
hold, routing, on air, order, each pass's wiring and uniforms) in Rust, with Python still making every OpenGL call.
It is off by default, and nothing in the release build was changed. The question: is it worth keeping, and worth going
on to step 2 (drawing on a thread of Rust's own)?

It follows [performance-review.md](performance-review.md) and the throwaway Python prototype after it, the
"kept walk", which keeps its answers until something changes them.

## The short answer

@@ANSWER@@

## The figures

The show patch: 119 instances, 2,070 parameters, 1920x1080 at 30 fps, its Full Screen as a Video Out over Spout, two
clips, cameras off. The bundled instrument is `patches/performance_instrument.json`. A Ryzen 7 5800X3D and an
RTX 2080 Ti; the show laptop was not measured. Ms of the frame thread's CPU.

Three walks, all with their Python compiled as the exe has it: **today's** (`graph.py`), the **kept** Python walk
(the prototype, all its steps) and **Rust** (this trial, all its steps).

@@TABLES@@

### What is left, and whose it is

@@FLOOR@@

### The estimate it was given

@@ESTIMATE@@

### Crossing between Python and Rust

On the show patch's own instances, at a small canvas:

@@CROSSING@@

## Is it right?

@@RIGHT@@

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
  adds about @@SIZE@@ to the exe and @@BUILD@@. The PC that builds needs Rust (rustup's minimal profile with the MSVC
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
- **Two languages.** @@LINES@@ A change to what rests, cuts, holds or goes on air would have to be made in Python and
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
