"""How long the web controller takes, over the network it plays on (scoobiekw/MagicLumenSynth#686).

    python tools/controller_latency.py "http://192.168.1.23:9013/?k=ABC234" [--address ADDR] [--count 50]

The link is the one in the QR code (File > Settings > Web controller). Run it on a laptop on the show's
Wi-Fi, beside the tablets, at soundcheck or rehearsal, never mid-set (it moves a control, so the Output
changes): it joins as one more page (one of the four the app
takes) and reports, as median, 95th percentile and worst:

- ping: a WebSocket round trip, as the page's status badge shows it;
- played: from a control message leaving to its feedback coming back. The host applies it at the
  start of its next frame and sends feedback at most FEEDBACK_HZ a second, so this is the round trip
  plus up to a frame plus up to a feedback tick;
- touch to Output, estimated: half a ping (the way there) plus a frame's wait and its work (at
  60 fps at most two frames; tests/test_lumensynth_web_controller.py's
  test_a_touch_is_on_the_output_within_two_frames measures that part) plus the Output's present.

It moves one control (--address, a control's /norm; by default the crossfade, else the first /norm the
layout listens on) back
and forth between 0.3 and 0.7, then puts it back where it was. The touch itself (the iPad's touch
screen and its browser) is the iPad's: film the iPad and the Output together at 240 fps to see it all.
"""
import argparse
import base64
import json
import os
import socket
import statistics
import struct
import sys
import time
from urllib.parse import parse_qs
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumensynth.viewer_feed import OPCODE_CLOSE  # noqa: E402
from lumensynth.viewer_feed import OPCODE_TEXT  # noqa: E402
from lumensynth.viewer_feed import read_frame  # noqa: E402

FRAME_MS = 1000 / 60


class Socket:
    """The page's WebSocket: masked JSON text frames out, JSON messages in."""

    def __init__(self, host, port, code, timeout=5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.held, self.at = bytearray(), 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /ws?k={code} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                break
            head += chunk
        status = head.split(b" ")[1] if head else b"nothing"
        if status != b"101":
            raise SystemExit(f"the controller refused the socket ({status.decode()}): "
                             "an old pairing code, or four pages already")

    def send(self, obj):
        payload = json.dumps(obj).encode()
        mask, n = os.urandom(4), len(payload)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def _recv(self, n):
        # bytes come from self.held, read from the socket as needed and kept there until a whole frame
        # is read: a timeout mid-frame leaves them for the next try, so the stream never loses its place
        while len(self.held) - self.at < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("the controller closed the socket")
            self.held += chunk
        out = bytes(self.held[self.at:self.at + n])
        self.at += n
        return out

    def until(self, test, timeout=3.0):
        """The first message `test` passes within `timeout` s, else None."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            self.sock.settimeout(left)
            self.at = 0
            try:
                opcode, payload = read_frame(self._recv, most=1 << 26)
            except (socket.timeout, TimeoutError):
                return None                               # what came of a frame stays in self.held
            del self.held[:self.at]
            if opcode == OPCODE_CLOSE:
                raise ConnectionError("the controller closed the socket")
            if opcode == OPCODE_TEXT:
                m = json.loads(payload)
                if test(m):
                    return m
        return None


def spread(ms):
    ms = sorted(ms)
    return f"{statistics.median(ms):6.1f} ms median, {ms[int(0.95 * (len(ms) - 1))]:6.1f} 95th, {ms[-1]:6.1f} worst"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url", help="the controller's link, from its QR code (http://HOST:PORT/?k=CODE)")
    ap.add_argument("--address", help="the control to move, e.g. /lumensynth/mixer1/crossfade/norm")
    ap.add_argument("--count", type=int, default=50, help="pings, and moves (default 50)")
    args = ap.parse_args(argv)
    u = urlsplit(args.url if "//" in args.url else "http://" + args.url)
    code = (parse_qs(u.query).get("k") or [""])[0]
    if not code:
        raise SystemExit("the link has no pairing code (?k=...): copy it from the QR code")
    ws = Socket(u.hostname, u.port or 9013, code)
    hello = ws.until(lambda m: "hello" in m)
    if not hello:
        raise SystemExit("no hello from the controller")
    hello = hello["hello"]                                # every value; "have" the layout, not to be sent it
    ws.send({"sync": True, "have": hello["version"], "epoch": hello["epoch"]})
    full = ws.until(lambda m: m.get("full"), timeout=10)
    if not full:
        raise SystemExit("no values from the controller")
    values = full["values"]
    # by default the crossfade, a continuous control; else the first /norm (a toggle or a stepped one
    # never reads back as 0.3 or 0.7: pick a fader with --address then)
    norms = [a for a, v in sorted(values.items()) if a.endswith("/norm") and v and isinstance(v[0], (int, float))]
    address = (args.address or "").lower() or next((a for a in norms if "/crossfade/" in a), None) or next(iter(norms), None)
    if address not in values:
        raise SystemExit(f"the layout doesn't listen on {address}: pick one with --address" if address
                         else "the layout listens on no /norm: pick a control with --address")

    pings = []
    for _ in range(args.count):
        t = time.perf_counter()
        ws.send({"ping": t})
        if ws.until(lambda m: m.get("pong") == t):
            pings.append((time.perf_counter() - t) * 1000)
        time.sleep(0.02)
    played, lost, was = [], 0, values[address]
    try:
        for i in range(args.count):
            x = round((0.3 if i % 2 else 0.7) + 0.001 * (i % 7), 4)
            t = time.perf_counter()
            ws.send({"osc": [[address, [x]]]})
            back = ws.until(lambda m: "values" in m and abs(((m["values"].get(address) or [None])[0] or -9) - x) < 1e-3)
            if back:
                played.append((time.perf_counter() - t) * 1000)
            else:
                lost += 1
            time.sleep(0.03 + 0.007 * (i % 3))            # off the frames' beat
    finally:
        ws.send({"osc": [[address, was]]})
    if not pings or not played:
        raise SystemExit(f"no answers: {len(pings)} pongs, {len(played)} feedbacks")
    print(f"{u.hostname}:{u.port}, moving {address}")
    print(f"ping          {spread(pings)}")
    print(f"played        {spread(played)}" + (f"  ({lost} never came back)" if lost else ""))
    half = statistics.median(pings) / 2
    print(f"touch to Output, estimated: {half + FRAME_MS:.0f} ms typical, {max(pings) / 2 + 2 * FRAME_MS:.0f} ms worst, "
          "plus the Output's present and the iPad's own touch")


if __name__ == "__main__":
    main()
