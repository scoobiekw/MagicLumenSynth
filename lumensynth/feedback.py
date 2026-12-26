"""OSC feedback for MagicLumenSynth: send changed parameter values back to controllers
(TouchOSC, Open Stage Control...) on UDP 9011, so their controls follow the host.

After every control change (Host.control_listeners) the host's values (those a value message set, for
one: Host.controls_of, #669) are diffed against what was last
sent, and only what changed goes out, as one bundle: /lumensynth/<instance>/<param> in real
units, plus /norm for floats, and the clock's priority order (/lumensynth/clock_priority). Values are what was set, not where a glide has got to, so a glide
doesn't stream 30 messages a second. A modulated parameter's value does move on its own: the app
calls tick() every frame, which sends what moved. Controllers get at most one bundle each per
`min_interval` (about 30 a second); changes in between are merged and the latest wins. A batch
goes as bundles of at most osc.MAX_PACKET bytes (build_bundles): a sync of a big patch's every
value is far more than one UDP packet holds. A TouchOSC tab asks for the instances it shows alone
(/lumensynth/sync <id> ...), so it gets a few packets, theirs first.

The frame thread only notes what changed (on_set, tick: Host.control_listeners and each frame run
there, under the host's lock); a thread of its own (Worker) lists those values once, diffs them
once, encodes each batch once and sends it to every controller (#683): listed, diffed and encoded
for each controller on the frame thread, 8 tablets took a frame's work from 7 to 16 ms.

Targets are a fixed host (if set) and the controllers that sent OSC (reply_to_sender): each of the
MAX_SENDERS that sent most recently, so TouchOSC and Chataigne connected at once both follow the
host (scoobiekw/MagicLumenSynth#398), where only the last sender used to. A controller
isn't sent back the value it just set (that makes faders jitter) unless `echo` is on, or the same
batch reset it (a double-tap's value and its reset arrive together: the reset moves it); a new
controller gets every value on first contact, as on /lumensynth/sync.

Which values are due (what was set, what moves, every value each FULL_EVERY, what hasn't been
sent: control_feedback.py) is decided as the web controller's is; the targets, the echo rule, syncs
and the cap per target are this adapter's own. The diff (changed), the cap (Throttle) and the thread
(Worker) are shared with the OSCQuery server's LISTEN stream (oscquery.py).

Adapted from Magic Moire Studio's osc_feedback.py (copied, not imported).
"""
import logging
import socket
import threading
import time
from contextlib import contextmanager

from .control_feedback import FULL_EVERY  # noqa: F401 (feedback.FULL_EVERY, as before)
from .control_feedback import Pace
from .control_feedback import changed
from .control_feedback import listing
from .old_names import Names
from .old_names import american
from .osc import build_bundles

log = logging.getLogger(__name__)
_clock = time.monotonic                 # the Worker's: a test may stand time.monotonic still

FEEDBACK_PORT = 9011
MIN_INTERVAL = 1 / 30               # seconds between batches to one target
MAX_SENDERS = 8                     # the controllers fed back to, the most recent senders
RESET = "/reset"                    # a reset's address ends so (Host.reset): its batch is echoed whole


class Throttle:
    """At most one batch per `min_interval` to each target: send(target, [(address, args)]) is
    called with the target's changes, those queued in between merged (the latest wins). `lock`
    (an RLock) guards it: hold it to call queue(), drop() and sent(); the timer takes it."""

    def __init__(self, send, lock, min_interval=MIN_INTERVAL):
        self.send, self.lock, self.min_interval = send, lock, min_interval
        self.pending = {}               # target -> {address: args} waiting for its slot
        self.next_ok = {}               # target -> time.monotonic() when it may be sent to again
        self.timer = None
        self.closed = False

    def queue(self, target, msgs):
        if not msgs or self.closed:
            return
        self.pending.setdefault(target, {}).update(msgs)
        wait = self.next_ok.get(target, 0) - time.monotonic()
        if wait <= 0:
            self.sent(target)
            self.send(target, list(self.pending.pop(target).items()))
        elif not self.timer:
            self.timer = threading.Timer(wait, self._flush)
            self.timer.daemon = True
            self.timer.start()

    def sent(self, target):
        """A batch goes to `target` now (queue's, or one sent around it): the next waits."""
        self.next_ok[target] = time.monotonic() + self.min_interval

    def drop(self, target):
        """Forget what waits for `target` (superseded, or the target has gone)."""
        self.pending.pop(target, None)
        self.next_ok.pop(target, None)

    def _flush(self):
        with self.lock:
            self.timer = None
            if self.closed:
                return
            for target in list(self.pending):
                self.queue(target, list(self.pending.pop(target).items()))

    def close(self):
        with self.lock:
            self.closed = True
            if self.timer:
                self.timer.cancel()
                self.timer = None


