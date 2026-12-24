"""Static thumbnails (#69): an instance's thumbnail is one picture, read back once after the
instance, or anything that feeds it, is edited or rewired (or the canvas or the Stage white
changes, or a Mapping's surfaces): THUMB_SETTLE after the last such change, so a glide has
mostly landed, and then not again until the next one. A Viewer is what shows a picture live.
Thumbnails never keep an instance running: an idle one (on_air.py) is brought up to date for
its thumbnail (Host.refresh), then stays idle, and the page dims it.

A source module (Texture In, NDI In, Camera In) can take a while to give its first picture
after a change: a camera opened with PyAV takes over a second. So the one picture waits until
every source upstream has given a new frame since the change, for THUMB_WAIT at most. Then it
is taken as it is, black from a source that gives nothing, and taken again once such a source
gives its first frame after all (a camera plugged in late, or let go by another Camera In).
Nothing is brought up to date for that: it costs nothing until the frame comes. An idle source receives only when
it runs, so the instances still waiting (Thumbnails.waiting) are brought up to date meanwhile,
without being read back.
"""
import json
import time

from . import mapping
from . import on_air

THUMB_SETTLE = 0.25     # seconds after its instance last changed that a thumbnail is read back, once
THUMB_WAIT = 5.0        # seconds at most it waits for a source's first frame since then


def _own(inst):
    v = inst.values
    return json.dumps([inst.manifest.id, inst.manifest.version, inst.seed, v.targets, v.depths,
                       sorted(v.per_beat), v.mod_settings() if v.mods else None, sorted(inst.wires.items()),
                       inst.extra.get(mapping.FIELD)],          # a Mapping's surfaces (#66: its editor shows them)
                      sort_keys=True, default=str)


class Thumbnails:
    """`now` is time.monotonic, or a stand-in on the same clock: it is compared with the
    receivers' frame times (Receives.last_frames)."""

    def __init__(self, settle=THUMB_SETTLE, wait=THUMB_WAIT, now=time.monotonic):
        self.settle, self.wait, self.now = settle, wait, now
        self._seen = {}     # instance id -> [signature, when it last changed (or its sources gave a
                            # frame since), whether it waits for its sources' first frame, whether
                            # its thumbnail has been read back since, when its signature changed,
                            # the sources that had given a frame since then when it was read back]
        self.waiting = []   # the instances due() last found waiting for a source's first frame: to
                            # bring up to date (Host.refresh) so an idle source gets to receive it

    def due(self, host):
        """The ids of the instances whose thumbnails to read back now (frame thread, host locked):
        each once per change, and again as a source it was taken without gives its first frame."""
        graph, now, last_frames = host.graph, self.now(), host.receives.last_frames
        own = {iid: _own(inst) for iid, inst in graph.instances.items()}
        with graph.values_held():           # what each reads, worked out once: asked again for every
            feeds = {iid: on_air.reads(graph, inst) for iid, inst in graph.instances.items()}  # instance
        due = []                            # downstream, it took 6 ms of a frame on a 60-module patch
        for iid in graph.instances:
            up = on_air.reach([iid], lambda i: feeds.get(i, ()))
            sig = (host.size, host.stage_white, sorted(own[i] for i in up))
            seen = self._seen.get(iid)
            if seen is None or seen[0] != sig:
                seen = self._seen[iid] = [sig, now, True, False, now, frozenset()]
            given = {i for i in up if last_frames.get(i) is not None and last_frames[i] >= seen[4]}
            if seen[2]:
                if all(i in given for i in up if i in last_frames):
                    seen[1:3] = [now, False]        # every source has a frame since: show it
                elif now - seen[4] > self.wait:
                    seen[2] = False
            elif seen[3] and not given <= seen[5]:
                seen[1], seen[3] = now, False       # one it was taken without has come: again
            if not seen[2] and not seen[3] and now - seen[1] >= self.settle:
                seen[3], seen[5] = True, frozenset(given)
                due.append(iid)
        self._seen = {k: v for k, v in self._seen.items() if k in graph.instances}
        self.waiting = [iid for iid, seen in self._seen.items() if seen[2]]
        return due
