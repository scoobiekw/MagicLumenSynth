"""Short labels (#581): the few characters a module's name gets where room is tight (a TouchOSC
tab, a slot row's name, a group's name over its controls, a Router's inputs).

Each instance, and each Group, has one. Until it is edited it is its name shortened (shortened):
what it shares in front with its Group, its Group's other members or the patch dropped ("Side A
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
    would be left but a number ("Mirror 1" keeps its "Mirror")."""
    if not prefix or not text.lower().startswith(prefix.lower()):
        return None
    rest = text[len(prefix):]
    if not rest or rest[0] not in SEPARATORS:
        return None
    rest = rest.lstrip(SEPARATORS)
    return rest if rest and not rest.split()[0].isdigit() else None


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
    """`name` shortened (see the module's docstring): without each of `prefixes` (its Group's
    name, what its Group's members' names share in front, the patch's name) and BRANDS in front;
    then, still longer than LONGEST, cut at a word, a number at the end kept ("UVC 1"), or, with
    none, each word before a number made an initial ("S1 colour") before it is cut. A first word
    longer than LONGEST is kept whole up to twice that."""
    text = " ".join(str(name).split())
    for prefix in (*prefixes, *BRANDS):
        rest = _without(text, " ".join(str(prefix or "").split()))
        if rest is not None:
            text = rest[:1].upper() + rest[1:]
    if len(text) <= LONGEST:
        return text
    words = text.split()
    tail = [words.pop()] if len(words) > 1 and words[-1].isdigit() else []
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
    """The words that all `names` (two or more) start with: "FX loop" of "FX loop colour" and
    "FX loop preset"."""
    words = [str(n).split() for n in names]
    if len(words) < 2:
        return ""
    same = []
    while all(len(w) > len(same) for w in words) and len({w[len(same)].lower() for w in words}) == 1:
        same.append(words[0][len(same)])
    return " ".join(same)


def label(iid, boxes, groups=(), patch_name=None):
    """The short label of `iid`, an instance or a Group: its own, else its name shortened.
    `boxes`: the patch's instances, {id: (name, its dict or its extra fields)} (of_patch,
    of_instances); `groups`: the patch's Groups (groups.of). None for neither."""
    for g in groups:
        if isinstance(g, dict) and str(g.get("id", "")).lower() == str(iid).lower():
            return own(g) or shortened(g.get("name") or g["id"], (patch_name,))
    if iid not in boxes:
        return None
    name, record = boxes[iid]
    if own(record):
        return own(record)
    group = next((g for g in groups if isinstance(g, dict) and iid in g.get("members", [])), None)
    if group is None:                       # in none: a Group's name it starts with (a Bus router feeding one)
        named = sorted((str(g.get("name") or "") for g in groups if isinstance(g, dict)), key=len, reverse=True)
        front = next((n for n in named if _without(" ".join(str(name).split()), " ".join(n.split()))), None)
        return shortened(name or iid, (front, patch_name))
    siblings = _shared([boxes[m][0] or m for m in group.get("members", []) if m in boxes])
    return shortened(name or iid, (group.get("name"), siblings, patch_name))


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