class Worker:
    """A thread of its own for a server's feedback, off the frame thread (#683). post() an event,
    from any thread, cheaply; the thread runs process(events) with every event posted since it
    last ran, in order; after a run in which process says it sent something (returns true), not
    again for `interval` seconds unless an event is urgent. process's errors are logged, and it
    carries on."""

    def __init__(self, process, name, interval=0.0):
        self.process, self.interval = process, interval
        self._events = []
        self._cond = threading.Condition()
        self._busy = self._urgent = self.closed = False
        self._next = 0.0                # _clock() when it may run again
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)
        self.thread.start()

    def post(self, event, urgent=False):
        with self._cond:
            if not self.closed:
                self._events.append(event)
                self._urgent = self._urgent or urgent
                self._cond.notify_all()

    def _run(self):
        while True:
            with self._cond:
                while not self._events and not self.closed:
                    self._cond.wait()
                while not self.closed and not self._urgent and (wait := self._next - _clock()) > 0:
                    self._cond.wait(min(wait, self.interval))
                if self.closed:
                    return
                events, self._events = self._events, []
                self._urgent, self._busy = False, True
            sent = False
            try:
                sent = self.process(events)
            except Exception:
                log.exception("%s", self.thread.name)
            finally:
                with self._cond:
                    self._busy = False
                    if sent:                # a run that sent nothing (a tick, nothing moved) keeps
                        self._next = _clock() + self.interval   # the next change waiting not
                    self._cond.notify_all()

    def take(self):
        """The events posted since the run began, taken (process's, to look at mid-run)."""
        with self._cond:
            events, self._events = self._events, []
            return events

    def put_back(self, events, urgent=False):
        """Events taken, to be processed first in the next run."""
        with self._cond:
            if events and not self.closed:
                self._events[:0] = events
                self._urgent = self._urgent or urgent
                self._cond.notify_all()

    def wait_idle(self, timeout=2.0):
        """Whether every event posted so far has been processed, waiting up to `timeout` s for it."""
        until = _clock() + timeout
        with self._cond:
            while (self._events or self._busy) and not self.closed:
                left = until - _clock()
                if left <= 0:
                    return False
                self._cond.wait(left)
            return True

    @contextmanager
    def held(self, timeout=2.0):
        """Once the thread is idle (up to `timeout` s), keep it from starting a run until the block
        ends, so what the block posts is processed in one run (tests: a burst a loaded machine's
        scheduler can't split, #644). Only post from inside: the run that would take the events
        can't start."""
        with self._cond:                # an RLock: post() from this thread takes it again
            self.wait_idle(timeout)
            yield

    def close(self):
        with self._cond:
            self.closed = True
            self._events = []
            self._cond.notify_all()


