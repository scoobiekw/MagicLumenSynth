"""The cue lists (scoobiekw/MagicLumenSynth#980, #982, #994; docs/adr/0020, 0021): Media played one after
another, from outside them. Their first use is an intro that plays once and runs straight into a loop.

The patch's "cue_lists" field holds its cue lists, the Master list first:
    [{"id": 1, "cues": [{"id": 1, "media": "media1", "end": "next"},
                        {"id": 2, "media": "media2", "end": "loop", "name": "Loop"}]},
     {"id": 2, "name": "Logo", "cues": [{"id": 3, "media": "media3", "router": "router2", "end": "hold"}]}]
A list's id is its own among the lists, a cue's among all the patch's cues; a rename or a move changes
neither. Of a cue:
- media: the instance id of the Media it plays;
- router: the instance id of the Bus router it plays on, once one was picked (scoobiekw/MagicLumenSynth#995).
  Without it that is the only one its Media's wires reach; a cue with several to pick from, or with
  one picked that its Media isn't wired to, plays and cuts nothing, and the pane says so;
- end: what happens at the end of the clip (ENDS): the "next" cue starts, it goes round ("loop"),
  or it stays on its last frame ("hold", as "next" does on the last cue);
- name: what the Cues pane calls it, if not its Media's name.
A patch without the field has no cues; one list with no cues and no name takes the field away.

Lists are to nest, a cue playing another list (scoobiekw/MagicLumenSynth#998). So that a patch made by a
version that can do that isn't spoiled here, what this one doesn't know is kept as it came: a cue
that plays no Media (Go passes over it), another `end` (held) and any other key. The field was a flat
"cues" list in the test builds of 2026-12-31: one is read as the Master list.

Lists run side by side: each has its own Place and at most one cue running, and its Go and Back never
leave it. Launching a list starts its first cue, and moves no other list's Place. They have no part in
the modules. They work them as a hand would, through what they already have: a Media's `loop`,
`off_air` and Restart, and the `program` of its Bus router (cue_deck.py):
- a cue starting plays its Media from its start and cuts its Bus router to it on that same frame, not
  waiting for the Bus router's quantize. It cuts no other, and changes no Matrix on the way: the input
  is the one a Matrix output brings the clip to at that moment, and where none does nothing is cut;
- the next cue's Media of every list waits off air at its first frame, already decoded (off_air
  "stop"), and so does one a list has left; but never one that another list is playing;
- a Bus router cut by hand to an input that a cue of the Master list plays (its button, on the page or
  a controller) starts that cue, unless it is on already: so an intro's button launches the intro and
  what follows it;
- "next" starts the next cue on the frame its clip's time is up, so no frame is missed or held. It
  waits, on the last frame, while the next Media can't show anything (its file is missing, or still
  opening), and while the cue isn't on Program: a list never takes Program back from the operator.

The operator's side, each also over OSC. The first five mean the Master list, and start any cue:
    /lumensynth/cues/go            start the next cue (at the end of the list: nothing)
    /lumensynth/cues/back          start the one before
    /lumensynth/cues/goto <n>      start cue n, 1 the first
    /lumensynth/cues/reset         the next Go starts the first cue; what is on screen stays
    /lumensynth/cues/start <id>    start the cue with that id, in whichever list and place it now is: what
                                   a cue's own MIDI button learns, so moving it changes nothing
    /lumensynth/cues/list/<id>/launch, /go, /back, /reset     the same of the list with that id; launch
                                   starts its first cue
Feedback sends /lumensynth/cues/current and /next, the Master list's cues' places in it (0: none).

Which cue is running isn't saved: a patch opens with none, and Go starts the first.

The edit ops (edits.py; they compile nothing, one step of Undo each):
    {"op": "set_cues", "lists": [...]}     every list, whole, as they are to be; a list or a cue without an
                                           id is new. The Master list stays first
    {"op": "make_master", "id": 2}         put that list first: what alone changes which is the Master list
"""
import copy

from .manifest import ManifestError
from .messages import first_number
from .messages import number

FIELD = "cue_lists"                 # the patch's field
OLD_FIELD = "cues"                  # and what it was: the one list, flat
ID = "cues"                         # the id the host's addresses take
ADDRESS = "/lumensynth/cues/"
LIST_ADDRESS = ADDRESS + "list/{list}/{word}"       # one list's own, by its id
SET, MAKE_MASTER = "set_cues", "make_master"
OPS = (SET, MAKE_MASTER)
LABELS = {SET: "Change the cues", MAKE_MASTER: "Make master"}       # the steps of Undo
INSTANCES = ("media", "router")     # a cue's keys that name an instance
ENDS = ("next", "loop", "hold")
END_NAMES = {"next": "Next cue", "loop": "Loop", "hold": "Hold last frame"}     # as the pane lists them
TRIGGERS = {"go": "Go", "back": "Back", "reset": "Reset"}                       # what a list is worked by
LAUNCH = "launch"                   # and, by its own address, started at its first cue
LIST_TRIGGERS = {LAUNCH: "Launch", **TRIGGERS}
START = "start"                     # the Trigger of one cue, fired with its id
MAX_LISTS, MAX_CUES = 50, 500       # a patch's: the cues of all its lists together
UNKNOWN = "Made by a newer version: kept in the patch, but not played here"     # the pane's word for a cue it can't play


