"""Whether the pictures look as they did on a screen: this checkout against a base (main).

    python tools/compare_pictures.py                        the bundled patches, against origin/main
    python tools/compare_pictures.py --patch <file.json>    that patch instead (repeatable): a copy of the user's own
    python tools/compare_pictures.py --base <commit>
    python tools/compare_pictures.py --out <folder>         keeps the pictures that differ, before | now

For a change to how anything is drawn, mixed or put on a screen. It checks the base out into a temporary
worktree, has each of the two draw the same frames of the same patches (the base's bundled ones), and
compares what a Full Screen shows of every Output's frame:

  - the patch as it opens;
  - each layer of every Compositor at full, half and none, the others as saved;
  - and at full and half, that layer in every blend mode.

So a fader fix that turns a layer black in one blend mode shows here, though no bundled patch uses that
mode. Every Media shows one still picture, so its layer has something to lose; cameras and received
pictures are empty in both. Exit status 1 when anything differs: a difference may be what the change is
for, so read it.
"""
import argparse
import glob
import itertools
import json
import os
import subprocess
import sys
import tempfile

SIZE = (192, 108)
LEVELS = (1.0, 0.5, 0.0)
MODES_AT = (1.0, 0.5)
SETTLE = 3                      # frames drawn after each change, before the picture is read
STEP = 1 / 60                   # seconds of the patch's time a frame takes
SEEN = 2                        # of 255: a picture no pixel of which differs by more is the same, but for rounding


