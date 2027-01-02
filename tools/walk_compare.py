"""PROTOTYPE, never merged: play the same show on both walks at once and compare every frame
(lumensynth/kept_walk.py; docs/research/performance-review.md's addendum).

    python tools/walk_compare.py                                the bundled patches, 300 frames each
    python tools/walk_compare.py --patch my.json --frames 3000 --seed 7 --level 4
    python tools/walk_compare.py --show                         print each thing done

Two Hosts in one GL context, one with graph.py's walk, one with the kept one, are given the same seeded
faders, modulators, tempo, routers, Takes, presets, live edits (at once and staged), sources that come and
go, clicks in the page, and steps of time. After every frame: which instances ran, held and are on air, the
passes drawn, every instance's values, each Output's frame and (every --pictures frames) every picture a
running instance holds, bit for bit. Exits 1 when anything differs.

Run one at a time: two Hosts of a large patch take gigabytes at its own canvas, so every patch is played
on one 54 px high, and no Output is given more than 400 px a side."""
import argparse
import collections
import copy
import glob
import json
import os
import random
import sys
import tempfile
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import numpy as np  # noqa: E402

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import countdown  # noqa: E402
from lumensynth import kept_params  # noqa: E402
from lumensynth import media  # noqa: E402
from lumensynth import receives  # noqa: E402
from lumensynth import rust_walk  # noqa: E402
from lumensynth import tracking  # noqa: E402
from lumensynth.host import TEMPO_TRIGGERS  # noqa: E402
from lumensynth.params import Values  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402

CLOCK = types.SimpleNamespace(now=1000.0)       # what the receivers and Countdowns take for the time
SOURCES = {"there": True, "every": 2, "frame": 0}
SIZED = ("mapping", "combine")      # their width and height size a picture of their own, up to 16384 px a side


class Fake(CpuReceiver):
    """A camera or NDI source: a new picture every SOURCES["every"] frames, the same in both hosts."""

    def __init__(self, name):
        super().__init__()
        self.source, self.key, self.last = name, sum(map(ord, name)), None

    def latest(self):
        n = SOURCES["frame"] // SOURCES["every"]
        if n == self.last or not SOURCES["there"]:
            return None
        self.last = n
        y, x = np.mgrid[0:18, 0:32]
        return np.dstack([(x * 7 + n * 5 + self.key) % 256, (y * 11 + n * 3) % 256, (x + y + n) % 256,
                          np.full_like(x, 255)]).astype(np.uint8)


def open_fake(system, name, options, receives_):
    if not SOURCES["there"] or not name or name.lower() in ("none", "any"):
        raise LookupError(f"no {system} source called {name!r}")
    return Fake(name)


def no_senders(system, name):
    raise Unavailable("nothing is sent")


def stand_ins():
    """Everything that reads the PC's own clock, or works on a thread, made to follow the frames."""
    receives.time = types.SimpleNamespace(monotonic=lambda: CLOCK.now, sleep=lambda s: None)
    receives.OPEN_GRACE = 10.0
    countdown.CountdownService.clock = staticmethod(lambda: 1_800_000_000.0 + CLOCK.now)
    opened = media.open_media
    media.open_media = lambda path, fps=30.0, wait=False: opened(path, fps, wait=True)
    want = media.Player.want

    def want_and_wait(self, n, *args, **kwargs):    # decoded by the time the frame asks for it
        want(self, n, *args, **kwargs)
        until = time.monotonic() + 2.0
        while not self.ready(n) and self._thread.is_alive() and time.monotonic() < until:
            time.sleep(0.0005)
    media.Player.want = want_and_wait
    hand = tracking.Tracker.hand

    def hand_and_wait(self, *args, **kwargs):       # measured by the time the next frame asks
        published, done = self._publish, threading.Event()

        def publish(m):
            published(m)
            done.set()
        self._publish = publish
        try:
            hand(self, *args, **kwargs)
            done.wait(2.0)
        finally:
            self._publish = published
    tracking.Tracker.hand = hand_and_wait


class Both:
    """The two Hosts, given everything alike."""

    def __init__(self, ctx, size, level, patch, folder):
        self.levels, self.hosts = (0, level), []
        for which, n in enumerate(self.levels):
            kept_params.LEVEL = n
            own = os.path.join(folder, str(which))      # (the patch's shaders are unpacked in it)
            os.makedirs(own)
            self.hosts.append(Host(size, ctx=ctx, senders=no_senders, receivers=open_fake, folder=own))
        self.do("load", lambda h: h.load_patch(copy.deepcopy(patch)))

    def do(self, what, fn):
        """fn(host) on each; whether both answered alike (a refusal's text is its answer)."""
        said = []
        for n, host in zip(self.levels, self.hosts):
            kept_params.LEVEL = n
            try:
                said.append(fn(host))
            except Exception as e:
                said.append(f"{type(e).__name__}: {e}")
        if what and not same(said[0], said[1]):
            raise Differs(f"{what}: {said[0]!r} | {said[1]!r}")
        return said[0]

    def release(self):
        for host in self.hosts:
            host.release()


