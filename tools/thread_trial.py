"""TRIAL, never merged (docs/research/rust-walk-trial.md, "A proposed cut for step 2"): does a Rust thread that draws in a
GL context of its own keep time while Python, or the card's driver, is held up?

    python tools/thread_trial.py --build                            the DLL, to build/thread_trial/ (needs Rust; no crates)
    python tools/thread_trial.py --who rust --json rust.0.json      every scene, about a minute
    python tools/thread_trial.py --who python --json python.0.json  the same plan drawn from Python's thread
    python tools/thread_trial.py --report <folder>                  the results read together

The plan: --passes full-screen passes at --size, each reading three textures, as many as the show patch draws in a fade.
--who rust: the thread of engine/thread_trial draws it, in a context that shares Python's textures and programs.
--who python: this thread draws it with moderngl, paced as lumensynth/live.py's run_live.
Meanwhile, a scene at a time:
  still     nothing else
  hold      another Python thread keeps the interpreter for 100 ms at a time, 50 ms apart
  gc        another Python thread runs full garbage collections, over --objects dicts
  heavy     Python's context draws a generator as heavy as an imported shader, every frame
  long      Python's context draws one pass of some 25 ms, ten times a second
  upload    Python's context uploads three 1920x1080 RGBA pictures every frame, as a clip's are (pixel_upload.py)
  compile   Python's context compiles a program never seen before and draws with it, ten times a second (one of the
            usual size: 17 of them took 85 to 91 ms in docs/research/render-performance.md)
  big       the same with one as slow as the worst there (66 to 72 ms), three times a second
  all       all of them together but big
and the ways round what holds the card's driver up, if something does:
  mapped    the upload through buffers that stay mapped: the copy into them is no call to the driver
  binary    the compile, of the worst size, in a context that shares with nobody, and its binary handed to the shared one
  process   the same, compiled by another process
  helped    another process compiles it first, and then Python's context does, from the same source: the driver finds it in
            its store on disk
  behind    the same, compiled on the driver's own threads (GL_KHR_parallel_shader_compile): asked after every frame, drawn
            with once it is ready
and what compiling ahead, as a patch loads, leaves: programs of the worst size made before the scene starts, a new one
drawn with for the first time three times a second, by whichever thread draws the plan:
  ready     compiled and drawn with once by Python's context, into a pixel, as Host.precompile does
  undrawn   only compiled
  round     hold, gc, heavy, long, mapped and process together
Others are made by name: --scenes hold+long,gc+mapped.
With --who python the heavy, long, upload and compile work falls in the frame, before the plan, as it does in the app today.

Counted for each: late frames (begun more than half a period after they were due, as run_live counts), the longest from
one frame's start to the next, how long a frame took to hand to the driver, and when the card had finished it, by the
card's own clock. Each scene also says how often its disturbance happened and how long it took: a scene in which nothing
happened proves nothing. Nothing is shown: no window is made visible. Windows only. To run where there is no Rust, take
the DLL along: --dll <file>."""
import argparse
import collections
import contextlib
import ctypes
import gc
import glob
import json
import math
import os
import shutil
import statistics
import struct
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import moderngl  # noqa: E402
import numpy as np  # noqa: E402

from lumensynth import frame_timing  # noqa: E402
from lumensynth.pixel_upload import PixelUpload  # noqa: E402

CRATE = os.path.join(ROOT, "engine", "thread_trial")
DLL = os.path.join(ROOT, "build", "thread_trial", "lumen_thread.dll")
SCENES = {"still": (), "hold": ("hold",), "gc": ("gc",), "heavy": ("heavy",), "long": ("long",), "upload": ("upload",),
          "compile": ("compile",), "big": ("big",), "all": ("hold", "gc", "heavy", "long", "upload", "compile"),
          "mapped": ("mapped",), "binary": ("binary",), "process": ("process",), "helped": ("helped",),
          "behind": ("behind",), "ready": ("ready",), "undrawn": ("undrawn",),
          "round": ("hold", "gc", "heavy", "long", "mapped", "process")}


def kinds_of(scene):
    return SCENES[scene] if scene in SCENES else tuple(scene.split("+"))


EVERY = {"heavy": 1, "long": 6, "upload": 1, "mapped": 1, "compile": 6, "big": 20, "binary": 20, "process": 20, "helped": 20, "behind": 20}
AHEAD = 20      # frames from one to the next
INPUTS = 3
ROW = ("due", "began", "submitted", "finished", "longest", "longest_at")
GL_TIMESTAMP, GL_QUERY_RESULT, GL_QUERY_RESULT_AVAILABLE = 0x8E28, 0x8866, 0x8867

