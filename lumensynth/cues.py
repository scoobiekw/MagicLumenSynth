"""The cue list (scoobiekw/MagicLumenSynth#980, #982): Media played one after another, from outside
them. Its first use is an intro that plays once and runs straight into a loop.

The patch's "cue_lists" field holds its cue lists. This version plays the first:
    [{"id": 1, "cues": [{"id": 1, "media": "media1", "end": "next"},
                        {"id": 2, "media": "media2", "end": "loop", "name": "Loop"}]}]
- media: the instance id of the Media it plays;
- router: the instance id of the Bus router it plays on, once one was picked (scoobiekw/MagicLumenSynth#995).
  Without it that is the only one its Media's wires reach; a cue with several to pick from, or with
  one picked that its Media isn't wired to, plays and cuts nothing, and the pane says so;
- end: what happens at the end of the clip (ENDS): the "next" cue starts, it goes round ("loop"),
  or it stays on its last frame ("hold", as "next" does on the last cue);
- name: what the Cues pane calls it, if not its Media's name; id: which cue it is while the list is
  edited, and what /start takes: no two cues of the patch have the same.
A patch without the field has no cues, and the last one removed takes the field away.

Lists are to nest, a cue playing another list (docs/adr/0020). So that a patch made by a version that
can do that isn't spoiled here, what this one doesn't know is kept as it came: the lists after the
first, a cue that plays no Media (Go passes over it), another `end` (held) and any other key. The
field was a flat "cues" list in the test builds of 2026-12-31: one is read as the first list.

It has no part in the modules. It works them as a hand would, through what they already have: a
Media's `loop`, `off_air` and Restart, and the `program` of its Bus router (cue_deck.py):
- a cue starting plays its Media from its start and cuts its Bus router to it on that same frame, not
  waiting for the Bus router's quantize. It cuts no other, and changes no Matrix on the way: the input
  is the one a Matrix output brings the clip to at that moment, and where none does nothing is cut;
- the next cue's Media waits off air at its first frame, already decoded (off_air "stop"), and so
  does one the list has left;
- a Bus router cut by hand to a cue's input (its button, on the page or a controller) starts that
  cue, unless it is on already: so an intro's button launches the intro and what follows it;
- "next" starts the next cue on the frame its clip's time is up, so no frame is missed or held. It
  waits, on the last frame, while the next Media can't show anything (its file is missing, or still
  opening), and while the cue isn't on Program: the list never takes Program back from the operator.

The operator's side, each also over OSC and (all but goto) by MIDI learn:
    /lumensynth/cues/go            start the next cue (at the end of the list: nothing)
    /lumensynth/cues/back          start the one before
    /lumensynth/cues/goto <n>      start cue n, 1 the first
    /lumensynth/cues/start <id>    start the cue with that id, wherever it now is in the list: what a
                                   cue's own MIDI button learns, so moving it changes nothing
    /lumensynth/cues/reset         the next Go starts the first cue; what is on screen stays
Feedback sends /lumensynth/cues/current and /next, the cues' places in the list (0: none).

Which cue is running isn't saved: a patch opens with none, and Go starts the first.

The edit op (edits.py; compiles nothing, one step of Undo):
    {"op": "set_cues", "cues": [...]}      the whole first list, as it is to be; a cue without an id is new
"""
import copy

from .manifest import ManifestError
from .messages import first_number
from .messages import number

FIELD = "cue_lists"                 # the patch's field
OLD_FIELD = "cues"                  # and what it was: the one list, flat
ID = "cues"                         # the id the host's addresses take
ADDRESS = "/lumensynth/cues/"
SET = "set_cues"
OPS = (SET,)
INSTANCES = ("media", "router")     # a cue's keys that name an instance
ENDS = ("next", "loop", "hold")
END_NAMES = {"next": "Next cue", "loop": "Loop", "hold": "Hold last frame"}     # as the pane lists them
TRIGGERS = {"go": "Go", "back": "Back", "reset": "Reset"}                       # and what fires them
START = "start"                     # the Trigger of one cue, fired with its id
MAX_CUES = 200
UNKNOWN = "Made by a newer version: kept in the patch, but not played here"     # the pane's word for a cue it can't play


# ---------------------------------------------------------------- the patch
def lists(patch):
    """The patch's cue lists, as they are saved; [] when it has none."""
    found, old = patch.get(FIELD), patch.get(OLD_FIELD)
    if isinstance(found, list):
        return [x for x in found if isinstance(x, dict) and isinstance(x.get("cues"), list)]
    return [{"id": 1, "cues": old}] if isinstance(old, list) and old else []


def of(patch):
    """The cues of the list this version plays, the first (the patch's own, not a copy); []: none."""
    found = lists(patch)
    return found[0]["cues"] if found else []


def plays(cue):
    """Whether this version can play `cue`: one of a Media."""
    return isinstance(cue.get("media"), str)


def _read(cue):
    """One cue as the patch keeps it (a copy), or None if it isn't one."""
    if not isinstance(cue, dict) or ("media" in cue and not plays(cue)) or not (set(cue) - {"id", "name"}):
        return None
    out = copy.deepcopy(cue)
    name = out.pop("name", None)
    if isinstance(name, str) and name.strip():
        out["name"] = name.strip()
    if plays(out) and not (isinstance(out.get("router"), str) and out["router"]):
        out.pop("router", None)
    return out


