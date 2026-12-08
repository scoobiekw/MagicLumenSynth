"""PROTOTYPE for #63 (throwaway, not product code): can the host's window show four live Viewers
at 60 fps while the patch keeps its frame budget?

Runs the starter patch at 1920x1080 and 30 fps (the user's show rate, with headroom; --fps 60
to try 60), with its Video Out sending over Spout, through these phases (30 s each, the first 3 s
not counted):

  baseline   the web window open, no Viewers
  web        four Viewers in the web window, raw RGB over a WebSocket, every frame
             (three at 640x360 and one at 1280x720: A, B, Composition, Last preview)
  web-sm     the same, with all four at 640x360
  native     four native GPU windows (GLFW) showing the same pictures: no readback at all

Pass: the host at the target fps with no late frames, and the Viewers at the target fps too.

and prints, per phase, the host's frame timing and late frames, the readback cost, and what the
Viewers actually showed (frames per second, latency). The results are also saved to
Documents\\MagicLumenSynth-viewer-prototype.txt.

  python prototypes/viewers_63/viewers_63.py [--seconds 30]
"""
import argparse
import base64
import ctypes
import hashlib
import json
import platform
import socket
import struct
import sys
import threading
import time
import traceback
from pathlib import Path

import glfw
import moderngl
import webview

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lumensynth import patch as patches                     # noqa: E402
from lumensynth.host import Host                            # noqa: E402
from lumensynth.live import run_live                        # noqa: E402
from lumensynth.manifest import KINDS                       # noqa: E402
from lumensynth.preview import Previews, fit                # noqa: E402

SIZE = (1920, 1080)
FPS = 30                                                    # --fps
SKIP = 3.0                                                  # seconds not counted at a phase's start
# the four Viewers: (label, instance, box)
VIEWERS = [("A", "pattern1", (640, 360)), ("B", "pattern2", (640, 360)),
           ("Composition", "interference1", (640, 360)), ("Last preview", "interference1", (1280, 720))]


def pct(values, p):
    return float(np.percentile(values, p)) if len(values) else float("nan")


class Stats:
    """One phase's numbers, filled in by the frame thread and the Viewers."""

    def __init__(self, name):
        self.name, self.t0 = name, None
        self.stamps, self.run_ms, self.view_ms = [], [], []
        self.late = 0
        self.shown = [0] * len(VIEWERS)                     # Viewer frames drawn (counted part)
        self.latency_ms = []
        self.dropped = 0                                    # Viewer frames replaced before they went out
        self.counted_s = 0.0
        self.closed = False

    def counting(self):
        return not self.closed and self.t0 is not None and time.perf_counter() - self.t0 >= SKIP

    def summary(self):
        iv = np.diff(self.stamps) * 1000 if len(self.stamps) > 1 else np.array([])
        s = max(self.counted_s, 1e-9)
        return {
            "phase": self.name,
            "host_fps": round(len(self.stamps) / s, 1),
            "late_frames": self.late,
            "frame_interval_ms": {"mean": round(float(iv.mean()), 2) if len(iv) else None,
                                  "p99": round(pct(iv, 99), 2), "max": round(float(iv.max()), 2) if len(iv) else None},
            "patch_ms": {"mean": round(float(np.mean(self.run_ms)), 2) if self.run_ms else None,
                         "p99": round(pct(self.run_ms, 99), 2)},
            "viewer_work_ms": {"mean": round(float(np.mean(self.view_ms)), 2) if self.view_ms else None,
                               "p99": round(pct(self.view_ms, 99), 2)},
            "viewer_fps": {label: round(n / s, 1) for (label, _, _), n in zip(VIEWERS, self.shown)},
            "viewer_latency_ms": {"mean": round(float(np.mean(self.latency_ms)), 1) if self.latency_ms else None,
                                  "p99": round(pct(self.latency_ms, 99), 1)},
            "viewer_frames_dropped": self.dropped,
        }


def run_phase(host, stats, seconds, each):
    """run_live for `seconds`, timing the patch and `each(n)` (the Viewers' work) per frame."""
    real_run = host.run_frame

    def timed_run():
        t = time.perf_counter()
        real_run()
        if stats.counting():
            stats.run_ms.append((time.perf_counter() - t) * 1000)

    host.run_frame = timed_run

    def each_frame(n):
        t = time.perf_counter()
        each(n)
        if stats.counting():
            stats.view_ms.append((time.perf_counter() - t) * 1000)
            stats.stamps.append(time.perf_counter())

    stats.t0 = time.perf_counter()
    frames, late_total = run_live(host, seconds=seconds, fps=FPS, each_frame=each_frame)
    stats.counted_s = max(0.0, time.perf_counter() - stats.t0 - SKIP)
    stats.closed = True
    host.run_frame = real_run
    stats.late = late_total
    return stats