# ---------------------------------------------------------------- the patch
def lists(patch):
    """The patch's cue lists, as they are saved; [] when it has none."""
    found, old = patch.get(FIELD), patch.get(OLD_FIELD)
    if isinstance(found, list):
        return [x for x in found if isinstance(x, dict) and isinstance(x.get("cues"), list)]
    return [{"id": 1, "cues": old}] if isinstance(old, list) and old else []


def shown(patch):
    """The lists as the Cues pane shows them: the Master list is there before it has a cue."""
    return lists(patch) or [{"id": 1, "cues": []}]


def plays(cue):
    """Whether this version can play `cue`: one of a Media."""
    return isinstance(cue.get("media"), str)


def _named(item):
    """A copy of a list or a cue with its name trimmed, or without one that says nothing."""
    out = copy.deepcopy(item)
    name = out.pop("name", None)
    if isinstance(name, str) and name.strip():
        out["name"] = name.strip()
    return out


def _with(listed, cues):
    """The list `listed` (a copy) with the cues `cues`."""
    return {**_named({k: v for k, v in listed.items() if k != "cues"}), "cues": cues}


def _read(cue):
    """One cue as the patch keeps it (a copy), or None if it isn't one."""
    if not isinstance(cue, dict) or ("media" in cue and not plays(cue)) or not (set(cue) - {"id", "name"}):
        return None
    out = _named(cue)
    if plays(out) and not (isinstance(out.get("router"), str) and out["router"]):
        out.pop("router", None)
    return out


def _whole(n):
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def _number(items):
    """Give each of `items` an id (a whole number) no other has: one without, or with another's, gets a
    new one."""
    taken, new = set(), []
    for item in items:
        if not _whole(item.get("id")) or item["id"] in taken:
            new.append(item)
        else:
            taken.add(item["id"])
    for n, item in enumerate(new, max(taken, default=0) + 1):
        item["id"] = n


def _keep(patch, found):
    """Put the lists `found` in `patch`, numbered; one list with no cues, and nothing else said of it, is
    no field."""
    patch.pop(OLD_FIELD, None)
    patch.pop(FIELD, None)
    if len(found) > 1 or any(x["cues"] or set(x) - {"id", "cues"} for x in found):
        _number(found)
        _number([c for x in found for c in x["cues"]])
        patch[FIELD] = found


def apply(patch, edit, find_instance):
    """Apply one of OPS to `patch` (edits.apply's: its own dict, not its values). Raises ManifestError."""
    had = lists(patch)
    if edit["op"] == MAKE_MASTER:
        at = next((n for n, x in enumerate(had) if x.get("id") == edit.get("id")), None)
        if at is None:
            raise ManifestError(f"no cue list {edit.get('id')!r} in the patch")
        _keep(patch, copy.deepcopy([had[at], *had[:at], *had[at + 1:]]))
        return
    given = edit.get("lists")
    if not isinstance(given, list) or not all(isinstance(x, dict) and isinstance(x.get("cues"), list) for x in given):
        raise ManifestError("the cue lists are a list of them, each with its cues")
    if len(given) > MAX_LISTS or sum(len(x["cues"]) for x in given) > MAX_CUES:
        raise ManifestError(f"a patch has at most {MAX_LISTS} cue lists, and {MAX_CUES} cues in them all")
    if had and given and given[0].get("id") != had[0].get("id"):
        raise ManifestError("the Master list stays first: only Make master puts another list there")
    was = {c["id"]: c for x in had for c in x["cues"] if isinstance(c, dict) and _whole(c.get("id"))}
    _keep(patch, [_with(x, [_checked(patch, cue, was, find_instance) for cue in x["cues"]]) for x in given])


def _checked(patch, cue, was, find_instance):
    """One cue of an edit as the patch keeps it. `was`: the patch's cues until then, by id."""
    read = _read(cue)
    if read is None or not (plays(read) and read.get("end") in ENDS or _same(read, was.get(read.get("id")))):
        raise ManifestError(f"a cue is a Media and what happens at its end ({', '.join(ENDS)}), not {cue!r}")
    if plays(read):
        read.update({key: find_instance(patch, read[key]) for key in INSTANCES if key in read})
    return read


