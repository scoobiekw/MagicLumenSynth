"""How quickly a PTZ camera answers a drive over VISCA and over NDI (scoobiekw/MagicLumenSynth#676).

    python tools/ptz_latency.py --visca 172.16.104.69 [--ndi "NAME (Channel)"] [--trials 3]

Both are timed by one observer, the camera's own VISCA readback (pan/tilt inquiries pipelined two at a
time, on one socket that the VISCA drives share), so the two paths are compared with the same clock and the same
resolution (the Tongveo answers on a ~50 ms tick). For each path and each direction (right, left, up,
down) it sends a drive at about the same speed, holds it, sends a stop, and reports:

- start: from the drive's send to the first readback that has moved;
- stop: from the stop's send to the first readback at where the head came to rest, and how far it
  coasted past the reading at the stop;
- rate: the head's speed during the hold (counts a second), and its spread between readings (how
  smooth a continuous move is);
- the call's own cost: a VISCA command's acknowledgement round trip, an NDI call's time to return.

With --ndi it also watches the picture (as NDI In receives it): "seen" start and stop are when the
image starts moving and comes to rest, what an operator sees, the video's own delay included.

Then a "joystick" run per path: the speed stepped every 50 ms through a ramp, as a stick is moved,
reporting how long the head's speed takes to follow a step. It moves the camera: about a minute.
Without --ndi it lists the NDI sources it can see and times VISCA alone.
"""
import argparse
import os
import socket
import statistics
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumensynth import visca  # noqa: E402

MOVED = 6           # counts: a reading this far from the last at rest has moved (the Tongveo steps 2)
HOLD = 1.0          # seconds a drive is held
SETTLE = 1.0        # seconds after a stop, and before a drive, for the head to be still
ASK = 0.005         # seconds between looks at whether another readback inquiry may go
IN_FLIGHT = 2       # inquiries awaiting their answer, at most: more and they queue in the camera, late
VISCA_SPEED = 8     # the Tongveo's speed byte 8: ~1550 counts a second (docs/ptz-calibration.md)


class Observer:
    """Reads pan/tilt over VISCA as fast as the camera answers, on a thread: (time, pan, tilt)."""

    def __init__(self, host, port=visca.PORT):
        self.target = (socket.gethostbyname(host), port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.2)
        self.readings, self.lock, self.closed, self.seq = [], threading.Lock(), False, 0
        self.acked, self.asked = threading.Event(), []
        self.sock.sendto(visca.header(visca.CONTROL, b"\x01", 0), self.target)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        threading.Thread(target=self._ask, daemon=True).start()
        while not self.closed:
            try:
                data, _ = self.sock.recvfrom(2048)
            except (socket.timeout, ConnectionResetError):
                continue
            if len(data) > 9 and data[9] & 0xF0 in (0x40, 0x60):
                self.acked.set()                # a command's acknowledgement (or error)
                continue
            found = visca.read_pan_tilt(data[8:])
            if found is not None:
                with self.lock:
                    self.asked = self.asked[1:]
                    self.readings.append((time.perf_counter(), found["pan"], found["tilt"]))

    def _ask(self):
        """Pipelined inquiries, one every ASK seconds: the camera answers them on its own tick."""
        while not self.closed:
            now = time.perf_counter()
            with self.lock:
                self.asked = [t for t in self.asked if now - t < 0.3]     # lost: let it go
                room = len(self.asked) < IN_FLIGHT
            if room:
                self.send(visca.INQUIRY, visca.PAN_TILT_INQUIRY)
                with self.lock:
                    self.asked.append(now)
            time.sleep(ASK)

    def send(self, ptype, payload):
        """Send on the one socket, with the one sequence (the Tongveo keeps one across clients)."""
        with self.lock:
            self.seq += 1
            self.sock.sendto(visca.header(ptype, payload, self.seq), self.target)

    def since(self, t):
        with self.lock:
            return [r for r in self.readings if r[0] >= t]

    def latest(self):
        with self.lock:
            return self.readings[-1] if self.readings else None

    def close(self):
        self.closed = True
        self.thread.join(timeout=1)


