"""OSC for MagicLumenSynth: UDP in on 9010, no extra dependencies.

Every message goes to Host.apply_control_messages (in batches, on the frame thread: OscServer),
the same path the rest of the host uses:

    /lumensynth/<instance>/<param>         value in real units (choices: name or index;
                                           toggles: 1/0, no argument toggles)
    /lumensynth/<instance>/<trigger>       fire a Trigger (any argument or none): at once, or at
                                           the next beat or bar of the master clock
    /lumensynth/<instance>/<param>/norm    0..1 through the parameter's curve (linear or log), over
                                           its Range
    /lumensynth/<instance>/<param>/now     the value with no glide, there on the next frame: for a
                                           timeline's automation (Chataigne), which draws its own
                                           curve (/norm/now: 0..1); a quantized one still waits
    /lumensynth/<instance>/<param>/norm/now   the same, as 0..1
    /lumensynth/<instance>/<param>/glide <s>   a float's glide time in this patch, 0-60 s (none: back
                                           to the module's), saved with the patch
    /lumensynth/<instance>/glide/<param> <s>   the same, as OSCQuery lists it
    /lumensynth/<instance>/<param>/range <min> <max>   a float's Range in this patch (none: back
                                           to the module's own range); values clamp to it
    /lumensynth/<instance>/<param>/depth   a field-driven parameter's depth
    /lumensynth/<instance>/<rate>/halve    a rate's ÷2 button: half as fast (stops at its range's end)
    /lumensynth/<instance>/<rate>/double   its ×2 button: twice as fast (stops at its range's end)
    /lumensynth/<instance>/<param>/mod/<setting>   its LFO: shape (sine, bounce, loop, saw_down,
                                           square, random_step, smooth_random, once; triangle and
                                           saw_up are bounce and loop; off removes it), sync 1/0,
                                           rate (a division such as "1/4" or "2 bars", or Hz when
                                           free), scale 0.25..4 (the period x it), restart (clock,
                                           bar or free), phase 0..1, depth -1..1, min and max 0..1
                                           (the window it swings in)
    /lumensynth/<instance>/<param>/mod/start   start a once modulator's pass (a Trigger)
    /lumensynth/<instance>/<param>/mod/<setting>/norm   rate, scale, phase, depth, min or max as 0..1
    /lumensynth/<group>/<control>          a Group's Control: its inner parameter (and /norm, /mod/...)
    /lumensynth/<router>/program <n>       cut input n straight to a Router's Program (at its quantize)
    /lumensynth/<router>/preview <n>       line input n up on its Preview (at once)
    /lumensynth/<router>/take              swap Program and Preview (a Trigger, at its quantize)
    /lumensynth/<router>/take/pending      feedback only: 1 while a Take waits for its quantize point
    /lumensynth/<router>/quantize <when>   immediate, next_beat (default) or next_bar
    /lumensynth/<group>/swap <name>        a Group's inside becomes the library Group <name> (live)
    /lumensynth/<router>/look <n> <name>   deprecated: swap the Group on input n (or place one there)
    /lumensynth/<router>/look/save <n> <name>   deprecated: save the chain on input n to the Group library
    /lumensynth/sync [<instance> ...]      send every value back (feedback, on 9011); with instance
                                           (or Group) ids, theirs alone: a TouchOSC tab's page
    /lumensynth/<router>/inputs <n>        feedback only: how many inputs the Router offers
    /lumensynth/<router>/inputs/labels     feedback only: what feeds each input, in order
    /lumensynth/<instance>/tally           feedback only: on_air, previewed or idle, for a tally light
    /lumensynth/<instance>/<param>/label   feedback only: a Control's name, or a Matrix output's label
    /lumensynth/tap                        a tap on tap tempo (the master clock; a Trigger)
    /lumensynth/halve_tempo, /double_tempo   tap tempo's ÷2 and ×2 (Triggers)
    /lumensynth/resync                     the beat nearest now starts a bar (a Trigger); these
                                           and tap also go to Pulse when set to (pulse_out.py)
    /lumensynth/tempo_up, /tempo_down      one BPM up or down (Triggers)
    /lumensynth/quantize <when>            the global Quantize: immediate, next_beat or next_bar
    /lumensynth/clock_source               feedback only: the source leading the master clock
    /lumensynth/beats_per_bar <n>          the master clock's bar, 1-16 beats
    /lumensynth/restart_on_bar <1|0>       modulators restart on the bar (those left to the clock)
    /lumensynth/clock_priority <id> ...    the clock sources' priority order
    /lumensynth/transport/play, /pause, /stop   the show position (transport.py; Triggers)
    /lumensynth/transport/locate <s>       jump the show position there (feedback sends position)
    /lumensynth/transport/playing <1|0>    play or pause
    /lumensynth/transport/rate <x>         show seconds a second, -4..4
    /lumensynth/transport/loop <1|0>, /length <s>   at its length (0: open-ended) go back to 0 s
    /lumensynth/cues/go, /back, /reset     the Master list (cues.py): the next cue, the one before, or
                                           have the next Go start the first (Triggers)
    /lumensynth/cues/goto <n>              start its cue n, 1 the first (feedback sends /current, /next)
    /lumensynth/cues/start <id>            start the cue with that id, whichever list it is in
    /lumensynth/cues/list/<id>/launch      start the cue list with that id at its first cue
    /lumensynth/cues/list/<id>/go, /back, /reset   the next cue of that list, the one before, or have
                                           its next Go start the first
    /lumensynth/link <1|0>                 Ableton Link on or off (shares tempo and bars)
    /lumensynth/resolume_address <host>    Resolume's OSC input (127.0.0.1), asked for its tempo
    /lumensynth/resolume_port <n>          ... and its port (7000)
    /lumensynth/resolume_listen_port <n>   Resolume's OSC output port, its answers (3335)
    /lumensynth/stage_white <K>            the Stage white, 1800-10000 K
    /lumensynth/saved_color/<1-8> <colour>   one of the patch's saved colours (saved_colours.py),
                                           "#rrggbb" or red, green and blue, 0 to 1
    /lumensynth/frame_rate <60|50|30|25|auto>   the frame rate (File > Settings); feedback also
                                           sends /lumensynth/fps, a readout
    /lumensynth/blackout [<1|0>]           Blackout: every Output fades to black over File > Settings'
                                           beats, or back; no argument toggles (Ctrl+Shift+B)
    /lumensynth/fullscreen/toggle          every projector off; again: back on (Ctrl+Shift+D)
    /lumensynth/canvas <w> <h>             run the patch at that canvas (host.canvas_size)
    /lumensynth/patch/load <path>          open a patch file (on this computer), at the next frame
    /lumensynth/<instance>/preset/save <name>    save the instance's values as a Preset of its module
    /lumensynth/<instance>/preset/recall <name>  recall a Preset of its module onto it (values glide)
    /lumensynth/<instance>/copy_to <other>     Copy values to: another instance of its module takes its
                                           values, modulators and field depths (one undo step, #144)
    /lumensynth/<instance>/swap_with <other>   Swap values with: the two swap them (one undo step)
    /lumensynth/<instance>/defaults        Reset to defaults: as a new one of its module starts
                                           (Ranges and glide times included)
    /lumensynth/<instance>/reset           every parameter back to the patch as saved
    /lumensynth/<instance>/<param>/reset   one parameter back to the patch as saved
    /lumensynth/<matrix>/output<n> <input> [confirm]   route an input into a Matrix's output (0:
                                           nothing); a Feedback crosspoint needs "confirm" after it
    /lumensynth/<matrix>/<output>/loops    feedback only: the inputs that would feed back in that output
    /lumensynth/<matrix>/<output>/offered <n> ...   feedback only: the inputs that output offers, in order
    /lumensynth/<matrix>/<output>/filtered <n> ...   feedback only: the inputs its Filter leaves out, which
                                           the output refuses (one it shows already stays)
    /lumensynth/<matrix>/salvo/save <name>   save a Matrix's Salvo: what is held for Take, else all
    /lumensynth/<matrix>/salvo/load <name>   load it: held for Take in Take mode, else at once
    /lumensynth/<matrix>/salvo/remove <name>  remove it
    /lumensynth/<matrix>/salvo/loaded <name>   feedback only: the Salvo loaded last
    /lumensynth/<matrix>/label/<output> <text>   name a Matrix's output ("Deck 1"; 1 to 32 characters)
    /lumensynth/<matrix>/filter/<output> <input> <1|0>   check or uncheck a Source in an output's
                                           Filter: an unchecked one isn't offered on its panel (#640)
    /lumensynth/<matrix>/filter/clear      check every Source again, for every output
    /lumensynth/<matrix>/filterset/save|load|remove <name>   a named copy of the whole Filter
    /lumensynth/<matrix>/filterset/loaded <name>   feedback only: the Filter set loaded last
    /lumensynth/<mapping>/surface/<id>/corner/<1-4> <x> <y>   a Mapping surface's corner pin (0..1, +y down)
    /lumensynth/<mapping>/surface/<id>/from/<1-4> <x> <y>     ... a corner of its input region
    /lumensynth/<mapping>/surface/<id>/nudge <dx> <dy>        move its whole pin, in output px
    /lumensynth/<mapping>/surface/<id>/bend <l> <r> <t> <b>   bend its mesh for a curved screen: each edge's bow
    /lumensynth/<mapping>/mask/<id>/point/<n> <x> <y>   move a point of a Mapping's mask (0..1, +y down)
    /lumensynth/<mapping>/mask/<id>/enabled <0|1>   the mask on or off
    /lumensynth/<mapping>/keystone/<1-4> <x> <y>   a corner of its keystone frame: surfaces and masks follow
    /lumensynth/<mapping>/keystone/reset   put the frame back on the output's corners, moving nothing
    /lumensynth/<mapping>/mapping/save <name>  save its calibration as a mapping file
    /lumensynth/<mapping>/mapping/load <name>  load a mapping file onto it
    /lumensynth/<compositor>/order <n> <n> ...  its layers' z order: layer numbers, bottom first
    /lumensynth/<tracker>/pick <x> <y>     take a Tracker's hue, or a Key's key colour, from that point of its
                                           picture (-1..1, +y down)
    /lumensynth/<ptz>/ptz/learn sweep|cancel   find a PTZ camera's ranges by an automatic sweep, or stop
    /lumensynth/<ptz>/ptz/mark left|right|down|up|wide|tele   say the camera is at that end of its range
    /lumensynth/<ptz>/ptz/edit <field> <low> <high>   set a range by hand: pan, tilt, zoom, focus (raw),
                                           pan_degrees or tilt_degrees
    /lumensynth/<ptz>/ptz/save [<name>]    keep its profile in the settings folder
    /lumensynth/<ptz>/ptz/use patch|settings   which copy of a profile to keep, when the patch's differs
    /lumensynth/<ptz>/ptz/degrees pan|tilt <degrees>   point the camera, in degrees
    /lumensynth/instance/add <module> [<id>]   add an instance (live, at the next frame)
    /lumensynth/instance/remove <id>       remove an instance and its wires
    /lumensynth/instance/rename <id> <new>  give an instance a new id (its addresses follow)
    /lumensynth/<instance>/name <text>     its display name (the page's; its id stays its address)
    /lumensynth/<instance>/short_label <text>   its short label, for TouchOSC's tabs ("" for none of its own)
    /lumensynth/wire/add <from> <output> <to> <input>   wire an output into an input
    /lumensynth/wire/remove <to> <input>   remove the wire into an input
    /lumensynth/undo, /lumensynth/redo     undo or redo the last node graph edit (Triggers)
    /lumensynth/library/place <name> [<instance> <input>]   place a Group from the Group library (onto that wire)
    /lumensynth/library/save <group> <name>   save a Group to the Group library (never over one it has)
    /lumensynth/measure/trigger/add <name> <address> [<arg> ...]   fire that Trigger when the Measurement crosses
                                           a level (/lumensynth/measure/trigger/set <index> <level> <gap> [<falls 1|0>], .../remove <index>)
    /lumensynth/measure/send <name> <1|0>   send a Measurement out over OSC, as /lumensynth/measure/<name>, or stop
    /beat, /measure, /bpm, /confidence     Hybrid Labs Pulse's beat and tempo (osc_clock.py)
    /composition/tempocontroller/tempo     Resolume's tempo, 0..1 over 20-500 BPM (osc_clock.py)

Out-of-range values clamp; unknown addresses change nothing and show as not ok in the log.

The global switch (#580, View > OSC input, as Resolume has): with OscServer.enabled False, every
/lumensynth/ message above changes nothing and shows as not ok ("OSC input is off"), for safety
and while editing. /lumensynth/sync still answers, feedback still goes out (so TouchOSC keeps
showing the host's values: a fader moved while off is sent the host's value back), the clock sources still take Pulse's and Resolume's beat and tempo,
and the TouchOSC layout server (touchosc_serve.py, its own TCP port) and OSCQuery's reads go on.

OSCQuery clients (Chataigne, ossia score) read these addresses with their types, ranges and choices
from the OSCQuery server (oscquery.py, TCP 9109), and set them here. A numeric value may come as
text ("2"), as an OSCQuery choice of a Router's input does.

Adapted from Magic Moire Studio's osc_control.py (copied, not imported: the host never imports
the app's Python).
"""
import logging
import socket
import struct
import threading
import time
from collections import deque

