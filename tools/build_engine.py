"""TRIAL: builds the Rust engine (engine/) as lumensynth/lumen_engine.pyd, for LUMENSYNTH_WALK=5 and 6
(lumensynth/rust_walk.py, docs/research/rust-walk-trial.md).

    python tools/build_engine.py                    for the Python that runs this
    python tools/build_engine.py --into <folder>    beside other compiled modules (tools/walk_times.py --compiled)
    python tools/build_engine.py --clean            takes the build folder away, 100 MB or so (the module stays)

Needs Rust (rustup's stable toolchain) and, on Windows, the MSVC build tools the compiled graph walk needs too.
Cargo's own files go under build/, which git ignores."""
import argparse
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "build", "cargo")
BUILT = {"win32": "lumen_engine.dll", "darwin": "liblumen_engine.dylib"}.get(sys.platform, "liblumen_engine.so")
MODULE = "lumen_engine" + (".pyd" if sys.platform == "win32" else ".so")


def cargo():
    """cargo's path: on PATH, or where rustup puts it."""
    return shutil.which("cargo") or shutil.which(os.path.join(os.path.expanduser("~"), ".cargo", "bin", "cargo"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--into", default=os.path.join(ROOT, "lumensynth"))
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--faults", action="store_true", help="with its faults on purpose (engine/src/faults.rs): needs --into")
    args = ap.parse_args()
    if args.clean:
        shutil.rmtree(TARGET, ignore_errors=True)
        return 0
    if args.faults and os.path.samefile(args.into, os.path.join(ROOT, "lumensynth")):
        sys.exit("build_engine: --faults goes into a folder of its own, never the app's: give --into")
    found = cargo()
    if found is None:
        sys.exit("build_engine: no cargo: install Rust from https://rustup.rs")
    env = {**os.environ, "PYO3_PYTHON": sys.executable, "CARGO_TARGET_DIR": TARGET}
    if sys.platform == "darwin":                # (Python's own symbols are found as the app loads the module)
        env["RUSTFLAGS"] = "-C link-arg=-undefined -C link-arg=dynamic_lookup"
    t0 = time.perf_counter()
    done = subprocess.run([found, "build", "--release", "--locked", *(("--features", "faults") if args.faults else ())], cwd=os.path.join(ROOT, "engine"), env=env)
    if done.returncode:
        return done.returncode
    shutil.copy2(os.path.join(TARGET, "release", BUILT), os.path.join(args.into, MODULE))
    print(f"{MODULE} in {args.into}: {os.path.getsize(os.path.join(args.into, MODULE)) / 1024:.0f} KB, {time.perf_counter() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