class Visca:
    """Drives over VISCA from the observer's socket, timing each command's acknowledgement."""
    name = "VISCA"

    def __init__(self, obs):
        self.obs, self.acks = obs, []

    def _command(self, payload):
        self.obs.acked.clear()
        t = time.perf_counter()
        self.obs.send(visca.COMMAND, payload)
        if self.obs.acked.wait(0.3):
            self.acks.append(time.perf_counter() - t)
        return t

    def drive(self, pan, tilt):
        """pan, tilt: -1, 0 or 1 (right, up positive), or a share 0..1 of the top in `speed`."""
        def axis(v, pos, neg):
            return visca.HOLD if not v else (pos if v > 0 else neg)
        byte = lambda v, most: max(1, min(most, round(abs(v) * most))) if v else 1  # noqa: E731
        return self._command(visca.pan_tilt_drive(axis(pan, visca.RIGHT, visca.LEFT), axis(tilt, visca.UP, visca.DOWN),
                                                  byte(pan, visca.PAN_SPEED_MOST), byte(tilt, visca.TILT_SPEED_MOST)))

    def stop(self):
        return self._command(visca.pan_tilt_stop())

    def cost(self):
        return self.acks


class Ndi:
    """Drives over NDI (cyndilib's Receiver.ptz, as NDI In does), timing each call."""
    name = "NDI"

    def __init__(self, source):
        from lumensynth import ndi_runtime
        ndi_runtime.load()
        from cyndilib.finder import Finder
        from cyndilib.receiver import Receiver
        from cyndilib.wrapper.ndi_recv import RecvBandwidth
        self.finder = Finder()
        self.finder.open()
        self.recv = Receiver(bandwidth=RecvBandwidth.metadata_only, recv_name="ptz_latency")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.finder.wait_for_sources(0.5)
            if source in self.finder.get_source_names():
                break
        else:
            raise SystemExit(f"NDI source {source!r} not found; seen: {self.finder.get_source_names()}")
        self.recv.set_source(self.finder.get_source(source))
        deadline = time.monotonic() + 10
        while not self.recv.is_ptz_supported():
            if time.monotonic() > deadline:
                raise SystemExit(f"{source} doesn't say it takes PTZ")
            time.sleep(0.1)
        self.calls = []

    def _call(self, method, *args):
        t = time.perf_counter()
        getattr(self.recv.ptz, method)(*args)
        self.calls.append(time.perf_counter() - t)
        return t

    def drive(self, pan, tilt):
        return self._call("pan_and_tilt", -float(pan), float(tilt))     # NDI: +pan is left

    def stop(self):
        return self._call("pan_and_tilt", 0.0, 0.0)

    def cost(self):
        return self.calls


class Video:
    """Watches the camera's NDI picture, as NDI In receives it, on a thread: for each new frame
    (time it arrived here, how much it moved from the frame before: the mean absolute change of a
    coarse grey copy, 0..255). What you'd see: the head's move plus the video's own delay."""

    def __init__(self, source):
        from lumensynth import ndi_runtime
        ndi_runtime.load()
        import numpy
        from cyndilib.finder import Finder
        from cyndilib.receiver import Receiver
        from cyndilib.video_frame import VideoFrameSync
        from cyndilib.wrapper.ndi_recv import RecvBandwidth
        from cyndilib.wrapper.ndi_recv import RecvColorFormat
        self.np = numpy
        self.finder = Finder()
        self.finder.open()
        deadline = time.monotonic() + 10
        while source not in self.finder.get_source_names() and time.monotonic() < deadline:
            self.finder.wait_for_sources(0.5)
        self.recv = Receiver(color_format=RecvColorFormat.RGBX_RGBA, bandwidth=RecvBandwidth.highest,
                             recv_name="ptz_latency video")
        self.frame = VideoFrameSync()
        self.recv.frame_sync.set_video_frame(self.frame)
        self.recv.set_source(self.finder.get_source(source))
        self.frames, self.lock, self.closed = [], threading.Lock(), False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        stamp, last = None, None
        while not self.closed:
            self.recv.frame_sync.capture_video()
            w, h, s = self.frame.xres, self.frame.yres, self.frame.get_timestamp_posix()
            if not w or s == stamp:
                time.sleep(0.003)
                continue
            t, stamp = time.perf_counter(), s
            grey = self.frame.get_array().reshape(h, -1)[::8, 1:w * 4:32].astype(self.np.int16)
            if last is not None and grey.shape == last.shape:
                with self.lock:
                    self.frames.append((t, float(self.np.abs(grey - last).mean())))
            last = grey

    def since(self, t):
        with self.lock:
            return [f for f in self.frames if f[0] >= t]

    def rate(self):
        with self.lock:
            ts = [f[0] for f in self.frames[-60:]]
        return (len(ts) - 1) / (ts[-1] - ts[0]) if len(ts) > 1 else 0.0

    def close(self):
        self.closed = True
        self.thread.join(timeout=1)