class OscFeedback:
    def __init__(self, host, port=FEEDBACK_PORT):
        self.host = host                # the Host: controls() lists values, resolve() addresses
        self.enabled = True
        self.target_host, self.port = "", int(port)
        self.ip = None                  # target_host resolved
        self.reply_to_sender = True     # also send to the controllers that sent us OSC
        self.old_names = False          # send by the names of 0.3 and earlier (old_names.py)
        self.echo = False               # also send a value back to the controller that set it
        self.senders = []               # the IPs that sent OSC, the most recent last (MAX_SENDERS)
        self.synced_senders = set()     # IPs already given a full sync
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.lock = threading.RLock()   # guards the settings and senders; never held while asking the host
        self.last = {}                  # address -> args last sent (the worker's alone)
        self.min_interval = MIN_INTERVAL
        self.closed = False
        self.sent = 0
        self.error = ""
        self._incoming = threading.local()   # the controller message being handled
        self.pace = Pace(self.min_interval)     # when tick() lists what moved, and every value
        self.worker = Worker(self._work, "OSC feedback", self.min_interval)
        host.control_listeners.append(self.on_set)

    def configure(self, enabled=None, host=None, port=None, reply_to_sender=None, echo=None):
        if host is not None:
            host = str(host).strip()
            try:                        # outside the lock: a slow lookup mustn't stall OSC
                ip = socket.gethostbyname(host) if host else None
            except OSError:
                ip = None
        with self.lock:
            if enabled is not None:
                self.enabled = bool(enabled)
            if host is not None:
                self.target_host, self.ip = host, ip
            if port is not None:
                self.port = int(port)
            if reply_to_sender is not None:
                self.reply_to_sender = bool(reply_to_sender)
            if echo is not None:
                self.echo = bool(echo)

    def use_old_names(self, on):
        """Send by the names of 0.3 and earlier, or by those of now: every value again when it changes."""
        with self.lock:
            changed_now, self.old_names = self.old_names != bool(on), bool(on)
        if changed_now:
            self.sync()

    def close(self):
        with self.lock:
            self.closed = True
        self.worker.close()
        self.sock.close()
        if self.on_set in self.host.control_listeners:
            self.host.control_listeners.remove(self.on_set)

    def wait_sent(self, timeout=2.0):
        """Whether what was posted so far has been sent, waiting up to `timeout` s (tests)."""
        return self.worker.wait_idle(timeout)

    def status(self):
        with self.lock:
            return {"enabled": self.enabled, "targets": [f"{ip}:{self.port}" for ip in self.targets()],
                    "host": self.target_host, "resolved": bool(self.ip) or not self.target_host,
                    "sent": self.sent, "error": self.error}

    def targets(self):
        out = [self.ip] if self.ip else []
        if self.reply_to_sender:
            out += [ip for ip in self.senders if ip not in out]
        return out

    # ---------------------------------------------------------------- events
    def _own_address(self, addr):
        """The value address a control message sets (its /norm and /depth forms included)."""
        found = self.host.resolve(addr)
        if found is None:
            return None
        inst, p, suffix = found
        own = f"/lumensynth/{inst.id}/{p.id}"
        if suffix.startswith("mod/"):
            return own + "/mod/" + suffix.split("/")[1]
        return own + "/depth" if suffix == "depth" else own

    @contextmanager
    def incoming(self, ip, addrs):
        """Wrap the handling of a controller's messages (an address, or a list of them: a
        batch), so the values they set aren't echoed to it."""
        addrs = [addrs] if isinstance(addrs, str) else addrs
        own = {a for a in map(self._own_address, set(addrs)) if a}
        if any(a.lower().rstrip("/").endswith(RESET) for a in addrs):
            own = set()                     # a reset (Host.reset: a double-tap) moves the control back
        self._incoming.value = (ip, own) if ip else None
        try:
            yield
        finally:
            self._incoming.value = None

    def on_set(self, params):
        """A control changed (Host.control_listeners, on the frame thread): `params`, the {(instance
        id, parameter id)} a batch of value messages set, lists those alone (Host.controls_of); None,
        every value. Only noted here, with the controller that sent it (incoming); the worker
        lists, diffs and sends. With no one to send to, nothing is noted: every value of a big
        patch took 14 ms under the host's lock, for each message of a fader's stream (#669)."""
        with self.lock:
            if not self.enabled or not self.targets():
                return
        origin, own = getattr(self._incoming, "value", None) or (None, None)
        self.worker.post(("set", None if params is None else frozenset(params), origin, own))

    def tick(self):
        """A frame ran: send the modulated values that moved (at most one bundle per target per
        min_interval). Those that move with no edit alone (Host.moving_controls): every value,
        thousands with their labels, cost a big patch's frames several ms each time; every value
        once each FULL_EVERY, for what changes with no edit and isn't among those. Only noted
        here: the worker lists them."""
        with self.lock:                     # no one to send to, or a batch couldn't go yet anyway: don't
            full = self.pace.tick() if self.enabled and self.targets() else None    # list every value
        if full is not None:
            self.worker.post(("tick", full))

    def restore(self, ip, addrs):
        """Send `ip` the host's values at what `addrs` (control addresses) set: its messages there
        were refused (OSC input off, #580), so its faders go back to show the host's, not where
        the hand left them. Throttled as any change."""
        found = [f for f in map(self.host.resolve, set(addrs)) if f is not None]
        own = {a for a in map(self._own_address, set(addrs)) if a}
        if ip and own:                      # theirs alone: a fader's stream refused, packet by packet,
            keys = frozenset((inst.id, p.id) for inst, p, _ in found)  # listed every value each time (#669)
            self.worker.post(("restore", ip, own, keys))

    def seen(self, ip, sync=False, only=None):
        """A packet arrived from `ip`. A new controller gets every value; so does /lumensynth/sync,
        or with `only` (instance or Group ids) only theirs, unless it's the controller's first."""
        with self.lock:
            if ip in self.senders:
                self.senders.remove(ip)
            self.senders.append(ip)
            for gone in self.senders[:-MAX_SENDERS]:    # no longer fed back: a full sync when it's back
                self.synced_senders.discard(gone)
            self.senders = self.senders[-MAX_SENDERS:]
            first = ip not in self.synced_senders
            self.synced_senders.add(ip)
            due = sync or (first and ip in self.targets())
        if due:
            self.sync(ip, None if first else only)

    def sync(self, ip=None, only=None):
        """Send every value to `ip`, or to all targets; with `only` (instance or Group ids), the
        values at their addresses alone (/lumensynth/<id>/...): a TouchOSC tab asks for its page's,
        as every value of a big patch is a lot to send each time a tab is picked. At once: not
        held for the next batch's turn."""
        self.worker.post(("sync", ip, list(only) if only else None), urgent=True)

    # ---------------------------------------------------------------- the worker
    def _work(self, events):
        """What `events` (on_set's, tick's, restore's and sync's, in order) say, sent: their values
        listed once (every value if any of them asks), diffed once against what was last sent,
        each batch encoded once for every controller it goes to. Whether it sent anything."""
        with self.lock:
            if not self.enabled or self.closed:
                return False
            echo = self.echo
        before = self.sent
        sets = [e for e in events if e[0] == "set"]
        ticks = [e[1] for e in events if e[0] == "tick"]
        restores = [e for e in events if e[0] == "restore"]
        syncs = [e for e in events if e[0] == "sync"]
        every = bool(syncs) or any(e[1] is None for e in sets) or any(ticks)
        keys = set().union(*(e[1] for e in sets if e[1] is not None), *(e[3] for e in restores))
        controls = listing(self.host, keys, every, moving=bool(ticks))
        late = self.worker.take()           # batches applied while we listed: their values may be in
        self.worker.put_back(late, any(e[0] == "sync" for e in late))     # the listing, so theirs are held back from their senders
        late_sets = [e for e in late if e[0] == "set"]  # too; they run next time, as all late events
        with self.lock:
            targets = self.targets()
        batch = changed(self.last, list(dict(controls).items())) if sets or ticks else []
        for _, ip, own, _ in restores:      # its faders back, whatever was sent before
            self._deliver([ip], [(a, v) for a, v in controls if _under(a, own)])
        given = {}                          # target -> the addresses a sync just sent it (None: every one)
        for _, ip, only in syncs:
            msgs = _ranked(controls, only) if only else controls
            self.last.update(msgs)
            to = [ip] if ip else targets
            with self.lock:
                self.synced_senders.update(to)
            for t in to:
                if msgs is controls or given.get(t, ()) is None:
                    given[t] = None
                else:
                    given.setdefault(t, set()).update(a for a, _ in msgs)
            self._deliver(to, msgs)
        if not batch:
            return self.sent != before
        held = {} if echo else _echoes(sets + late_sets)
        alike = {}                          # (held back, given) -> the targets sent the same batch
        for t in targets:
            if given.get(t, ()) is not None:
                alike.setdefault((frozenset(held.get(t, ())), frozenset(given.get(t, ()))), []).append(t)
        for (own, done), to in alike.items():
            self._deliver(to, [(a, v) for a, v in batch if a not in done and not _under(a, own)])
        return self.sent != before

    # --------------------------------------------------------------- sending
    def _deliver(self, ips, msgs):
        """Send `msgs` to each of `ips`, encoded once (the worker's)."""
        if not msgs or not ips or self.closed:
            return
        if self.old_names:
            names = Names.of(self.host)
            msgs = [names.message(a, v) for a, v in msgs]
        bundles = build_bundles(msgs)       # several, each small enough to arrive whole
        for ip in ips:
            try:
                for bundle in bundles:
                    self.sock.sendto(bundle, (ip, self.port))
                self.sent += len(msgs)
                self.error = ""
            except OSError as e:
                self.error = f"Can't send to {ip}:{self.port}: {e}"