class Differs(Exception):
    pass


def same(a, b):
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(a, b)
    return a == b or a != a and b != b


def state(host):
    """What a frame decided, and every value, of a Host."""
    g = host.graph
    found = {"ran": set(g.ran), "held": set(g.held), "lit": set(g.lit), "aired": set(g.aired), "sent": dict(g.sent),
             "recut": set(g.recut), "runs": dict(g.runs), "pre_runs": dict(g.pre_runs), "port_runs": dict(g.port_runs),
             "copies": dict(g.copies), "holds": dict(g.holds), "drawn": dict(g.drawn), "errors": dict(g.errors),
             "bare": set(g.bare), "undrawn": set(g._undrawn), "passed": dict(g._passed), "fresh": set(g._fresh),
             "rested": {i.id for i in g.instances.values() if i.rested}}
    for iid, inst in g.instances.items():
        mine = inst.values
        if getattr(mine, "_engine", None) is not None:      # (read past the engine, which would take it for a write)
            mine = rust_walk._plain(mine)
        found["values", iid] = Values.now(mine)             # from its state, whatever is kept
        found["asked", iid] = dict(g.values(inst))
        found["set", iid] = (dict(inst.values.targets), dict(inst.values.depths), dict(mine.positions))
        found["measures", iid] = (inst.values.clock, inst.values.measures is host.measured or host.measured is None)
    return found


def pictures(host, every):
    """{what: bytes} of each Output's frame, and with `every` of each picture a running instance holds."""
    g, found = host.graph, {}
    for iid, inst in g.instances.items():
        if inst.send is not None and iid in g.ran:
            found[iid, "sent"] = host.sent_frame(iid).tobytes()
        if every and iid in g.ran and iid not in g.bare:
            for port, wire in inst.outputs.items():
                found[iid, port] = wire.texture.read()
    return found


