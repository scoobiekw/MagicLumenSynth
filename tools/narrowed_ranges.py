"""List the Ranges (Min/Max) a saved patch narrows, and put chosen ones in the module manifests
(scoobiekw/MagicLumenSynth#907). Edit > Copy narrowed ranges copies the same list from the open patch.

    python tools/narrowed_ranges.py my.json                                  # list them
    python tools/narrowed_ranges.py my.json --write geometry.scale           # its commonest narrowed range
    python tools/narrowed_ranges.py my.json --write geometry.scale=1..4 blur.amount     # or one you type
    python tools/narrowed_ranges.py my.json --write geometry.scale --dry-run # check it, write nothing

A range where the patch's instances have several has to be typed. Before anything is written, every
one is checked, and one refusal writes none:
- it must be inside the module's range now (only someone who has read the shader widens one);
- the default must be in it, and the manifest must still load (bends, neutral values, whole numbers);
- the low end that rests a mixed module ("rests") stays, since there it costs nothing;
- the module must be the newest version: an older one is kept unchanged for old patches.

It then names the bundled patches and built-in Groups the cut changes: values and Ranges outside
it, and modulators, whose Depth and Window are shares of the range. They aren't changed: rescale them by hand.

After 2026-12-28 a released module's range changes only in a new version of it
(docs/writing-a-module.md, "Versions and old patches"); this script doesn't make one.
Exit status: 0, or 1 when it refused.
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lumensynth import mapping  # noqa: E402
from lumensynth import narrowed_ranges  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.bundled import PATCHES_DIR  # noqa: E402
from lumensynth.group_library import BUILT_IN  # noqa: E402
from lumensynth.host import _wired  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.manifest import version_key  # noqa: E402
from lumensynth.narrowed_ranges import declared  # noqa: E402
from lumensynth.narrowed_ranges import show  # noqa: E402
from lumensynth.params import Values  # noqa: E402
from lumensynth.params import to_norm  # noqa: E402

VERSION_RULE = ("Ranges may change in place only until 2026-12-28; from then on a released module needs a new version "
                "for it (docs/writing-a-module.md).")


class Refused(ValueError):
    """A range that can't go in a manifest."""


# ---- reading a patch ----

def instances(patch, registry):
    """([(instance id, Manifest, Values)], [module ids that aren't here]) of a saved patch."""
    for versions in (patch.get("shaders") or {}).values():
        for raw in versions.values():
            try:
                registry.add(shader_sources.from_embedded(raw, ()))
            except ManifestError:
                pass                    # its instances are then listed as missing
    ins, outs = _wired(patch.get("wires", []))
    found, missing = [], []
    for raw in patch.get("instances", []):
        iid = raw.get("id")
        try:
            m = registry.get(raw.get("module"), raw.get("version"))
        except ManifestError:
            missing.append(str(raw.get("module")))
            continue
        items = mapping.items(mapping.of(raw)) if m.id == mapping.MODULE else {}
        m = m.grown(ins.get(iid, ()), outs.get(iid, ()), items)
        found.append((iid, m, Values(m, raw.get("params"), depth=raw.get("depth"), mods=raw.get("mods"),
                                     ranges=raw.get("range") if isinstance(raw.get("range"), dict) else None)))
    return found, sorted(set(missing))


# ---- choosing and checking ----

def choose(asked, found, registry):
    """{(module, parameter): (lo, hi)} of --write's words: module.parameter, or module.parameter=lo..hi.
    Raises Refused."""
    out = {}
    for word in asked:
        name, eq, span = word.partition("=")
        module, dot, pid = name.partition(".")
        if not dot:
            raise Refused(f"{word}: write module.parameter, or module.parameter=1..3")
        try:
            newest = registry.get(module)
        except ManifestError as e:
            raise Refused(f"{name}: {e}") from None
        if eq:
            ends = span.split("..")
            try:
                lo, hi = (float(v) for v in ends)
            except ValueError:
                raise Refused(f"{word}: a range is two numbers, such as 1..3") from None
            out[module, pid] = (lo, hi)
            continue
        here = [n for n in found if (n.module, n.parameter) == (module, pid)]
        if not here:
            raise Refused(f"{name}: the patch doesn't narrow it")
        if len(here) > 1 or here[0].version != newest.version:
            raise Refused(f"{name}: the patch has it at version {', '.join(n.version for n in here)}, and an old "
                          f"version is kept unchanged: type the range for {newest.version} ({name}=lo..hi)")
        if len(here[0].spans) > 1:
            raise Refused(f"{name}: its instances have several ranges "
                          f"({', '.join(show(s) for s, _ in here[0].spans)}): type one ({name}=lo..hi)")
        out[module, pid] = here[0].spans[0][0]
    return out


