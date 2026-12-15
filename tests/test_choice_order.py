"""A choice parameter's value travels as its index in the manifest's "choices": to the shader as
an int uniform (graph.py), over OSC by index and on a MIDI controller as a position across the
range. Patches keep the name, so they survive any change, but a choice moved, removed or added
in the middle changes what every later index means. So a choice list may only grow at its end.

`choice_order.json` holds every bundled module's choice lists as they are. A new choice goes on
the end of its list, here and in the manifest; a change to this file other than an appended
choice, or a new module or parameter, is the thing a reviewer should question. A choice renamed in
place keeps its index, and its manifest's "renamed_choices" keeps its old name loading (the
Viewer's last_preview, now selected: MagicLumenSynth#405)."""
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWN = os.path.join(ROOT, "tests", "choice_order.json")


def _choices_now():
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "lumensynth", "modules", "*", "manifest.json"))):
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        for p in m.get("parameters", []):
            if "choices" in p:
                out.setdefault(m["id"], {})[p["id"]] = list(p["choices"])
    return out


def test_choice_lists_only_grow_at_their_end():
    with open(KNOWN, encoding="utf-8") as f:
        known = json.load(f)
    now = _choices_now()
    problems = []
    for module, params in now.items():
        for param, choices in params.items():
            before = known.get(module, {}).get(param)
            where = f"{module}.{param}"
            if before is None:
                problems.append(f"{where} is new: add it to tests/choice_order.json as {json.dumps(choices)}")
            elif choices[:len(before)] != before:
                problems.append(f"{where} changed its existing choices {before} -> {choices}: "
                                "put them back in order and add new ones at the end")
            elif len(choices) > len(before):
                problems.append(f"{where} has new choices {choices[len(before):]} at its end: "
                                "add them to tests/choice_order.json")
    for module, params in known.items():
        for param in params:
            if param not in now.get(module, {}):
                problems.append(f"{module}.{param} has no choice parameter any more: remove it from tests/choice_order.json")
    assert not problems, "\n".join(problems)
