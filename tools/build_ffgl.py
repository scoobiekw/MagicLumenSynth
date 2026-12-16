"""Build the FFGL host's test plugins (scoobiekw/MagicLumenSynth#175) into build/ffgl, on Windows:
  build/ffgl/moire/Release/MoirePattern.dll, MoireSynth.dll   Moire Pattern and Moire Synth (resolume/)
  build/ffgl/test/Release/LumenTest.dll                       ours (tests/ffgl)
with CMake and the Visual Studio C++ tools (CMake from PATH, else the one Visual Studio carries).
Both use the FFGL SDK commit resolume/CMakeLists.txt pins.

    python tools/build_ffgl.py          build what is missing or older than its sources
    python tools/build_ffgl.py --force  build again

tests/test_lumensynth_ffgl.py calls build() when a plugin is missing; CI builds them first and
caches build/ffgl by their sources (resolume/, shaders/MoireField.glsl, tests/ffgl).
"""
import argparse
import glob
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "ffgl"
PROJECTS = {"moire": (ROOT / "resolume", ("MoirePattern.dll", "MoireSynth.dll")),
            "test": (ROOT / "tests" / "ffgl", ("LumenTest.dll",))}
EXTRA = {"moire": (ROOT / "shaders" / "MoireField.glsl",)}   # its CMakeLists reads it
STAMP = "sources.sha256"     # beside each build: what it was built from (file times change with every checkout)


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


def _digest(project, source):
    h = hashlib.sha256()
    for p in sorted(p for p in source.iterdir() if p.is_file()) + list(EXTRA.get(project, ())):
        h.update(p.name.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def _built_from_elsewhere(source, build):
    """Whether build's CMake cache was made for another source folder (as one made before the
    plugins moved from vendor/MagicMoireStudio/resolume to resolume/, #561): CMake refuses it."""
    cache = build / "CMakeCache.txt"
    if not cache.is_file():
        return False
    for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("CMAKE_HOME_DIRECTORY:"):
            return Path(line.split("=", 1)[1]).resolve() != source.resolve()
    return False


def _stale(project, source, dlls, build):
    stamp = build / STAMP
    return (any(not (build / "Release" / d).is_file() for d in dlls)
            or not stamp.is_file() or stamp.read_text().strip() != _digest(project, source))


def build(force=False, log=sys.stdout):
    """Build every test plugin that is missing or out of date; returns their paths. Raises
    RuntimeError if a build fails (its output in the message)."""
    if sys.platform != "win32":
        raise RuntimeError("the FFGL test plugins are built on Windows")
    exe = cmake()
    for project, (source, dlls) in PROJECTS.items():
        build_dir = OUT / project
        if not force and not _stale(project, source, dlls, build_dir):
            continue
        if _built_from_elsewhere(source, build_dir):     # configure afresh; the downloaded SDK (_deps) stays
            (build_dir / "CMakeCache.txt").unlink()
            shutil.rmtree(build_dir / "CMakeFiles", ignore_errors=True)
        for args in ([exe, "-S", str(source), "-B", str(build_dir), "-A", "x64"],
                     [exe, "--build", str(build_dir), "--config", "Release"]):
            r = subprocess.run(args, capture_output=True, text=True, env=dict(os.environ))
            if r.returncode != 0:
                raise RuntimeError(f"{' '.join(args)} failed:\n{r.stdout[-4000:]}\n{r.stderr[-4000:]}")
            print(r.stdout[-400:], file=log)
        (build_dir / STAMP).write_text(_digest(project, source) + "\n")
    return [dll(d) for _, dlls in PROJECTS.values() for d in dlls]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the FFGL host's test plugins into build/ffgl.")
    parser.add_argument("--force", action="store_true", help="build again, even if up to date")
    for path in build(parser.parse_args().force):
        print(path)
