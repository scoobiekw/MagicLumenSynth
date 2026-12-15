"""OSC receive under a timeline's load (scoobiekw/MagicLumenSynth#329): Chataigne sends each
automation layer at its sequence's rate, unthrottled, so ten layers are about 500 messages a
second. A real headless Host running frames at 60 fps, the OSC server and its feedback, and a
sender in a process of its own, as Chataigne is."""
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.messages import IgnoredLog  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402

PATCH = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"},
                                    {"id": "pattern2", "module": "pattern"}]}
SENDER = """
import socket, sys, time
sys.path.insert(0, sys.argv[1])
from lumensynth.osc import build_message
port, rate, seconds, targets = int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), sys.argv[5:]
tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
tick, start, n = len(targets) / rate, time.perf_counter(), 0
while n * tick < seconds:
    while (wait := start + n * tick - time.perf_counter()) > 0:
        time.sleep(wait - 0.001 if wait > 0.002 else 0)
    for a in targets:                         # one sequence tick: every layer at once, as Chataigne
        tx.sendto(build_message(a, (n % 100) / 100), ("127.0.0.1", port))
    n += 1
print(n)
"""


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((64, 36), ctx=ctx) as h:
        h.load_patch(PATCH)
        yield h


def floats(host, n):
    """n plain floats' /norm addresses (no rates, nothing quantized or absorbing)."""
    out = []
    for inst in host.graph.instances.values():
        for p in inst.manifest.parameters:
            if p.type == "float" and not p.rate and not p.quantize and not p.absorbs:
                out.append(f"/lumensynth/{inst.id}/{p.id}/norm")
    assert len(out) >= n
    return out[:n]


class Frames:
    """run_live at 60 fps on a thread of its own, noting when each frame started."""

    def __init__(self, host):
        self.starts, self.stop = [], threading.Event()
        self.thread = threading.Thread(target=run_live, args=(host,), kwargs=dict(
            fps=60, stop=self.stop, meter=self))
        self.thread.start()

    def add(self, began, end):                # run_live's meter
        self.starts.append(began)

    def late(self, t0, t1):
        """Frames in t0..t1 that started more than half a frame after the one before was due."""
        starts = [t for t in self.starts if t0 <= t <= t1]
        return sum(b - a > 1.5 / 60 for a, b in zip(starts, starts[1:]))

    def close(self):
        self.stop.set()
        self.thread.join(10)


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.mark.timing
def test_500_messages_a_second_are_all_applied_and_cost_no_frames(host):
    fb = OscFeedback(host, port=free_port())          # feedback on, to a port no one reads
    server = OscServer(host, fb)
    port = free_port()
    assert server.start(port), server.error
    frames = Frames(host)
    targets = floats(host, 10)
    try:
        time.sleep(1.0)                               # settle, then a quiet second to compare with
        t0 = time.perf_counter()
        time.sleep(2.0)
        t1 = time.perf_counter()
        out = subprocess.run([sys.executable, "-c", SENDER, ROOT, str(port), "500", "3"] + targets,
                             capture_output=True, text=True, timeout=30)
        t2 = time.perf_counter()
        ticks = int(out.stdout.strip())
        deadline = time.monotonic() + 5
        while server.received < ticks * len(targets) and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        frames.close()
        server.stop()
        fb.close()
    assert server.received == ticks * len(targets) >= 1400      # nothing lost on localhost
    last = ((ticks - 1) % 100) / 100
    controls = dict(host.controls())
    for a in targets:
        assert controls[a] == [pytest.approx(last, abs=1e-3)]   # and the last value of each landed
    quiet, busy = frames.late(t0, t1) * 3 / 2, frames.late(t1 + 0.3, t2)    # per 3 s, from the sender's start
    assert busy <= quiet + 2, f"{busy} frames late under load, {quiet} without"
    lines = [e for e in server.status()["log"] if e["msg"].split()[0] in targets]
    assert len(lines) == len(targets)                           # a stream is a line, not a flood
    assert all(e["count"] == ticks and 40 <= e["rate"] <= 60 for e in lines), lines


def test_a_batch_is_applied_in_order_with_one_round_of_feedback(host):
    fb = OscFeedback(host, port=free_port())
    server = OscServer(host, fb)
    told = []
    host.listeners.append(lambda: told.append(1))
    try:
        oks = server.handle_many([("/lumensynth/pattern1/spacing", [0.05], "127.0.0.1"),
                                  ("/lumensynth/nobody/spacing", [0.1], "127.0.0.1"),
                                  ("/lumensynth/pattern1/spacing", [0.06], "127.0.0.1"),
                                  ("/lumensynth/pattern2/opacity", [0.5], "127.0.0.1")])
    finally:
        fb.close()
    assert oks == [True, False, True, True]
    assert len(told) == 1
    controls = dict(host.controls())
    assert controls["/lumensynth/pattern1/spacing"] == [pytest.approx(0.06)]    # in order: the last wins
    assert controls["/lumensynth/pattern2/opacity"] == [0.5]


