"""Fetch libomt, the Open Media Transport library OMT In and OMT Out use (#610), into libs/omt/.

    python tools/fetch_omt.py                    # this platform's, from the pinned release
    python tools/fetch_omt.py --all              # Windows's and macOS's (both builds')
    python tools/fetch_omt.py --zip <file.zip>   # from a copy of that release already downloaded

It downloads libomtnet's binaries release that lumensynth/omt_runtime.py pins (RELEASE_URL), refuses
it unless its SHA-256 is the pinned one (SHA256), and takes out of it libomt for Windows x64
(libs/omt/windows), or libomt and libvmx for macOS (libs/omt/macos: universal, arm64 and x86_64),
with the licence (LICENSE.txt). Windows's libvmx.dll isn't the release's (built with Intel's
compiler, so carrying Intel's runtime): tools/build_libvmx.py builds it from source with MSVC,
which this runs on Windows. Running from source finds them there; build_lumensynth.bat and
build_lumensynth_mac.sh run this and bundle them. A newer release: change RELEASE, RELEASE_URL and
SHA256 together, and check its libomt.h still matches omt_runtime's declarations.
"""
import argparse
import hashlib
import os
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import build_libvmx  # noqa: E402
from lumensynth import omt_runtime  # noqa: E402

LICENSE = "LICENSE.txt"
BUILT_HERE = {("win32", "libvmx.dll")}     # not taken from the release: build_libvmx.py builds it


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, path):
    with urllib.request.urlopen(url, timeout=60) as response, open(path, "wb") as f:
        while block := response.read(1 << 20):
            f.write(block)


def extract(zip_path, platforms, out=os.path.join(ROOT, "libs", "omt")):
    """Take each platform's libomt and libvmx, and the licence, out of the release zip into
    out/<folder>. Returns the files written."""
    written = []
    with zipfile.ZipFile(zip_path) as z:
        for platform in platforms:
            inside, folder, names = omt_runtime.FILES[platform]
            target = os.path.join(out, folder)
            os.makedirs(target, exist_ok=True)
            taken = [n for n in names if (platform, n) not in BUILT_HERE]
            for member, name in [(f"{inside}/{n}", n) for n in taken] + [(LICENSE, LICENSE)]:
                path = os.path.join(target, name)
                with z.open(member) as src, open(path, "wb") as dst:
                    dst.write(src.read())
                written.append(path)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true", help="Windows's and macOS's, not only this platform's")
    ap.add_argument("--zip", help="the release zip, already downloaded (still checked)")
    args = ap.parse_args(argv)
    platforms = list(omt_runtime.FILES) if args.all else [sys.platform]
    if any(p not in omt_runtime.FILES for p in platforms):
        print(f"libomt has no release for {sys.platform}: OMT In and OMT Out won't work here", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = args.zip
        if zip_path is None:
            zip_path = os.path.join(tmp, "omt.zip")
            print(f"Downloading {omt_runtime.RELEASE_URL}")
            download(omt_runtime.RELEASE_URL, zip_path)
        found = sha256(zip_path)
        if found != omt_runtime.SHA256:
            print(f"Refused: {zip_path} has SHA-256 {found}, not the pinned {omt_runtime.SHA256}", file=sys.stderr)
            return 1
        for path in extract(zip_path, platforms):
            print(f"  {os.path.relpath(path, ROOT)}")
    if "win32" in platforms:
        if sys.platform != "win32":
            print("libvmx.dll is built on Windows: run this there for the Windows build", file=sys.stderr)
            return 1
        try:
            print(f"  {os.path.relpath(build_libvmx.build(), ROOT)}")
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
    print(f"libomt {omt_runtime.RELEASE} is in libs/omt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
