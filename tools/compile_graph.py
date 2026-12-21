"""Compiles the graph walk with Cython for a release build (scoobiekw/MagicLumenSynth#699;
docs/research/render-performance.md, the addenda on compiled code).

    python tools/compile_graph.py build/compiled             # what the build scripts run
    python tools/compile_graph.py build/compiled --require   # CI: fail instead of falling back

It copies lumensynth_app.py and the lumensynth package into the staging folder given (emptied
first) and compiles graph.py, params.py, routers.py and on_air.py there with Cython in
pure-Python mode: the same source, no changes. Each compiled module's .py is then removed from
the staging copy, so PyInstaller, run on the staging copy's lumensynth_app.py, can only collect
the compiled one. The working tree is never written to: Python imports an extension module
before the .py beside it, so a stale build there would run old code silently.

With no Cython or no C compiler (MSVC on Windows, Xcode's command-line tools on macOS) the
staging copy stays plain Python, the build goes on, and this says so; --require makes that an
error instead. The built app says which form it runs (lumensynth/compiled.py, --self-test).
"""
import argparse
import glob
import importlib.util
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# lumensynth/compiled.py's MODULES (a test keeps the two the same): this tool doesn't import
# lumensynth, whose package imports numpy and moderngl
MODULES = ("graph", "params", "routers", "on_air")
MARKER = "compile_graph.txt"            # in a staging folder this tool made, and may empty again

SETUP = """
from setuptools import setup
from Cython.Build import cythonize
setup(name="lumensynth_compiled", packages=[], script_args=["build_ext", "--inplace"],
      ext_modules=cythonize({sources!r}, language_level=3, quiet=True,
                            compiler_directives={{"binding": True, "embedsignature": True}}))
"""


def refusal(out):
    """Why out mustn't be emptied, or None. stage() empties it, so it must be a folder of its own:
    never the tree, a folder holding it, or one inside its sources, and if it exists, one this tool
    made (it holds MARKER)."""
    root, target = os.path.normcase(ROOT), os.path.normcase(os.path.abspath(out))
    if root == target or root.startswith(target.rstrip(os.sep) + os.sep):
        return "it holds the source tree"
    if target.startswith(os.path.join(root, "lumensynth")):
        return "it is inside the source tree's package"
    if os.path.exists(out) and not os.path.isfile(os.path.join(out, MARKER)):
        return f"it exists and this tool didn't make it (no {MARKER})"
    return None


def stage(out):
    """A fresh plain-Python copy of the entry point and the package in out (emptied first)."""
    why = refusal(out)
    if why:
        sys.exit(f"compile_graph: won't empty {out}: {why}. Give a staging folder of its own, such as build/compiled")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    with open(os.path.join(out, MARKER), "w", encoding="utf-8") as f:
        f.write("Made by tools/compile_graph.py, which empties this folder each time it runs.\n")
    shutil.copy2(os.path.join(ROOT, "lumensynth_app.py"), out)
    shutil.copytree(os.path.join(ROOT, "lumensynth"), os.path.join(out, "lumensynth"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyd", "*.so", "*.c"))


def no_compiler():
    """Why there is no compiler to try, or None. Only macOS is checked ahead: there a missing
    compiler opens Apple's install dialog rather than just failing."""
    if sys.platform == "darwin" and subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:
        return "Xcode's command-line tools aren't installed (xcode-select --install)"
    return None


def built(package):
    """The compiled modules in a staging copy's package folder, by module name."""
    found = {}
    for name in MODULES:
        found.update({name: f for f in glob.glob(os.path.join(package, name + ".*"))
                      if f.endswith((".pyd", ".so"))})
    return found


def compile_modules(out):
    """Compiles MODULES in the staging copy; returns None, or why it couldn't."""
    why = no_compiler()
    if why:
        return why
    if importlib.util.find_spec("Cython") is None:
        return "Cython isn't installed (pip install -r requirements/build.txt)"
    sources = [f"lumensynth/{name}.py" for name in MODULES]
    r = subprocess.run([sys.executable, "-c", SETUP.format(sources=sources)], cwd=out,
                       capture_output=True, text=True)
    package = os.path.join(out, "lumensynth")
    if r.returncode or len(built(package)) != len(MODULES):
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])
        return f"the compile failed (no C compiler?):\n{tail}"
    for name in MODULES:                                 # only the compiled form is left to collect
        os.remove(os.path.join(package, name + ".py"))
        os.remove(os.path.join(package, name + ".c"))
    shutil.rmtree(os.path.join(out, "build"), ignore_errors=True)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="the staging folder (emptied first), e.g. build/compiled")
    ap.add_argument("--require", action="store_true", help="fail rather than fall back to plain Python")
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    stage(out)
    why = compile_modules(out)
    if why:
        stage(out)                                       # whatever a failed compile left: plain again
        print(f"Graph walk: plain Python, not compiled: {why}", flush=True)
        return 1 if args.require else 0
    names = sorted(os.path.basename(f) for f in built(os.path.join(out, "lumensynth")).values())
    print("Graph walk: compiled with Cython:", ", ".join(names), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