VERTEX = """#version 330 core
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0, 0.0, 1.0); }
"""
PASS = """#version 330 core
uniform sampler2D a, b, c;
uniform float time;
out vec4 color;
void main() {
    vec2 at = gl_FragCoord.xy / vec2(textureSize(a, 0));
    vec4 s = vec4(0.0);
    for (int i = 0; i < TAPS; i++) {
        vec2 o = 0.004 * vec2(cos(float(i) + time), sin(1.7 * float(i) + time));
        s += 0.6 * texture(a, at + o) + 0.4 * texture(b, at - o);
    }
    color = 0.9 * s / float(TAPS) + 0.1 * fract(texture(c, at) + time);
}
"""
GENERATOR = """#version 330 core
uniform float time;
uniform int steps;
out vec4 color;
void main() {
    vec2 p = gl_FragCoord.xy / 400.0;
    vec3 s = vec3(0.0);
    for (int i = 0; i < steps; i++) { p = mat2(0.8, 0.6, -0.6, 0.8) * p + sin(p.yx * 1.3 + time); s += cos(vec3(p, p.x + p.y)); }
    color = vec4(0.5 + 0.5 * s / float(steps), 1.0);
}
"""


class Pass(ctypes.Structure):
    _fields_ = [("program", ctypes.c_uint32), ("target", ctypes.c_uint32), ("inputs", ctypes.c_uint32 * 4),
                ("count", ctypes.c_uint32), ("time_at", ctypes.c_int32)]


def build():
    cargo = shutil.which("cargo") or shutil.which(os.path.join(os.path.expanduser("~"), ".cargo", "bin", "cargo"))
    if cargo is None:
        sys.exit("thread_trial: no cargo: install Rust from https://rustup.rs, or bring the DLL (--dll)")
    target = os.path.join(ROOT, "build", "cargo_thread")
    env = {**os.environ, "CARGO_TARGET_DIR": target, "RUSTFLAGS": "-C target-feature=+crt-static"}      # (no runtime to install)
    for command in (["clippy", "--release", "--", "-D", "warnings"], ["build", "--release"]):
        done = subprocess.run([cargo, *command], cwd=CRATE, env=env)
        if done.returncode:
            return done.returncode
    os.makedirs(os.path.dirname(DLL), exist_ok=True)
    shutil.copy2(os.path.join(target, "release", "lumen_thread.dll"), DLL)
    print(f"{DLL}: {os.path.getsize(DLL) / 1024:.0f} KB")
    return 0


class Plan:
    """The fixed plan, its textures and programs made by Python's context, and how moderngl draws it."""

    def __init__(self, ctx, size, passes, taps):
        self.ctx, rng = ctx, np.random.default_rng(1)
        self.sources = [ctx.texture(size, 4, rng.random((size[1], size[0], 4)).astype(np.float16).tobytes(), dtype="f2") for _ in range(3)]
        self.steps, before = [], list(self.sources)
        for n in range(passes):
            program = ctx.program(vertex_shader=VERTEX, fragment_shader=PASS.replace("TAPS", str(taps)))
            for unit, name in enumerate("abc"):
                program[name].value = unit
            target = ctx.texture(size, 4, dtype="f2")
            inputs = [before[-1], before[-2], self.sources[n % 3]]
            self.steps.append((program, program["time"], inputs, target, ctx.framebuffer([target]), ctx.vertex_array(program, [])))
            before.append(target)

    def rows(self):
        """The plan as the Rust thread is told it."""
        return (Pass * len(self.steps))(*(
            Pass(program.glo, target.glo, (ctypes.c_uint32 * 4)(*(t.glo for t in inputs)), len(inputs), at.location)
            for program, at, inputs, target, _, _ in self.steps))

    def draw(self, t):
        """Draw it: (the longest any pass took, which)."""
        longest, which, at = 0.0, 0, time.perf_counter()
        for n, (_, clock, inputs, _, fbo, vao) in enumerate(self.steps):
            clock.value = t
            for unit, texture in enumerate(inputs):
                texture.use(unit)
            fbo.use()
            fbo.clear()
            vao.render(moderngl.TRIANGLES, vertices=3)
            after = time.perf_counter()
            if after - at > longest:
                longest, which = after - at, n
            at = after
        return longest, which

    def picture(self):
        return self.steps[-1][3].read()


def driver(name, *args, gives=None):
    """A function of the driver's, as it is for the current context. Calls keep the interpreter, as moderngl's do."""
    gl = ctypes.PyDLL("opengl32")
    gl.wglGetProcAddress.argtypes, gl.wglGetProcAddress.restype = (ctypes.c_char_p,), ctypes.c_void_p
    found = gl.wglGetProcAddress(name.encode())
    if found:
        return ctypes.PYFUNCTYPE(gives, *args)(found)
    plain = getattr(gl, name)                   # (GL 1.1's are opengl32's own)
    plain.argtypes, plain.restype = args, gives
    return plain


