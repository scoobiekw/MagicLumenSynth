"""The names 0.3 and earlier had for what 0.4 spells the American way: `centre_x` is `center_x` now,
the module `colour_map` is `color_map`, /lumensynth/saved_colour/1 is /lumensynth/saved_color/1.

What comes in is always taken by either name:
- a parameter's and a choice's old name by its manifest ("renamed", "renamed_choices"), a module's by
  manifest.RENAMED;
- an instance of a bundled patch whose id was respelled by its old id (Host._instance: `american`);
- a patch or Group file from before by `bring_up_to_date`, which names what it says of a parameter
  (wires, Controls, performance marks, the Layout document's addresses) as it is named now.

What goes out has the 0.4 names, or with File > Settings > "Use 0.3 and earlier OSC addresses" the
old ones (`Names`): OSC feedback, the OSCQuery tree, and the TouchOSC layout exported and served, so
a controller set up for 0.3 follows the host as it did. The web controller is the app's own, so it
keeps the names of now whatever the setting.

Only the American respelling is undone: a parameter renamed for another reason has its name of now.
An instance keeps the id its patch gives it; one of a bundled patch's respelled for 0.4 says its old
id in "was".
"""
import copy
import re

from . import groups as groups_module
from . import perform as perform_module
from .manifest import RENAMED
from .manifest import ManifestError
from .messages import PREFIX
from .saved_colours import ID as SAVED
from .saved_colours import OLD_ID as OLD_SAVED

WAS = "was"                             # a bundled patch's instance's field: its id up to 0.3
LAYOUT = "controller_layout"            # controller_layout.FIELD (it imports the palette: not from here)
WORDS = (("colour", "color"), ("centre", "center"), ("analyser", "analyzer"), ("grey", "gray"))
_KEYED = ("params", "glide", "depth", "range", "mods", "performance", "on_controller")     # an instance's {parameter id: ...}
_ADDRESS = re.compile(re.escape(PREFIX) + r"/([A-Za-z0-9_]+)(?:/([A-Za-z0-9_]+))?(?:/([A-Za-z0-9_]+))?")


def american(name):
    """`name` with its British words spelled as 0.4 spells them."""
    for british, now in WORDS:
        name = name.replace(british, now)
    return name


def mentioned(edits):
    """Whether a batch of edits says any British word, so may name something as 0.3 did."""
    text = repr(edits)
    return any(british in text for british, _ in WORDS)


def respelled(pairs):
    """{name now: name up to 0.3} of `pairs` ((old, now), ...: a manifest's "renamed"), those respelled."""
    return {now: old for old, now in pairs if old != now and american(old) == now}


# ------------------------------------------------------------------ what comes in
def bring_up_to_date(doc, registry):
    """`doc` (a patch, a Group file or a copy of boxes) with every parameter it names called as its
    module calls it now: `doc` itself where nothing is old, else a copy. What it can't read (a
    module this copy hasn't, a field of another shape) is left for the loader to refuse."""
    if not isinstance(doc, dict) or not isinstance(doc.get("instances"), list):
        return doc
    old, modules = {}, False                # {instance id: {old parameter id: its id now}}
    for raw in doc["instances"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("module"), str) or not isinstance(raw.get("id"), str):
            continue
        modules = modules or RENAMED.get(raw["module"], (None, ""))[1] is None
        try:
            renamed = registry.get(raw["module"], raw.get("version")).renamed
        except (ManifestError, TypeError, AttributeError):
            continue
        if renamed:
            old[raw["id"]] = dict(renamed)
    if not old and not modules:
        return doc
    doc = copy.deepcopy(doc)
    for raw in doc["instances"]:
        if not isinstance(raw, dict):
            continue
        if isinstance(raw.get("module"), str) and RENAMED.get(raw["module"], (None, ""))[1] is None:
            raw["module"] = RENAMED[raw["module"]][0]
        names = old.get(raw.get("id")) if isinstance(raw.get("id"), str) else None
        for key in _KEYED if names else ():
            if isinstance(raw.get(key), dict):
                raw[key] = _keys(raw[key], names)
        if names and isinstance(raw.get("per_beat"), list):
            raw["per_beat"] = [names.get(p, p) if isinstance(p, str) else p for p in raw["per_beat"]]
    for wire in _dicts(doc.get("wires")):
        _pair(wire, "to", old)
    group = doc.get("group")                # a Group file's record
    for g in [*_dicts(doc.get(groups_module.FIELD)), *([group] if isinstance(group, dict) else [])]:
        for c in _dicts(g.get("controls")):
            _pair(c, "param", old)
        for p in _dicts(g.get("ports")):
            _pair(p, "port", old)
    for e in _dicts(doc.get(perform_module.FIELD)):
        _pair(e, "param", old)
    if isinstance(doc.get(LAYOUT), dict):
        pairs = {(iid, was): now for iid, names in old.items() for now, was in respelled(names.items()).items()}
        doc[LAYOUT] = _strings(doc[LAYOUT], lambda s: _layout_text(s, pairs))
    return doc


