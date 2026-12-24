"""Edit > Copy narrowed ranges (scoobiekw/MagicLumenSynth#907): every Range (Min/Max, params.py) a
patch narrows, as text, so one worth keeping can go into its module's manifest
(tools/narrowed_ranges.py lists the same from a saved patch, and writes the chosen ones).

    find(instances) -> [Narrowed, ...]     instances: [(instance id, Manifest, {float id: (lo, hi)})]
    text(found, patch name) -> str

A line for each module's parameter: what the module has, then what the patch narrows it to, the
span most of its instances have first, with how many have it and which ones differ:

    geometry scale 0.1..10 -> 1..3 (11 of 12 instances), whole range (1: geo4)

A parameter a module declares once for each of its ports or surfaces (a Mixer's Opacity) is one
line, counting each of them."""
from collections import Counter
from typing import NamedTuple

NAMED = 6               # the most instances a line names for one span


class Narrowed(NamedTuple):
    """One module's parameter that a patch narrows."""
    module: str
    version: str
    parameter: str      # its id as the manifest declares it
    full: tuple         # the module's own range
    spans: tuple        # (((lo, hi), (where, ...)), ...): each narrowed span, the commonest first
    whole: tuple        # where it has the module's whole range
    each: str           # what is counted: "instances", or "ports" or "surfaces" of them
    hosted: bool        # an imported shader's or plugin's: it has no manifest to change

    @property
    def count(self):
        return len(self.whole) + sum(len(places) for _, places in self.spans)


def declared(p):
    """The id parameter p is declared by: a port's or item's copy, its declaration's."""
    return p.port[0] if p.port else p.item[0] if p.item else p.id


def find(instances):
    """The Narrowed of a patch's `instances`, by module, then in the manifest's order."""
    places = {}             # (module, version, declared id) -> (manifest, parameter, [(where, span or None)])
    for iid, m, ranges in instances:
        for p in m.parameters:
            if p.type == "float":
                where = iid if declared(p) == p.id else f"{iid} {p.id}"
                places.setdefault((m.id, m.version, declared(p)), (m, p, []))[2].append((where, ranges.get(p.id)))
    out = []
    for (module, version, pid), (m, p, found) in places.items():
        spans = Counter(tuple(span) for _, span in found if span is not None)
        if spans:
            out.append(Narrowed(module, version, pid, tuple(p.range),
                                tuple((s, tuple(w for w, span in found if span is not None and tuple(span) == s))
                                      for s, _ in spans.most_common()),
                                tuple(w for w, span in found if span is None),
                                "ports" if p.port else p.item and "surfaces" or "instances", m.hosted))
    return sorted(out, key=lambda n: (n.module, n.version))     # stable: the manifest's order inside one


def show(span):
    """A range as a line has it: 0.1..10."""
    return "..".join(f"{v:.6g}" for v in span)


def _named(places):
    more = len(places) - NAMED
    return ", ".join(places[:NAMED]) + (f" and {more} more" if more > 0 else "")


def line(n):
    """A Narrowed as its line."""
    (first, places), *others = n.spans
    out = f"{n.module} {n.parameter} {show(n.full)} -> {show(first)} ({len(places)} of {n.count} {n.each})"
    out += "".join(f", {show(span)} ({len(where)}: {_named(where)})" for span, where in others)
    if n.whole:
        out += f", whole range ({len(n.whole)}: {_named(n.whole)})"
    return out + (" [imported: it has no manifest here]" if n.hosted else "")


def text(found, name=None):
    """What the menu copies: a heading, then a line for each of `found`. "" for none. Where a patch
    has two versions of a module, its lines say which."""
    if not found:
        return ""
    versions = Counter(module for module, _ in {(n.module, n.version) for n in found})
    lines = [line(n) + (f" [version {n.version}]" if versions[n.module] > 1 else "") for n in found]
    return "\n".join([f"Narrowed ranges in {name or 'an unsaved patch'}:", *lines]) + "\n"
