"""OSC feedback for MagicLumenSynth: send changed parameter values back to controllers
(TouchOSC, Open Stage Control...) on UDP 9011, so their controls follow the host.

After every control change (Host.control_listeners) the host's values (those a value message set, for
one: Host.controls_of, #669) are diffed against what was last
sent, and only what changed goes out, as one bundle: /lumensynth/<instance>/<param> in real
units, plus /norm for floats, and the clock's priority order (/lumensynth/clock_priority). Values are what was set, not where a glide has got to, so a glide
doesn't stream 30 messages a second. A modulated parameter's value does move on its own: the app
calls tick() every frame, which sends what moved. Each target gets at most one bundle per
`min_interval` (about 30 a second); changes in between are merged and the latest wins. A batch
goes as bundles of at most osc.MAX_PACKET bytes (build_bundles): a sync of a big patch's every
value is far more than one UDP packet holds. A TouchOSC tab asks for the instances it shows alone
(/lumensynth/sync <id> ...), so it gets a few packets, theirs first.

Targets are a fixed host (if set) and the controllers that sent OSC (reply_to_sender): each of the
MAX_SENDERS that sent most recently, so TouchOSC and Chataigne connected at once both follow the
host (scoobiekw/MagicLumenSynth#398), where only the last sender used to. A controller
isn't sent back the value it just set (that makes faders jitter) unless `echo` is on, or the same
batch reset it (a double-tap's value and its reset arrive together: the reset moves it); a new
controller gets every value on first contact, as on /lumensynth/sync.

The diff (changed) and the cap (Throttle) are shared with the OSCQuery server's LISTEN stream
(oscquery.py).

Adapted from Magic Moire Studio's osc_feedback.py (copied, not imported).
"""
import socket
import threading
import time
from contextlib import contextmanager

from .osc import build_bundles

FEEDBACK_PORT = 9011
MIN_INTERVAL = 1 / 30               # seconds between batches to one target
MAX_SENDERS = 8                     # the controllers fed back to, the most recent senders
RESET = "/reset"                    # a reset's address ends so (Host.reset): its batch is echoed whole
FULL_EVERY = 1.0                    # seconds between ticks that list every value, not only the moving


def changed(last, msgs):
    """The (address, args) of `msgs` that differ from `last` ({address: args}, what was last
    sent); `last` is updated with them, as sent."""
    out = [(a, v) for a, v in msgs if last.get(a) != v]
    last.update(out)
    return out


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


