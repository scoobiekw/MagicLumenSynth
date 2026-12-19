"""What controllers' feedback costs the frame thread (scoobiekw/MagicLumenSynth#683).

A real Host renders a patch at 60 fps (run_live, as the app runs it) with the OSC server, OSC
feedback and the OSCQuery server, while a process of its own plays the controllers: tablets each
sending a fader's stream from an address of its own (127.0.0.2, .3 ...), so each is a feedback
target, and OSCQuery clients LISTENing to the whole tree. Prints, per scenario, the frame's work
(run_live's meter: what the frame holds Host.lock for), the frame thread's CPU time per frame,
the whole process's CPU time per second (the threads that send feedback included) and late frames.

    python tools/feedback_load.py                                   # every scenario
    python tools/feedback_load.py --only "8 tablets" --seconds 20
    python tools/feedback_load.py --patch patches/performance_instrument.json --size 1920x1080

Time only while nothing else loads the computer (CLAUDE.md): other sessions' test suites change
the numbers far more than the feedback does. The frame thread's CPU time moves least with them."""
import argparse
import base64
import cProfile
import json
import math
import os
import pstats
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from frame_profile import load  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.oscquery import OscQueryServer  # noqa: E402

SCENARIOS = [("idle", {}),
             ("1 tablet 60/s", {"tablets": 1}),
             ("2 tablets 60/s", {"tablets": 2}),
             ("4 tablets 60/s", {"tablets": 4}),
             ("8 tablets 120/s", {"tablets": 8, "rate": 120}),
             ("4 OSCQuery listeners", {"listeners": 4}),
             ("4 tablets 60/s + 4 OSCQuery listeners", {"tablets": 4, "listeners": 4})]


# ------------------------------------------------------------------ the controllers (a child process)
def _pad(b):
    return b + b"\0" * (4 - len(b) % 4)


def _osc(addr, f):
    return _pad(addr.encode()) + _pad(b",f") + struct.pack(">f", f)


def _tablet(i, addr, osc_port, fb_port, rate, stop):
    ip = f"127.0.0.{2 + i}"
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    out.bind((ip, 0))
    back = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)     # its feedback comes to <ip>:<feedback port>
    back.bind((ip, fb_port))
    back.setblocking(False)
    t0, n = time.perf_counter(), 0
    while not stop.is_set():
        v = 0.5 + 0.5 * math.sin((time.perf_counter() - t0) * 2.0)
        out.sendto(_osc(addr, v), ("127.0.0.1", osc_port))
        n += 1
        while (wait := t0 + n / rate - time.perf_counter()) > 0:
            try:
                while True:
                    back.recv(65536)
            except OSError:
                pass
            time.sleep(min(wait, 0.002))


