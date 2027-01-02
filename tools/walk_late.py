"""TRIAL (docs/research/rust-walk-trial.md): late frames on one walk. tools/fader_sweep.py, which counts them, on the
walk of --level (kept_params.LEVEL) and, with --compiled <folder>, the modules compiled there.

    python tools/walk_late.py --level 6 --compiled build/both --fps 60 --part 5 --json out.json

It has no display in it: no Full Screen is opened, so a frame shown late or twice by the display isn't seen here."""
import sys

from walk_times import fs       # (it reads --compiled from the command line before anything imports lumensynth)
from walk_times import kept_params


def main():
    argv = sys.argv[1:]
    for name in ("--compiled", "--level"):
        if name in argv:
            at = argv.index(name)
            value = argv[at + 1]
            del argv[at:at + 2]
            if name == "--level":
                kept_params.LEVEL = int(value)
    return fs.main(argv)


if __name__ == "__main__":
    sys.exit(main())
