"""TRIAL (docs/research/rust-walk-trial.md): can compiled shader programs be stored between runs, and what does it save?

    python tools/store_programs.py <new folder> --patch <file>

Every program of the modules there are and of the patch is made three ways, each in a process of its own, and drawn with
once, into a pixel:
  new      from its source, as never seen by the driver (a line of its own in each); its binary is written to the folder
  handed   from the binary in the folder, in a process that had its context before `new` started: what a helper process
           could do for an app that is already running
  running  from the source in such a process: does the driver's store reach an app that is already running?
  seen     from that same source again, in a process started afterwards: the driver has kept what it compiled, in its own store on disk
  stored   from the binary (glProgramBinary), no source given, in a process started afterwards
A binary is good for one card and one version of its driver: with any other the driver refuses it, and the source has to
be compiled. moderngl can't make its Program from a binary, so `stored` calls OpenGL itself."""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import moderngl  # noqa: E402

WAYS = ("new", "handed", "running", "seen", "stored")
EARLY = ("handed", "running")           # started before `new`
LENGTH, LINKED = 0x8741, 0x8B82


def gather(path, folder):
    """The sources, once each: what the patch and every module by itself compile."""
    from compile_ahead import ahead  # noqa: PLC0415
    from swap_bench import open_host  # noqa: PLC0415
    from swap_bench import quiet  # noqa: PLC0415
    found, plain = {}, moderngl.Context.program

    def program(ctx, **source):
        if all(v is None or isinstance(v, str) for v in source.values()) and not source.get("geometry_shader"):
            found.setdefault(source["fragment_shader"] + source["vertex_shader"], [source["vertex_shader"], source["fragment_shader"]])
        return plain(ctx, **source)
    moderngl.Context.program = program
    with open(path, encoding="utf-8") as f:
        patch = quiet(json.load(f))
    patch["canvas"], ctx = [320, 180], moderngl.create_standalone_context(require=330)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as own, open_host((320, 180), ctx, own) as host:
        host.load_patch(patch)
        ahead(host, sorted(set(host.registry._modules)))
    with open(os.path.join(folder, "sources.json"), "w", encoding="utf-8") as f:
        json.dump(list(found.values()), f)
    print(f"{len(found)} programs")


def make(way, folder):
    """Make each `way` and draw with it: [[ms to make it, ms of its first draw, finished]]."""
    from thread_trial import driver  # noqa: PLC0415
    u, i, p = ctypes.c_uint, ctypes.c_int, ctypes.c_void_p
    ctx = moderngl.create_standalone_context(require=330)
    if way in EARLY:
        ctx.program(vertex_shader="#version 330 core\nvoid main() { gl_Position = vec4(0.0); }",
                    fragment_shader="#version 330 core\nout vec4 c;\nvoid main() { c = vec4(1.0); }")
        print("up", flush=True)
        sys.stdin.readline()
    with open(os.path.join(folder, "sources.json"), encoding="utf-8") as f:
        sources = json.load(f)
    size, kind = i(0), u(0)
    ask, get, put = driver("glGetProgramiv", u, u, p), driver("glGetProgramBinary", u, i, p, p, p), driver("glProgramBinary", u, u, p, i)
    create, use, draw = driver("glCreateProgram", gives=u), driver("glUseProgram", u), driver("glDrawArrays", u, i, i)
    bind, name = driver("glBindVertexArray", u), u()
    driver("glGenVertexArrays", i, p)(1, ctypes.byref(name))
    pixel, seed, rows, refused, total = ctx.framebuffer([ctx.texture((1, 1), 4, dtype="f2")]), time.time_ns() % 1_000_000_007, [], 0, 0
    if way == "new":
        sources = [[v, f + f"\nfloat never_seen_{seed + n}(float x) {{ return x * {seed + n}.5; }}\n"] for n, (v, f) in enumerate(sources)]
        with open(os.path.join(folder, "sources.json"), "w", encoding="utf-8") as f:
            json.dump(sources, f)
    pixel.use()
    ctx.finish()
    for n, (vertex, fragment) in enumerate(sources):
        path, data = os.path.join(folder, f"{n}.bin"), None
        if way in ("handed", "stored"):
            with open(path, "rb") as f:
                data = f.read()
        at = time.perf_counter()
        if data is None:
            made = ctx.program(vertex_shader=vertex, fragment_shader=fragment).glo
        else:
            made = create()
            put(made, int.from_bytes(data[:4], "little"), data[4:], len(data) - 4)
            ask(made, LINKED, ctypes.byref(size))
            refused += not size.value
        between = time.perf_counter()
        use(made)
        bind(name)
        draw(4, 0, 3)
        ctx.finish()
        rows.append([1000 * (between - at), 1000 * (time.perf_counter() - between)])
        if way == "new":
            ask(made, LENGTH, ctypes.byref(size))
            into = ctypes.create_string_buffer(size.value)
            get(made, size.value, None, ctypes.byref(kind), into)
            total += size.value
            with open(path, "wb") as f:
                f.write(kind.value.to_bytes(4, "little") + into.raw)
    with open(os.path.join(folder, f"{way}.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f)
    each = sorted(a + b for a, b in rows)
    print(f"{way:7} {sum(each):6.0f} ms in all ({sum(a for a, _ in rows):.0f} making, {sum(b for _, b in rows):.0f} first draws); middle "
          f"{each[len(each) // 2]:5.2f}, worst {each[-1]:6.1f}; {sum(x > 1000 / 60 for x in each)} longer than a 60 fps frame"
          + (f"; the binaries {total / (1 << 20):.1f} MB" if total else "") + (f"; {refused} REFUSED" if refused else "")
          + ("" if ctx.error == "GL_NO_ERROR" else "; GL ERROR"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--patch")
    ap.add_argument("--way", choices=("gather", *WAYS), help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.way == "gather":
        return gather(args.patch, args.folder)
    if args.way:
        return make(args.way, args.folder)
    os.makedirs(args.folder)            # (a folder that is there is somebody's)

    def command(way):
        return [sys.executable, os.path.abspath(__file__), args.folder, "--way", way, "--patch", args.patch]
    subprocess.run(command("gather"), check=True)
    early = [subprocess.Popen(command(way), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for way in EARLY]
    try:
        for p in early:
            p.stdout.readline()
        subprocess.run(command("new"), check=True)
        for p in early:
            print(p.communicate("go\n")[0], end="", flush=True)
    finally:
        for p in early:
            p.kill()
    for way in ("seen", "stored"):
        subprocess.run(command(way), check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
