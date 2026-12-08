"""Static thumbnails (#69): an instance's thumbnail is read back only for a while after the
instance, or anything that feeds it, is edited or rewired (or the canvas or the Stage white
changes), so it shows the change, glides included, and then holds still. Thumbnails never keep
an instance running: an idle one (on_air.py) is brought up to date for its thumbnail once per
refresh (Host.refresh), then stays idle, and the page dims it.
"""
import json
import time

from . import on_air

THUMB_HOLD = 1.0        # seconds a thumbnail keeps refreshing after its instance last changed


def _own(inst):
    v = inst.values
    return json.dumps([inst.manifest.id, inst.manifest.version, inst.seed, v.targets, v.depths,
                       sorted(v.per_beat), v.mod_settings() if v.mods else None, sorted(inst.wires.items())],
                      sort_keys=True, default=str)


class Thumbnails:
    def __init__(self, hold=THUMB_HOLD, now=time.monotonic):
        self.hold, self.now = hold, now
        self._seen = {}                 # instance id -> (signature, when it last changed)

    def due(self, host):
        """The ids of the instances whose thumbnails to read back now (frame thread, host locked)."""
        graph, now = host.graph, self.now()
        own = {iid: _own(inst) for iid, inst in graph.instances.items()}
        due = []
        for iid in graph.instances:
            sig = (host.size, host.stage_white, sorted(own[i] for i in on_air.upstream(graph, [iid])))
            seen = self._seen.get(iid)
            if seen is None or seen[0] != sig:
                seen = self._seen[iid] = (sig, now)
            if now - seen[1] <= self.hold:
                due.append(iid)
        self._seen = {k: v for k, v in self._seen.items() if k in graph.instances}
        return due