def _dicts(found):
    return [d for d in found if isinstance(d, dict)] if isinstance(found, list) else []


def _keys(d, names):
    """`d` keyed by the ids now; where it has both, the one now wins."""
    return {**{names[k]: v for k, v in d.items() if k in names}, **{k: v for k, v in d.items() if k not in names}}


def _pair(d, key, old):
    """`d[key]`, an [instance id, parameter or port id], named as now."""
    pair = d.get(key)
    if isinstance(pair, (list, tuple)) and len(pair) == 2 and isinstance(pair[0], str) and isinstance(pair[1], str):
        d[key] = [pair[0], old.get(pair[0], {}).get(pair[1], pair[1])]


def _strings(v, change):
    """The JSON value `v` with `change` made to every string in it, a dict's keys too."""
    if isinstance(v, str):
        return change(v)
    if isinstance(v, list):
        return [_strings(x, change) for x in v]
    if isinstance(v, dict):
        return {_strings(k, change): _strings(x, change) for k, x in v.items()}
    return v


def _layout_text(s, pairs):
    """A string of the Layout document with the parameters `pairs` names as now: in an address
    (/lumensynth/<instance>/<parameter>) and in a generated widget's id, which its instance and
    parameter make (<instance>_<parameter>)."""
    if s == f"{PREFIX}/{OLD_SAVED}" or s.startswith(f"{PREFIX}/{OLD_SAVED}/"):
        return s.replace(OLD_SAVED, SAVED, 1)
    join = "/" if "/" in s else "_"         # an address never by its parts' underscores: /lumensynth/key/key_colour
    for (iid, was), now in pairs.items():
        if was in s:
            s = re.sub(rf"(?<![A-Za-z0-9_])({re.escape(iid)}{join}){re.escape(was)}(?![A-Za-z0-9_])", rf"\g<1>{now}", s)
    return s