class Mapped:
    """A 1920x1080 RGBA texture written through a ring of buffers that stay mapped (GL_ARB_buffer_storage)."""
    FLAGS, UNPACK, SIZE, RING = 0x2 | 0x40 | 0x80, 0x88EC, 1920 * 1080 * 4, 3       # write, persistent, coherent

    def __init__(self, ctx):
        u, i, p, z = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t
        self.bind, store = driver("glBindBuffer", u, u), driver("glBufferStorage", u, z, p, u)
        make, mapped = driver("glGenBuffers", i, p), driver("glMapBufferRange", u, z, z, u, gives=p)
        self.sub = driver("glTexSubImage2D", u, i, i, i, i, i, u, u, p)
        self.texture, self.buffers, self.views, self.next = ctx.texture((1920, 1080), 4, dtype="f1"), (u * self.RING)(), [], 0
        make(self.RING, self.buffers)
        for b in self.buffers:
            self.bind(self.UNPACK, b)
            store(self.UNPACK, self.SIZE, None, self.FLAGS)
            at = mapped(self.UNPACK, 0, self.SIZE, self.FLAGS)
            if not at:
                raise RuntimeError("the driver keeps no buffer mapped")
            self.views.append(np.ctypeslib.as_array((ctypes.c_uint8 * self.SIZE).from_address(at)))
        self.bind(self.UNPACK, 0)

    def write(self, image):
        k, self.next = self.next, (self.next + 1) % self.RING
        np.copyto(self.views[k], image.reshape(-1))
        self.texture.use(0)
        self.bind(self.UNPACK, self.buffers[k])
        self.sub(0x0DE1, 0, 0, 0, 1920, 1080, 0x1908, 0x1401, None)
        self.bind(self.UNPACK, 0)


def compiler():
    """The other process (--compiler): a shader's source in, its binary out, until the input ends."""
    ctx, get, back = moderngl.create_standalone_context(require=330), sys.stdin.buffer, sys.stdout.buffer
    taker = Elsewhere.__new__(Elsewhere)
    taker.ask, taker.get = (driver(n, *a) for n, a in Elsewhere.TAKING)
    while len(size := get.read(4)) == 4:
        kind, data = taker.taken(ctx, get.read(struct.unpack("<I", size)[0]).decode())
        back.write(struct.pack("<II", kind, len(data)) + data.raw)
        back.flush()
    return 0


class Elsewhere:
    """Compiles in a context of its own that shares with nobody, and makes the program from its binary in the shared one."""
    LENGTH, LINKED = 0x8741, 0x8B82
    TAKING = (("glGetProgramiv", (ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p)),
              ("glGetProgramBinary", (ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)))

    def __init__(self, ctx):
        u, i, p = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p
        self.ask, self.get = (driver(n, *a) for n, a in self.TAKING)
        self.put, self.create = driver("glProgramBinary", u, u, p, i), driver("glCreateProgram", gives=u)
        self.use, self.delete = driver("glUseProgram", u), driver("glDeleteProgram", u)
        self.where, self.float = driver("glGetUniformLocation", u, ctypes.c_char_p, gives=i), driver("glUniform1f", i, ctypes.c_float)
        self.draw, self.bind, make = driver("glDrawArrays", u, i, i), driver("glBindVertexArray", u), driver("glGenVertexArrays", i, p)
        vertices = u()
        make(1, ctypes.byref(vertices))
        self.vertices = vertices.value
        with ctx:                               # (making a context leaves it current: after this, `ctx` is again)
            self.other = moderngl.create_standalone_context(require=330)

        self.process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--compiler"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)

    def binary(self, source):
        with self.other:
            return self.taken(self.other, source)

    def taken(self, ctx, source):
        program, size, kind = ctx.program(vertex_shader=VERTEX, fragment_shader=source), ctypes.c_int(0), ctypes.c_uint(0)
        self.ask(program.glo, self.LENGTH, ctypes.byref(size))
        data = ctypes.create_string_buffer(size.value)
        self.get(program.glo, size.value, None, ctypes.byref(kind), data)
        program.release()
        return kind.value, data

    def from_process(self, source):
        source, to, back = source.encode(), self.process.stdin, self.process.stdout
        to.write(struct.pack("<I", len(source)) + source)
        to.flush()
        kind, size = struct.unpack("<II", back.read(8))
        return kind, ctypes.create_string_buffer(back.read(size), size)

    def close(self):
        """End the other process: it stops where its input does."""
        self.process.stdin.close()
        self.process.wait(10)

    def first_draw(self, kind, data, t):
        program, linked = self.create(), ctypes.c_int(0)
        self.put(program, kind, data, len(data))
        self.ask(program, self.LINKED, ctypes.byref(linked))
        if not linked.value:
            raise RuntimeError("the driver didn't take its own binary")
        self.draw_once(program, t)

    def draw_once(self, program, t):
        self.use(program)
        self.float(self.where(program, b"time"), t)
        self.bind(self.vertices)
        self.draw(4, 0, 3)
        self.use(0)
        self.delete(program)


