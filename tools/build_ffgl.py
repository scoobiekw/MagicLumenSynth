"""Build the FFGL host's test plugins (scoobiekw/MagicLumenSynth#175) into build/ffgl, on Windows:
  build/ffgl/moire/Release/MoirePattern.dll, MoireSynth.dll   Magic Moire Studio's (vendor/, read only)
  build/ffgl/test/Release/LumenTest.dll                       ours (tests/ffgl)
with CMake and the Visual Studio C++ tools (CMake from PATH, else the one Visual Studio carries).
Both use the FFGL SDK commit vendor/MagicMoireStudio/resolume/CMakeLists.txt pins.

    python tools/build_ffgl.py          build what is missing or older than its sources
    python tools/build_ffgl.py --force  build again

tests/test_lumensynth_ffgl.py calls build() when a plugin is missing; CI builds them first and
caches build/ffgl by the submodule's commit and tests/ffgl's sources.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "ffgl"
PROJECTS = {"moire": (ROOT / "vendor" / "MagicMoireStudio" / "resolume", ("MoirePattern.dll", "MoireSynth.dll")),
            "test": (ROOT / "tests" / "ffgl", ("LumenTest.dll",))}


def dll(name):
    """The path a test plugin is built to."""
    for project, (_, dlls) in PROJECTS.items():
        if name in dlls:
            return OUT / project / "Release" / name
    raise KeyError(name)


def cmake():
    found = shutil.which("cmake")
    if found:
        return found
    pattern = r"C:\Program Files*\Microsoft Visual Studio\*\*\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
    hits = sorted(glob.glob(pattern), reverse=True)
    if not hits:
        raise RuntimeError("CMake wasn't found (on PATH or with Visual Studio): install Visual Studio's C++ tools")
    return hits[0]


def _stale(source, dlls, build):
    newest = max(p.stat().st_mtime for p in source.iterdir() if p.is_file())
    return any(not (build / "Release" / d).is_file() or (build / "Release" / d).stat().st_mtime < newest for d in dlls)


def build(force=False, log=sys.stdout):
    """Build every test plugin that is missing or out of date; returns their paths. Raises
    RuntimeError if a build fails (its output in the message)."""
    if sys.platform != "win32":
        raise RuntimeError("the FFGL test plugins are built on Windows")
    exe = cmake()
    for project, (source, dlls) in PROJECTS.items():
        build_dir = OUT / project
        if not force and not _stale(source, dlls, build_dir):
            continue
        for args in ([exe, "-S", str(source), "-B", str(build_dir), "-A", "x64"],
                     [exe, "--build", str(build_dir), "--config", "Release"]):
            r = subprocess.run(args, capture_output=True, text=True, env=dict(os.environ))
            if r.returncode != 0:
                raise RuntimeError(f"{' '.join(args)} failed:\n{r.stdout[-4000:]}\n{r.stderr[-4000:]}")
            print(r.stdout[-400:], file=log)
    return [dll(d) for _, dlls in PROJECTS.values() for d in dlls]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the FFGL host's test plugins into build/ffgl.")
    parser.add_argument("--force", action="store_true", help="build again, even if up to date")
    for path in build(parser.parse_args().force):
        print(path)