from .messages import PREFIX
from .messages import address_key

OSC_PORT = 9010
ADDRESS_HELP = [line.strip() for line in __doc__.splitlines() if line.strip().startswith("/lumensynth")]
SYNC = "/lumensynth/sync"
MONITOR_SOURCE = "OSC"       # what the OSC monitor (messages.ControlMonitor, #145) calls these messages
OFF = "OSC input is off"    # why a control message wasn't applied while the switch is off (#580)
log = logging.getLogger("lumensynth.osc")


# ------------------------------------------------------------------- encoding ---
def _read_str(b, i):
    end = b.index(b"\0", i)
    return b[i:end].decode("utf-8", "replace"), (end + 4) & ~3


def parse_packet(b):
    """Yield (address, [args]) for a message or a (nested) bundle."""
    if b.startswith(b"#bundle\0"):
        i = 16
        while i + 4 <= len(b):
            (n,) = struct.unpack(">i", b[i:i + 4])
            yield from parse_packet(b[i + 4:i + 4 + n])
            i += 4 + n
        return
    addr, i = _read_str(b, 0)
    args = []
    if i < len(b) and b[i:i + 1] == b",":
        tags, i = _read_str(b, i)
        for tag in tags[1:]:
            if tag == "i":
                args.append(struct.unpack(">i", b[i:i + 4])[0])
                i += 4
            elif tag == "f":
                args.append(struct.unpack(">f", b[i:i + 4])[0])
                i += 4
            elif tag == "d":
                args.append(struct.unpack(">d", b[i:i + 8])[0])
                i += 8
            elif tag == "h":
                args.append(struct.unpack(">q", b[i:i + 8])[0])
                i += 8
            elif tag == "s":
                s, i = _read_str(b, i)
                args.append(s)
            elif tag == "b":
                (n,) = struct.unpack(">i", b[i:i + 4])
                args.append(b[i + 4:i + 4 + n])
                i += 4 + ((n + 3) & ~3)
            elif tag == "T":
                args.append(True)
            elif tag == "F":
                args.append(False)
            elif tag in "NI":
                args.append(None)
    yield addr, args


