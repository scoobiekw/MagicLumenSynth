"""This computer's camera, NDI and PTZ settings, kept for the bundled patches (local builds only).

A bundled patch opens as it ships: cameras "any", no PTZ address. Testing one means setting the same
camera, NDI source and PTZ address every time it is opened again. So before another patch loads, what
the running one says of its devices (KEPT) is kept in the settings folder (device_settings.json), by
the bundled patch's name and the instance, where it differs from the patch as it ships; opening that
bundled patch puts it back. A setting put back to the patch's own is forgotten. Nothing is written into
the patches, so no build carries anyone's device names or addresses.

Only in a local build (local_build()): running from source, or an exe built with build_lumensynth.bat,
which puts MARKER in it unless LUMENSYNTH_RELEASE is set, as release.ps1 sets it. A release opens the
bundled patches as they ship.
"""
import json
import logging
import os
import sys

from . import bundled
from .ptz import PROFILE_FIELD
from .store import read_json
from .store import write_json

log = logging.getLogger(__name__)

FILE = "device_settings.json"
MARKER = "local_build.txt"          # in an exe's folder of files: built here, not a release
# module: the parameters kept: which device it is and how it is opened, never where a camera points
KEPT = {"camera_in": ("device", "size", "fps", "decoder", "format", "keep_open"),
        "ndi_in": ("source", "bandwidth", "keep_open"),
        "ptz": ("address", "profile", "command_rate", "max_speed")}
FIELDS = {"ptz": ("range", PROFILE_FIELD)}      # and the instance's fields: a PTZ's limits (Min/Max), its profile
UNSET = {("ptz", "address"): ("none", "")}      # values that say nothing is set: never kept over the patch's


def local_build():
    """Whether this is a local build: running from source, or an exe with MARKER in it."""
    if not getattr(sys, "frozen", False):
        return True
    return os.path.isfile(os.path.join(getattr(sys, "_MEIPASS", ""), MARKER))


def _read(folder):
    try:
        found = read_json(os.path.join(folder, FILE), {})
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _devices(patch):
    return {i["id"]: i for i in patch.get("instances", []) if i.get("module") in KEPT}


def _changed(ships, now, default):
    """What instance `now` has set of its device that `ships`, the bundled patch's, doesn't."""
    module, out = now["module"], {}
    was, params = ships.get("params") or {}, now.get("params") or {}
    changed = {p: params[p] for p in KEPT[module] if p in params and params[p] != was.get(p, default(module, p))
               and params[p] not in UNSET.get((module, p), ())}
    if changed:
        out["params"] = changed
    for f in FIELDS.get(module, ()):
        if now.get(f) and now[f] != ships.get(f):
            out[f] = now[f]
    return out


def remember(folder, patch, default):
    """Keep the devices of the running `patch` (Host.patch()'s) if it is a bundled one; `default`:
    (module, parameter) -> the parameter's default. An instance gone from it keeps what it had."""
    name = patch.get("name")
    if name not in bundled.names():
        return
    ships, everything = _devices(bundled.read(name)), _read(folder)
    kept = everything.get(name) if isinstance(everything.get(name), dict) else {}
    after = dict(kept)
    for iid, now in _devices(patch).items():
        if iid in ships and ships[iid]["module"] == now["module"]:
            found = _changed(ships[iid], now, default)
            if found:
                after[iid] = {"module": now["module"], **found}
            else:
                after.pop(iid, None)
    if after != kept:
        write_json(os.path.join(folder, FILE), {**{k: v for k, v in everything.items() if k != name},
                                                **({name: after} if after else {})})


def restore(folder, patch):
    """The bundled `patch` (bundled.read's own copy) with the devices kept for it put back."""
    kept = _read(folder).get(patch.get("name"))
    for iid, inst in _devices(patch).items():
        mine = kept.get(iid) if isinstance(kept, dict) else None
        if not isinstance(mine, dict) or mine.get("module") != inst["module"]:
            continue
        if isinstance(mine.get("params"), dict):
            inst["params"] = {**(inst.get("params") or {}),
                              **{p: v for p, v in mine["params"].items() if p in KEPT[inst["module"]]}}
        for f in FIELDS.get(inst["module"], ()):
            if isinstance(mine.get(f), dict):
                inst[f] = json.loads(json.dumps(mine[f]))
    return patch