def test_the_log_folds_a_stream_into_one_line_and_starts_a_new_one_after_a_pause(host):
    clock = [100.0]
    server = OscServer(host, now=lambda: clock[0])
    for i in range(50):
        server._note("/lumensynth/pattern1/spacing", "10.0.0.2", True, [i / 100])
        clock[0] += 0.02
    server._note("/lumensynth/nobody/x", "10.0.0.2", False, [1])
    log = server.status()["log"]
    assert [(e["msg"], e["count"], e["ok"]) for e in log] == [
        ("/lumensynth/nobody/x 1", 1, False), ("/lumensynth/pattern1/spacing 0.490", 50, True)]
    assert log[1]["rate"] == pytest.approx(50, abs=1)
    assert not any(k.startswith("_") for e in log for k in e)
    clock[0] += 5                                     # quiet a while: a new stream
    server._note("/lumensynth/pattern1/spacing", "10.0.0.2", True, [0.5])
    assert server.status()["log"][0]["count"] == 1


def test_work_handed_to_the_next_frame_runs_on_the_frame_thread_or_here_without_frames(host):
    here = threading.get_ident()
    assert host.at_next_frame(threading.get_ident) == here         # no frames yet: at once, here
    frames = Frames(host)
    try:
        time.sleep(0.3)
        ran_on = host.at_next_frame(threading.get_ident)
        assert ran_on not in (here, None) and ran_on == frames.thread.ident
        with pytest.raises(ZeroDivisionError):
            host.at_next_frame(lambda: 1 / 0)                       # raised where it was asked
    finally:
        frames.close()
    assert host.at_next_frame(threading.get_ident, wait=0.1) == here     # the frames stopped


def test_an_address_ignored_again_and_again_is_logged_once_per_quiet_spell():
    lines, clock = [], [0.0]

    class Logger:
        def warning(self, fmt, *args):
            lines.append(fmt % args)

    ignored = IgnoredLog(Logger(), quiet=10, now=lambda: clock[0])
    for i in range(500):                              # 10 s of a 50 Hz layer on a wrong address
        clock[0] = i * 0.02
        ignored.warn("/lumensynth/nobody/x", [0.5], "unknown address")
    clock[0] = 10.0
    ignored.warn("/lumensynth/nobody/x", [0.5], "unknown address")
    assert lines == ["ignored control message /lumensynth/nobody/x [0.5]: unknown address",
                     "ignored control message /lumensynth/nobody/x [0.5]: unknown address"
                     " (and 499 more like it since)"]


def test_a_udp_burst_bigger_than_a_frame_is_taken_whole(host):
    """While the frame thread is busy, packets wait in the socket's buffer; the next wake takes
    them all as one batch."""
    server = OscServer(host)
    port = free_port()
    assert server.start(port), server.error
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with host.lock:                               # a long frame
            for i in range(2000):
                tx.sendto(build_message("/lumensynth/pattern1/opacity", 0.5 + i * 1e-4), ("127.0.0.1", port))
            time.sleep(0.2)
        deadline = time.monotonic() + 5
        while server.received < 2000 and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        tx.close()
        server.stop()
    assert server.received == 2000
    assert dict(host.controls())["/lumensynth/pattern1/opacity"] == [pytest.approx(0.5 + 1999e-4)]


def test_a_batch_that_raises_is_logged_and_osc_carries_on(host, monkeypatch):
    server = OscServer(host)
    port = free_port()
    real, calls = host.apply_control_messages, []

    def flaky(messages, *via):
        calls.append(messages)
        if len(calls) == 1:
            raise RuntimeError("a bug")
        return real(messages, *via)

    monkeypatch.setattr(host, "apply_control_messages", flaky)
    assert server.start(port), server.error
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        tx.sendto(build_message("/lumensynth/pattern1/opacity", 0.25), ("127.0.0.1", port))
        deadline = time.monotonic() + 5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        tx.sendto(build_message("/lumensynth/pattern1/opacity", 0.75), ("127.0.0.1", port))
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.1)
    finally:
        tx.close()
        server.stop()
    assert dict(host.controls())["/lumensynth/pattern1/opacity"] == [0.75]
    assert any(e["msg"] == "error: a bug" and not e["ok"] for e in server.status()["log"])
