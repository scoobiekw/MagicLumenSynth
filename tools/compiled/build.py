"""Prototype: compile the frame loop's hot Python (docs/research/render-performance.md, "Compiled
code on the Zephyrus"). Builds extension modules beside the .py files, which Python then imports
in their place; `clean` deletes them again, so the plain .py files run.

    python tools/compiled/build.py mypyc      # needs mypy and a C compiler (MSVC on Windows)
    python tools/compiled/build.py cython     # needs Cython and a C compiler
    python tools/compiled/build.py clean

Not part of any build or test run: a measurement aid only.
"""
import glob
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODULES = ["lumensynth/graph.py", "lumensynth/params.py", "lumensynth/routers.py", "lumensynth/on_air.py"]

SETUP_MYPYC = """
from setuptools import setup
from mypyc.build import mypycify
setup(name="lumensynth_compiled", packages=[],
      ext_modules=mypycify(["--follow-imports=silent", "--ignore-missing-imports", "--allow-untyped-globals",
                            *{modules!r}], opt_level="3"))
"""

SETUP_CYTHON = """
from setuptools import setup
from Cython.Build import cythonize
setup(name="lumensynth_compiled", packages=[],
      ext_modules=cythonize({modules!r}, language_level=3,
                            compiler_directives={{"binding": True, "embedsignature": True}}))
"""


def built():
    """The extension modules and build leftovers a build left in the tree."""
    found = []
    for pattern in ("lumensynth/*.pyd", "lumensynth/*.so", "*__mypyc*.pyd", "*__mypyc*.so",
                    "lumensynth/graph.c", "lumensynth/params.c", "lumensynth/routers.c", "lumensynth/on_air.c"):
        found += glob.glob(os.path.join(ROOT, pattern))
    # only ours: any other .pyd in lumensynth/ is left alone
    return [f for f in found if os.path.splitext(os.path.basename(f))[0].split(".")[0] in
            {"graph", "params", "routers", "on_air"} or "__mypyc" in f]


def clean():
    for f in built():
        os.remove(f)
    for d in ("build", ".mypy_cache"):
        shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)


def main():
    how = sys.argv[1] if len(sys.argv) > 1 else ""
    if how not in ("mypyc", "cython", "clean"):
        sys.exit(__doc__)
    clean()
    if how == "clean":
        return
    setup = (SETUP_MYPYC if how == "mypyc" else SETUP_CYTHON).format(modules=MODULES)
    subprocess.run([sys.executable, "-c", setup, "build_ext", "--inplace"], cwd=ROOT, check=True)
    print("built:", *sorted(os.path.relpath(f, ROOT) for f in built()))


if __name__ == "__main__":
    main()