# ---------------------------------------------------------------- what is done
class Hand:
    """Seeded things to do to a running patch."""

    def __init__(self, both, rng, log):
        self.both, self.rng, self.log, self.added = both, rng, log, 0
        self.drags = []         # [(address, from, to, frames left, of how many)]: faders on the move

    @property
    def g(self):
        return self.both.hosts[0].graph

    def send(self, address, *args):
        self.log(f"{address} {args}")
        self.both.do(f"{address} {args}", lambda h: h.apply_control_message(address, list(args)))

    def some(self, kinds, want=lambda inst, p: True):
        """A parameter of one of `kinds` at random: one that decides something half of the time."""
        rows = [(i, p) for i in self.g.instances.values() for p in i.manifest.parameters if p.type in kinds and want(i, p)
                and not (i.manifest.id in SIZED and p.id in ("width", "height"))]       # (resize: several GB at the top)
        deciding = [(i, p) for i, p in rows if p.id in ("mix", "program", "preview", "bypass", "half_size", "keep_preview", "on")
                    or p.id == i.manifest.rests or any(p.id == n for n, _ in i.manifest.neutral)
                    or p.id.startswith(("opacity", "output")) or i.manifest.cuts is not None]
        rows = deciding if deciding and self.rng.random() < 0.6 else rows
        return self.rng.choice(rows) if rows else (None, None)

    def frame(self):
        for d in list(self.drags):
            d[3] -= 1
            x = d[1] + (d[2] - d[1]) * (1 - d[3] / d[4])
            self.both.do(d[0], lambda h, a=d[0], v=x: h.apply_control_message(a, [v]))
            if d[3] <= 0:
                self.drags.remove(d)
        for _ in range(self.rng.choice((0, 0, 1, 1, 2))):
            self.rng.choice(self.DOES)(self)

    def fader(self):
        inst, p = self.some(("float",))
        if p is not None:
            self.send(f"/lumensynth/{inst.id}/{p.id}/norm", self.rng.choice((0.0, 0.0, 1.0, 1.0, 0.5, self.rng.random())))

    def neutral(self):
        """A float back to its default: where an Effect rests, or a Mixer lands."""
        inst, p = self.some(("float",))
        if p is not None:
            self.send(f"/lumensynth/{inst.id}/{p.id}" + self.rng.choice(("", "/now")), p.default)

    def drag(self):
        inst, p = self.some(("float",))
        if p is not None:
            n = self.rng.randint(5, 40)
            self.drags.append([f"/lumensynth/{inst.id}/{p.id}/norm", *self.rng.choice(((0.0, 1.0), (1.0, 0.0), (0.3, 0.7))), n, n])

    def resize(self):
        """An Output with a size of its own, given another: a small one, since both Hosts hold it and it is read back."""
        rows = [i for i in self.g.instances.values() if i.manifest.id in SIZED]
        if rows:
            self.send(f"/lumensynth/{self.rng.choice(rows).id}/{self.rng.choice(('width', 'height'))}", float(self.rng.randint(1, 400)))

    def switch(self):
        inst, p = self.some(("toggle", "choice"))
        if p is not None:
            self.send(f"/lumensynth/{inst.id}/{p.id}", self.rng.choice((0, 1)) if p.type == "toggle" else self.rng.choice(p.choices))

    def trigger(self):
        inst, p = self.some(("trigger",), lambda i, p: "random" not in p.id)
        if p is not None:
            self.send(f"/lumensynth/{inst.id}/{p.id}")

    def modulate(self):
        inst, p = self.some(("float", "choice", "toggle"))
        if p is None:
            return
        at = f"/lumensynth/{inst.id}/{p.id}/mod/"
        if inst.values.mods and self.rng.random() < 0.4:
            pid = self.rng.choice(sorted(inst.values.mods))
            return self.send(f"/lumensynth/{inst.id}/{pid}/mod/shape", "off")
        self.send(at + "shape", self.rng.choice(("sine", "square", "saw_up", "random_step", "once")))
        self.send(at + "depth", self.rng.choice((0.0, 0.3, 1.0, -0.5)))
        self.send(at + "rate", self.rng.choice(("1/4", "1", "1 bar")))
        if self.rng.random() < 0.3:
            self.send(at + "sync", 0)
        if self.rng.random() < 0.3:
            self.send(at + "start", 1)

    def follow(self):
        inst, p = self.some(("float",))
        if p is not None:
            at = f"/lumensynth/{inst.id}/{p.id}/mod/"
            self.send(at + "source", "test/level")
            self.send(at + "depth", 0.6)
            self.send(at + "release", self.rng.choice((0.0, 0.4)))

    def shape(self):
        """A parameter's Range, glide, rate buttons or field depth."""
        inst, p = self.some(("float",))
        if p is None:
            return
        at, (lo, hi) = f"/lumensynth/{inst.id}/{p.id}", p.range
        what = self.rng.randrange(4)
        if what == 0:
            self.send(at + "/range", *(() if self.rng.random() < 0.4 else (lo + (hi - lo) * 0.2, lo + (hi - lo) * 0.7)))
        elif what == 1:
            self.send(at + "/glide", *(() if self.rng.random() < 0.4 else (self.rng.choice((0.0, 0.02, 0.5, 3.0)),)))
        elif what == 2:
            self.send(at + self.rng.choice(("/halve", "/double")))
        elif p.field:
            self.send(at + "/depth", self.rng.choice((0.0, 0.5)))

    def tempo(self):
        if self.rng.random() < 0.3:
            self.send("/lumensynth/restart_on_bar", self.rng.choice((0, 1)))
        else:
            self.send(self.rng.choice(sorted(TEMPO_TRIGGERS)))

    def host_wide(self):
        what = self.rng.randrange(4)
        if what == 0:
            k = self.rng.choice((3200.0, 5200.0, 6500.0))
            self.both.do("stage white", lambda h: setattr(h, "stage_white", k))
        elif what == 1:
            self.send("/lumensynth/blackout", self.rng.choice((0, 1)))
        elif what == 2:
            q = self.rng.choice(("low", "medium", "high"))
            self.both.do("quality", lambda h: (h.set_quality({"level": q}), True)[1])
        else:
            SOURCES["every"] = self.rng.choice((1, 2, 5))

    def sources(self):
        SOURCES["there"] = not SOURCES["there"] or self.rng.random() < 0.3
        self.log(f"sources there: {SOURCES['there']}")

    def page(self):
        """What the page does: boxes watched, one clicked, a thumbnail read, its state asked."""
        ids = sorted(self.g.instances)
        what = self.rng.randrange(5)
        if what == 0:
            some = set(self.rng.sample(ids, min(len(ids), self.rng.randint(0, 4))))
            self.log(f"watch {some}")
            self.both.do("watch", lambda h: h.watch(some))
        elif what == 1:
            iid = self.rng.choice(ids)
            self.log(f"click {iid}")
            self.both.do("click", lambda h: h.choose_preview(iid))
        elif what == 2:
            inst = self.g.instances[self.rng.choice(ids)]
            if inst.manifest.outputs:
                port = self.rng.choice([None, *(p.id for p in inst.manifest.outputs)])
                self.log(f"read {inst.id} {port}")
                self.both.do(f"read {inst.id} {port}", lambda h, iid=inst.id: h.read_output(iid, port))
        elif what == 3:
            some = self.rng.sample(ids, min(len(ids), 3))
            self.log(f"thumbnails {some}")
            self.both.do("thumbnails", lambda h: h.refresh(some))
        else:
            self.both.do("controls", lambda h: repr(h.moving_controls()))

    def edit(self):
        """A live edit: at once, or staged over two frames as the page's are."""
        ids, what, g = sorted(self.g.instances), self.rng.randrange(7), self.g
        inst = g.instances[self.rng.choice(ids)]
        wired = [(i.id, port) for i in g.instances.values() for port in i.wires]
        if what == 0:
            self.added += 1
            module = self.rng.choice(("solid", "color", "geometry", "mixer", "feedback", "blur"))
            new = {"module": module, "id": f"new{self.added}"}
            on = [list(w) for w in wired if g.instances[w[0]].manifest.inputs and w[1] in g.instances[w[0]].manifest.input_ids]
            edits = [{"op": "insert_instance", "instance": new, "on": self.rng.choice(on)}] if on and module != "solid" \
                else [{"op": "add_instance", "instance": new}]
        elif what == 1 and self.added:
            gone = [i for i in ids if i.startswith("new")]
            edits = [{"op": "remove_instance", "id": self.rng.choice(gone)}] if gone else []
        elif what == 2 and wired:
            edits = [{"op": "remove_wire", "to": list(self.rng.choice(wired))}]
        elif what == 3:
            a = g.instances[self.rng.choice(ids)]
            edits = [{"op": "add_wire", "from": [a.id, a.manifest.outputs[0].id], "to": [inst.id, inst.manifest.inputs[0].id]}] \
                if a.manifest.outputs and inst.manifest.inputs and a is not inst else []
        elif what == 4:
            self.log("undo")
            self.both.do("undo", lambda h: (h.undo(), True)[1])
            return
        elif what == 5:
            old, new = inst.id, inst.id[:-2] if inst.id.endswith("_r") else inst.id + "_r"
            self.log(f"rename {old}")
            self.both.do(f"rename {old}", lambda h: bool(h.rename_instance(old, new)))
            self.drags = []
            return
        else:
            self.log(f"defaults {inst.id}")
            self.both.do("defaults", lambda h, iid=inst.id: (h.reset_to_defaults(iid), True)[1])
            return
        if not edits:
            return
        staged = self.rng.random() < 0.5
        self.log(f"{'staged ' if staged else ''}{edits}")
        self.both.do("edit", lambda h: (self._edit(h, edits, staged), True)[1])

    @staticmethod
    def _edit(host, edits, staged):
        host._in_jobs = staged
        try:
            host.apply_edits(copy.deepcopy(edits))
        finally:
            host._in_jobs = False

    DOES = [fader] * 5 + [neutral] * 4 + [drag] * 4 + [switch] * 4 + [resize, trigger, modulate, modulate, follow, shape, tempo, host_wide,
                                                                     sources, page, page, edit]


