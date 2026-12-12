"""Measurements: numbers inputs keep up to date between frames (docs/modulation-sources.md,
section 0), such as a Tracker's x, an audio band or a DMX channel. Followers (modulators.py)
follow them.

Input threads offer what they can measure, then publish values as they arrive; the frame thread
takes one frozen snapshot a frame (Host.set_time), so every modulator in a frame sees the same
values and the frame thread never waits on an input. The store has a lock of its own and never
takes Host.lock.

    store.offer("Tracker 1/x", "x", BIPOLAR, group="Tracker 1", owner=service)
    store.publish({"Tracker 1/x": 0.25})                # any thread
    snap = store.take()                                 # the frame thread, once a frame
    snap.value("Tracker 1/x")                           # 0.25; a name nobody offers reads 0
    snap.measured("Tracker 1/x")                        # True: published since it was offered

One offered but not yet published also reads 0, but isn't measured (Snapshot.measured): a
Trigger from a Measurement (measure_triggers.py) waits for a real value before it can arm.

An owner whose input starts again (a source in a Tracker's picture opens or reopens) calls
restart(names): Snapshot.restarts(name) counts it, and such a Trigger waits for the Measurement to
settle again (#190).

A Measurement's name is "<input>/<what>"; its group (what the page lists it under) defaults to
the part before the first "/". Its polarity says its range: UNIPOLAR 0..1, BIPOLAR -1..+1, SECONDS 0 and up (a Media's total and
remaining time: a Follower clamps one to 0..1, so a Follower follows its progress instead).
Offered with clocked=True (a Media's play head: exact, not a sensor), a Trigger from it needs no
time to settle (measure_triggers.py; Snapshot.clocked).
Offered with peak=True (audio), take() gives the largest value published since the last take, so
a hit that falls between two frames is not lost; once taken, it starts again from the latest.
An owner withdraws what it offered (withdraw), and only what it still owns: a Tracker's service
rebuilt by a live edit offers the same names before the old one is released.

An input may also publish a block of samples under a name (publish_samples: the audio input's
waveform, "audio/wave", which MilkDrop presets draw), kept as the latest block, not as a value a
Follower can follow; a snapshot gives it (samples), and its owner withdraws it with the rest.
"""
import threading
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np

UNIPOLAR, BIPOLAR, SECONDS = "unipolar", "bipolar", "seconds"
POLARITIES = (UNIPOLAR, BIPOLAR, SECONDS)
RANGES = {UNIPOLAR: (0.0, 1.0), BIPOLAR: (-1.0, 1.0), SECONDS: (0.0, 1.0)}     # a Follower's (Follower.target)


@dataclass(frozen=True)
class Offer:
    name: str
    label: str
    polarity: str
    group: str
    peak: bool = False
    clocked: bool = False


class Snapshot:
    """The Measurements as one frame sees them: frozen."""

    def __init__(self, values=None, offers=None, restarts=None, samples=None):
        self._values = MappingProxyType(dict(values or {}))
        self._offers = MappingProxyType(dict(offers or {}))
        self._restarts = MappingProxyType(dict(restarts or {}))
        self._samples = MappingProxyType(dict(samples or {}))

    def samples(self, name):
        """The latest block of samples published as `name` (a read-only NumPy array), or None."""
        return self._samples.get(name)

    def value(self, name):
        """The Measurement's value, 0 if nothing offers it (a deleted Tracker, no audio device)."""
        return self._values.get(name, 0.0) if name in self._offers else 0.0

    def measured(self, name):
        """True once the Measurement has been published since it was offered (a value() of 0
        before then means nothing has been measured yet, not a measured 0)."""
        return name in self._offers and name in self._values

    def restarts(self, name):
        """How many times the Measurement's input has started again (Measurements.restart)."""
        return self._restarts.get(name, 0)

    def clocked(self, name):
        """True if it was offered clocked (a play head): a Trigger from it needs no settling."""
        offer = self._offers.get(name)
        return bool(offer and offer.clocked)

    def polarity(self, name):
        """UNIPOLAR or BIPOLAR; None if nothing offers it."""
        offer = self._offers.get(name)
        return offer.polarity if offer else None

    def __contains__(self, name):
        return name in self._offers

    def offers(self):
        """Every offered Measurement, as Offer, in the order offered."""
        return list(self._offers.values())


EMPTY = Snapshot()


class Measurements:
    def __init__(self):
        self._lock = threading.Lock()
        self._offers = {}           # name -> Offer
        self._owners = {}           # name -> who offered it
        self._latest = {}           # name -> the last value published
        self._peaks = {}            # name -> the largest since the last take (peak offers only)
        self._restarts = {}         # name -> how many times its input has started again
        self._samples = {}          # name -> (owner, the latest block of samples)

    def offer(self, name, label, polarity, group=None, peak=False, owner=None, clocked=False):
        if polarity not in POLARITIES:
            raise ValueError(f"a Measurement's polarity is one of {POLARITIES}, not {polarity!r}")
        offer = Offer(name, label, polarity, name.split("/")[0] if group is None else group, peak, clocked)
        with self._lock:
            self._offers[name] = offer
            self._owners[name] = owner

    def withdraw(self, owner, names=None):
        """Withdraw what `owner` offered (only `names`, if given) and still owns."""
        with self._lock:
            for name in [n for n, o in self._owners.items() if o is owner and (names is None or n in names)]:
                for d in (self._offers, self._owners, self._latest, self._peaks, self._restarts):
                    d.pop(name, None)
            for name in [n for n, (o, _) in self._samples.items() if o is owner and (names is None or n in names)]:
                del self._samples[name]

    def rename(self, old, new):
        """An input named `old` is now `new`: its Measurements "<old>/<what>" become "<new>/<what>"
        (with their values, so a Follower moved to the new name finds them on the next frame)."""
        with self._lock:
            for name in [n for n in self._offers if n.startswith(old + "/")]:
                moved = new + name[len(old):]
                o = self._offers.pop(name)
                self._offers[moved] = Offer(moved, o.label, o.polarity, new if o.group == old else o.group, o.peak,
                                           o.clocked)
                for d in (self._owners, self._latest, self._peaks, self._restarts):
                    if name in d:
                        d[moved] = d.pop(name)

    def restart(self, names):
        """The input behind `names` has started again (a source in its picture has opened):
        what it measures from now is new, so a Trigger from it settles again (#190)."""
        with self._lock:
            for name in names:
                if name in self._offers:
                    self._restarts[name] = self._restarts.get(name, 0) + 1

    def publish(self, values):
        """New values, {name: value}; names nobody offers are ignored."""
        with self._lock:
            for name, v in values.items():
                offer = self._offers.get(name)
                if offer is None:
                    continue
                v = float(v)
                self._latest[name] = v
                if offer.peak:
                    self._peaks[name] = max(self._peaks.get(name, v), v)

    def publish_samples(self, name, samples, owner=None):
        """The latest block of samples `name` (any thread): a copy is kept, read-only. An owner
        that offers nothing (withdrawn: its device stopped) is ignored, as publish ignores names
        nobody offers, so a block published as it withdraws isn't kept."""
        block = np.array(samples, dtype=np.float32)
        block.flags.writeable = False
        with self._lock:
            if owner is not None and not any(o is owner for o in self._owners.values()):
                return
            self._samples[name] = (owner, block)

    def take(self):
        """A frozen Snapshot of every Measurement now (peak offers: the peak since the last take)."""
        with self._lock:
            values = {**self._latest, **self._peaks}
            self._peaks = {}
            return Snapshot(values, self._offers, self._restarts, {n: b for n, (_, b) in self._samples.items()})