def wait_still(obs, quiet=0.4, most=5.0):
    """Wait until readback hasn't moved for `quiet` seconds; the reading then."""
    end = time.perf_counter() + most
    last, since = obs.latest(), time.perf_counter()
    while time.perf_counter() < end:
        time.sleep(0.02)
        r = obs.latest()
        if r and last and (abs(r[1] - last[1]) > 2 or abs(r[2] - last[2]) > 2):
            last, since = r, time.perf_counter()
        elif time.perf_counter() - since >= quiet:
            return r
    return obs.latest()


def seen(video, t_drive, t_stop, t_rest):
    """From the picture: the first frame after the drive that moved (past three times the noise
    of the frames before it), and the first frame after the stop from which it stays still."""
    calm = [m for _, m in video.since(t_rest) if _ < t_drive]
    noise = statistics.median(calm) if calm else 0.0
    edge = max(3 * noise, noise + 1.0)
    frames = video.since(t_drive)
    moved = next((t for t, m in frames if m > edge), None)
    after = [(t, m) for t, m in frames if t >= t_stop]
    last = max((i for i, (_, m) in enumerate(after) if m > edge), default=None)
    still = after[last + 1][0] if last is not None and last + 1 < len(after) else None
    return (moved - t_drive if moved else None), (still - t_stop if still else None)


def step_trial(obs, path, pan, tilt, speed, video=None):
    """A drive held HOLD seconds, then a stop: its start and stop times, coast and rate."""
    t_rest = time.perf_counter()
    rest = wait_still(obs)
    t_rest = max(t_rest, time.perf_counter() - 0.4)
    axis = 1 if pan else 2
    t_drive = path.drive(pan * speed, tilt * speed)
    time.sleep(HOLD)
    t_stop = path.stop()
    time.sleep(SETTLE)
    readings = obs.since(t_drive - 0.05)
    moved = next((r for r in readings if r[0] >= t_drive and abs(r[axis] - rest[axis]) > MOVED), None)
    end = readings[-1][axis]
    after = [r for r in readings if r[0] >= t_stop]
    at_stop = after[0][axis] if after else end
    rested = next((r for r in after if abs(r[axis] - end) <= 2), None)
    hold = [r for r in readings if moved and moved[0] + 0.15 <= r[0] <= t_stop]
    rates = [(b[axis] - a[axis]) / (b[0] - a[0]) for a, b in zip(hold, hold[1:]) if b[0] > a[0]]
    v_start, v_stop = seen(video, t_drive, t_stop, t_rest) if video else (None, None)
    return {"start": moved[0] - t_drive if moved else None, "seen_start": v_start, "seen_stop": v_stop,
            "stop": rested[0] - t_stop if rested else None,
            "coast": abs(end - at_stop),
            "rate": abs(statistics.mean(rates)) if rates else None,
            "spread": statistics.pstdev(rates) if len(rates) > 1 else None,
            "readings": len(readings)}


def joystick_trial(obs, path, speeds=(0.15, 0.3, 0.6, 0.3, 0.15), every=0.05, each=0.6):
    """A stick moved through `speeds` (pan right), its value sent every `every` seconds as the
    TouchOSC joystick does: how long the head's speed takes to reach each new level."""
    wait_still(obs)
    steps, t_end = [], None
    for s in speeds:
        t0 = time.perf_counter()
        steps.append((t0, s))
        while time.perf_counter() - t0 < each:
            path.drive(s, 0)
            time.sleep(every)
    t_end = path.stop()
    time.sleep(SETTLE)
    readings = obs.since(steps[0][0])
    vel = [((a[0] + b[0]) / 2, (b[1] - a[1]) / (b[0] - a[0])) for a, b in zip(readings, readings[1:]) if b[0] > a[0]]
    out = []
    for (t0, s), (t1, _) in zip(steps, steps[1:] + [(t_end, 0)]):
        window = [v for t, v in vel if t0 + each / 2 <= t <= t1]
        level = statistics.median(window) if window else None
        prev = out[-1]["level"] if out else 0.0
        reached = None
        if level is not None:
            mid = (prev + level) / 2
            reached = next((t - t0 for t, v in vel if t >= t0 and (v - mid) * (level - prev) >= 0), None)
        out.append({"speed": s, "level": level, "follow": reached})
    return out