def number(v):
    """v as a manifest writes it: 1, 0.05."""
    return str(int(v)) if v == int(v) else repr(float(v))


def _parameters(text, raw):
    """[(start, end)] of each of the "parameters" objects in a manifest's text."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r'"parameters"\s*:\s*', text):
        if text[m.end()] != "[" or decoder.raw_decode(text, m.end())[0] != raw["parameters"]:
            continue
        spans, at = [], m.end() + 1
        for _ in raw["parameters"]:
            at = text.index("{", at)
            end = decoder.raw_decode(text, at)[1]
            spans.append((at, end))
            at = end
        return spans
    raise Refused("its manifest has no list of parameters")


def rewritten(text, pid, span):
    """A manifest's text with parameter pid's range `span`, and nothing else changed."""
    raw = json.loads(text)
    n = next((n for n, p in enumerate(raw.get("parameters", [])) if p.get("id") == pid), None)
    if n is None or raw["parameters"][n].get("type") != "float":
        raise Refused(f"its manifest has no float {pid} (the host adds Mix itself)")
    start, end = _parameters(text, raw)[n]
    new, count = re.subn(r'("range"\s*:\s*)\[[^\]]*\]', lambda m: f"{m[1]}[{', '.join(number(v) for v in span)}]",
                         text[start:end])
    out = text[:start] + new + text[end:]
    raw["parameters"][n]["range"] = list(span)
    if count != 1 or json.loads(out) != raw:
        raise Refused(f"{pid}'s range can't be found in its manifest's text: change it by hand")
    return out


def _constants(m, pid):
    """The numbers of parameter pid that module m's manifest acts on: [(what for, the number)]."""
    return ([("an input is unread", v) for p in m.inputs if p.unread and p.unread[0] == pid for v in p.unread[1:]]
            + [("it cuts", v) for q, values in m.cuts or () if q == pid for v in values]
            + [("a pass starts", v) for pre in m.prepasses for q, test, v in pre.when if q == pid and test == "above"])


def _check(module, pid, span, m):
    """Raise Refused where `span` can't be the range of m's parameter pid."""
    name = f"{module}.{pid}"
    p = next((p for p in m.parameters if p.id == pid), None)
    if p is None or p.type != "float":
        raise Refused(f"{name}: {module} has no number called {pid}")
    lo, hi = span
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        raise Refused(f"{name}: {show(span)} isn't a range, lowest first")
    if lo < p.range[0] or hi > p.range[1]:
        raise Refused(f"{name}: {show(span)} goes past the module's {show(p.range)}; this only narrows")
    if p.whole and (lo != int(lo) or hi != int(hi)):
        raise Refused(f"{name}: it takes whole numbers, not {show(span)}")
    if not lo <= p.default <= hi:
        raise Refused(f"{name}: {show(span)} leaves out its default, {p.default:g}")
    if m.rests == pid and lo != p.range[0]:
        raise Refused(f"{name}: at its low end, {p.range[0]:g}, the module rests and costs nothing: keep it")


