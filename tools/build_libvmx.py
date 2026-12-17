"""Build libvmx.dll, Open Media Transport's video codec, from its MIT source with the Visual Studio
C++ tools (Windows x64), into libs/omt/windows (#610).

    python tools/build_libvmx.py            build it if it isn't there, or was built from other source
    python tools/build_libvmx.py --force    build it again

The Windows libvmx.dll in OMT's binaries release is built with Intel's C++ compiler, which links in
Intel's runtime libraries: this build carries only libvmx's own code and Microsoft's C runtime
(linked in: /MT), as the rest of the app does; /Brepro makes the same source build the same bytes.
The macOS release's libvmx.dylib is built with Apple's clang from the same source and is used as
it is (tools/fetch_omt.py).

It downloads libvmx at COMMIT from GitHub, refuses it unless the files it builds from hash to
SOURCE_SHA256 (source_digest), and compiles vmxcodec_avx2.cpp with AVX2 and the rest without, as
libvmx picks its AVX2 code at run time (__cpuidex), so the DLL runs on a CPU without AVX2 too.
MSVC 2019 has no stdalign.h, which C++ doesn't need (alignas is a keyword): an empty one stands in.
tools/fetch_omt.py runs this on Windows; so do the Windows build and CI, through it.
"""
import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "libs" / "omt" / "windows"
COMMIT = "31724bb96530325a989bc157c8e07538d6f1c4db"     # libvmx master, 2026-10-20
URL = f"https://github.com/openmediatransport/libvmx/archive/{COMMIT}.tar.gz"
SOURCE_SHA256 = "7625ed6ddad96c722a087e41ccbe51cc24c0ec1721514f9ece4912262c9cc360"
STAMP = "libvmx.source.sha256"      # beside the DLL: the source it was built from
VSWHERE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"


def source_digest(folder):
    """The hash of what the build reads: src/, exports.def and LICENSE.txt, line endings as LF (a
    GitHub archive's bytes may change; the files don't)."""
    folder = Path(folder)
    files = sorted([*(folder / "src").iterdir(), folder / "exports.def", folder / "LICENSE.txt"])
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(folder).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def vcvars():
    """vcvars64.bat of the newest Visual Studio with the x64 C++ tools."""
    if VSWHERE.is_file():
        found = subprocess.run([str(VSWHERE), "-latest", "-products", "*", "-requires",
                                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                               capture_output=True, text=True).stdout.strip().splitlines()
        for place in found:
            bat = Path(place) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
            if bat.is_file():
                return bat
    raise RuntimeError("the Visual Studio C++ tools (x64) weren't found: install them to build libvmx")


def fetch(into):
    """libvmx's source at COMMIT, unpacked into `into`, checked. Returns its folder."""
    with urllib.request.urlopen(URL, timeout=60) as response:
        data = response.read()
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(into, filter="data")
    folder = next(Path(into).iterdir())
    found = source_digest(folder)
    if found != SOURCE_SHA256:
        raise RuntimeError(f"libvmx's source at {COMMIT[:7]} hashes to {found}, not the pinned {SOURCE_SHA256}")
    return folder


def compile_dll(source, out):
    """Build source/ into out/libvmx.dll with MSVC."""
    source, out = Path(source), Path(out)
    with tempfile.TemporaryDirectory(prefix="libvmx-") as tmp:
        tmp = Path(tmp)
        (tmp / "shim").mkdir()
        (tmp / "shim" / "stdalign.h").write_text("/* MSVC in C++: alignas and alignof are keywords */\n#pragma once\n")
        src = source / "src"
        flags = f'/nologo /c /O2 /std:c++17 /EHsc /MT /DNDEBUG /Brepro /I"{tmp / "shim"}"'
        script = tmp / "build.cmd"
        script.write_text("\r\n".join([
            "@echo off",
            f'call "{vcvars()}" >nul || exit /b 1',
            f'cd /d "{tmp}"',
            f'cl {flags} /arch:AVX2 "{src / "vmxcodec_avx2.cpp"}" || exit /b 1',
            f'cl {flags} "{src / "vmxcodec.cpp"}" "{src / "vmxcodec_x86.cpp"}" || exit /b 1',
            f'link /nologo /Brepro /DLL /OUT:libvmx.dll /DEF:"{source / "exports.def"}" '
            "vmxcodec.obj vmxcodec_x86.obj vmxcodec_avx2.obj || exit /b 1", ""]))
        result = subprocess.run(["cmd", "/c", str(script)], capture_output=True, text=True)
        if result.returncode or not (tmp / "libvmx.dll").is_file():
            raise RuntimeError(f"building libvmx failed:\n{result.stdout}\n{result.stderr}")
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / "libvmx.dll", out / "libvmx.dll")


def build(force=False, out=OUT):
    """libvmx.dll in `out`, built unless it's there from the pinned source. Returns its path."""
    out = Path(out)
    dll, stamp = out / "libvmx.dll", out / STAMP
    if not force and dll.is_file() and stamp.is_file() and stamp.read_text().strip() == SOURCE_SHA256:
        return dll
    if sys.platform != "win32":
        raise RuntimeError("libvmx.dll is built on Windows")
    with tempfile.TemporaryDirectory(prefix="libvmx-src-") as tmp:
        print(f"Building libvmx {COMMIT[:7]} with MSVC")
        compile_dll(fetch(tmp), out)
    stamp.write_text(SOURCE_SHA256 + "\n")
    return dll


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--force", action="store_true", help="build it again")
    args = ap.parse_args(argv)
    try:
        print(f"  {os.path.relpath(build(args.force), ROOT)}")
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