class Behind:
    """Programs the driver compiles on threads of its own, asked about and never waited for."""
    DONE, LINKED = 0x91B1, 0x8B82

    def __init__(self, ctx):
        u, i, p, s = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p
        self.there = bool({"GL_KHR_parallel_shader_compile", "GL_ARB_parallel_shader_compile"} & set(ctx.extensions))
        if not self.there:
            return
        kind = "KHR" if "GL_KHR_parallel_shader_compile" in ctx.extensions else "ARB"
        driver(f"glMaxShaderCompilerThreads{kind}", u)(0xFFFFFFFF)          # (as many as the driver likes)
        self.shader, self.text = driver("glCreateShader", u, gives=u), driver("glShaderSource", u, i, ctypes.POINTER(s), p)
        self.compile, self.attach, self.link = driver("glCompileShader", u), driver("glAttachShader", u, u), driver("glLinkProgram", u)
        self.drop, self.ask, self.waiting = driver("glDeleteShader", u), driver("glGetProgramiv", u, u, p), []

    def begin(self, program, source):
        at = time.perf_counter()
        for kind, text in ((0x8B31, VERTEX), (0x8B30, source)):
            shader = self.shader(kind)
            self.text(shader, 1, ctypes.byref(ctypes.c_char_p(text.encode())), None)
            self.compile(shader)
            self.attach(program, shader)
            self.drop(shader)                           # (kept until the program goes)
        self.link(program)
        self.waiting.append((at, program))

    def ready(self):
        """Those finished since: [(when begun, program)]."""
        done, state = [], ctypes.c_int(0)
        for at, program in list(self.waiting):
            self.ask(program, self.DONE, ctypes.byref(state))
            if state.value:
                self.ask(program, self.LINKED, ctypes.byref(state))
                if not state.value:
                    raise RuntimeError("a program compiled behind didn't link")
                self.waiting.remove((at, program))
                done.append((at, program))
        return done


class Card:
    """When the card finished something, by its own clock, asked without waiting."""
    RING = 64

    def __init__(self):
        u, p = ctypes.c_uint, ctypes.c_void_p
        self.counter, self.ask = driver("glQueryCounter", u, u), driver("glGetQueryObjectiv", u, u, p)
        self.take, self.clock = driver("glGetQueryObjectui64v", u, u, p), driver("glGetInteger64v", u, p)
        self.flush, self.queries = driver("glFlush"), (u * self.RING)()
        driver("glGenQueries", ctypes.c_int, p)(self.RING, self.queries)
        self.offset = 0.0

    def set(self):
        best, at = math.inf, ctypes.c_int64()
        for _ in range(8):
            a = time.perf_counter()
            self.clock(GL_TIMESTAMP, ctypes.byref(at))
            b = time.perf_counter()
            if b - a < best:
                best, self.offset = b - a, (a + b) / 2 - at.value * 1e-9

    def mark(self, n):
        self.counter(self.queries[n % self.RING], GL_TIMESTAMP)

    def finished(self, n):
        there, at = ctypes.c_int(0), ctypes.c_uint64(0)
        self.ask(self.queries[n % self.RING], GL_QUERY_RESULT_AVAILABLE, ctypes.byref(there))
        if not there.value:
            return None
        self.take(self.queries[n % self.RING], GL_QUERY_RESULT, ctypes.byref(at))
        return at.value * 1e-9 + self.offset