class OscFeedback:
    def __init__(self, host, port=FEEDBACK_PORT):
        self.host = host                # the Host: controls() lists values, resolve() addresses
        self.enabled = True
        self.target_host, self.port = "", int(port)
        self.ip = None                  # target_host resolved
        self.reply_to_sender = True     # also send to the controllers that sent us OSC
        self.echo = False               # also send a value back to the controller that set it
        self.senders = []               # the IPs that sent OSC, the most recent last (MAX_SENDERS)
        self.synced_senders = set()     # IPs already given a full sync
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.lock = threading.RLock()
        self.last = {}                  # address -> args last sent
        self.throttle = Throttle(self._send, self.lock)
        self.closed = False
        self.sent = 0
        self.error = ""
        self._incoming = threading.local()   # the controller message being handled
        self._next_tick = 0.0           # time.monotonic() when tick() next looks for moved values
        self._next_full = 0.0           # ... and next lists every value (FULL_EVERY)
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

    def close(self):
        with self.lock:
            self.closed = True
            self.throttle.close()
            self.sock.close()
        if self.on_set in self.host.control_listeners:
            self.host.control_listeners.remove(self.on_set)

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

    def on_change(self, controls=None):
        """A control value changed: send what changed since the last send (of `controls`, those
        listed; every value by default)."""
        if controls is None:
            controls = self.host.controls()     # before our lock: the frame thread holds the host's
        with self.lock:                     # lock when it ticks, and then takes ours
            if not self.enabled:
                return
            changed = self._changed(controls)
            origin, own = getattr(self._incoming, "value", None) or (None, None)
            for ip in self.targets():
                msgs = changed
                if ip == origin and own and not self.echo:
                    msgs = [(a, v) for a, v in changed
                            if not any(a == o or a.startswith(o + "/") for o in own)]
                self.throttle.queue(ip, msgs)

    def on_set(self, params):
        """A control changed (Host.control_listeners): `params`, the {(instance id, parameter id)} a
        batch of value messages set, lists those alone (Host.controls_of); None, every value. With
        no one to send to, nothing is listed: every value of a big patch took 14 ms under the
        host's lock, for each message of a fader's stream (#669)."""
        with self.lock:
            if not self.enabled or not self.targets():
                return
        self.on_change(None if params is None else self.host.controls_of(params))

    def tick(self):
        """A frame ran: send the modulated values that moved (at most one bundle per target per
        min_interval). Those that move with no edit alone (Host.moving_controls): every value,
        thousands with their labels, cost a big patch's frames several ms each time; every value
        once each FULL_EVERY, for what changes with no edit and isn't among those."""
        now = time.monotonic()
        with self.lock:                     # no one to send to, or a batch couldn't go yet anyway: don't
            idle = not self.enabled or not self.targets() or now < self._next_tick     # list every value
            full = not idle and now >= self._next_full
            if not idle:
                self._next_tick = now + self.throttle.min_interval
            if full:
                self._next_full = now + FULL_EVERY
        if not idle:
            moving = getattr(self.host, "moving_controls", None)
            self.on_change(None if full or moving is None else moving())

    def restore(self, ip, addrs):
        """Send `ip` the host's values at what `addrs` (control addresses) set: its messages there
        were refused (OSC input off, #580), so its faders go back to show the host's, not where
        the hand left them. Throttled as any change."""
        found = [f for f in map(self.host.resolve, set(addrs)) if f is not None]
        own = {a for a in map(self._own_address, set(addrs)) if a}
        if not ip or not own:
            return
        controls = self.host.controls_of({(inst.id, p.id) for inst, p, _ in found})     # theirs alone: a fader's
        # stream refused, packet by packet, listed every value each time (#669); before our lock, as on_change
        with self.lock:
            if not self.enabled:
                return
            self.throttle.queue(ip, [(a, v) for a, v in controls
                                     if any(a == o or a.startswith(o + "/") for o in own)])

    def seen(self, ip, sync=False, only=None):
        """A packet arrived from `ip`. A new controller gets every value; so does /lumensynth/sync,
        or with `only` (instance or Group ids) only theirs, unless it's the controller's first."""
        with self.lock:
            if ip in self.senders:
                self.senders.remove(ip)
            self.senders.append(ip)
            for gone in self.senders[:-MAX_SENDERS]:    # no longer fed back: a full sync when it's back
                self.synced_senders.discard(gone)
                self.throttle.drop(gone)
            self.senders = self.senders[-MAX_SENDERS:]
            first = ip not in self.synced_senders
            self.synced_senders.add(ip)
            due = sync or (first and ip in self.targets())
        if due:
            self.sync(ip, None if first else only)

    def sync(self, ip=None, only=None):
        """Send every value to `ip`, or to all targets; with `only` (instance or Group ids), the
        values at their addresses alone (/lumensynth/<id>/...): a TouchOSC tab asks for its page's,
        as every value of a big patch is a lot to send each time a tab is picked."""
        msgs = self.host.controls()         # before our lock, as on_change
        if only:                            # in the order asked: the first id's in the first packet
            ranked = [f"/lumensynth/{i}/" for i in only]
            picked = [(next((k for k, p in enumerate(ranked) if a.startswith(p)), None), a, v) for a, v in msgs]
            kept = [(a, v) for k, a, v in sorted((x for x in picked if x[0] is not None), key=lambda x: x[0])]
            msgs = kept or msgs             # ids naming nothing here: every value, as a plain sync
        with self.lock:
            if not self.enabled:
                return
            self.last.update(msgs)
            for target in [ip] if ip else self.targets():
                self.synced_senders.add(target)
                pending = self.throttle.pending.get(target)
                if only and pending:                        # what else is queued still goes, after
                    for a, _ in msgs:
                        pending.pop(a, None)
                else:
                    self.throttle.pending.pop(target, None)     # superseded by the full set
                self.throttle.sent(target)
                self._send(target, msgs)

    def _changed(self, msgs):
        """The (address, args) that differ from what was last sent; remembered as sent."""
        return changed(self.last, msgs)

    # --------------------------------------------------------------- sending
    def _send(self, ip, msgs):
        if not msgs or self.closed:
            return
        try:
            for bundle in build_bundles(msgs):     # several, each small enough to arrive whole
                self.sock.sendto(bundle, (ip, self.port))
            self.sent += len(msgs)
            self.error = ""
        except OSError as e:
            self.error = f"Can't send to {ip}:{self.port}: {e}"
