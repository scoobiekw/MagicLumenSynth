"""The master Blackout (scoobiekw/MagicLumenSynth#433): every Output fades to black over a number
of beats of the master clock, and a second press fades it back.

It acts at the Outputs, not in the patch: the patch, its previews and the Viewers keep running,
so the operator still sees what's coming. Each Output's frame is scaled by `level` as it is
encoded (services.ENCODE): 1 sends the picture, 0 sends opaque black. The fade runs in beats, so
it follows the tempo; `beats` 0 cuts. Turned round half way, it goes back from where it is.

It is never kept in the patch: a restart starts with the Outputs showing. How many beats it
fades over is a setting (settings.read_blackout), kept in the settings folder.

    /lumensynth/blackout [<1|0>]   on (fade to black) or off (fade back); no argument toggles.
                                   Feedback sends where it is going: 1 on, 0 off
Ctrl+Shift+B toggles it from the app's window, whatever has the focus, and from a Full Screen or
projector window (screens.py, projectors.py).
"""

DEFAULT_BEATS = 4.0
BEATS_RANGE = (0.0, 64.0)


class Blackout:
    """The Outputs' level, stepped each frame by the master clock's beat (Host.run_frame)."""

    def __init__(self, beats=DEFAULT_BEATS):
        self.beats = float(beats)       # how many beats a fade takes; 0: a cut
        self.on = False                 # where it is going: True, to black
        self.level = 1.0                # the Outputs' level now: 1 the picture, 0 black
        self._beat = None               # the master clock's beat when it last moved

    def set(self, on, beat):
        """Fade to black (on) or back, from `beat` of the master clock."""
        self.on = bool(on)
        self._beat = beat
        if self.beats <= 0:
            self.level = self.target

    def toggle(self, beat):
        self.set(not self.on, beat)

    @property
    def target(self):
        return 0.0 if self.on else 1.0

    @property
    def fading(self):
        return self.level != self.target

    def step(self, beat):
        """Move the level towards the target by the beats since the last step (at most 1 in
        `beats`), the master clock now at `beat`. Returns the level."""
        last, self._beat = self._beat, beat
        if not self.fading:
            return self.level
        if self.beats <= 0:
            self.level = self.target
            return self.level
        moved = 0.0 if last is None else max(0.0, beat - last) / self.beats
        if self.on:
            self.level = max(0.0, self.level - moved)
        else:
            self.level = min(1.0, self.level + moved)
        return self.level

    def status(self):
        """{"on": where it is going, "level": now, "fading", "beats"}: the page's badge."""
        return {"on": self.on, "level": self.level, "fading": self.fading, "beats": self.beats}
