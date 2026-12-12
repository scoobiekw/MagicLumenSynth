"""Patch files (the starter patch, the rig, is rig.py's).

A patch is JSON (format PATCH_FORMAT); the Host reads and writes it (host.py's docstring has
the fields). Files are written atomically, so a crash mid-save never leaves half a patch.
"""
import json
import os
from pathlib import Path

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


def write(path, patch):
    """Write a patch to a file atomically (via path.tmp)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(patch, f, indent=2)
    os.replace(tmp, path)
