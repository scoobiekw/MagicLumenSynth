"""OSC for MagicLumenSynth: UDP in on 9010, no extra dependencies.

Every message goes to Host.apply_control_message, the same path the rest of the host uses:

    /lumensynth/<instance>/<param>         value in real units (choices: name or index;
                                           toggles: 1/0, no argument toggles)
    /lumensynth/<instance>/<trigger>       fire a Trigger (any argument or none): at once, or at
                                           the next beat or bar of the master clock
    /lumensynth/<instance>/<param>/norm    0..1 through the parameter's curve (linear or log), over
                                           its Range
    /lumensynth/<instance>/<param>/now     the value with no glide, there on the next frame: for a
                                           timeline's automation (Chataigne), which draws its own
                                           curve (/norm/now: 0..1); a quantized one still waits
    /lumensynth/<instance>/<param>/glide <s>   a float's glide time in this patch, 0-60 s (none: back
                                           to the module's), saved with the patch
    /lumensynth/<instance>/<param>/range <min> <max>   a float's Range in this patch (none: back
                                           to the module's own range); values clamp to it
    /lumensynth/<instance>/<param>/depth   a field-driven parameter's depth
    /lumensynth/<instance>/<rate>/halve    a rate's ÷2 button: half as fast (stops at its range's end)
    /lumensynth/<instance>/<rate>/double   its ×2 button: twice as fast (stops at its range's end)
    /lumensynth/<instance>/<param>/mod/<setting>   its LFO: shape (sine, triangle, saw_up, saw_down,
                                           square, random_step, smooth_random; off removes it),
                                           sync 1/0, rate (a division such as "1/4" or "2 bars",
                                           or Hz when free), phase 0..1, depth -1..1, min and
                                           max 0..1 (the window it swings in)
    /lumensynth/<instance>/<param>/mod/<setting>/norm   rate, phase, depth, min or max as 0..1
    /lumensynth/<group>/<control>          a Group's Control: its inner parameter (and /norm, /mod/...)
    /lumensynth/<router>/program <n>       cut input n straight to a Router's Program (at its quantize)
    /lumensynth/<router>/preview <n>       line input n up on its Preview (at once)
    /lumensynth/<router>/take              swap Program and Preview (a Trigger, at its quantize)
    /lumensynth/<router>/quantize <when>   immediate, next_beat (default) or next_bar
    /lumensynth/<group>/swap <name>        a Group's inside becomes the library Group <name> (live)
    /lumensynth/<router>/look <n> <name>   deprecated: swap the Group on input n (or place one there)
    /lumensynth/<router>/look/save <n> <name>   deprecated: save the chain on input n to the Group library
    /lumensynth/sync                       send every value back (feedback, on 9011)
    /lumensynth/<router>/inputs <n>        feedback only: how many inputs the Router offers
    /lumensynth/tap                        a tap on tap tempo (the master clock; a Trigger)
    /lumensynth/beats_per_bar <n>          the master clock's bar, 1-16 beats
    /lumensynth/clock_priority <id> ...    the clock sources' priority order
    /lumensynth/transport/play, /pause, /stop   the show position (transport.py; Triggers)
    /lumensynth/transport/locate <s>       jump the show position there (playing <1|0>, rate <x>,
                                           loop <1|0>, length <s> too; feedback sends position)
    /lumensynth/link <1|0>                 Ableton Link on or off (shares tempo and bars)
    /lumensynth/resolume_address <host>    Resolume's OSC input (127.0.0.1), asked for its tempo
    /lumensynth/resolume_port <n>          ... and its port (7000)
    /lumensynth/resolume_listen_port <n>   Resolume's OSC output port, its answers (3335)
    /lumensynth/stage_white <K>            the Stage white, 1800-10000 K
    /lumensynth/patch/load <path>          open a patch file (on this computer), at the next frame
    /lumensynth/<instance>/preset/save <name>    save the instance's values as a Preset of its module
    /lumensynth/<instance>/preset/recall <name>  recall a Preset of its module onto it (values glide)
    /lumensynth/<matrix>/salvo/save <name>   save a Matrix's Salvo: what is held for Take, else all
    /lumensynth/<matrix>/salvo/load <name>   load it: held for Take in Take mode, else at once
    /lumensynth/<matrix>/salvo/remove <name> remove it
    /lumensynth/<mapping>/surface/<id>/corner/<1-4> <x> <y>   a Mapping surface's corner pin (0..1, +y down)
    /lumensynth/<mapping>/surface/<id>/from/<1-4> <x> <y>     ... a corner of its input region
    /lumensynth/<mapping>/surface/<id>/nudge <dx> <dy>        move its whole pin, in output px
    /lumensynth/<mapping>/mapping/save <name>  save its calibration as a mapping file
    /lumensynth/<mapping>/mapping/load <name>  load a mapping file onto it
    /lumensynth/<compositor>/order <n> <n> ...  its layers' z order: layer numbers, bottom first
    /lumensynth/instance/add <module> [<id>]   add an instance (live, at the next frame)
    /lumensynth/instance/remove <id>       remove an instance and its wires
    /lumensynth/instance/rename <id> <new> give an instance a new id (its addresses follow)
    /lumensynth/<instance>/name <text>     its display name (the page's; its id stays its address)
    /lumensynth/wire/add <from> <output> <to> <input>   wire an output into an input
    /lumensynth/wire/remove <to> <input>   remove the wire into an input
    /lumensynth/undo, /lumensynth/redo     undo or redo the last node graph edit (Triggers)
    /lumensynth/library/place <name> [<instance> <input>]   place a Group from the Group library (onto that wire)
    /lumensynth/library/save <group> <name>   save a Group to the Group library (never over one it has)
    /beat, /measure, /bpm, /confidence     Hybrid Labs Pulse's beat and tempo (osc_clock.py)
    /composition/tempocontroller/tempo     Resolume's tempo, 0..1 over 20-500 BPM (osc_clock.py)

Out-of-range values clamp; unknown addresses change nothing and show as not ok in the log.

OSCQuery clients (Chataigne, ossia score) read these addresses with their types, ranges and choices
from the OSCQuery server (oscquery.py, TCP 9012), and set them here. A numeric value may come as
text ("2"), as an OSCQuery choice of a Router's input does.

Adapted from Magic Moire Studio's osc_control.py (copied, not imported: the host never imports
the app's Python).
"""
import socket
import struct
import threading
import time
from collections import deque

