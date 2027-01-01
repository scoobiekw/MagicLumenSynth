"""Control feedback: which values controllers are due, for OSC feedback (feedback.py) and the web
controller (web_controller.py) alike (scoobiekw/MagicLumenSynth#723).

Both follow the Host the same way, so it is decided here once:

    what was set      Host.control_listeners says which parameters a batch of value messages set
                      ({(instance id, parameter id)}, or None: anything); Noted keeps them for the
                      sender's thread (the listener runs on the frame thread, under the Host's lock,
                      so it only notes).
    what moves        Host.moving_controls: what changes with no edit (a modulated parameter, the
                      tallies, the tempo), listed at each tick (Pace, at most every `interval`).
    every value       once each FULL_EVERY s (Pace), for what changes with no edit and isn't among
                      those (labels, a Matrix's /loops, a Router's inputs).
    what a listener   changed(last, msgs): of what was listed, what differs from what it was last
    hasn't heard      sent.

listing() lists the Host once for a pass, however many listeners it goes to. What stays each
adapter's own: OSC's targets, its echo rule, its syncs and its per-target Throttle; the web
controller's filter to the addresses its layout listens on, and its pages.
"""
import threading
import time

from . import background

FULL_EVERY = 1.0                    # s between passes that list every value, not only what moves
EVERY = "listing every value for the controllers"       # the jobs (background.py), as the frame log names them
SOME = "listing what moved for the controllers"


def changed(last, msgs):
    """The (address, args) of `msgs` that differ from `last` ({address: args}, what a listener was
    last sent); `last` is updated with them, as sent."""
    out = [(a, v) for a, v in msgs if last.get(a) != v]
    last.update(out)
    return out


class Noted:
    """What batches of value messages set since the sender last asked (Host.control_listeners
    calls it, on the frame thread: noting is all it does there). Thread safe."""

    def __init__(self):
        self._lock = threading.Lock()
        self._params, self._every = set(), False

    def __call__(self, params):
        """A batch set `params` ({(instance id, parameter id)}); None: it may have set anything."""
        with self._lock:
            if params is None:
                self._every = True
            else:
                self._params |= set(params)

    def take(self):
        """What was noted since last asked, forgotten: ({(instance id, parameter id)}, every)."""
        with self._lock:
            params, every = self._params, self._every
            self._params, self._every = set(), False
        return params, every


class Pace:
    """When a tick lists what moves, and when it lists every value. `clock()` gives seconds (a test
    gives a fake one). One thread calls it (the frame thread's tick, or a sender's loop)."""

    def __init__(self, interval, full_every=FULL_EVERY, clock=None):
        self.interval, self.full_every = interval, full_every
        self.clock = clock or (lambda: time.monotonic())    # looked up each time: tests stand it still
        self.reset()

    def reset(self):
        """The next tick lists every value."""
        self._next_tick = self._next_full = float("-inf")

    def tick(self):
        """None: too soon after the last tick; False: list what moves; True: list every value."""
        now = self.clock()
        if now < self._next_tick:
            return None
        self._next_tick = now + self.interval
        if now < self._next_full:
            return False
        self._next_full = now + self.full_every
        return True


def listing(host, params=(), every=False, moving=False):
    """The Host's [(address, args)] for one pass, listed once: every value with `every` (a frame may
    run between instances); else the values of `params` ({(instance id, parameter id)}), and with
    `moving` what moves with no edit (Host.moving_controls)."""
    with background.job(host, EVERY if every else SOME):
        if every:
            return host.controls(breathe=True)
        out = host.controls_of(params) if params else []
        if moving:
            listed = getattr(host, "moving_controls", None)     # a test's stand-in Host may have none
            out = out + (listed() if listed is not None else host.controls())
        return out
