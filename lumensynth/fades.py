"""Auto fades: a Trigger whose manifest gives it a "fade" (the Mixer's Auto) moves a float parameter
to the other end of its range over a number of beats of the master clock.

The fade starts where the float is when the Trigger lands and heads for the end it is further
from (from the middle, the top end). It runs in a straight line, in beats, over the length the
instance's choice parameter says, whatever distance it has to cover, and sets the float's value
outright each frame (no glide: the fade is its own glide). Firing it again during a fade starts a
new one from where the float is. Setting the float any other way (a control message, or recalling a
Preset) stops the fade there; the value set then glides from wherever the fade had reached. Live
edits leave a fade running; loading another patch drops it.
"""
from dataclasses import dataclass


@dataclass
class Fade:
    values: object              # the instance's Values (live edits keep them; a new patch doesn't)
    pid: str                    # the float parameter it moves
    start: float                # its value as the fade began
    end: float
    beat: float                 # the master clock's beat as the fade began
    beats: float                # its length


class Fades:
    """The fades running in a host's patch."""

    def __init__(self):
        self._running = {}          # (id(instance's Values), parameter id) -> Fade

    def start(self, inst, trigger, beat):
        """A fading Trigger landed on `inst` at `beat`: start (or restart) its fade."""
        pid, length = trigger.fade
        p = inst.manifest.parameter(pid)
        value = inst.values.current(p)
        lo, hi = inst.values.range(p)        # its Range in this patch
        end = lo if value - lo > hi - value else hi
        beats = float(inst.values.targets[length])
        self._running[(id(inst.values), pid)] = Fade(inst.values, pid, value, end, beat, beats)

    def moving(self):
        """The parameters fades are moving: {(id(instance's Values), parameter id)} (feedback
        lists them each tick: Host.moving_controls)."""
        return set(self._running)

    def stop(self, inst, pid=None):
        """The parameter (None: every one of the instance's, as a Preset recall sets) was set
        by hand: its fade (if any) stops where it is."""
        for key in [k for k in self._running if k[0] == id(inst.values) and pid in (None, k[1])]:
            del self._running[key]

    def step(self, beat, instances):
        """Move every fade on to `beat`; fades of instances no longer in the patch (a patch
        loaded since) are dropped. What ended: {id(instance's Values): [parameter id]}."""
        live = {id(i.values) for i in instances}
        ended = {}
        for key, f in list(self._running.items()):
            if key[0] not in live:
                del self._running[key]
                continue
            t = min(max((beat - f.beat) / f.beats, 0.0), 1.0)
            value = f.start + (f.end - f.start) * t
            f.values.targets[f.pid] = value
            f.values.glides[f.pid].set(value, 0.0)
            if t >= 1.0:
                del self._running[key]
                ended.setdefault(key[0], []).append(f.pid)
        return ended