def _under(addr, own):
    """Whether `addr` is one of the addresses `own` or below one."""
    return any(addr == o or addr.startswith(o + "/") for o in own)


def _ranked(msgs, only):
    """`msgs` at the addresses of the instances or Groups `only` (/lumensynth/<id>/...), in the
    order asked: the first id's in the first packet; every one if the ids name nothing here."""
    ranked = [f"/lumensynth/{i}/" for i in dict.fromkeys(j for i in only for j in (i, american(i)))]   # a 0.3 layout's too
    picked = [(next((k for k, p in enumerate(ranked) if a.startswith(p)), None), a, v) for a, v in msgs]
    kept = [(a, v) for k, a, v in sorted((x for x in picked if x[0] is not None), key=lambda x: x[0])]
    return kept or msgs


def _echoes(sets):
    """{controller: the addresses not sent back to it}: what its batches among `sets` (on_set's
    events, in order) set, unless a later batch from elsewhere may have set it too (then it gets
    the value): one that set the same parameter, or one that may have set anything (params None)."""
    last = {}                           # (instance id, parameter id) -> the last batch that set it
    for k, (_, params, _, _) in enumerate(sets):
        for key in params or ():
            last[key] = k
    out = {}
    for k, (_, _, origin, own) in enumerate(sets):
        if not origin:
            continue
        anything = max((j for j, e in enumerate(sets) if e[1] is None and e[2] != origin), default=-1)
        for o in own or ():
            parts = o.split("/")
            if max(last.get((parts[2], parts[3]), k), anything) <= k:
                out.setdefault(origin, set()).add(o)
    return out