def fmt(v, scale=1000, unit="ms"):
    return "-" if v is None else f"{v * scale:.0f} {unit}"


def summary(name, trials):
    def col(k):
        vs = [t[k] for t in trials if t[k] is not None]
        return (statistics.median(vs), min(vs), max(vs)) if vs else (None, None, None)
    s, st, c, r, sp = col("start"), col("stop"), col("coast"), col("rate"), col("spread")
    vs, vst = col("seen_start"), col("seen_stop")
    print(f"{name}: start {fmt(s[0])} ({fmt(s[1])}..{fmt(s[2])}), stop {fmt(st[0])} ({fmt(st[1])}..{fmt(st[2])}), "
          f"coast {c[0]:.0f} counts, rate {r[0] or 0:.0f} counts/s (spread {sp[0] or 0:.0f})"
          + (f"; seen: start {fmt(vs[0])} ({fmt(vs[1])}..{fmt(vs[2])}), stop {fmt(vst[0])} ({fmt(vst[1])}..{fmt(vst[2])})"
             if vs[0] is not None or vst[0] is not None else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--visca", required=True, help="the camera's VISCA over IP address (host or host:port)")
    ap.add_argument("--ndi", help="its NDI source name; leave out to list the sources seen")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--visca-speed", type=float, default=VISCA_SPEED / visca.PAN_SPEED_MOST,
                    help="the VISCA drive's speed, a share of the top byte")
    ap.add_argument("--ndi-speed", type=float, default=0.5, help="the NDI drive's speed, 0..1")
    ap.add_argument("--centre", default="12550,6240",
                    help="raw pan,tilt the head is sent to before each run, clear of the end stops (the Tongveo's middle)")
    ap.add_argument("--no-video", action="store_true", help="don't watch the NDI picture")
    a = ap.parse_args()
    host, port = visca.parse_address(a.visca)
    obs = Observer(host, port)
    time.sleep(0.5)
    if obs.latest() is None:
        raise SystemExit(f"no VISCA readback from {a.visca}")
    paths, video = [(Visca(obs), a.visca_speed)], None
    if a.ndi:
        paths.append((Ndi(a.ndi), a.ndi_speed))
        video = None if a.no_video else Video(a.ndi)
    else:
        from lumensynth import ndi_runtime
        ndi_runtime.load()
        from cyndilib.finder import Finder
        f = Finder()
        f.open()
        f.wait_for_sources(3)
        print("NDI sources:", f.get_source_names())
    gaps = [b[0] - a_[0] for a_, b in zip(obs.readings[-20:], obs.readings[-19:])]
    print(f"readback every {fmt(statistics.median(gaps))} (median)")
    if video:
        time.sleep(1.5)
        print(f"video: {video.rate():.1f} frames a second")
    try:
        centre = tuple(int(v) for v in a.centre.split(","))

        def park():
            obs.send(visca.COMMAND, visca.pan_tilt_absolute(*centre))
            time.sleep(0.3)
            wait_still(obs, most=15)
        for path, speed in paths:
            park()
            trials = {d: [] for d in ("right", "left", "up", "down")}
            for _ in range(a.trials):
                for d, (p, t) in {"right": (1, 0), "left": (-1, 0), "up": (0, 1), "down": (0, -1)}.items():
                    trials[d].append(step_trial(obs, path, p, t, speed, video))
            for d, ts in trials.items():
                summary(f"{path.name} {d}", ts)
            cost = path.cost()
            print(f"{path.name} call: median {fmt(statistics.median(cost))}, most {fmt(max(cost))}")
            park()
            for step in joystick_trial(obs, path):
                print(f"{path.name} joystick {step['speed']:.2f}: {step['level'] or 0:.0f} counts/s, "
                      f"followed in {fmt(step['follow'])}")
            path.stop()
            wait_still(obs)
    finally:
        for path, _ in paths:
            path.stop()
        obs.close()
        if video:
            video.close()


if __name__ == "__main__":
    main()