# ------------------------------------------------------------ in each checkout (run with its folder as the current one)
def _still(folder):
    """An opaque picture of every hue, light to dark, for the Media boxes: its path."""
    import numpy as np
    from PIL import Image
    w, h = SIZE
    hue, value = np.meshgrid(np.arange(w) * 255 // w, 255 - np.arange(h) * 160 // h)
    path = os.path.join(folder, "still.png")
    Image.fromarray(np.dstack([hue, np.full_like(hue, 200), value]).astype(np.uint8), "HSV").convert("RGB").save(path)
    return path


class Screen:
    """What a Full Screen's window shows of a frame, by this checkout's own shader."""

    def __init__(self, ctx):
        from lumensynth import screens
        self.ctx = ctx
        self.program = ctx.program(vertex_shader=screens.VERTEX, fragment_shader=screens.FRAGMENT)
        self.vao = ctx.vertex_array(self.program, [])

    def shows(self, frame):
        """`frame` as sent (RGBA8, top row first) on the screen, RGB8: of a larger one than SIZE, every few pixels."""
        import numpy as np
        every = max(1, frame.shape[1] // SIZE[0])
        frame = np.ascontiguousarray(frame[every // 2::every, every // 2::every])
        h, w = frame.shape[:2]
        texture, fbo = self.ctx.texture((w, h), 4, frame[::-1].tobytes()), self.ctx.simple_framebuffer((w, h), 4)
        try:
            self.ctx.disable(self.ctx.BLEND)
            fbo.use()
            fbo.clear(0.0, 0.0, 0.0, 1.0)
            texture.use(0)
            self.vao.render(vertices=3)
            return np.frombuffer(fbo.read(components=4), np.uint8).reshape(h, w, 4)[::-1, :, :3].copy()
        finally:
            fbo.release()
            texture.release()


def states(layers):
    """[(what it is called, {parameter: value})] to draw a patch in. layers: [(compositor, n, its modes)]."""
    yield "as it opens", {}
    for iid, n, modes in layers:
        opacity, mode = f"{iid}/opacity{n}", f"{iid}/mode{n}"
        for level in LEVELS:
            yield f"{opacity} {level:g}", {opacity: level}
        for name, level in itertools.product(modes, MODES_AT):
            yield f"{opacity} {level:g}, {mode} {name}", {opacity: level, mode: name}


def dump(patches, out):
    """Every patch in the folder `patches` in all its states: <patch>.npz of {state | output: picture} in `out`."""
    import moderngl
    import numpy as np

    import test_lumensynth_performance_instrument as rig
    from lumensynth import media
    opened = media.open_media
    media.open_media = lambda path, fps=30.0, wait=False: opened(path, fps, wait=True)     # its picture from the first frame
    still = _still(out)
    ctx = moderngl.create_standalone_context(require=330)
    screen = Screen(ctx)
    for path in sorted(glob.glob(os.path.join(patches, "*.json"))):
        with open(path, encoding="utf-8") as f:
            patch = json.load(f)
        for inst in patch["instances"]:
            if inst["module"] == "media":
                inst["params"] = {**inst.get("params", {}), "file": still}
        host = rig.host(ctx, SIZE)
        try:
            host.load_patch(patch)
            instances = host.graph.instances
            outs = [iid for iid, inst in instances.items() if inst.send is not None]
            layers = []
            for iid, inst in instances.items():
                if inst.manifest.id == "compositor":
                    layers += [(iid, int(p.id[4:]), p.choices) for p in inst.manifest.parameters if p.id.startswith("mode")]
            frames, pictures = itertools.count(1), {}

            def draw(values):
                for address, value in values.items():
                    if not host.apply_control_message("/lumensynth/" + address, [value]):
                        raise SystemExit(f"{os.path.basename(path)}: {address} {value} didn't apply")
                for _ in range(SETTLE):
                    host.set_time(next(frames) * STEP)
                    host.run_frame()
            saved = {f"{iid}/{what}{n}": instances[iid].values.targets[f"{what}{n}"] for iid, n, _ in layers for what in ("opacity", "mode")}
            for name, values in states(layers):
                draw(values)
                for iid in outs:
                    pictures[f"{name} | {iid}"] = screen.shows(host.sent_frame(iid))
                for address in values:          # back as it was, without drawing it
                    host.apply_control_message("/lumensynth/" + address, [saved[address]])
            np.savez(os.path.join(out, os.path.basename(path)[:-5]), **pictures)
        finally:
            host.release()


# ------------------------------------------------------------ the two compared
def differences(was, now):
    """[(how much, text, state, before, after)] of two {state: picture}, the most changed first."""
    import numpy as np
    said = []
    for name in was.keys() | now.keys():
        if name not in was or name not in now:
            said.append((256, f"{name}: only {'before' if name in was else 'now'}", name, None, None))
            continue
        a, b = was[name].astype(int), now[name].astype(int)
        if a.shape != b.shape:
            said.append((256, f"{name}: {a.shape[1]}x{a.shape[0]} -> {b.shape[1]}x{b.shape[0]}", name, was[name], now[name]))
            continue
        off = np.abs(a - b).max(2)
        if off.max() <= SEEN:
            continue
        black = " - now black" if b.max() <= SEEN else " - was black" if a.max() <= SEEN else ""
        said.append((off.mean(), f"{name}: mean level {a.mean():.0f} -> {b.mean():.0f}, {(off > SEEN).mean():.0%} of the picture{black}",
                     name, was[name], now[name]))
    return sorted(said, key=lambda d: (-d[0], d[1]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default="origin/main")
    p.add_argument("--patch", action="append", default=[], help="a patch file to draw instead of the bundled ones (repeatable)")
    p.add_argument("--out", help="keep the pictures that differ here, a new or empty folder")
    p.add_argument("--most", type=int, default=12, help="differences listed for each patch (12)")
    p.add_argument("--dump", nargs=2, metavar=("PATCHES", "OUT"), help=argparse.SUPPRESS)      # itself, in a checkout
    args = p.parse_args()
    if args.dump:
        sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tests")]
        dump(*args.dump)
        return 0
    import numpy as np
    from PIL import Image
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if args.out and os.path.isdir(args.out) and os.listdir(args.out):
        p.error(f"{args.out} isn't empty")
    with tempfile.TemporaryDirectory(prefix="compare-pictures-", ignore_cleanup_errors=True) as temp:
        base = os.path.join(temp, "base")
        subprocess.run(["git", "-C", here, "worktree", "add", "-q", "--detach", base, args.base], check=True)
        try:
            patches = os.path.join(base, "patches")
            if args.patch:
                patches = os.path.join(temp, "patches")
                os.makedirs(patches)
                for n, path in enumerate(args.patch, 1):
                    with open(path, encoding="utf-8") as f, \
                            open(os.path.join(patches, f"{n} {os.path.basename(path)}"), "w", encoding="utf-8") as to:
                        to.write(f.read())
            runs = []
            for name, folder in (("before", base), ("now", here)):
                os.makedirs(os.path.join(temp, name))
                runs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), "--dump", patches, os.path.join(temp, name)], cwd=folder))
            if any([run.wait() for run in runs]):
                print("a run failed: see above")
                return 1
        finally:
            subprocess.run(["git", "-C", here, "worktree", "remove", "--force", base], check=False)
        drawn = changed = 0
        for path in sorted(glob.glob(os.path.join(temp, "before", "*.npz"))):
            patch = os.path.basename(path)[:-4]
            with np.load(path) as a, np.load(os.path.join(temp, "now", patch + ".npz")) as b:
                was, now = dict(a), dict(b)
            drawn += len(was)
            said = differences(was, now)
            changed += len(said)
            if said:
                print(f"{patch}: {len(said)} of {len(was)} pictures differ")
                print("\n".join(f"  {text}" for _, text, *_ in said[:args.most]) + (f"\n  and {len(said) - args.most} more" if len(said) > args.most else ""))
            for n, (_, _, name, before, after) in enumerate(said if args.out else (), 1):
                if before is None or before.shape != after.shape:
                    continue
                os.makedirs(os.path.join(args.out, patch), exist_ok=True)
                file = "".join(c if c.isalnum() or c in " ._-" else "_" for c in name)
                Image.fromarray(np.hstack([before, after])).save(os.path.join(args.out, patch, f"{n:03} {file}.png"))
    print(f"{drawn} pictures drawn on each, {changed} differ." if changed else f"{drawn} pictures drawn on each: no difference.")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