def build_message(addr, *args):
    """Encode an OSC message: bool -> T/F, int -> i, float -> f, anything else -> s."""
    def pad(s):
        s = s.encode() + b"\0"
        return s + b"\0" * (-len(s) % 4)
    tags, data = ",", b""
    for a in args:
        if isinstance(a, bool):
            tags += "T" if a else "F"
        elif isinstance(a, int):
            tags += "i"
            data += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"
            data += struct.pack(">f", a)
        else:
            tags += "s"
            data += pad(str(a))
    return pad(addr) + pad(tags) + data


def build_bundle(messages):
    """Encode [(address, [args])] as one OSC bundle, time tag 'immediately'."""
    out = b"#bundle\0" + struct.pack(">Q", 1)
    for addr, args in messages:
        m = build_message(addr, *args)
        out += struct.pack(">i", len(m)) + m
    return out


MAX_PACKET = 1400   # bytes: a UDP packet that fits one Ethernet or Wi-Fi frame whole


def build_bundles(messages, limit=MAX_PACKET):
    """build_bundle's messages as bundles of at most `limit` bytes each, in order (a message
    bigger than that goes alone, in a bundle of its own). One bundle can't carry every value of a
    big patch: UDP refuses a packet over 65,507 bytes (a sync of 3,733 values is 186 KB, which
    was never sent), and one bigger than a frame goes in fragments, all of it lost with any one."""
    head = b"#bundle\0" + struct.pack(">Q", 1)
    out, current = [], head
    for addr, args in messages:
        m = build_message(addr, *args)
        item = struct.pack(">i", len(m)) + m
        if len(current) > len(head) and len(current) + len(item) > limit:
            out.append(current)
            current = head
        current += item
    if len(current) > len(head):
        out.append(current)
    return out


