"""The edit lock: while an Output is on air, nothing rebuilds the running patch until editing is
unlocked by hand.

Adding, removing or wiring a module builds the patch a second time beside the running one, which can
hold every picture for a moment (Host._swap_in), so the lock engages by itself as an Output goes on
air (Host.shown_outputs) and stays engaged until someone unlocks it. Off air it releases, and once
nothing has been on air for RELOCK_AFTER seconds the next time on air is locked again.

What compiles nothing stays free: values, moving and naming boxes, a Mapping's surfaces. So do the
cues a show plays from a controller or over OSC: a Group's Swap, a Look, /lumensynth/patch/load.
"""

RELOCK_AFTER = 3.0      # s with nothing on air before it counts as off air: an NDI receiver reconnecting, or a
#                         Full Screen's window coming back, isn't the end of the show


def refusal(names):
    """Why an edit can't go in while the Outputs called `names` are on air."""
    return (f"Editing is locked: {', '.join(names)} {'is' if len(names) == 1 else 'are'} on air. "
            "Unlock editing first (above the node graph, or in the Edit menu)")


class EditLock:
    """Whether editing is locked. `shown`, each time: whether any Output is on air now."""

    def __init__(self):
        self._unlocked = False      # by hand, for this time on air
        self._off_since = None      # when the Outputs went off air, while they may only be coming back

    def locked(self, shown):
        return bool(shown) and not self._unlocked

    def set(self, locked, shown):
        """Lock or unlock by hand. Off air there is nothing to unlock: the next time on air is locked."""
        self._unlocked = not locked and bool(shown)
        self._off_since = None

    def step(self, shown, now):
        """Every frame, `now` in seconds: a time on air that has ended takes its unlocking with it.
        `shown` is a callable: it is asked only while unlocked."""
        if not self._unlocked:
            return
        if shown():
            self._off_since = None
        elif self._off_since is None:
            self._off_since = now
        elif now - self._off_since >= RELOCK_AFTER:
            self.set(True, False)
