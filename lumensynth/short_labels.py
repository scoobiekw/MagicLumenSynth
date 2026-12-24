"""Short labels (#581): the few characters a module's name gets where room is tight (a TouchOSC
tab, a slot row's name, a group's name over its controls, a Router's inputs).

Each instance, and each Group, has one. Until it is edited it is its name shortened (shortened):
what it shares in front with its Group, most of its Group's members or the patch dropped ("Side A
source 1 colour" in Side A, "Source 1 colour"; "Performance instrument: A1 Colour",
"A1 Colour"), then, longer than LONGEST, cut at a word, a number at its end kept ("UVC Camera 12",
"UVC 12"), or each word before a number made an initial ("S1 colour"). Worked out each time, not
kept, so it follows a rename. An edited one is the user's own text, kept in the instance's (or
Group's) FIELD, and stays put through renames; cleared, the field goes and it is the name
shortened again.

    {"op": "short_label", "id": "side_a_s1_color", "short_label": "A1 Col"}   (edits.py; "" or
        null: cleared). Compiles nothing; a step of the node graph's Undo, as a rename is.
    /lumensynth/<instance or Group>/short_label <text>   the same edit over OSC ("" clears), and
        its feedback: the short label as it is now, on a change, a rename and a sync.
"""
from collections.abc import Mapping
from functools import lru_cache

FIELD = "short_label"                   # an instance's (a Group's) own short label, when edited
OP = "short_label"                      # the edit (edits.py)
SUFFIX = "/short_label"                 # /lumensynth/<instance or Group>/short_label <text>
LONGEST = 12                            # a shortened name's most: a slot row's name (84 px at 12 pt), a tab
MOST = 32                               # the longest short label one can type
BRANDS = ("MagicLumenSynth", "LumenSynth")      # in front of bundled shaders' names ("LumenSynth - Spiral Bloom")
SEPARATORS = " :-·|/"                   # what may stand between a dropped prefix and the rest
CONNECTIVES = {"and", "or", "of", "the", "to", "in", "on", "with", "&", "+"}  # not left at the end


def _without(text, prefix):
    """`text` without `prefix` in front, as a word or words ("Side A" from "Side A feedback",
    not from "Side Arm"), and the separators after it; None where it isn't in front, or nothing
    would be left but a number or a letter ("Mirror 1" keeps its "Mirror", "Pattern A" its "Pattern")."""
    if not prefix or not text.lower().startswith(prefix.lower()):
        return None
    rest = text[len(prefix):]
    if not rest or rest[0] not in SEPARATORS:
        return None
    rest = rest.lstrip(SEPARATORS)
    return rest if len(rest) > 1 and not rest.split()[0].isdigit() else None


def _paired(words):
    """Each word before a number made its initial and the number: "Source 1 colour", "S1 colour"."""
    out = []
    for w in words:
        if w.isdigit() and out and out[-1].isalpha():
            out[-1] = out[-1][0].upper() + w
        else:
            out.append(w)
    return out


def shortened(name, prefixes=()):
    """_shortened's, remembered: feedback lists every short label at each change (Host.controls),
    and working each out again cost a connected controller half of each listing."""
    return _shortened(str(name), tuple(str(p or "") for p in prefixes))


@lru_cache(maxsize=4096)
def _shortened(name, prefixes):
    """`name` shortened (see the module's docstring): without `prefixes` (its Group's name, what
    its Group's members' names share in front, the patch's name) and BRANDS in front, the longest
    that is in front first, each once; then, still longer than LONGEST, cut at a word, a number or
    a letter at the end kept ("UVC 12", "Projector B"), or, with neither, each word before a
    number made an initial ("S1 colour") before it is cut. A first word longer than LONGEST is
    kept whole up to twice that."""
    text = " ".join(str(name).split())
    left = {" ".join(str(p or "").split()) for p in (*prefixes, *BRANDS)} - {""}
    while True:
        cut = max(((p, _without(text, p)) for p in left), key=lambda c: (c[1] is not None, len(c[0])), default=None)
        if cut is None or cut[1] is None:
            break
        left.discard(cut[0])
        text = cut[1][:1].upper() + cut[1][1:]
    if len(text) <= LONGEST:
        return text
    words = text.split()
    last = words[-1]
    tail = [words.pop()] if len(words) > 1 and (last.isdigit() or (len(last) == 1 and last.isalpha())) else []
    if not tail:
        words = _paired(words)
    room = LONGEST - sum(len(w) + 1 for w in tail)
    kept = [words[0][:2 * LONGEST]]
    for w in words[1:]:
        if len(" ".join(kept + [w])) > room:
            break
        kept.append(w)
    while len(kept) > 1 and kept[-1].lower() in CONNECTIVES:
        kept.pop()
    return " ".join(kept + tail)


