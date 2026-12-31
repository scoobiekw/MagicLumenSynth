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
    """Over a graph.Graph. `fire(inst, parameter, value)` is the host's, landing on the frame about to
    be drawn: a Trigger with None, else a parameter's new value."""

    def __init__(self, graph, fire):
        self.graph, self.fire = graph, fire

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
        found, seen, todo = {}, {iid}, [iid]
        while todo:
            here = todo.pop()
            for inst in self.graph.instances.values():
                ports = [port for port, (src, _) in inst.wires.items() if src == here]
                if not ports:
                    continue
                if bus_router.is_bus_router(inst):
                    inputs = [int(p[len(routers.INPUT):]) for p in ports if p[len(routers.INPUT):].isdigit()]
                    if inputs:
                        found.setdefault(inst.id, (inst, min(inputs)))
                elif inst.id not in seen:
                    seen.add(inst.id)
                    todo.append(inst.id)
        return list(found.values())

    def start(self, iid):
        """Play it from its start and cut it to Program, on this frame."""
        inst, _ = self._media(iid)
        if inst is None:
            return
        self._set(inst, "off_air", "continue")      # it runs on whatever else the operator does
        self.fire(inst, inst.manifest.parameter("restart"), None)
        for router, n in self.routes(iid):
            self.fire(router, router.manifest.parameter("program"), float(n))

    def line_up(self, iid):
        """Off air it waits at its start, its first frame decoded."""
        inst, _ = self._media(iid)
        if inst is not None:
            self._set(inst, "off_air", "stop")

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