# ------------------------------------------------------------------ the web window (phases 1-3)
PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0b0c0e;color:#ccc;font:13px system-ui}
#grid{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:4px;height:calc(100% - 24px)}
.pane{position:relative;background:#000;overflow:hidden}
.pane canvas{width:100%;height:100%;object-fit:contain;display:block}
.pane span{position:absolute;left:6px;top:4px;background:#0008;padding:1px 5px}
#bar{height:24px;line-height:24px;padding:0 8px}
</style></head><body><div id="grid"></div><div id="bar">connecting…</div><script>
const labels = LABELS, panes = [], draws = labels.map(() => 0);
const VS = `attribute vec2 p; varying vec2 uv; void main(){ uv = vec2(p.x*0.5+0.5, p.y*0.5+0.5); gl_Position = vec4(p,0.,1.); }`;
const FS = `precision mediump float; varying vec2 uv; uniform sampler2D t; void main(){ gl_FragColor = texture2D(t, uv); }`;
for (const label of labels) {
  const d = document.createElement("div"); d.className = "pane";
  const c = document.createElement("canvas"); d.appendChild(c);
  const s = document.createElement("span"); s.textContent = label; d.appendChild(s);
  document.getElementById("grid").appendChild(d);
  const gl = c.getContext("webgl", {antialias: false, alpha: false});
  const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); return o; };
  const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(pr); gl.useProgram(pr);
  const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 3,-1, -1,3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  panes.push({c, gl, w: 0, h: 0});
}
const ws = new WebSocket("ws://127.0.0.1:PORT/");
ws.binaryType = "arraybuffer";
ws.onopen = () => { document.getElementById("bar").textContent = "connected"; };
ws.onmessage = (e) => {
  if (typeof e.data === "string") { document.getElementById("bar").textContent = e.data; return; }
  const v = new DataView(e.data), i = v.getUint32(0, true), w = v.getUint32(4, true), h = v.getUint32(8, true), f = v.getUint32(12, true);
  const p = panes[i], gl = p.gl;
  if (p.w !== w || p.h !== h) { p.c.width = w; p.c.height = h; p.w = w; p.h = h; gl.viewport(0, 0, w, h); }
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, w, h, 0, gl.RGB, gl.UNSIGNED_BYTE, new Uint8Array(e.data, 16));
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  draws[i]++;
  if (f % 15 === 0) ws.send("ack " + i + " " + f);
};
setInterval(() => { if (ws.readyState === 1) ws.send("draws " + draws.join(" ")); }, 500);
</script></body></html>"""


class SocketServer:
    """A one-client WebSocket server (just enough of RFC 6455): sends binary frames, reads text."""

    def __init__(self):
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.conn = None
        self.connected = threading.Event()
        self.on_text = lambda text: None
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        conn, _ = self.listener.accept()
        data = b""
        while b"\r\n\r\n" not in data:
            data += conn.recv(4096)
        key = next(line.split(b":", 1)[1].strip() for line in data.split(b"\r\n")
                   if line.lower().startswith(b"sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.conn = conn
        self.connected.set()
        self._read()

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def _read(self):
        try:
            while True:
                b0, b1 = self._recv(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._recv(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._recv(8))[0]
                mask = self._recv(4) if b1 & 0x80 else b"\0\0\0\0"
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(self._recv(n)))
                if b0 & 0x0F == 8:
                    return
                if b0 & 0x0F == 1:
                    self.on_text(payload.decode())
        except (ConnectionError, OSError):
            pass

    def send(self, payload, text=False):
        n = len(payload)
        head = bytes([0x81 if text else 0x82])
        if n < 126:
            head += bytes([n])
        elif n < 65536:
            head += bytes([126]) + struct.pack(">H", n)
        else:
            head += bytes([127]) + struct.pack(">Q", n)
        self.conn.sendall(head + payload)


def web_phases(seconds, results, window_ref, done):
    """The frame thread for phases 1-3: the host, the readbacks and the sender."""
    server = window_ref["server"]
    server.connected.wait(30)
    host = Host(SIZE)
    results["renderer"] = host.renderer
    results["gpu_warning"] = host.gpu_warning
    host.load_patch(patches.starter())
    previews = Previews(host.ctx)
    outbox = {}                                             # viewer index -> (frame, payload)
    sent_at = {}                                            # (viewer, frame) -> perf_counter it went out
    have = threading.Condition()
    phase = {"stats": None}

    def on_text(text):
        st = phase["stats"]
        parts = text.split()
        if st is None:
            return
        if parts[0] == "ack":
            t = sent_at.pop((int(parts[1]), int(parts[2])), None)
            if t is not None and st.counting():
                st.latency_ms.append((time.perf_counter() - t) * 1000)
        elif parts[0] == "draws":
            counts = [int(x) for x in parts[1:]]
            if st.counting():
                base = phase.setdefault("base", counts)
                st.shown = [c - b for c, b in zip(counts, base)]
            else:
                phase["base"] = counts

    server.on_text = on_text

    def sender():
        while True:
            with have:
                while not outbox:
                    have.wait()
                items = sorted(outbox.items())
                outbox.clear()
            for i, (frame, payload) in items:
                if frame % 15 == 0:
                    sent_at[(i, frame)] = time.perf_counter()
                try:
                    server.send(payload)
                except OSError:
                    return

    threading.Thread(target=sender, daemon=True).start()
    sizes = {i: (iid, box) for i, (_, iid, box) in enumerate(VIEWERS)}

    def viewers(every, sizes):
        def each(n):
            if n % every:
                return
            got = [(i, size, buf.read(), frame) for i, size, buf, frame in previews.pending]
            for _, _, buf, _ in previews.pending:
                buf.release()
            previews.pending = []
            previews.request(host.graph, sizes, n)
            st = phase["stats"]
            with have:
                for i, (w, h), data, frame in got:      # bottom row first: the page flips it
                    if i in outbox and st is not None and st.counting():
                        st.dropped += 1
                    outbox[i] = (frame, struct.pack("<4I", i, w, h, frame) + data)
                have.notify()
        return each

    small = {i: (iid, (640, 360)) for i, (_, iid, _) in enumerate(VIEWERS)}

    plan = [("baseline", lambda n: None), ("web", viewers(1, sizes)), ("web-sm", viewers(1, small))]
    for name, each in plan:
        server.send(f"phase {name}: running {seconds:.0f} s".encode(), text=True)
        print(f"  {name} ...", flush=True)
        st = Stats(name)
        phase.pop("base", None)
        phase["stats"] = st
        run_phase(host, st, seconds, each)
        previews.collect()
        results["phases"].append(st.summary())
    phase["stats"] = None
    previews.release()
    host.release()
    done.set()
    window_ref["window"].destroy()


def run_web(seconds, results):
    server = SocketServer()
    labels = json.dumps([label for label, _, _ in VIEWERS])
    html = PAGE.replace("LABELS", labels).replace("PORT", str(server.port))
    window = webview.create_window("PROTOTYPE #63 - Viewers in the web window", html=html,
                                   width=1400, height=900, background_color="#0b0c0e")
    ref, done = {"server": server, "window": window}, threading.Event()
    errors = []

    def go():
        try:
            web_phases(seconds, results, ref, done)
        except Exception as e:                              # report it rather than hang the window
            errors.append(repr(e))
            traceback.print_exc()
            window.destroy()

    webview.start(go)
    if errors:
        results["web_error"] = errors[0]


# ------------------------------------------------------------------ native windows (phase 4)
BLIT = """#version 330 core
uniform sampler2D t;
uniform vec2 size;
out vec4 color;
void main() { color = texture(t, vec2(gl_FragCoord.x / size.x, gl_FragCoord.y / size.y)); }
"""
VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


def run_native(seconds, results):
    if not glfw.init():
        results["native_error"] = "GLFW didn't start"
        return
    for hint, value in ((glfw.CONTEXT_VERSION_MAJOR, 3), (glfw.CONTEXT_VERSION_MINOR, 3),
                        (glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)):
        glfw.window_hint(hint, value)
    glfw.window_hint(glfw.VISIBLE, False)
    main = glfw.create_window(64, 64, "host", None, None)
    glfw.make_context_current(main)
    ctx = moderngl.create_context(require=330)
    host = Host(SIZE, ctx=ctx)
    host.load_patch(patches.starter())
    previews = Previews(ctx)
    glfw.window_hint(glfw.VISIBLE, True)
    wins = []
    for i, (label, iid, box) in enumerate(VIEWERS):
        size = fit(SIZE, box)
        win = glfw.create_window(size[0] // (2 if size[0] > 700 else 1), size[1] // (2 if size[0] > 700 else 1),
                                 f"PROTOTYPE #63 - native Viewer: {label}", None, main)
        glfw.set_window_pos(win, 40 + (i % 2) * 680, 60 + (i // 2) * 420)
        glfw.make_context_current(win)
        glfw.swap_interval(0)
        vctx = moderngl.create_context(require=330)
        prog = vctx.program(vertex_shader=VERTEX, fragment_shader=BLIT)
        wins.append({"win": win, "ctx": vctx, "prog": prog, "vao": vctx.vertex_array(prog, []),
                     "iid": iid, "size": size, "ext": None})
    glfw.make_context_current(main)
    targets = {}

    def draw_target(i, iid, size):
        """Downscale an instance's main output into a texture of the Viewer's size (as the
        previews do, without the readback)."""
        inst = host.graph.instances[iid]
        wire = inst.outputs.get(inst.manifest.outputs[0].id)
        if i not in targets:
            tex = ctx.texture(size, 4, dtype="f1")
            targets[i] = (tex, ctx.framebuffer(color_attachments=[tex]))
        tex, fbo = targets[i]
        wire.texture.use(0)
        previews.program["source"].value = 0
        previews.program["source_kind"].value = KINDS.index(wire.kind)
        previews.program["scale"].value = (SIZE[0] / size[0], SIZE[1] / size[1])
        fbo.use()
        previews.vao.render(vertices=3)
        return tex

    gl_flush = None
    if sys.platform == "win32":
        gl_flush = ctypes.windll.opengl32.glFlush

    def each(n):
        texs = [draw_target(i, w["iid"], w["size"]) for i, w in enumerate(wins)]
        if gl_flush:
            gl_flush()
        else:
            ctx.finish()
        for w, tex in zip(wins, texs):
            if glfw.window_should_close(w["win"]):
                continue
            glfw.make_context_current(w["win"])
            if w["ext"] is None:
                w["ext"] = w["ctx"].external_texture(tex.glo, w["size"], 4, 0, "f1")
            fw, fh = glfw.get_framebuffer_size(w["win"])
            w["ctx"].screen.use()
            w["ctx"].viewport = (0, 0, fw, fh)
            w["ext"].use(0)
            w["prog"]["t"].value = 0
            w["prog"]["size"].value = (max(fw, 1), max(fh, 1))
            w["vao"].render(vertices=3)
            glfw.swap_buffers(w["win"])
            if st.counting():
                st.shown[wins.index(w)] += 1
        glfw.make_context_current(main)
        glfw.poll_events()

    print("  native ...", flush=True)
    st = Stats("native")
    run_phase(host, st, seconds, each)
    results["phases"].append(st.summary())
    previews.release()
    host.release()
    for w in wins:
        glfw.destroy_window(w["win"])
    glfw.destroy_window(main)
    glfw.terminate()


def report(results):
    lines = [f"PROTOTYPE #63: four live Viewers, starter patch at 1920x1080 {FPS} fps with Video Out over Spout",
             f"Machine: {results['machine']}", f"GPU: {results.get('renderer')}"]
    if results.get("gpu_warning"):
        lines.append(f"GPU WARNING: {results['gpu_warning']}")
    for key in ("web_error", "native_error"):
        if results.get(key):
            lines.append(f"{key}: {results[key]}")
    lines.append("")
    lines.append(f"{'phase':<11}{'host fps':>9}{'late':>6}{'interval p99/max ms':>21}{'patch ms':>10}"
                 f"{'viewer ms':>11}{'viewer fps (A/B/C/LP)':>24}{'latency ms':>12}{'dropped':>9}")
    for p in results["phases"]:
        iv, vf = p["frame_interval_ms"], "/".join(f"{v:.0f}" for v in p["viewer_fps"].values())
        ivs = "%s/%s" % (iv["p99"], iv["max"])
        lines.append(f"{p['phase']:<11}{p['host_fps']:>9}{p['late_frames']:>6}"
                     f"{ivs:>21}{str(p['patch_ms']['mean']):>10}"
                     f"{str(p['viewer_work_ms']['mean']):>11}{vf:>24}"
                     f"{str(p['viewer_latency_ms']['mean']):>12}{p['viewer_frames_dropped']:>9}")
    lines += ["", f"Pass: host at {FPS} fps with no late frames, and every Viewer near {FPS} (web or native).",
              "", json.dumps(results, indent=1)]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--only", choices=["web", "native"])
    ap.add_argument("--fps", type=int, default=30)
    a = ap.parse_args()
    global FPS
    FPS = a.fps
    print(__doc__.split("\n\n")[0], flush=True)
    print("Keep the laptop plugged in. Don't touch the windows while it runs (about "
          f"{(a.seconds + 1) * 4 / 60:.0f} minutes).\n", flush=True)
    results = {"machine": f"{platform.node()} / {platform.platform()} / {platform.processor()}", "fps": FPS,
               "seconds_per_phase": a.seconds, "phases": []}
    if a.only != "native":
        run_web(a.seconds, results)
    if a.only != "web":
        try:
            run_native(a.seconds, results)
        except Exception as e:
            traceback.print_exc()
            results["native_error"] = repr(e)
    text = report(results)
    print("\n" + text.split("\n\n{")[0] if "\n\n{" in text else text)
    out = Path.home() / "Documents" / "MagicLumenSynth-viewer-prototype.txt"
    try:
        out.write_text(text, encoding="utf-8")
        print(f"\nSaved to {out}")
    except OSError as e:
        print(f"\nCouldn't save {out}: {e}")
    if getattr(sys, "frozen", False):
        input("\nPress Enter to close.")


if __name__ == "__main__":
    main()