def own(record):
    """The short label an instance's (or Group's) dict was given, or None: its name shortened."""
    text = record.get(FIELD) if isinstance(record, dict) else None
    return text if isinstance(text, str) and text.strip() else None


def _shared(names):
    """The words that most of `names` (two or more, over half of them) start with: "FX loop" of "FX
    loop colour", "FX loop preset" and "Watercolour 1", so an effect swapped in under a name of
    its own leaves the others' labels as they were."""
    words = [str(n).split() for n in names]
    same = []
    while True:
        after = [w[len(same)] for w in words if len(w) > len(same)]
        most = max(after, key=lambda x: sum(x.lower() == y.lower() for y in after), default=None)
        alike = [w for w in words if len(w) > len(same) and most is not None and w[len(same)].lower() == most.lower()]
        if len(alike) < 2 or 2 * len(alike) <= len(names):
            return " ".join(same)
        words = alike
        same.append(most)


def _prefixes(iid, boxes, groups, patch_name, shared):
    """What an instance's name drops in front: its Group's name and what its members share
    (`shared`, {Group id: that}), or, in none, the Groups' names (a Bus router feeding one, "Side A
    source 1"); and the patch's name."""
    group = next((g for g in groups if isinstance(g, dict) and iid in g.get("members", [])), None)
    if group is None:
        return (*(g.get("name") for g in groups if isinstance(g, dict)), patch_name)
    if group["id"] not in shared:
        shared[group["id"]] = _shared([boxes[m][0] or m for m in group.get("members", []) if m in boxes])
    return group.get("name"), shared[group["id"]], patch_name


def label(iid, boxes, groups=(), patch_name=None, shared=None):
    """The short label of `iid`, an instance or a Group: its own, else its name shortened.
    `boxes`: the patch's instances, {id: (name, its dict or its extra fields)} (of_patch,
    of_instances); `groups`: the patch's Groups (groups.of); `shared`: a dict kept between calls
    on one patch, to work out what each Group's members share once. None for neither."""
    for g in groups:
        if isinstance(g, dict) and str(g.get("id", "")).lower() == str(iid).lower():
            return own(g) or shortened(g.get("name") or g["id"], (patch_name,))
    if iid not in boxes:
        return None
    name, record = boxes[iid]
    return own(record) or shortened(name or iid, _prefixes(iid, boxes, groups, patch_name, {} if shared is None else shared))


def labels(boxes, groups=(), patch_name=None):
    """{id: its short label} for every instance in `boxes` and every Group (label's)."""
    out, shared = {}, {}
    groups = [g for g in groups if isinstance(g, dict)]
    owner = {m: [g] for g in groups for m in g.get("members", [])}
    for iid, (name, record) in boxes.items():
        out[iid] = own(record) or shortened(name or iid, _prefixes(iid, boxes, owner.get(iid, groups), patch_name, shared))
    for g in groups:
        if isinstance(g, dict):
            out[g["id"]] = own(g) or shortened(g.get("name") or g["id"], (patch_name,))
    return out


def of_patch(patch):
    """label()'s boxes from a patch dict."""
    return {raw["id"]: (raw.get("name") or raw["id"], raw) for raw in patch.get("instances", [])}


class _Instances(Mapping):
    """label()'s boxes read from the graph's instances as asked for, not copied."""

    def __init__(self, instances):
        self.instances = instances

    def __getitem__(self, iid):
        inst = self.instances[iid]
        return inst.name or iid, inst.extra

    def __iter__(self):
        return iter(self.instances)

    def __len__(self):
        return len(self.instances)


def of_instances(instances):
    """label()'s boxes from the graph's instances ({id: graph.Instance})."""
    return _Instances(instances)


def in_patch(patch, iid):
    """The short label of the instance or Group `iid` in `patch` (a patch dict), or None."""
    return label(iid, of_patch(patch), patch.get("groups") or [], patch.get("name"))


def text(value):
    """An edit's short label: its text, spaces tidied, or None (cleared: "" or null). Raises
    ValueError for one that isn't text or is longer than MOST."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"a short label is text, not {value!r}")
    value = " ".join(value.split())
    if len(value) > MOST:
        raise ValueError(f"a short label is at most {MOST} characters, not {len(value)}")
    return value or None


def apply(record, edit):
    """short_label on an instance's (or Group's) dict: its own set, or cleared."""
    value = text(edit.get(FIELD))
    if value is None:
        record.pop(FIELD, None)
    else:
        record[FIELD] = value