def _whole(n):
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def _numbered(found):
    """The lists `found`, each of their cues with an id (a whole number) no other cue has: one
    without, or with another's, gets a new one."""
    taken, new = set(), []
    for cue in (c for x in found for c in x["cues"]):
        if not _whole(cue.get("id")) or cue["id"] in taken:
            new.append(cue)
        else:
            taken.add(cue["id"])
    for n, cue in enumerate(new, max(taken, default=0) + 1):
        cue["id"] = n
    return found


def _keep(patch, found):
    """Put the lists `found` in `patch`; one list with no cues is no field."""
    patch.pop(OLD_FIELD, None)
    patch.pop(FIELD, None)
    if len(found) > 1 or any(x["cues"] for x in found):
        patch[FIELD] = _numbered(found)


def apply(patch, edit, find_instance):
    """Apply set_cues to `patch` (edits.apply's: its own dict, not its values). Raises ManifestError."""
    given = edit.get("cues")
    if not isinstance(given, list) or len(given) > MAX_CUES:
        raise ManifestError(f"a cue list is a list of at most {MAX_CUES} cues")
    was, cues = {c["id"]: c for c in of(patch) if isinstance(c, dict) and _whole(c.get("id"))}, []
    for cue in given:
        read = _read(cue)
        if read is None or not (plays(read) and read.get("end") in ENDS or _same(read, was.get(read.get("id")))):
            raise ManifestError(f"a cue is a Media and what happens at its end ({', '.join(ENDS)}), not {cue!r}")
        if plays(read):
            read.update({key: find_instance(patch, read[key]) for key in INSTANCES if key in read})
        cues.append(read)
    found = copy.deepcopy(lists(patch)) or [{"id": 1}]
    found[0]["cues"] = cues
    _keep(patch, found)


def _same(cue, was):
    """Whether `cue` is the patch's cue `was` but for its name: then it may hold what this version doesn't know."""
    return was is not None and {**cue, "name": ""} == {**was, "name": ""}


def prune(patch):
    """Keep the cues in step with the patch's instances (after every edit batch, and when a patch
    loads): one that isn't a cue, or whose Media went, goes; none left takes the field away. One
    whose Bus router went stays, with none picked."""
    if FIELD not in patch and OLD_FIELD not in patch:
        return patch
    here = {i["id"] for i in patch.get("instances", [])}
    found = [{**x, "cues": [c for c in map(_read, x["cues"]) if c is not None and (not plays(c) or c["media"] in here)]}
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
    """The undo label of a batch that sets the cues (graph_history.label), or None for another."""
    return "Change the cues" if edits and all(e.get("op") == SET for e in edits) else None


# ---------------------------------------------------------------- running it
class CueList:
    """Which cue is running, and when the next starts. Its `cues` are the patch's (of), handed in
    each time, and it works the patch through a cue_deck.Deck, so it is tested without either."""

    def __init__(self):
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
        """Apply /lumensynth/cues/<word>: (ok, why), or None for a word it doesn't know. The cue
        starts on the next frame (step)."""
        if word not in (*TRIGGERS, START, "goto"):
            return None
        if word in TRIGGERS and args and (args[0] is False or first_number(args) == 0):
            return True, ""                     # a button's release
        if word == "reset":
            self.reset()
            return True, ""
        if not cues:
            return False, "the patch has no cues"
        waiting = self.place(cues, self.wanted) if self.wanted is not None else None    # Go twice within a frame: two on
        if word == "go":
            to = self.next(cues) if waiting is None else self._playable(cues, waiting + 1)
            why = "at the end of the cue list"
        elif word == "back":
            at = self.place(cues) if waiting is None else waiting
            to = self._playable(cues, min(self.at if at is None else at, len(cues)) - 1, -1)
            why = "no cue before this one"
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
        after = self.next(cues)
        if to is None and at is not None and cues[at].get("end") == "next" and after is not None:
            if deck.over(self.playing, dt, self.where) and deck.can_show(cues[after]["media"]):
                to = after
        if to is not None:
            playing, leaving = cues[to]["media"], self.playing
            if leaving is not None and leaving != playing:
                deck.line_up(leaving)
            self.where = deck.start(playing, cues[to].get("router"))
            self.current, self.playing, self.at = cues[to]["id"], playing, to
            at = to
        if at is not None:
            deck.go_round(self.playing, cues[at].get("end") == "loop")     # its end can be changed as it runs
        following = self.next(cues)
        if following is not None and (at is None or cues[following]["media"] != self.playing):
            deck.line_up(cues[following]["media"])
        return gone or to is not None

    def rename(self, old, new):
        """The instance `old` is called `new` now."""
        if self.playing == old:
            self.playing = new
        if self.where[0] == old:
            self.where = (new, self.where[1])

    def controls(self, cues):
        """[(address, [args])] for feedback."""
        at, following = self.place(cues), self.next(cues)
        return [(ADDRESS + "current", [0 if at is None else at + 1]),
                (ADDRESS + "next", [0 if following is None else following + 1])] if cues else []
