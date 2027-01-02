"""The page's poll made cheap (scoobiekw/MagicLumenSynth#508): what App.state builds is kept
between polls, and a page is sent only what changed since the poll it last had.

The page asks for the state ten times a second, on an HTTP thread that holds the GIL while it
builds it: every millisecond of Python there can hold a frame up. So:

    Kept    what App.state keeps from one poll to the next. Its slow parts (the patch, the node
            graph, the menus, the lists of files) are built again only when something says they
            may have changed: the host told its listeners of more than parameters' values
            (Host.structure), the patch runs in a
            new graph, a page posted something other than a control message, a document was
            written (store.writes), or RECHECK seconds have passed. The last is the safety net:
            whatever changed without any of the others telling shows a second late, never not at
            all. What moves by itself (the clock, the meters, every parameter's value) is read
            at every poll, so a fader's stream builds none of the slow parts again (it built all
            of them, at every poll: the poll took two and a half times as long while one moved),
            and a part that is costly to build from them (a module's parameter
            rows, the graph's layout) is kept under the values it was built from (memo).
    Fresh   the same calls with nothing kept: App.state() as GET /api/state without `since`
            gives it, and what the tests compare a page's merged state with.
    Deltas  the state last built, part by part, each with the version it last changed at;
            since(token) gives the parts newer than the page's token (GET /api/state?since=).

A part counts as changed when it compares unequal (==) with the one kept, so a value that only
changed between 1, 1.0 and True would not be sent; no part does that.
"""
import os
import threading
import time

RECHECK = 1.0           # seconds a slow part is kept at most with nothing saying it changed
INSTANCES = "instances"
ORDER = "order"
THUMBS = "thumbs"
THUMB = "thumb_frame"


class Fresh:
    """Nothing kept: every part is built when asked for."""
    tick = None
    open = True

    def begin(self, changes, lists):
        pass

    def end(self):
        pass

    def slow(self, name, build):
        return build()

    def memo(self, name, key, build):
        return build()

    def listed(self, name, build, key=None):
        return build()

    def latched(self, name, key, changes, build):
        return build()


