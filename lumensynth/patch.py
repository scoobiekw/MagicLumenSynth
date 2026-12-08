"""Patch files and the starter patch.

A patch is JSON (format PATCH_FORMAT); the Host reads and writes it (host.py's docstring has
the fields). Files are written atomically, so a crash mid-save never leaves half a patch.
"""
import copy
import json
import os
import sys
from pathlib import Path

PATCH_FORMAT = 1

# a new patch: two Patterns' phases into Interference's beams, so it plays fringes at once, and
# Interference's picture into an Output (Spout Out here; starter() makes it Syphon Out on a Mac).
STARTER_PATCH = {
    "format": PATCH_FORMAT,
    "stage_white": 5200.0,
    "clock": {"priority": ["pulse", "resolume", "rtpmidi", "usb_midi", "tap"], "beats_per_bar": 4},
    "instances": [
        {"id": "interference1", "module": "interference", "name": "Interference", "seed": 3,
         "params": {"fringe_spacing": 2.0}},
        {"id": "pattern1", "module": "pattern", "name": "Pattern A", "seed": 1,
         "params": {"pattern": "lines", "spacing": 0.02}},
        {"id": "pattern2", "module": "pattern", "name": "Pattern B", "seed": 2,
         "params": {"pattern": "lines", "spacing": 0.02, "angle": 4.0}},
        {"id": "output1", "module": "spout_out", "name": "Output", "seed": 4,
         "params": {"sender": "Magic LumenSynth"}}],
    "wires": [{"from": ["pattern1", "phase"], "to": ["interference1", "beam_a"]},
              {"from": ["pattern2", "phase"], "to": ["interference1", "beam_b"]},
              {"from": ["interference1", "picture"], "to": ["output1", "picture"]}],
}


def starter(platform=None):
    """A fresh copy of the starter patch, sending over Syphon on macOS (platform defaults to
    sys.platform) and Spout elsewhere."""
    patch = copy.deepcopy(STARTER_PATCH)
    if (platform or sys.platform) == "darwin":
        for inst in patch["instances"]:
            if inst["module"] == "spout_out":
                inst["module"] = "syphon_out"
    return patch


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