# ------------------------------------------------------------------- server ---
RECV_BUFFER = 4 << 20       # bytes the OS holds for us while a frame has the host's lock
STREAM_GAP = 2.0            # seconds: a message to an address quieter than this starts a new log line


class OscServer:
    """Listens on UDP and applies each message to the host; tells `feedback` (an OscFeedback)
    who is talking, so a controller isn't sent back the value it just set.

    Built for a timeline's load (#329): Chataigne sends each automation layer at its sequence's
    rate, unthrottled, so ten layers are about 500 messages a second. Each time it wakes, the
    loop takes every packet already waiting and hands them to the next frame as one batch
    (Host.at_next_frame, Host.apply_control_messages: applied on the frame thread at the start
    of the frame, so they land in it, with one round of feedback and OSCQuery), and the
    socket's buffer is large, so nothing is lost while it waits for the frame. The log (`log`, the newest first, which status() shows) summarises a stream: a
    message to the address of a line already there, from the same sender, updates that line
    with its latest value, its "count" and its "rate" (messages a second), so a stream is one
    line, not a flood."""

    def __init__(self, host, feedback=None, now=time.monotonic):
        self.host = host
        self.feedback = feedback
        self.now = now
        self.log = deque(maxlen=12)
        self.received = 0           # messages taken (parsed), ever
        self.sock = None
        self.thread = None
        self.port = None
        self.error = ""
        self.enabled = True         # the global OSC input switch (#580): False, control messages move nothing

    def start(self, port=OSC_PORT):
        self.stop()
        self.error = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECV_BUFFER)
            except OSError:
                pass                # the OS's own size, then
            s.bind(("0.0.0.0", int(port)))   # all interfaces, so tablets on the LAN can reach it
            s.settimeout(0.5)
        except OSError as e:
            self.error = f"Can't listen on UDP {port}: {e}"
            return False
        self.sock, self.port = s, int(port)
        self.thread = threading.Thread(target=self._loop, args=(s,), daemon=True)
        self.thread.start()
        return True

    def stop(self):
        if self.sock:
            s, self.sock = self.sock, None
            s.close()
            if self.thread:
                self.thread.join(timeout=2)
        self.port = None

    def status(self):
        return {"running": self.sock is not None, "port": self.port, "error": self.error,
                "log": [{k: v for k, v in e.items() if not k.startswith("_")} for e in list(self.log)],
                "received": self.received, "addresses": ADDRESS_HELP,
                "feedback": self.feedback.status() if self.feedback else None}

    @staticmethod
    def _waiting(s):
        """Every packet already waiting on `s`, without blocking: [(data, sender)]."""
        out = []
        s.settimeout(0.0)
        try:
            while True:
                out.append(s.recvfrom(65536))
        except (BlockingIOError, socket.timeout):
            pass
        except OSError:             # Windows: a "port unreachable" from an earlier send
            pass
        finally:
            s.settimeout(0.5)
        return out

    def _loop(self, s):
        while self.sock is s:
            try:
                packets = [s.recvfrom(65536)]
            except socket.timeout:
                continue
            except ConnectionResetError:
                continue            # Windows: an ICMP "port unreachable" for an earlier send
            except OSError:
                break               # closed under us
            try:
                packets += self._waiting(s)
            except OSError:
                break               # closed under us
            messages = []
            for data, sender in packets:
                try:
                    messages += [(addr, args, sender[0]) for addr, args in parse_packet(data)]
                except Exception as e:  # malformed packet
                    self._note(f"bad packet: {e}", sender[0], False)
                    self.host.monitor.record(MONITOR_SOURCE, "", [], False, f"bad packet: {e}", sender[0])
            if not messages:
                continue
            self.received += len(messages)
            try:
                oks = self.host.at_next_frame(lambda: self.handle_many(messages))
            except Exception as e:  # a bug in the host's control path mustn't stop OSC
                log.exception("OSC batch")
                self._note(f"error: {e}", messages[0][2], False)
                for addr, args, ip in messages:
                    self.host.monitor.record(MONITOR_SOURCE, addr, args, False, f"error: {e}", ip)
                continue
            for (addr, args, ip), ok in zip(messages, oks):
                self._note(addr, ip, ok, args)

    def _note(self, addr, sender, ok, args=None):
        """Log a message, folding it into the line for its address if one is there (see the
        class docstring)."""
        shown = " ".join(f"{a:.3f}" if isinstance(a, float) else str(a) for a in args or ())
        key, t = (sender, addr if args is None else address_key(addr), bool(ok)), self.now()
        line = {"t": time.strftime("%H:%M:%S"), "from": sender, "msg": f"{addr} {shown}".strip(),
                "ok": bool(ok), "count": 1, "rate": None, "_key": key, "_first": t, "_last": t}
        for old in list(self.log):
            if old["_key"] == key:
                self.log.remove(old)
                if t - old["_last"] < STREAM_GAP:
                    count = old["count"] + 1
                    span = t - old["_first"]
                    line.update(count=count, _first=old["_first"],
                                rate=round((count - 1) / span, 1) if span >= 0.5 else old["rate"])
                break
        self.log.appendleft(line)

    def _refused(self, addr):
        """Whether the switch being off refuses `addr`: a control address, not /lumensynth/sync."""
        if self.enabled:
            return False
        key = address_key(addr)
        return (key == PREFIX or key.startswith(PREFIX + "/")) and key != SYNC

    def handle(self, addr, args, sender=None):
        """Apply one message. `sender` is the controller's IP, so feedback isn't echoed to it."""
        return self.handle_many([(addr, args, sender)])[0]

    def handle_many(self, messages):
        """Apply [(address, args, sender)] in order; a list of whether each was applied. A run of
        messages from one sender goes to the host as one batch (Host.apply_control_messages);
        /lumensynth/sync answers on its own; while the switch is off a control message is
        refused (see the module docstring)."""
        oks, i, refused = [], 0, {}
        while i < len(messages):
            addr, args, sender = messages[i]
            if self._refused(addr):
                self.host.monitor.record(MONITOR_SOURCE, addr, args, False, OFF, sender)
                refused.setdefault(sender, []).append(addr)
                oks.append(False)
                i += 1
                continue
            if address_key(addr) == SYNC:
                self.host.monitor.record(MONITOR_SOURCE, addr, args, True, "", sender)
                only = [a.lower() for a in args if isinstance(a, str)] or None    # ids: theirs alone (a button's 1.0 isn't one)
                if self.feedback and sender:
                    self.feedback.seen(sender, sync=True, only=only)
                elif self.feedback:
                    self.feedback.sync(only=only)
                oks.append(True)
                i += 1
                continue
            j = i + 1
            while (j < len(messages) and messages[j][2] == sender and address_key(messages[j][0]) != SYNC
                   and not self._refused(messages[j][0])):
                j += 1
            run = [(a, v) for a, v, _ in messages[i:j]]
            if self.feedback:
                with self.feedback.incoming(sender, [a for a, _ in run]):
                    oks += self.host.apply_control_messages(run, MONITOR_SOURCE, sender)
                if sender:
                    self.feedback.seen(sender)
                back = [a for (a, _), ok in zip(run, oks[i:]) if not ok]
                if back and sender:                 # not taken (a Source its Matrix's Filter leaves out: #941): the
                    self.feedback.restore(sender, back)     # control shows what is, not what it asked for
            else:
                oks += self.host.apply_control_messages(run, MONITOR_SOURCE, sender)
            i = j
        if self.feedback:
            for sender, addrs in refused.items():
                if sender:
                    self.feedback.seen(sender)          # still a controller to send feedback to
                    self.feedback.restore(sender, addrs)    # its faders back where the host is
        return oks
