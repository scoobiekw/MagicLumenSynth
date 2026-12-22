"""MagicLumenSynth's entry point for its PyInstaller builds (build_lumensynth.bat,
build_lumensynth_mac.sh): the same as `python -m lumensynth`."""
from lumensynth import ffgl
from lumensynth import process_end
from lumensynth.__main__ import main

if __name__ == "__main__":
    process_end.run(main, before=(ffgl.Library.deinitialise_all,))