def _same(cue, was):
    """Whether `cue` is the patch's cue `was` but for its name: then it may hold what this version doesn't know."""
    return was is not None and {**cue, "name": ""} == {**was, "name": ""}


def prune(patch):
    """Keep the cues in step with the patch's instances (after every edit batch, and when a patch
    loads): one that isn't a cue, or whose Media went, goes. One whose Bus router went stays, with
    none picked."""
    if FIELD not in patch and OLD_FIELD not in patch:
        return patch
    here = {i["id"] for i in patch.get("instances", [])}
    found = [_with(x, [c for c in map(_read, x["cues"]) if c is not None and (not plays(c) or c["media"] in here)])
             for x in lists(patch)]
    for cue in (c for x in found for c in x["cues"] if plays(c)):
        if cue.get("router") not in here:
            cue.pop("router", None)
    _keep(patch, found)
    return patch


def rename(found, old, new):
    """The cue lists `found` (a copy) with instance id `old` renamed `new`."""
    return [{**x, "cues": [{**c, **{key: new for key in INSTANCES if c.get(key) == old}} for c in x["cues"]]} for x in found]


def label(edits):
    """The undo label of a batch that changes the cue lists (graph_history.label), or None for another."""
    return next((text for op, text in LABELS.items() if edits and all(e.get("op") == op for e in edits)), None)


# ---------------------------------------------------------------- running them
class CueList:
    """One list's Place: which of its cues is running, and when the next starts. Its `cues` are the
    patch's, handed in each time. CueLists keeps one for every list."""

    def __init__(self):
        self.left = None            # the Media it left on this frame, to line up again
        self.reset()

    def reset(self):
        """None running: the next Go starts the first cue."""
        self.current = None         # the running cue's id
        self.playing = None         # the Media it started: the cue may be given another while it runs
        self.where = (None, None)   # and the Bus router and input it was cut to (Deck.start), for the same reason
        self.at = -1                # its place when it started: where Go carries on if it is removed
        self.wanted = None          # the id of the cue to start on the next frame

    def place(self, cues, cue_id=None):
        """The place (0 the first) of the cue `cue_id`, else of the running one; None: none."""
        want = self.current if cue_id is None else cue_id
        return None if want is None else next((n for n, c in enumerate(cues) if c["id"] == want), None)

    def next(self, cues):
        """The place of the cue Go would start, or None at the end of the list."""
        at = self.place(cues)
        return self._playable(cues, at + 1 if at is not None else max(self.at, 0))    # one removed left its place to the cue after it

    @staticmethod
    def _playable(cues, n, by=1):
        """Place n, or the nearest past it (`by` -1: before it) whose cue this version can play; None: none."""
        return next((k for k in range(n, len(cues) if by > 0 else -1, by) if plays(cues[k])), None)

    def handle(self, word, args, cues):
        """Apply `word` (LIST_TRIGGERS, goto or start) to it: (ok, why). The cue starts on the next frame."""
        if word in LIST_TRIGGERS and args and (args[0] is False or first_number(args) == 0):
            return True, ""                     # a button's release
        if word == "reset":
            self.reset()
            return True, ""
        if not cues:
            return False, "the cue list has no cues"
        waiting = self.place(cues, self.wanted) if self.wanted is not None else None    # Go twice within a frame: two on
        if word == "go":
            to = self.next(cues) if waiting is None else self._playable(cues, waiting + 1)
            why = "at the end of the cue list"
        elif word == "back":
            at = self.place(cues) if waiting is None else waiting
            to = self._playable(cues, min(self.at if at is None else at, len(cues)) - 1, -1)
            why = "no cue before this one"
        elif word == LAUNCH:
            to, why = self._playable(cues, 0), "this version can't play its cues"
        elif word == START:
            to = self.place(cues, number(args[0])) if len(args) == 1 and number(args[0]) is not None else None
            why = "not a cue's id"
        else:
            n = number(args[0]) if len(args) == 1 else None
            to = int(n) - 1 if n is not None and n == int(n) else None
            why = f"not a cue's place, 1 to {len(cues)}"
        if to is None or not 0 <= to < len(cues):
            return False, why
        if not plays(cues[to]):
            return False, "this version can't play that cue"
        self.wanted = cues[to]["id"]
        return True, ""

    def launched(self, cues, cuts, deck):
        """The place of the cue the operator's `cuts` start ([(Bus router id, the input it had, the
        input it was cut to)], this frame's), or None: the first cue on that input, unless the cut
        changed nothing and one of that input's is running (a Take to the same input with the Bus
        router's restart_same on says it had another: host.CUT_AGAIN)."""
        to, at = None, self.place(cues)
        for router, was, now in cuts:
            on = [n for n, c in enumerate(cues) if plays(c) and deck.on(c["media"], router, now, c.get("router"))]
            if on and (was != now or at not in on):
                to = on[0]
        return to

    def step(self, cues, dt, deck, cuts=()):
        """Before a frame `dt` seconds after the last one is drawn: start the cue asked for, the one
        whose input the operator cut a Bus router to (`cuts`: launched), or the next one if the
        running one's clip is over by this frame. True if which cue runs has changed."""
        to = self.place(cues, self.wanted) if self.wanted is not None else None
        self.wanted = None
        at = self.place(cues)
        gone = at is None and self.current is not None
        if gone:                                # removed from the list: its id may come round again
            self.current = self.playing = None
            self.where = (None, None)
        if to is None and cuts:
            to = self.launched(cues, cuts, deck)
        if to is None and at is not None and cues[at].get("end") == "next":
            after = self.next(cues)
            if after is not None and deck.over(self.playing, dt, self.where) and deck.can_show(cues[after]["media"]):
                to = after
        if to is not None:
            self.left = self.playing
            self.playing = cues[to]["media"]
            self.where = deck.start(self.playing, cues[to].get("router"))
            self.current, self.at = cues[to]["id"], to
            at = to
        if at is not None:
            deck.go_round(self.playing, cues[at].get("end") == "loop")     # its end can be changed as it runs
        return gone or to is not None

    def line_up(self, cues, deck, playing):
        """After every list's step: the Media it left and its next cue's wait off air at their start, but
        for one of `playing`, those the lists are playing."""
        following = self.next(cues)
        for media in (self.left, None if following is None else cues[following]["media"]):
            if media is not None and media not in playing:
                deck.line_up(media)
        self.left = None

    def rename(self, old, new):
        """The instance `old` is called `new` now."""
        if self.playing == old:
            self.playing = new
        if self.where[0] == old:
            self.where = (new, self.where[1])


