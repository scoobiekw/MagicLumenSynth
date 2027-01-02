"""MagicLumenSynth's entry point for its PyInstaller builds (build_lumensynth.bat,
build_lumensynth_mac.sh): the same as `python -m lumensynth`, or a Full Screen's window in a
process of its own (lumensynth/full_screen_window.py), which the app starts."""
import sys

if __name__ == "__main__" and sys.argv[1:2] == ["--full-screen-window"]:
    from lumensynth import full_screen_window
    from lumensynth import process_end
    process_end.run(lambda: full_screen_window.main(sys.argv[2:]))

from lumensynth import ffgl  # noqa: E402
from lumensynth import process_end  # noqa: E402
from lumensynth.__main__ import main  # noqa: E402

if __name__ == "__main__":
    process_end.run(main, before=(ffgl.Library.deinitialise_all,))