# ---------------------------------------------------------------- a run
def play(ctx, patch, args, log):
    """Play `patch`; [(frame, what differed)], and the kept walk's counts."""
    rng = random.Random(args.seed)
    SOURCES.update(there=True, every=2, frame=0)
    folder = tempfile.TemporaryDirectory(prefix="lumensynth-compare-", ignore_cleanup_errors=True)
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder.name
    both, found = Both(ctx, (96, 54), args.level, patch, folder.name), []
    log_rows = collections.deque(maxlen=12)

    def note(text):
        log_rows.append(text)
        log(f"  {n}: {text}")
    try:
        hand, t, n = Hand(both, rng, note), 0.0, 0
        for n in range(1, args.frames + 1):
            SOURCES["frame"] = n
            step = rng.choice((1 / 30, 1 / 30, 1 / 30, 1 / 60, 0.1)) if rng.random() < 0.97 else rng.choice((0.0, 2.0, -0.2))
            t = max(0.0, t + step)
            CLOCK.now += max(step, 0.0)
            try:
                if n > 5 and not args.still:
                    hand.frame()
                level = float(np.float32(0.5 + 0.5 * np.sin(n / 7)))

                def frame(h):
                    h.measurements.offer("test/level", "Test", "unipolar")
                    h.measurements.publish({"test/level": level})
                    h.ctx.finish()                  # (so each one's readbacks are in)
                    h.set_time(t)
                    h.run_frame()
                both.do("frame", frame)
                a, b = (state(h) for h in both.hosts)
                for what in a.keys() | b.keys():
                    if not same(a.get(what), b.get(what)):
                        raise Differs(f"{what}: {difference(a.get(what), b.get(what))}")
                a, b = (pictures(h, n % args.pictures == 0) for h in both.hosts)
                for what in a.keys() | b.keys():
                    if a.get(what) != b.get(what):
                        raise Differs(f"picture {what}: {picture_difference(a.get(what), b.get(what))}")
            except Differs as e:
                found.append((n, str(e)[:600], list(log_rows)))
                if len(found) >= args.most:
                    break
        g = both.hosts[1].graph
        if getattr(g, "level", args.level) != args.level:       # it says "no differences" of graph.py against itself
            found.append((args.frames, "the Rust engine gave this patch up (see the log): nothing was compared", []))
        for row in getattr(g, "mismatches", ())[:5]:
            found.append((row["frame"], f"check: {row}", []))
        return found, dict(getattr(g, "counted", {}))
    finally:
        both.release()
        folder.cleanup()


