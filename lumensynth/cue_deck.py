"""What the cue list (cues.py) works in the running patch: each cue's Media and the Bus router its
picture reaches, through the parameters and Triggers they already have, as a hand would. The
modules know nothing of it.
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
        self._feeds = None          # {instance id: [(instance it feeds, that one's port)]}

    def _media(self, iid):
        """(its instance, its MediaService); (None, None) for an instance that isn't a Media."""
        inst = self.graph.instances.get(iid)
        if inst is None or SERVICE not in inst.manifest.services:
            return None, None
        return inst, next((s for s in inst.services if hasattr(s, "playing_now")), None)

    def _set(self, inst, pid, value):
        if inst.values.targets[pid] != value:
            inst.values.set(pid, [value])

    def routes(self, iid):
        """[(Bus router, the input its picture arrives at)]: the first Bus router down each way its
        picture takes, through whatever effects are between."""
        if self._feeds is None:
            self._feeds = {}
            for inst in self.graph.instances.values():
                for port, (src, _) in inst.wires.items():
                    self._feeds.setdefault(src, []).append((inst, port))
        found, seen, todo = {}, {iid}, [iid]
        while todo:
            for inst, port in self._feeds.get(todo.pop(), ()):
                if bus_router.is_bus_router(inst):
                    n = port[len(routers.INPUT):]
                    if n.isdigit():
                        found[inst.id] = (inst, min(int(n), found.get(inst.id, (inst, int(n)))[1]))
                elif inst.id not in seen:
                    seen.add(inst.id)
                    todo.append(inst.id)
        return list(found.values())

    def on(self, iid, router_id, n):
        """Whether its picture arrives at input n of the Bus router `router_id`."""
        return any(router.id == router_id and at == n for router, at in self.routes(iid))

    def start(self, iid):
        """Play it from its start and cut it to Program, on this frame."""
        inst, _ = self._media(iid)
        if inst is None:
            return
        self._set(inst, "off_air", "continue")      # it runs on whatever else the operator does
        self.fire(inst, "restart")
        for router, n in self.routes(iid):
            self.cut(router, n)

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

    def over(self, iid, dt):
        """Whether its clip is over by the frame `dt` seconds after the last, and it is on Program."""
        _, service = self._media(iid)
        now = service.playing_now if service is not None else None
        if now is None:
            return False
        left = now["remaining"] - (dt if now["state"] == "playing" else 0.0)
        if left > (EARLY if now["state"] == "playing" else 0.0):
            return False
        routes = self.routes(iid)
        return not routes or any(r.values.targets["program"] == n for r, n in routes)

    def can_show(self, iid):
        _, service = self._media(iid)
        return service is not None and service.ready and not service.media.error

    def remaining(self, iid):
        """Seconds left of its clip (this time round), or None for one with no time."""
        _, service = self._media(iid)
        now = service.playing_now if service is not None else None
        return None if now is None else now["remaining"]

    def problem(self, iid):
        """Why a cue on it wouldn't do what it says, for the pane; None: it would."""
        inst, service = self._media(iid)
        if inst is None:
            return "Not a Media"
        if not str(inst.values.targets["file"]).strip():
            return "No file picked in this Media"
        if service is not None and service.ready and service.media.error:
            return str(service.media.error)
        if inst.values.targets["follow"]:
            return "This Media follows the show's Transport: turn follow off to play it from here"
        if not self.routes(iid):
            return "Not wired to a Bus router: it plays, but the cue can't put it on Program"
        return None
