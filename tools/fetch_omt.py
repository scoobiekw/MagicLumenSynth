"""Fetch libomt, the Open Media Transport library OMT In and OMT Out use (#610), into libs/omt/.

    python tools/fetch_omt.py                    # this platform's, from the pinned release
    python tools/fetch_omt.py --zip <file.zip>   # from a copy of that release already downloaded

The app downloads libomt itself when an OMT In or OMT Out is first used (lumensynth/omt_runtime.py),
into the settings folder; nothing bundles it. This puts the same pinned release (RELEASE_URL,
refused unless its SHA-256 is SHA256) in libs/omt/<platform> beside the code instead, which running
from source also finds: the tests' real-library checks (OMT Out to OMT In over this computer) use
it, and the Windows CI job runs it. A newer release: change RELEASE, RELEASE_URL and SHA256 in
omt_runtime.py together, and check its libomt.h still matches omt_runtime's declarations.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import omt_runtime  # noqa: E402


def target(platform=None):
    return os.path.join(ROOT, "libs", "omt", omt_runtime.FILES[platform or sys.platform][1])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--zip", help="the release zip, already downloaded (still checked)")
    args = ap.parse_args(argv)
    if sys.platform not in omt_runtime.FILES:
        print(f"libomt has no release for {sys.platform}: OMT In and OMT Out won't work here", file=sys.stderr)
        return 1
    if args.zip is None:
        print(f"Downloading {omt_runtime.RELEASE_URL}")
    try:
        folder = omt_runtime.fetch(target(), zip_path=args.zip)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"libomt {omt_runtime.RELEASE} in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