def difference(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return {k: (a.get(k), b.get(k)) for k in a.keys() | b.keys() if not same(a.get(k), b.get(k))}
    if isinstance(a, set) and isinstance(b, set):
        return {"only now": a - b, "only kept": b - a}
    return a, b


def picture_difference(a, b):
    if a is None or b is None or len(a) != len(b):
        return "only one of them has it" if a is None or b is None else f"{len(a)} bytes | {len(b)}"
    return f"{sum(x != y for x, y in zip(a, b))} of {len(a)} bytes differ"


def small(patch):
    """`patch` as it is played here: 54 px high, its clips there, nothing opening a window."""
    clips = sorted(glob.glob(os.path.join(ROOT, "patches", "media", "*.mp4")))
    if patch.get("canvas"):         # (a patch's own canvas wins over the Host's: at 5184 x 1080 a run takes 8 GB)
        w, h = patch["canvas"]
        patch["canvas"] = [max(1, round(w * 54 / h)), 54]
    for inst in patch["instances"]:
        if inst["module"] in SIZED:
            inst.setdefault("params", {}).update({k: max(1, v // 20) for k, v in inst.get("params", {}).items() if k in ("width", "height")})
        if inst["module"] == "media" and not os.path.isfile(str(inst.get("params", {}).get("file", ""))):
            inst.setdefault("params", {})["file"] = clips[len(inst["id"]) % len(clips)]
        if inst["module"] == "fullscreen_out":      # no window: drawn and sent as a Video Out
            inst["module"] = "video_out"
            inst.pop("version", None)
            inst["params"] = {"sender": f"compare {inst['id']}"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patch", action="append", default=[], help="a patch file (repeatable); the bundled ones by default")
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--seed", type=int, action="append", default=[])
    ap.add_argument("--level", type=int, default=4)
    ap.add_argument("--pictures", type=int, default=5, help="compare every running picture each so many frames")
    ap.add_argument("--most", type=int, default=3, help="stop a run after so many differences")
    ap.add_argument("--still", action="store_true", help="do nothing to the patch but run it")
    ap.add_argument("--show", action="store_true", help="print each thing done")
    args = ap.parse_args()
    stand_ins()
    ctx = standalone_context(330)
    wrong, frames = 0, 0
    for path in args.patch or sorted(glob.glob(os.path.join(ROOT, "patches", "*.json"))):
        with open(path, encoding="utf-8") as f:
            patch = json.load(f)
        small(patch)
        for seed in args.seed or [1]:
            one = argparse.Namespace(**{**vars(args), "seed": seed})
            found, counted = play(ctx, patch, one, print if args.show else lambda text: None)
            frames += args.frames
            wrong += len(found)
            print(f"{os.path.basename(path)[:60]:60} seed {seed}: {len(found) or 'no'} difference{'' if len(found) == 1 else 's'}  {counted}", flush=True)
            for n, what, did in found:
                print(f"    frame {n}: {what}")
                for row in did:
                    print(f"        after {row[:200]}")
    print(f"{frames} frames compared, {wrong} differences")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
