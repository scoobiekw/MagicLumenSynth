"""MagicLumenSynth's entry point for its PyInstaller builds (build_lumensynth.bat,
build_lumensynth_mac.sh): the same as `python -m lumensynth`."""
import sys

from lumensynth.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