class CueLists:
    """The Places of all the patch's lists (`found`, each time: lists). It works the patch through a
    cue_deck.Deck, so it is tested without either."""

    def __init__(self):
        self.runs = {}              # {list id: its CueList}, of the lists asked for so far

    def reset(self):
        """None running, in any list."""
        self.runs.clear()

    def run(self, listed):
        """The CueList of one of the patch's lists."""
        run = self.runs.get(listed["id"])
        if run is None:
            run = self.runs[listed["id"]] = CueList()
        return run

    def places(self, listed):
        """(the place of its running cue, that of the cue its Go would start): 1 the first, 0 none."""
        run, cues = self.runs.get(listed["id"]) or CueList(), listed["cues"]     # (only read: none is kept for it)
        return tuple(0 if n is None else n + 1 for n in (run.place(cues), run.next(cues)))

    def handle(self, word, args, found):
        """Apply /lumensynth/cues/<word>: (ok, why), or None for a word it doesn't know."""
        listed = found[0] if found else {"id": None, "cues": []}
        parts = word.split("/")
        if len(parts) == 3 and parts[0] == "list" and parts[2] in LIST_TRIGGERS:
            listed, word = next((x for x in found if str(x["id"]) == parts[1]), None), parts[2]
            if listed is None:
                return False, f"no cue list {parts[1]} in the patch"
        elif word == START:
            listed = next((x for x in found if len(args) == 1 and any(c["id"] == number(args[0]) for c in x["cues"])), listed)
        elif word not in (*TRIGGERS, "goto"):
            return None
        return (self.run(listed) if found else CueList()).handle(word, args, listed["cues"])

    def step(self, found, dt, deck, cuts=()):
        """Before a frame `dt` seconds after the last one is drawn: every list's step. The operator's
        `cuts` start the Master list's cues. True if which cue runs has changed in any."""
        changed, runs = False, [(self.run(x), x["cues"]) for x in found]
        if len(self.runs) > len(runs):
            for gone in self.runs.keys() - {x["id"] for x in found}:       # its id may come round again
                changed = self.runs.pop(gone).current is not None or changed
        for run, listed in runs:
            changed = run.step(listed, dt, deck, cuts) or changed
            cuts = ()                           # (the Master list's alone)
        playing = {run.playing for run, _ in runs}
        for run, listed in runs:
            run.line_up(listed, deck, playing)
        return changed

    def rename(self, old, new):
        """The instance `old` is called `new` now."""
        for run in self.runs.values():
            run.rename(old, new)

    def controls(self, found):
        """[(address, [args])] for feedback: the Master list's."""
        return [(ADDRESS + name, [n]) for name, n in zip(("current", "next"), self.places(found[0]))] if found else []