class Work:
    """What Python's context does besides, and how long each kind of it took the thread that did it."""

    def __init__(self, ctx, args):
        self.ctx, self.took, size = ctx, collections.defaultdict(list), args.size
        self.small, self.big = args.small, args.big
        self.target, self.few = ctx.framebuffer([ctx.texture(size, 4, dtype="f2")]), ctx.framebuffer([ctx.texture((64, 64), 4, dtype="f2")])
        self.generator = ctx.program(vertex_shader=VERTEX, fragment_shader=GENERATOR)
        self.vao, self.heavy, self.long = ctx.vertex_array(self.generator, []), args.heavy, args.long
        self.pictures = [np.random.default_rng(n).integers(0, 255, (1080, 1920, 4), np.uint8) for n in range(4)]
        self.uploads, self.mapped, self.nonce = [PixelUpload() for _ in range(3)], [Mapped(ctx) for _ in range(3)], time.time_ns() % 1_000_000_007
        self.elsewhere, self.behind = Elsewhere(ctx), Behind(ctx)
        self.pixel, self.fresh = ctx.framebuffer([ctx.texture((1, 1), 4, dtype="f2")]), []

    def generate(self, steps, t):
        self.generator["steps"].value, self.generator["time"].value = steps, t
        self.target.use()
        self.vao.render(moderngl.TRIANGLES, vertices=3)

    def source(self, parts):
        """A fragment shader the driver can't have seen (each has other numbers in it), of `parts` functions."""
        self.nonce += 1
        each = [f"vec3 f{k}(vec3 p) {{ for (int i = 0; i < {3 + k % 5}; i++) p = abs(fract(p * {1 + (self.nonce % 99999989) * 1e-8 + k * .01:.8f} "
                f"+ p.yzx * {.3 + k * .007:.4f}) - 0.5) + sin(p.zxy * {k + 1}.0 + time); return p; }}" for k in range(parts)]
        return ("#version 330 core\nuniform float time;\nout vec4 color;\n" + "\n".join(each)
                + "\nvoid main() { vec3 p = vec3(gl_FragCoord.xy / 1000.0, time); "
                + "".join(f"p += f{k}(p); " for k in range(parts)) + "color = vec4(fract(p), 1.0); }\n")

    def compile(self, kind, parts, t, source=None):
        """Compile one and draw with it, a few pixels: drivers do the last of the work at the first draw."""
        source = source or self.source(parts)
        with self.timed(kind):
            program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=source)
            program["time"].value = t
        vao = self.ctx.vertex_array(program, [])
        self.few.use()
        with self.timed(f"{kind}, first draw"):
            vao.render(moderngl.TRIANGLES, vertices=3)
        vao.release()
        program.release()

    def binary(self, kind, t):
        source = self.source(self.big)
        with self.timed(f"{kind}, compiled elsewhere"):
            made = self.elsewhere.binary(source) if kind == "binary" else self.elsewhere.from_process(source)
        self.few.use()
        with self.timed(f"{kind}, taken and drawn with"):
            self.elsewhere.first_draw(*made, t)

    def prepare(self, scene, frames):
        """Before a scene that first uses programs compiled ahead: make them."""
        for program, vao in self.fresh:
            vao.release()
            program.release()
        self.fresh = []
        if scene in ("ready", "undrawn"):
            at = time.perf_counter()
            for _ in range(-(-frames // AHEAD)):
                program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=self.source(self.big))
                self.fresh.append((program, self.ctx.vertex_array(program, [])))
            if scene == "ready":
                self.pixel.use()
                for _, vao in self.fresh:
                    vao.render(moderngl.TRIANGLES, vertices=3)
            self.ctx.finish()
            self.ahead_ms = 1000 * (time.perf_counter() - at)

    def fresh_rows(self):
        """The programs made ahead, as the Rust thread is told them."""
        target = self.few.color_attachments[0].glo
        return (Pass * len(self.fresh))(*(Pass(p.glo, target, (ctypes.c_uint32 * 4)(), 0, p["time"].location) for p, _ in self.fresh))

    def use_fresh(self, n, t):
        """Python's own first use of them."""
        if self.fresh and n % AHEAD == 0:
            program, vao = self.fresh[n // AHEAD]
            program["time"].value = t
            self.few.use()
            self.few.clear()
            vao.render(moderngl.TRIANGLES, vertices=3)

    def compile_behind(self, n, t):
        if n % EVERY["behind"] == 0:
            source = self.source(self.big)
            with self.timed("behind, begun"):
                self.behind.begin(self.elsewhere.create(), source)
        for at, program in self.behind.ready():
            self.took["behind, ready after"].append((at, time.perf_counter()))
            self.few.use()
            with self.timed("behind, drawn with"):
                self.elsewhere.draw_once(program, t)

    @contextlib.contextmanager
    def timed(self, kind):
        at = time.perf_counter()
        yield
        self.took[kind].append((at, time.perf_counter()))

    def upload(self, kind, n):
        for k in range(3):
            image = self.pictures[(n + k) % 4]
            if kind == "mapped":
                self.mapped[k].write(image)
            else:
                self.uploads[k].write(self.ctx, image)

    def frame(self, scene, n, t):
        """The scene's work of frame `n`, on the thread whose context it is."""
        for kind in kinds_of(scene):
            if kind == "behind":
                self.compile_behind(n, t)
                continue
            if kind not in EVERY or n % EVERY[kind]:
                continue
            if kind == "helped":
                source = self.source(self.big)
                with self.timed("helped, compiled elsewhere"):
                    self.elsewhere.from_process(source)
                self.compile(kind, self.big, t, source)
            elif kind in ("compile", "big"):
                self.compile(kind, self.small if kind == "compile" else self.big, t)
            elif kind in ("binary", "process"):
                self.binary(kind, t)
            else:
                with self.timed(kind):
                    if kind in ("upload", "mapped"):
                        self.upload(kind, n)
                    else:
                        self.generate(self.heavy if kind == "heavy" else self.long, t)


class Holder(threading.Thread):
    """Another Python thread that keeps the interpreter: in a C call that doesn't let it go, or in full collections."""

    def __init__(self, scene, took):
        super().__init__(daemon=True)
        self.scene, self.took, self.stop = scene, took, threading.Event()
        self.sleep = ctypes.PyDLL("kernel32").Sleep             # (PyDLL: the interpreter is kept for the call)

    def run(self):
        kinds = [k for k in ("hold", "gc") if k in kinds_of(self.scene)]
        n = 0
        while kinds and not self.stop.wait(0.05):
            kind, at = kinds[n % len(kinds)], time.perf_counter()
            self.sleep(100) if kind == "hold" else gc.collect()
            self.took[kind].append((at, time.perf_counter()))
            n += 1


def wait_until(due):
    while (left := due - time.perf_counter()) > 0:          # as live.run_live waits
        if left > 0.002:
            time.sleep(left - 0.0015)


def play_python(plan, card, work, scene, fps, frames):
    """The plan drawn from this thread, with the scene's work before it in the same frame."""
    rows, period, read = [], 1.0 / fps, 0
    plan.ctx.finish()
    card.set()
    due = time.perf_counter() + 0.05
    for n in range(frames):
        wait_until(due)
        began, was_due = time.perf_counter(), due
        if began - due > period / 2:
            due = began
        t = n / fps
        work.frame(scene, n, t)
        work.use_fresh(n, t)
        longest, at = plan.draw(t)
        card.mark(n)
        card.flush()
        rows.append([was_due, began, time.perf_counter(), math.nan, longest, at])
        while read <= n:
            done = card.finished(read)
            if done is None and n - read < card.RING - 1:
                break
            rows[read][3] = math.nan if done is None else done
            read += 1
        due += period
    plan.ctx.finish()
    for n in range(read, frames):
        rows[n][3] = card.finished(n) or math.nan
    return rows


def play_rust(dll, plan, card, work, scene, fps, frames):
    """The plan drawn by the Rust thread, while this one does the scene's work at its own pace."""
    fresh = work.fresh_rows()
    dll.lumen_thread_play(fps, frames, fresh, len(fresh), AHEAD)
    n, due = 0, time.perf_counter() + 0.05
    while not dll.lumen_thread_done():
        wait_until(due)
        work.frame(scene, n, n / fps)
        card.flush()
        due, n = max(due + 1.0 / fps, time.perf_counter()), n + 1
    rows = (ctypes.c_double * (len(ROW) * frames))()
    got = dll.lumen_thread_rows(rows, frames)
    if got != frames:
        raise RuntimeError(f"the thread drew {got} of {frames} frames")
    return [list(rows[len(ROW) * k:len(ROW) * (k + 1)]) for k in range(frames)]


def load(path):
    dll = ctypes.CDLL(path)
    dll.lumen_thread_start.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t]
    dll.lumen_thread_play.argtypes, dll.lumen_thread_play.restype = [ctypes.c_double, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t], None
    dll.lumen_thread_rows.argtypes, dll.lumen_thread_rows.restype = [ctypes.c_void_p, ctypes.c_size_t], ctypes.c_size_t
    dll.lumen_thread_stop.restype = None
    return dll


def at(values, q):
    v = sorted(x for x in values if not math.isnan(x))
    return v[min(len(v) - 1, int(q * len(v)))] if v else math.nan


def summary(rows, fps):
    """What is counted of a scene's frames, its first one left out. Ms, but for the counts."""
    period, rows = 1.0 / fps, [dict(zip(ROW, r)) for r in rows]
    gaps = [b["began"] - a["began"] for a, b in zip(rows, rows[1:])]
    rows = rows[1:]
    handed = [r["submitted"] - r["began"] for r in rows]
    ready = [r["finished"] - r["due"] for r in rows]
    worst = max(rows, key=lambda r: r["longest"])
    return {"frames": len(rows), "late": sum(r["began"] - r["due"] > period / 2 for r in rows),
            "gap_worst": 1000 * max(gaps), "gap_p99": 1000 * at(gaps, 0.99),
            "handed_median": 1000 * at(handed, 0.5), "handed_p99": 1000 * at(handed, 0.99), "handed_worst": 1000 * max(handed),
            "call_worst": 1000 * worst["longest"], "call_worst_pass": int(worst["longest_at"]),
            "ready_median": 1000 * at(ready, 0.5), "ready_p99": 1000 * at(ready, 0.99), "ready_worst": 1000 * at(ready, 1.0),
            "unready": sum(not r <= period for r in ready), "untimed": sum(math.isnan(r) for r in ready)}


def overdue(rows, fps, took):
    """Each frame begun late or finished past the next one's start: [frame, ms after due it began, ms after due it was
    finished, what else was going on in between]."""
    found = []
    for n, r in enumerate(rows[1:], 1):
        r = dict(zip(ROW, r))
        began, done = r["began"] - r["due"], r["finished"] - r["due"]
        if began > 0.5 / fps or not done <= 1.0 / fps:
            end = r["due"] + (1.0 / fps if math.isnan(done) else done)
            found.append([n, round(1000 * began, 1), None if math.isnan(done) else round(1000 * done, 1),
                          sorted({k for k, each in took.items() for a, b in each if a < end and b > r["due"]})])
    return found


def heap(objects):
    """As many dicts as it takes for a full collection to be felt, none of them garbage."""
    return [{"n": n, "of": [n]} for n in range(objects)]


def run(args):
    ctx = moderngl.create_standalone_context(require=330)
    plan, card = Plan(ctx, args.size, args.passes, args.taps), Card()
    work = Work(ctx, args)
    kept, rust, how = heap(args.objects), args.who == "rust", None
    out = {"who": args.who, "card": ctx.info["GL_RENDERER"], "driver": ctx.info["GL_VERSION"], "fps": args.fps, "size": args.size,
           "passes": args.passes, "taps": args.taps, "heavy": args.heavy, "long": args.long, "small": args.small, "big": args.big, "objects": len(kept), "scenes": {}}
    if rust:
        dll, said, steps = load(args.dll), ctypes.create_string_buffer(400), plan.rows()
        ctx.finish()
        how = dll.lumen_thread_start(steps, len(steps), *args.size, said, len(said))
        if not how:
            raise RuntimeError(f"the thread didn't start: {said.value.decode()}")
        out["shared"] = {1: "wglShareLists", 2: "as the context was made"}[how]
    with contextlib.ExitStack() as raised:
        if not rust:
            raised.enter_context(frame_timing.frame_thread())

        def play(scene, frames):
            work.prepare(scene, frames)
            holder = Holder(scene, work.took)
            holder.start()
            try:
                return play_rust(dll, plan, card, work, scene, args.fps, frames) if rust else \
                    play_python(plan, card, work, scene, args.fps, frames)
            finally:
                holder.stop.set()
                holder.join()
        try:
            play("all", int(args.fps))                  # (warmed up: the card's clocks, and every path once)
            play("round", int(args.fps) // 2)
            for scene in args.scenes:
                if scene == "behind" and not work.behind.there:
                    out["no_behind"] = True
                    continue
                work.took.clear()
                rows = play(scene, int(args.seconds * args.fps))
                took = {}
                if work.fresh:          # (those frames, whole: where the first use fell)
                    work.took["first used"] = [(r[0], r[0] + 1 / args.fps if math.isnan(r[3]) else r[3]) for r in rows[::AHEAD]]
                for kind, each in work.took.items():
                    ms = [1000 * (b - a) for a, b in each]
                    took[kind] = {"times": len(ms), "median": at(ms, 0.5), "worst": max(ms)}
                out["scenes"][scene] = {**summary(rows, args.fps), "meanwhile": took, "overdue": overdue(rows, args.fps, work.took)}
                zero = rows[0][0]           # (each frame's due, begun, handed over and finished; each event: s from the first's due)
                out["scenes"][scene]["rows"] = [[round(x - zero, 5) for x in r[:4]] for r in rows]
                out["scenes"][scene]["events"] = {k: [[round(a - zero, 5), round(b - zero, 5)] for a, b in v] for k, v in work.took.items()}
                if work.fresh:
                    out["scenes"][scene]["ahead"] = [len(work.fresh), work.ahead_ms]
            # the same last frame, drawn again from here with moderngl: the picture has to be the thread's, bit for bit
            last = plan.picture()
            plan.draw((int(args.seconds * args.fps) - 1) / args.fps)
            out["same_picture"], out["blank"] = plan.picture() == last, not any(last)
            out["card_ms"] = card_ms(ctx, plan, work)
        finally:
            work.elsewhere.close()
            if rust:
                dll.lumen_thread_stop()
    out["gl_error"] = ctx.error
    return out


def card_ms(ctx, plan, work):
    """The card's own ms for the plan, the heavy generator and the long pass: what the scenes were made of."""
    found = {}
    for name, do in (("plan", lambda: plan.draw(1.0)), ("heavy", lambda: work.generate(work.heavy, 1.0)),
                     ("long", lambda: work.generate(work.long, 1.0))):
        times = []
        for _ in range(12):
            query = ctx.query(time=True)
            with query:
                do()
            times.append(query.elapsed * 1e-6)
        found[name] = round(at(times, 0.5), 2)
    return found


def show(found, label=""):
    print(f"{label}{found['who']}: {found['passes']} passes at {found['size'][0]}x{found['size'][1]}, {found['fps']:g} fps, on {found['card']} "
          f"({found['driver']}); shared: {found.get('shared', 'not needed')}; the card's ms: {found['card_ms']}; "
          f"same picture as moderngl's: {found['same_picture']}{', BLANK' if found['blank'] else ''}; GL error: {found['gl_error']}")
    for scene, s in found["scenes"].items():
        meanwhile = "; ".join(f"{k} {m['times']} times, {m['median']:.1f} ms (worst {m['worst']:.1f})" for k, m in s["meanwhile"].items())
        print(f"  {scene:8} {s['late']:3d} late of {s['frames']}; start to start p99 {s['gap_p99']:6.2f} worst {s['gap_worst']:6.2f}; handed over in "
              f"{s['handed_median']:5.2f} (p99 {s['handed_p99']:5.2f}, worst {s['handed_worst']:6.2f}; one call {s['call_worst']:6.2f} at {s['call_worst_pass']}); "
              f"finished {s['ready_median']:5.2f} after due (p99 {s['ready_p99']:6.2f}, worst {s['ready_worst']:6.2f}), {s['unready']} past the next"
              f"{', ' + str(s['untimed']) + ' untimed' if s['untimed'] else ''} | {meanwhile or 'nothing else'}")
        if "ahead" in s:
            print(f"           {s['ahead'][0]} programs made before it, in {s['ahead'][1]:.0f} ms")
        during = collections.Counter(" + ".join(f[3]) or "nothing" for f in s["overdue"])
        if during:
            print("           overdue frames, by what overlapped them: " + "; ".join(f"{n} {k}" for k, n in during.most_common(6)))


def report(folder):
    """Every run in `folder`, then each scene's runs together: late frames summed, the worst of the worsts."""
    runs = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
        show(found, os.path.basename(path) + ": ")
        runs[found["who"]].append(found)
    for scene in SCENES:
        for who, mine in sorted(runs.items()):
            some = [f["scenes"][scene] for f in mine if scene in f["scenes"]]
            if some:
                print(f"{scene:8} {who:7} late {[s['late'] for s in some]} of {sum(s['frames'] for s in some)}; worst start to start "
                      f"{max(s['gap_worst'] for s in some):6.2f}; handed over in {statistics.median(s['handed_median'] for s in some):5.2f}, worst "
                      f"{max(s['handed_worst'] for s in some):6.2f}; finished past the next frame's start {[s['unready'] for s in some]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", metavar="FOLDER")
    ap.add_argument("--who", choices=("rust", "python"), default="rust")
    ap.add_argument("--dll", default=DLL)
    ap.add_argument("--scenes", type=lambda t: t.split(","), default=list(SCENES))
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--size", type=lambda t: tuple(int(x) for x in t.split("x")), default=(1920, 1080))
    ap.add_argument("--passes", type=int, default=20)
    ap.add_argument("--taps", type=int, default=5)
    ap.add_argument("--heavy", type=int, default=250, help="the generator's steps")
    ap.add_argument("--long", type=int, default=3700, help="the long pass's steps")
    ap.add_argument("--small", type=int, default=1, help="functions in a program of the usual size")
    ap.add_argument("--big", type=int, default=7, help="... and in one of the worst")
    ap.add_argument("--objects", type=int, default=300_000)
    ap.add_argument("--json")
    ap.add_argument("--compiler", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("thread_trial: Windows only")
    if args.compiler:
        return compiler()
    if args.build:
        return build()
    if args.report:
        return report(args.report)
    found = run(args)
    show(found)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(found, f, indent=1)
    return 0 if found["same_picture"] and not found["blank"] and found["gl_error"] == "GL_NO_ERROR" else 1


if __name__ == "__main__":
    sys.exit(main())
