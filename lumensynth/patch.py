"""Patch files (the starter patch, the rig, is rig.py's).

A patch is JSON (format PATCH_FORMAT); the Host reads and writes it (host.py's docstring has
the fields). Files are written atomically, so a crash mid-save never leaves half a patch.
"""
import itertools
import json
import os
from pathlib import Path

from .background import give_way

PATCH_FORMAT = 5                # 2: modulators ("mods"); 3: the pane layout ("layout"); 4: Followers;
                                # 5: Groups ("groups", groups.py); older still open


def read(path):
    """The patch in a file. Raises ValueError (not a patch: bad JSON or not an object) or
    OSError."""
    with open(path, encoding="utf-8") as f:
        patch = json.load(f)
    if not isinstance(patch, dict):
        raise ValueError(f"{path} isn't a patch (a JSON object)")
    return patch


PIECES = 500                    # of a patch's JSON written at a time


def write(path, patch):
    """Write a patch to a file atomically (via path.tmp), a few pieces of it at a time: a big patch's JSON is
    tens of milliseconds of Python (indented, it isn't the C encoder's), a second after any control moved."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        pieces = json.JSONEncoder(indent=2).iterencode(patch)
        while some := "".join(itertools.islice(pieces, PIECES)):
            give_way()
            f.write(some)
    os.replace(tmp, path)
