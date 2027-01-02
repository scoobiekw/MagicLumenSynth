"""What the cue lists (cues.py) work in the running patch: each cue's Media and the Bus router it
plays on, through the parameters and Triggers they already have, as a hand would. The modules know
nothing of it.

Which Bus router (scoobiekw/MagicLumenSynth#995): the one picked for the cue, else the only one the
Media's wires reach. With several and none picked, or one picked that they don't reach, the cue plays
and nothing is cut. Through a Matrix the wires say which Bus routers can be reached, and what each
Matrix output shows at that moment says at which of their inputs the clip arrives: at none, nothing
is cut. The Matrix is only read.
"""
from . import bus_router
from . import routers

SERVICE = "media"                   # the service of the instances a cue plays
LOOPS = ("loop", "ping_pong")       # a Media's `loop` choices that go round
EARLY = 1e-3                        # s: a clip this near its end is over (the frames' times are never exact)


class Deck:
    """Over a graph.Graph, for one frame or one look at it (it reads the wires once). `fire(inst,
    trigger id)` and `cut(router, input)` are the host's, landing on the frame about to be drawn."""

    def __init__(self, graph, fire=None, cut=None):
        self.graph, self.fire, self.cut = graph, fire, cut
        self._feeds = None          # {instance id: [(its output, the instance that feeds, that one's port)]}
        self._matrices = {}         # {Matrix id: _shown}
        self._reached = {}          # {instance id: reaches}

    def _media(self, iid):
        """(its instance, its MediaService); (None, None) for an instance that isn't a Media."""
        inst = self.graph.instances.get(iid)
        if inst is None or SERVICE not in inst.manifest.services:
            return None, None
        return inst, next((s for s in inst.services if hasattr(s, "playing_now")), None)

    def _set(self, inst, pid, value):
        if inst.values.targets[pid] != value:
            inst.values.set(pid, [value])

    def reaches(self, iid):
        """{Bus router id: its inputs that its picture arrives at now, lowest first}, for the first Bus
        router down each way its picture can take, through whatever is between: no inputs for one
        that it reaches only through a Matrix output showing something else now."""
        if iid not in self._reached:        # (once a look: the page asks for every cue, with the host locked)
            self._reached[iid] = self._walk(iid)
        return self._reached[iid]

    def _walk(self, iid):
        if self._feeds is None:
            self._feeds = {}
            for inst in self.graph.instances.values():
                for port, (src, out) in inst.wires.items():
                    self._feeds.setdefault(src, []).append((out, inst, port))
        found, seen, todo = {}, set(), [(iid, None, True)]
        while todo:                         # (an instance, the Matrix input the picture comes in at, whether it does now)
            at = todo.pop()
            if at in seen:
                continue
            seen.add(at)
            src, came_in, arrives = at
            for out, inst, port in self._feeds.get(src, ()):
                shown = arrives and (came_in is None or self._shown(src).get(out) == came_in)
                if bus_router.is_bus_router(inst):
                    n = port[len(routers.INPUT):]
                    if n.isdigit():
                        found.setdefault(inst.id, set()).update([int(n)] if shown else [])
                else:                       # (a Router that isn't a Bus router is a Matrix)
                    todo.append((inst.id, port if routers.of(inst) else None, shown))
        return {router: sorted(inputs) for router, inputs in found.items()}

    def choices(self):
        """{Media id: the Bus routers its wires reach, in the patch's order}: what a cue on it can play on."""
        instances = self.graph.instances
        reached = {m.id: self.reaches(m.id) for m in instances.values() if SERVICE in m.manifest.services}
        return {m: [iid for iid in instances if iid in found] for m, found in reached.items()}

    def _shown(self, iid):
        """{output: the input it shows now} of the Matrix `iid`."""
        if iid not in self._matrices:
            self._matrices[iid] = self.graph.selected(self.graph.instances[iid])
        return self._matrices[iid]

    def where(self, iid, picked=None):
        """(the Bus router a cue on it plays on, the input to cut that to): `picked` is the cue's own.
        No router: none or several to play on; no input: nothing brings its picture there now."""
        reached = self.reaches(iid)
        router = picked or (next(iter(reached)) if len(reached) == 1 else None)
        return (router, next(iter(reached[router]), None)) if router in reached else (None, None)

    def on(self, iid, router, n, picked=None):
        """Whether cutting the Bus router `router` to its input n puts a cue on it on Program. One that
        plays on no one Bus router yet, with several to pick from, is on each of them."""
        reached = self.reaches(iid)
        return picked in (None, router) and reached.get(router, [])[:1] == [n]

    def start(self, iid, picked=None):
        """Play it from its start and cut its Bus router to it, on this frame. Returns where it was cut (where)."""
        inst, _ = self._media(iid)
        if inst is None:
            return None, None
        self._set(inst, "off_air", "continue")      # it runs on whatever else the operator does
        self.fire(inst, "restart")
        router, n = self.where(iid, picked)
        if n is not None:
            self.cut(self.graph.instances[router], n)
        return router, n

    def line_up(self, iid):
        """Off air it waits at its start, its first frame decoded; a sound file, which is never off
        air, is stopped there."""
        inst, service = self._media(iid)
        if inst is None:
            return
        self._set(inst, "off_air", "stop")
        if service is not None and service.ready and service.media.kind == "audio" and inst.values.targets["playing"]:
            self.fire(inst, "stop")

    def go_round(self, iid, on):
        inst, _ = self._media(iid)
        if inst is not None and (inst.values.targets["loop"] in LOOPS) != on:
            self._set(inst, "loop", LOOPS[0] if on else "once")

    def over(self, iid, dt, where=(None, None)):
        """Whether its clip is over by the frame `dt` seconds after the last, and it is on Program
        (on_program)."""
        _, service = self._media(iid)
        now = service.playing_now if service is not None else None
        if now is None:
            return False
        left = now["remaining"] - (dt if now["state"] == "playing" else 0.0)
        if left > (EARLY if now["state"] == "playing" else 0.0):
            return False
        return self.on_program(iid, where)

    def on_program(self, iid, where=(None, None)):
        """Whether the Bus router it was started on (`where`: what start gave) shows it on Program: at the
        input it was cut to, or the one it would be cut to now. One started on no Bus router, or on one
        it no longer reaches, may be on any it reaches; where there is none there is nothing to wait for."""
        reached, (router, cut_to) = self.reaches(iid), where
        if router in reached:
            reached = {router: reached[router]}
        else:
            cut_to = None
        for rid, inputs in reached.items():
            n = self.graph.instances[rid].values.targets["program"]
            if n in inputs and n in (inputs[0], cut_to):
                return True
        return not reached

    def can_show(self, iid):
        _, service = self._media(iid)
        return service is not None and service.ready and not service.media.error

    def remaining(self, iid):
        """Seconds left of its clip (this time round), or None for one with no time."""
        _, service = self._media(iid)
        now = service.playing_now if service is not None else None
        return None if now is None else now["remaining"]

    def problem(self, iid, picked=None):
        """Why a cue on it, with the Bus router `picked` for it, wouldn't do what it says, for the
        pane; None: it would."""
        inst, service = self._media(iid)
        if inst is None:
            return "Not a Media"
        if not str(inst.values.targets["file"]).strip():
            return "No file picked in this Media"
        if service is not None and service.ready and service.media.error:
            return str(service.media.error)
        if inst.values.targets["follow"]:
            return "This Media follows the show's Transport: turn follow off to play it from here"
        reached, (router, n) = self.reaches(iid), self.where(iid, picked)
        if not reached:
            return "Not wired to a Bus router: it plays, but the cue can't put it on Program"
        if router is None:
            return (f"Not wired to {self._name(picked)}, the Bus router picked: it plays, but nothing is cut" if picked else
                    "It can play on several Bus routers: pick one. Until then it plays, but nothing is cut")
        if n is None:
            return f"No Matrix output sends it to {self._name(router)} now: it plays, but nothing is cut"
        return None

    def _name(self, iid):
        inst = self.graph.instances.get(iid)
        return iid if inst is None else inst.name