# ------------------------------------------------------------------ what goes out
class Names:
    """The names up to 0.3 of what a patch has: `address`, `message`, `text`, `tree` and `node` give
    what goes out by them. `instances`: {id: the Host's instance}; `groups`: the patch's Groups."""

    def __init__(self, instances, groups=()):
        self.ids = {SAVED: OLD_SAVED}       # an address's first part now -> up to 0.3
        self.params = {}                    # (instance id, parameter id) -> the parameter's old id
        self.choices = {}                   # (its first part, its second) now -> {choice now: its old name}
        for iid, inst in instances.items():
            was = inst.extra.get(WAS)
            if isinstance(was, str) and was != iid and american(was) == iid and was not in instances:
                self.ids[iid] = was
            for now, old in respelled(inst.manifest.renamed).items():
                self.params[iid, now] = old
            for p in inst.manifest.parameters:
                if p.renamed_choices and respelled(p.renamed_choices):
                    self.choices[iid, p.id] = respelled(p.renamed_choices)
        for g in groups:                    # a Control has its own id, and its parameter's choices
            for c in g.get("controls", []):
                found = self.choices.get(tuple(c["param"]))
                if found:
                    self.choices[g["id"], c["id"]] = found

    @classmethod
    def of(cls, host):
        """Those of the patch `host` runs."""
        return host.read(lambda: cls(dict(host.graph.instances) if host.graph else {}, groups_module.of(host.fields)))

    def _parts(self, first, second, third=None):
        """An address's parts after /lumensynth by their old names; a glide time's
        (<instance>/glide/<parameter>) has the parameter third."""
        if second == "glide" and (first, third) in self.params:
            third = self.params[first, third]
        return self.ids.get(first, first), self.params.get((first, second), second), third

    def address(self, address):
        parts = address.split("/", 5)       # "", "lumensynth", first, second, third, the rest
        if len(parts) < 3:
            return address
        first, second, third = self._parts(*(parts[2:5] + [None] * 3)[:3])
        old = [first, second, third][:len(parts) - 2]
        return "/".join(parts[:2] + old + parts[5:])

    def message(self, address, args):
        """A feedback message (address, args) by the old names; a choice's value too."""
        parts = address.split("/")
        choices = self.choices.get((parts[2], parts[3])) if len(parts) == 4 else None
        if choices:
            args = [choices.get(a, a) if isinstance(a, str) else a for a in args]
        return self.address(address), args

    def text(self, s):
        """Text of a TouchOSC layout (a tag, a message's address) by the old names: the addresses in
        it, and the choices on a line with their parameter's address (touchosc_export.CHOICE_SCRIPT's
        tag: "names <address> <choice> ...")."""
        if PREFIX + "/" not in s:
            return s
        return "\n".join(map(self._line, s.split("\n")))

    def _line(self, line):
        choices = {}
        for m in _ADDRESS.finditer(line):
            choices.update(self.choices.get((m[1], m[2]), {}))
        if choices:
            line = " ".join(choices.get(w, w) for w in line.split(" "))
        return _ADDRESS.sub(lambda m: "/".join([PREFIX, *(p for p in self._parts(*m.groups()) if p is not None)]), line)

    def node(self, n):
        """A node of a layout's tree (touchosc_wire.tree's) by the old names, a copy; its scripts,
        which take their addresses from tags and messages, are left alone."""
        def change(v):
            return self.text(v) if isinstance(v, str) else [change(x) for x in v] if isinstance(v, list) else \
                tuple(change(x) for x in v) if isinstance(v, tuple) else v
        return [n[0], n[1], [p if p[1] == "script" else change(p) for p in n[2]], change(n[3]), change(n[4]),
                [self.node(c) for c in n[5]]]

    def xml(self, xml):
        """A layout's XML by the old names: each CDATA text, as `text`."""
        return re.sub(r"(<!\[CDATA\[)(.*?)(\]\]>)", lambda m: m[1] + self.text(m[2]) + m[3], xml, flags=re.S)

    def tree(self, flat, owners=None):
        """OSCQuery's flat tree ({address: node}, oscquery.namespace's) and its owners by the old names."""
        out = {}
        for path, node in flat.items():
            parts = path.split("/")
            choices = self.choices.get((parts[2], parts[3])) if len(parts) == 4 else None
            if choices and node.get("TYPE") == "s":
                node = {**node, "VALUE": [choices.get(v, v) for v in node["VALUE"]],
                        "RANGE": [{**r, "VALS": [choices.get(v, v) for v in r["VALS"]]} for r in node["RANGE"]]}
            old = self.address(path)
            out[old] = node if old == path else {**node, "FULL_PATH": old}
        return out, {self.address(p): o for p, o in (owners or {}).items()}
