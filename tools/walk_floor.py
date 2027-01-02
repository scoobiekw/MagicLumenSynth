"""TRIAL (docs/research/rust-walk-trial.md): the least a frame of the walk can cost while Python makes the GL
calls and the services are Python, whatever decides what to draw.

    python tools/walk_floor.py --scenes rest,fade --part 5 -- <tools/walk_times.py's other arguments>

Plays the kept walk as walk_times.py does, and notes each frame's moderngl calls (binds, framebuffers, clears,
draws, uniforms). After the frame they are made again from a list, with nothing looked up or decided: that is `gl`.
`services` is the CPU of what the modules' services are asked (hold_key, idle, uniforms, after), GL calls in them
included; `others` of the readbacks, the sends' and receives' end of frame and the loops' copies. Spout's sends and
the clips' uploads are left out of all, as in walk_times.py's `run`, which these three are to be read beside."""
import collections
import functools
import statistics
import sys

import _moderngl
import moderngl

import walk_times as wt
from lumensynth import services
from lumensynth.graph import Graph
from lumensynth.kept_walk import KeptGraph
from lumensynth.readback import Readback

ASKED = ("hold_key", "idle", "uniforms", "port_uniforms", "after")


class Floor:
    def __init__(self):
        self.calls, self.noting, self.cpu, self.apart = [], False, None, None
        self.spent, self.asked, self.inside = collections.Counter(), collections.Counter(), False
        self.rows, self.scene = collections.defaultdict(list), None

    def note(self, owner, name):
        plain = getattr(owner, name)

        def told(this, *args, **kwargs):
            if self.noting and not self.inside:
                self.calls.append((name, functools.partial(plain, this, *args, **kwargs)))
            return plain(this, *args, **kwargs)
        setattr(owner, name, told)

    def note_uniforms(self):
        plain = _moderngl.Uniform.value

        def told(this, value):
            if self.noting and not self.inside:
                self.calls.append(("uniform", functools.partial(plain.fset, this, value)))
            plain.fset(this, value)
        _moderngl.Uniform.value = property(plain.fget, told)

    def time(self, owner, name, into):
        plain = getattr(owner, name)

        def timed(*args, **kwargs):
            if self.inside or not self.noting:
                return plain(*args, **kwargs)
            self.inside, out, at = True, self.apart.outside, self.cpu.now()
            try:
                return plain(*args, **kwargs)
            finally:
                self.spent[into] += self.cpu.now() - at - (self.apart.outside - out)
                self.asked[into] += 1
                self.inside = False
        setattr(owner, name, timed)

    def frame(self, run):
        def told(graph, *args, **kwargs):
            if self.scene is None:
                return run(graph, *args, **kwargs)
            self.calls.clear()
            self.spent.clear()
            self.asked.clear()
            self.noting = True
            try:
                run(graph, *args, **kwargs)
            finally:
                self.noting = False
            calls, out = [call for _, call in self.calls], self.apart.outside
            at = self.cpu.now()
            for call in calls:
                call()
            gl = self.cpu.now() - at
            at = self.cpu.now()
            for _ in range(100):
                self.cpu.now()
            clock = (self.cpu.now() - at) / 101         # what one look at the clock costs: one is inside each timing
            self.rows[self.scene].append({
                "gl": gl, **{k: v - clock * self.asked[k] for k, v in self.spent.items()},
                "n": {**collections.Counter(name for name, _ in self.calls), **self.asked}})
            self.apart.outside = out
        return told


def main():
    floor = Floor()
    floor.note(moderngl.Texture, "use")
    floor.note(moderngl.TextureArray, "use")
    floor.note(moderngl.Framebuffer, "use")
    floor.note(moderngl.Framebuffer, "clear")
    floor.note(moderngl.VertexArray, "render")
    floor.note_uniforms()
    plain_play = wt.play

    def play(host, cpu, apart, scene, *rest):
        if floor.cpu is None:                   # (by now every service's class is there, and Apart has wrapped its own)
            floor.cpu, floor.apart = cpu, apart
            kinds = [services.Service]          # (media_host's and the like are imported with the patch that has them)
            for kind in kinds:
                kinds.extend(kind.__subclasses__())
            for kind in dict.fromkeys(kinds):
                for name in ASKED:
                    if name in vars(kind):
                        floor.time(kind, name, "services")
            floor.time(Readback, "collect", "others")
            floor.time(Graph, "_copy_loops", "others")
            floor.time(Graph, "_take_pictures", "others")
            for ends in (host.graph.sends, host.graph.receives):
                floor.time(type(ends), "end_frame", "others")
            KeptGraph.run = floor.frame(KeptGraph.run)
        floor.scene = scene
        try:
            return plain_play(host, cpu, apart, scene, *rest)
        finally:
            floor.scene = None
    wt.play = play
    sys.argv = [sys.argv[0], "--levels", "4", *(a for a in sys.argv[1:] if a != "--")]
    wt.main()
    print("\nthe floor, ms of the frame thread's CPU: median (p95)")
    for scene, rows in floor.rows.items():
        rows = rows[20:]
        parts = {k: [1000 * r.get(k, 0.0) for r in rows] for k in ("gl", "services", "others")}
        parts["all"] = [sum(v) for v in zip(*parts.values())]
        said = "   ".join(f"{k} {statistics.median(v):.2f} ({sorted(v)[int(0.95 * len(v))]:.2f})" for k, v in parts.items())
        counts = collections.Counter()
        for r in rows:
            counts.update(r["n"])
        print(f"  {scene:5} {said}   {len(rows)} frames; calls a frame: "
              + ", ".join(f"{k} {n / len(rows):.0f}" for k, n in counts.most_common()))


if __name__ == "__main__":
    sys.exit(main())
