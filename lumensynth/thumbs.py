"""Static thumbnails (#69): an instance's thumbnail is read back only for a while after the
instance, or anything that feeds it, is edited or rewired (or the canvas or the Stage white
changes, or a Mapping's surfaces), so it shows the change, glides included, and then holds
still; a weighed move (params.py) counts as a change until it comes to rest. Thumbnails never
keep an instance running: an idle one (on_air.py) is brought up to date for its thumbnail once
per refresh (Host.refresh), then stays idle, and the page dims it.

A source module (Texture In, NDI In, Camera In) can take longer than that to give its first
picture after a change: a camera opened with PyAV takes over a second. So while a source
upstream has given no new frame since the change, the thumbnail keeps refreshing, for THUMB_WAIT
at most, and once each has, it refreshes for THUMB_HOLD more, to show it.
"""
import json
import time

from . import mapping
from . import on_air

THUMB_HOLD = 1.0        # seconds a thumbnail keeps refreshing after its instance last changed
THUMB_WAIT = 5.0        # seconds at most it keeps refreshing for a source's first frame since then


def _own(inst):
    v = inst.values
    return json.dumps([inst.manifest.id, inst.manifest.version, inst.seed, v.targets, v.depths,
                       sorted(v.per_beat), v.mod_settings() if v.mods else None, sorted(inst.wires.items()),
                       inst.extra.get(mapping.FIELD)],          # a Mapping's surfaces (#66: its editor shows them)
                      sort_keys=True, default=str)


class Thumbnails:
    """`now` is time.monotonic, or a stand-in on the same clock: it is compared with the
    receivers' frame times (Receives.last_frames)."""

    def __init__(self, hold=THUMB_HOLD, wait=THUMB_WAIT, now=time.monotonic):
        self.hold, self.wait, self.now = hold, wait, now
        self._seen = {}     # instance id -> [signature, when it last changed (or its sources gave a
                            # frame since), whether it waits for its sources' first frame]

    def due(self, host):
        """The ids of the instances whose thumbnails to read back now (frame thread, host locked)."""
        graph, now, last_frames = host.graph, self.now(), host.receives.last_frames
        own = {iid: _own(inst) for iid, inst in graph.instances.items()}
        due = []
        for iid in graph.instances:
            up = on_air.upstream(graph, [iid])
            sig = (host.size, host.stage_white, sorted(own[i] for i in up))
            seen = self._seen.get(iid)
            if seen is None or seen[0] != sig:
                seen = self._seen[iid] = [sig, now, True]
            if seen[2]:
                changed = seen[1]
                if all(last_frames[i] is not None and last_frames[i] >= changed for i in up if i in last_frames):
                    seen[1:] = [now, False]         # every source has a frame since: show it
                elif now - changed > self.wait:
                    seen[2] = False
            if not seen[2] and any(graph.instances[i].values.moving() for i in up):
                seen[1] = now                       # a weighed move is still on its way
            if seen[2] or now - seen[1] <= self.hold:
                due.append(iid)
        self._seen = {k: v for k, v in self._seen.items() if k in graph.instances}
        return due