class Kept:
    """What App.state keeps between polls (see the module docstring). One poll at a time:
    begin(gate), the parts, end()."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._gate = None
        self._slow = {}
        self._memo = {}
        self._used = set()
        self.open = True            # this poll builds the slow parts again
        self.tick = 0               # goes up every RECHECK seconds
        self.rebuilt = 0            # polls that built the slow parts (tests, the profiler)

    def begin(self, changes, lists):
        """Start a poll. changes, lists: what says the slow parts may have changed, read before
        they are built (so a change that lands meanwhile opens the next poll's too); lists:
        that of them which says a list of files may have (see listed)."""
        self.tick = int(self._clock() / RECHECK)
        gate = (changes, lists, self.tick)
        self.open = gate != self._gate
        self._gate = gate
        self._used = set()
        if self.open:
            self.rebuilt += 1

    def end(self):
        """End a poll: after one that built the slow parts, what it didn't ask for is dropped
        (the parts of instances that are gone)."""
        if self.open:
            self._memo = {k: v for k, v in self._memo.items() if k in self._used}
            self._slow = {k: v for k, v in self._slow.items() if k in self._used}

    def slow(self, name, build):
        """build()'s result, built again only by a poll whose gate opened."""
        self._used.add(name)
        if self.open or name not in self._slow:
            self._slow[name] = build()
        return self._slow[name]

    def memo(self, name, key, build):
        """build()'s result, built again only when `key` (everything it is built from) differs."""
        self._used.add(name)
        found = self._memo.get(name)
        if found is not None and found[0] == key:
            return found[1]
        value = build()
        self._memo[name] = (key, value)
        return value

    def listed(self, name, build, key=None):
        """build()'s result (a list read from the disk or asked of the system), read again
        only when begin's `lists` or `key` differ or RECHECK seconds have passed, not for the
        host's own changes: a fader being moved doesn't list the Presets folders ten times a
        second."""
        return self.memo(name, (key, self._gate[1], self.tick), build)

    def latched(self, name, key, changes, build):
        """build()'s yes or no, where a change of `changes` hardly ever turns a yes back to no: a yes
        is kept until `key` differs or the gate opens, a no only while `changes` stays too. For
        "unsaved": comparing the whole patch again at each poll, as a fader moves, to hear that it
        is unsaved still took longer than the rest of the poll. (A fader put back exactly where
        it was saved shows as saved up to RECHECK seconds late.)"""
        self._used.add(name)
        at, found = (self._gate, key), self._memo.get(name)
        if found is not None and found[0][0] == at and (found[1] or found[0][1] == changes):
            return found[1]
        value = build()
        self._memo[name] = ((at, changes), value)
        return value


class Deltas:
    """The state last built, in parts, and what changed in it since a page's last poll."""

    def __init__(self):
        self.lock = threading.Lock()
        self.boot = os.urandom(4).hex()     # a page with another app's token is sent everything
        self.version = 0
        self._parts = {}                    # top-level key -> (version, value); not "instances"
        self._instances = {}                # instance id -> (version, value)
        self._order = (0, [])
        self._thumbs = (0, {})              # instance id -> the frame its thumbnail is from
        self._gone = {}                     # top-level key no longer there -> version it went at

    def token(self):
        return f"{self.boot}.{self.version}"

    def update(self, state):
        """Take a state just built (App.state's); True if anything in it changed."""
        v = self.version + 1
        changed = False
        for key, value in state.items():
            if key == INSTANCES:
                continue
            old = self._parts.get(key)
            if old is None or not (old[1] is value or old[1] == value):
                self._parts[key] = (v, value)
                self._gone.pop(key, None)
                changed = True
        for key in [k for k in self._parts if k not in state]:
            del self._parts[key]
            self._gone[key] = v
            changed = True
        order, thumbs = [], {}
        for inst in state.get(INSTANCES, ()):
            order.append(inst["id"])
            if THUMB in inst:                       # sent apart: with a moving picture every thumbnail
                thumbs[inst["id"]] = inst[THUMB]    # is new at every poll, and nothing else of its module
                inst = {k: x for k, x in inst.items() if k != THUMB}
            old = self._instances.get(inst["id"])
            if old is None or old[1] != inst:
                self._instances[inst["id"]] = (v, inst)
                changed = True
        if thumbs != self._thumbs[1]:
            self._thumbs = (v, thumbs)
            changed = True
        if order != self._order[1]:
            self._order = (v, order)
            here = set(order)
            self._instances = {k: x for k, x in self._instances.items() if k in here}
            changed = True
        if changed:
            self.version = v
        return changed

    def since(self, token):
        """What a page that last had `token` (None: nothing yet) lacks: {"since": the token to
        ask with next, "full": true when it is everything (the page starts over), "parts":
        {top-level key: value}, "gone": [top-level keys no longer there], "instances":
        {instance id: its entry, without "thumb_frame"}, "order": the instances' ids in order, if
        that changed, "thumbs": {instance id: its "thumb_frame"}, if any changed}."""
        boot, _, n = str(token or "").partition(".")
        have = None
        if boot == self.boot and n.isascii() and n.isdecimal() and len(n) < 19:
            have = int(n) if int(n) <= self.version else None
        out = {"since": self.token(), "full": have is None}
        if have is None:
            have = -1
        out["parts"] = {k: x for k, (v, x) in self._parts.items() if v > have}
        out["gone"] = [] if out["full"] else [k for k, v in self._gone.items() if v > have]
        out["instances"] = {k: x for k, (v, x) in self._instances.items() if v > have}
        if self._order[0] > have:
            out[ORDER] = self._order[1]
        if self._thumbs[0] > have:
            out[THUMBS] = self._thumbs[1]
        return out


def merged(kept, delta):
    """A page's state after `delta` (Deltas.since's), from what it kept (None at first):
    (the state as App.state gives it, what to keep). What the page does in poll(), for tests."""
    if kept is None or delta["full"]:
        kept = {"parts": {}, "instances": {}, ORDER: [], THUMBS: {}}
    kept["parts"].update(delta["parts"])
    for key in delta["gone"]:
        kept["parts"].pop(key, None)
    kept["instances"].update(delta["instances"])
    kept[THUMBS] = delta.get(THUMBS, kept[THUMBS])
    if ORDER in delta:
        kept[ORDER] = delta[ORDER]
        kept["instances"] = {k: kept["instances"][k] for k in kept[ORDER]}
    thumbs = kept[THUMBS]
    return {**kept["parts"], INSTANCES: [{**kept["instances"][k], **({THUMB: thumbs[k]} if k in thumbs else {})}
                                         for k in kept[ORDER]]}, kept