def cut(chosen, registry, modules=MODULES_DIR):
    """({manifest path: its new text}, [notes]) for `chosen` ({(module, parameter): (lo, hi)}), each
    checked, the module loaded with them all. Writes nothing in `modules`. Raises Refused."""
    folders = {}
    for path in sorted(Path(modules).glob("*/manifest.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        folders.setdefault(raw["id"], []).append((version_key(raw["version"]), path))
    texts, notes = {}, []
    for (module, pid), span in chosen.items():
        if module not in folders:
            raise Refused(f"{module}.{pid}: {module} has no manifest here (an imported shader's or plugin's range is its own)")
        m, path = registry.get(module), max(folders[module])[1]
        _check(module, pid, span, m)
        if path not in texts:
            with open(path, encoding="utf-8", newline="") as f:     # its line ends kept
                texts[path] = f.read()
        try:
            texts[path] = rewritten(texts[path], pid, span)
        except Refused as e:
            raise Refused(f"{module}.{pid}: {e}") from None
        notes += [f"{module}.{pid}: {what} at {v:g}, which it can no longer reach"
                  for what, v in dict.fromkeys(_constants(m, pid)) if not span[0] <= v <= span[1]]
    for path, text in texts.items():
        with tempfile.TemporaryDirectory() as tmp:          # the module as it would be, loaded
            copy = Path(tmp) / path.parent.name
            shutil.copytree(path.parent, copy)
            (copy / "manifest.json").write_text(text, encoding="utf-8")
            try:
                load_manifest(copy)
            except ManifestError as e:
                raise Refused(f"{path.parent.name}: {str(e).replace(str(copy), str(path.parent))}") from None
    return texts, notes


# ---- what a cut changes ----

def _change(v, p, new):
    """What a cut of its module's range to `new` changes for parameter p of an instance's Values v: [text]."""
    was = v.range(p)
    now = max(was[0], new[0]), min(was[1], new[1])
    if now[0] >= now[1]:
        now = tuple(new)                    # its Range is all outside: ignored, as a patch loads it
    out, value, mod = [], v.targets[p.id], v.mods.get(p.id)
    if not now[0] <= value <= now[1]:
        out.append(f"value {value:g} -> {min(max(value, now[0]), now[1]):g}")
    if p.id in v.ranges and now != was:
        out.append(f"Min/Max {show(was)} -> {show(now)}")
    if mod is not None and now != was:
        swing = f"modulator swings over {show(now)}, not {show(was)}"
        if (mod.min, mod.max) == (0.0, 1.0):
            share = to_norm(p, now[1], was) - to_norm(p, now[0], was)
            swing += f" (Depth {mod.depth:g} -> {mod.depth / share:.3g} swings as far as before)"
        out.append(swing)
    depth, width = v.depths.get(p.id, 0.0), new[1] - new[0]
    if abs(depth) > width:
        out.append(f"field depth {depth:g} -> {math.copysign(width, depth):g}")
    return out


def affected(chosen, documents, modules=MODULES_DIR):
    """What `chosen` changes in `documents` ({name: a patch or Group}): [(name, [text, ...]), ...]."""
    out = []
    for name, doc in documents.items():
        registry = Registry((modules,))
        lines = [f"{iid} {p.id}: {text}" for iid, m, v in instances(doc, registry)[0]
                 for p in m.parameters
                 if (m.id, declared(p)) in chosen and m.version == registry.get(m.id).version
                 for text in _change(v, p, chosen[m.id, declared(p)])]
        if lines:
            out.append((name, lines))
    return out


def bundled(folder=PATCHES_DIR):
    """{name: document} of the patches in `folder` and the patches and Groups made in code."""
    docs = {f"patches/{p.name}": json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(folder).glob("*.json"))}
    return {**docs, "the starter rig (lumensynth/rig.py)": rig.starter(),
            **{f"built-in Group {name}": doc for name, doc in BUILT_IN.items()}}


def main(argv=None, modules=MODULES_DIR, patches=PATCHES_DIR):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("patch", help="a saved patch's file")
    ap.add_argument("--write", nargs="+", metavar="MODULE.PARAMETER[=LO..HI]", help="put these in the module manifests")
    ap.add_argument("--dry-run", action="store_true", help="with --write: check them and say what they change, write nothing")
    args = ap.parse_args(argv)
    registry = Registry((modules,))
    try:
        patch = json.loads(Path(args.patch).read_text(encoding="utf-8"))
        here, missing = instances(patch, registry)
    except (OSError, ValueError, AttributeError) as e:
        print(f"can't read {args.patch}: {e}", file=sys.stderr)
        return 1
    found = narrowed_ranges.find([(iid, m, v.ranges) for iid, m, v in here])
    if not args.write:
        print(narrowed_ranges.text(found, Path(args.patch).name) or f"{args.patch} narrows no range")
        if missing:
            print(f"Not read, as their modules aren't here: {', '.join(missing)}")
        return 0
    try:
        chosen = choose(args.write, found, registry)
        texts, notes = cut(chosen, registry, modules)
    except Refused as e:
        print(f"Refused, nothing written. {e}", file=sys.stderr)
        return 1
    changes = affected(chosen, bundled(patches), modules)           # against the ranges as they are still
    for (module, pid), span in chosen.items():
        was = next(p.range for p in registry.get(module).parameters if p.id == pid)
        print(f"{module}.{pid}: {show(was)} -> {show(span)}")
    print("\n".join(notes))
    for name, lines in changes:
        print(f"{name}:\n" + "\n".join(f"    {line}" for line in lines))
    if not changes:
        print("No bundled patch is affected.")
    if args.dry_run:
        print("Nothing written (--dry-run).")
        return 0
    for path, text in texts.items():
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        print(f"wrote {path}")
    print(f"{VERSION_RULE}\nRun the modules' tests, and play the show patch through.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