def _listener(port, stop):
    s = socket.create_connection(("127.0.0.1", port))
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall(("GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += s.recv(4096)
    payload = json.dumps({"COMMAND": "LISTEN", "DATA": "/lumensynth"}).encode()
    mask = os.urandom(4)
    s.sendall(bytes([0x81, 0x80 | len(payload)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
    s.settimeout(0.2)
    while not stop.is_set():
        try:
            if not s.recv(65536):
                break
        except socket.timeout:
            pass
    s.close()


def controllers(args):
    """The child: run the tablets and listeners until stdin closes."""
    stop = threading.Event()
    threads = [threading.Thread(target=_tablet, args=(i, args.addrs[i % len(args.addrs)], args.osc,
                                                      args.feedback, args.rate, stop), daemon=True)
               for i in range(args.tablets)]
    threads += [threading.Thread(target=_listener, args=(args.oscquery, stop), daemon=True)
                for _ in range(args.listeners)]
    for t in threads:
        t.start()
    sys.stdin.read()
    stop.set()


# ------------------------------------------------------------------ the host (this process)
class Meter:
    """run_live's meter, plus the frame thread's CPU time from one frame to the next."""

    def __init__(self):
        self.work, self.cpu, self.starts = [], [], []
        self._cpu = None
        self.on = False

    def add(self, began, end):
        cpu = time.thread_time()
        if self.on:
            self.work.append(end - began)
            self.starts.append(began)
            if self._cpu is not None:
                self.cpu.append(cpu - self._cpu)
        self._cpu = cpu


def fader_addresses(host, n=8):
    out = []
    for inst in host.graph.instances.values():
        for p in inst.manifest.parameters:
            if p.type == "float" and not p.rate and not p.quantize and not p.absorbs:
                out.append(f"/lumensynth/{inst.id}/{p.id}/norm")
    return out[:: max(1, len(out) // n)][:n]


def free_port(kind=socket.SOCK_DGRAM):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def measure(host, servers, name, kw, seconds, settle=3.0):
    fb, osc, oq, meter = servers
    child = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--controllers",
                              "--osc", str(osc.port), "--feedback", str(fb.port), "--oscquery", str(oq.port),
                              "--tablets", str(kw.get("tablets", 0)), "--listeners", str(kw.get("listeners", 0)),
                              "--rate", str(kw.get("rate", 60)), "--addrs", *fader_addresses(host)],
                             stdin=subprocess.PIPE)
    time.sleep(settle)
    meter.work.clear(), meter.cpu.clear(), meter.starts.clear()
    meter.on = True
    p0, w0 = time.process_time(), time.perf_counter()
    time.sleep(seconds)
    p1, w1 = time.process_time(), time.perf_counter()
    meter.on = False
    child.stdin.close()
    child.wait(10)
    time.sleep(1.0)                     # what the tablets sent last is applied
    with fb.lock:                       # the tablets have gone: forget them, as a show's next scenario would
        fb.senders, fb.synced_senders = [], set()
    work = sorted(meter.work)
    late = sum(b - a > 1.5 / 60 for a, b in zip(meter.starts, meter.starts[1:]))
    out = {"scenario": name, "fps": round(len(meter.starts) / seconds, 1),
           "work_ms_mean": round(1000 * statistics.mean(work), 2),
           "work_ms_p95": round(1000 * work[int(0.95 * (len(work) - 1))], 2),
           "frame_cpu_ms_mean": round(1000 * statistics.mean(meter.cpu), 2),
           "process_cpu_pct": round(100 * (p1 - p0) / (w1 - w0), 1),
           "late_frames": late, "feedback_sent": fb.sent}
    print(json.dumps(out), flush=True)
    time.sleep(1.0)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--patch", default=os.path.join(ROOT, "patches", "performance_instrument.json"))
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--seconds", type=float, default=12)
    ap.add_argument("--only", default="", help="the scenarios whose names contain this")
    ap.add_argument("--json", help="append the results to this file, one line each")
    ap.add_argument("--label", default="", help="a label put in each line of --json")
    ap.add_argument("--profile", action="store_true", help="cProfile the frame thread, print where its time went")
    ap.add_argument("--controllers", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--osc", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--feedback", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--oscquery", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--tablets", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--listeners", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--rate", type=float, default=60, help=argparse.SUPPRESS)
    ap.add_argument("--addrs", nargs="*", default=[], help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.controllers:
        return controllers(args)

    size = tuple(int(v) for v in args.size.lower().split("x"))
    results = []
    folder = tempfile.mkdtemp(prefix="lumensynth-feedback-load-")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder       # never the performer's settings
    with Host(size, folder=folder) as host:
        host.load_patch(load(args.patch, size))         # its Outputs under names of their own
        fb = OscFeedback(host, port=free_port())
        osc = OscServer(host, fb)
        assert osc.start(free_port()), osc.error
        oq = OscQueryServer(host, "feedback-load", osc.port)
        assert oq.start(0, bind="127.0.0.1"), oq.error
        meter, stop = Meter(), threading.Event()

        prof = cProfile.Profile() if args.profile else None

        def each_frame(n):
            fb.tick()
            oq.tick()
            if prof is not None and meter.on != getattr(prof, "running", False):
                (prof.enable if meter.on else prof.disable)()
                prof.running = meter.on

        frames = threading.Thread(target=run_live, args=(host,), kwargs=dict(
            fps=60, stop=stop, meter=meter, each_frame=each_frame), daemon=True)
        frames.start()
        try:
            for name, kw in SCENARIOS:
                if args.only in name:
                    r = measure(host, (fb, osc, oq, meter), name, kw, args.seconds)
                    results.append(dict(r, label=args.label))
        finally:
            stop.set()
            frames.join(10)
            osc.stop()
            oq.close()
            fb.close()
    if prof is not None:
        pstats.Stats(prof).sort_stats("cumulative").print_stats(40)
    if args.json:
        with open(args.json, "a", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