from .messages import address_key

OSC_PORT = 9010
ADDRESS_HELP = [line.strip() for line in __doc__.splitlines() if line.strip().startswith("/lumensynth")]
SYNC = "/lumensynth/sync"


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


# ------------------------------------------------------------------- server ---
class OscServer:
    """Listens on UDP and applies each message to the host; tells `feedback` (an OscFeedback)
    who is talking, so a controller isn't sent back the value it just set."""

    def __init__(self, host, feedback=None):
        self.host = host
        self.feedback = feedback
        self.log = deque(maxlen=12)
        self.sock = None
        self.thread = None
        self.port = None
        self.error = ""

    def start(self, port=OSC_PORT):
        self.stop()
        self.error = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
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
                "log": list(self.log), "addresses": ADDRESS_HELP,
                "feedback": self.feedback.status() if self.feedback else None}

    def _loop(self, s):
        while self.sock is s:
            try:
                data, sender = s.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                for addr, args in parse_packet(data):
                    ok = self.handle(addr, args, sender=sender[0])
                    shown = " ".join(f"{a:.3f}" if isinstance(a, float) else str(a) for a in args)
                    self.log.appendleft({"t": time.strftime("%H:%M:%S"), "from": sender[0],
                                         "msg": f"{addr} {shown}".strip(), "ok": ok})
            except Exception as e:  # malformed packet
                self.log.appendleft({"t": time.strftime("%H:%M:%S"), "from": sender[0],
                                     "msg": f"bad packet: {e}", "ok": False})

    def handle(self, addr, args, sender=None):
        """Apply one message. `sender` is the controller's IP, so feedback isn't echoed to it."""
        wants_sync = address_key(addr) == SYNC
        if not self.feedback:
            return wants_sync or self.host.apply_control_message(addr, args)
        ok = wants_sync
        if not wants_sync:
            with self.feedback.incoming(sender, addr):
                ok = self.host.apply_control_message(addr, args)
        if sender:
            self.feedback.seen(sender, sync=wants_sync)
        elif wants_sync:
            self.feedback.sync()
        return ok
