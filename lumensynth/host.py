"""The headless Host: MagicLumenSynth's core and its test seam.

It owns the GL context (its own standalone one, or one it is given), the loaded patch and the
clock. The window, the OSC server and the clock sources are thin shells around it.

    with Host((1920, 1080)) as host:
        host.load_patch(patch)
        host.set_time(1.5)
        host.run_frame()
        picture = host.read_output("pattern1")     # float32 (height, width, 4), top row first
        host.apply_control_message("/lumensynth/pattern1/spacing", [0.05])

A patch is JSON:
    {"format": 1,
     "instances": [{"id": "pattern1", "module": "pattern", "version": "0.1.0", "params": {...},
                    "glide": {"spacing": 0.5}, "depth": {"spacing": 0.01}}],
     "wires": [{"from": ["pattern1", "picture"], "to": ["other1", "beam_a"]}],
     "clock": {"priority": ["pulse", "resolume", "tap"], "beats_per_bar": 4}}
`version` pins the module version the patch was made with (the newest when absent); params are
in the manifest's real units, and missing ones take their defaults. `glide` overrides the
manifest's suggested glide times (seconds) for this instance; `depth` sets field-driven
parameters' depths; `sync` {"flow": "beat"} makes a rate parameter a speed per beat of the
master clock instead of per second. A wire may end at a field-driven parameter instead of an input port.
`clock` is the master clock's priority order (source ids; sources it doesn't list follow,
network before local, and tap tempo is always last) and beats per bar (1-16, default 4).

Control messages (the OSC server passes every message it gets to apply_control_message):
    /lumensynth/<instance>/<param>         value in real units (choices: name or index;
                                           toggles: 1/0, none toggles; triggers: anything)
    /lumensynth/<instance>/<param>/norm    0..1 through the parameter's curve (floats, choices)
    /lumensynth/<instance>/<param>/depth   a field-driven parameter's depth
    /lumensynth/tap                        a tap on tap tempo
    /lumensynth/beats_per_bar <n>          1-16
    /lumensynth/clock_priority <id> ...    the clock sources' priority order
Every other message is offered to the clock sources first (Pulse's /beat and so on).
Addresses are matched ignoring case (Magic Moire Studio's OSC lowercases them too). Values out
of range clamp; an address or value the host doesn't know changes nothing and is logged.
"""
import logging
import re
import threading

import moderngl

from .clock import MasterClock
from .graph import Graph, Instance
from .manifest import ManifestError, Registry
from .params import Values, to_norm

PATCH_FORMAT = 1
INSTANCE_ID = re.compile(r"^[a-z][a-z0-9_]*$")      # lowercase: OSC addresses are matched so
log = logging.getLogger("lumensynth.control")
TAP = "/lumensynth/tap"                         # host-level clock addresses: two parts, so they
BEATS_PER_BAR = "/lumensynth/beats_per_bar"     # never clash with /lumensynth/<instance>/<param>
CLOCK_PRIORITY = "/lumensynth/clock_priority"

gpu_log = logging.getLogger("lumensynth.gpu")

# GL renderers that aren't a discrete GPU: integrated ones (Intel; AMD APUs, named "... Graphics"
# without "RX"), and software ones. Apple Silicon has one GPU, so it is never warned about.
_NOT_DISCRETE = re.compile(r"intel|llvmpipe|softpipe|swiftshader|software|gdi generic|basic render"
                           r"|^(?!.*\brx\b).*radeon.*graphics", re.IGNORECASE)


def gpu_warning(renderer):
    """Why the host shouldn't draw on `renderer` (a GL_RENDERER string), or None."""
    if not _NOT_DISCRETE.search(renderer):
        return None
    return (f"drawing on {renderer}, not the discrete GPU: frames may drop. Switch MagicLumenSynth to the "
            "discrete GPU (Windows: Settings > Display > Graphics, High performance)")


class Host:
    def __init__(self, size, ctx=None, module_dirs=None):
        """size: the canvas, (width, height) in px. ctx: a moderngl context to render on (else
        the host makes a standalone GL 3.3 one, and releases it when it is released).
        module_dirs: folders of modules to use instead of the host's own (tests)."""
        self.size = (int(size[0]), int(size[1]))
        self._own_ctx = ctx is None
        self.ctx = moderngl.create_standalone_context(require=330) if ctx is None else ctx
        self.registry = Registry(module_dirs) if module_dirs else Registry()
        self.graph = None
        self.time = 0.0
        self.clock = MasterClock()          # the master clock (clock.py); sources: clock.add_source
        self.clock.update(self.time)
        self.lock = threading.RLock()       # control messages arrive on the OSC thread
        self.listeners = []                 # called with no arguments after a control change
        self.gpu_warning = gpu_warning(self.renderer)
        gpu_log.info("GL renderer: %s (%s)", self.renderer, self.ctx.info.get("GL_VENDOR", "unknown vendor"))
        if self.gpu_warning:
            gpu_log.warning(self.gpu_warning)

    @property
    def renderer(self):
        """The GL renderer the host draws with (worth logging: Optimus laptops)."""
        return self.ctx.info["GL_RENDERER"]

    def status(self):
        """What the performer should know about the host:
        renderer     the GL renderer it draws with
        gpu_warning  why that isn't the discrete GPU, or None
        errors       {instance id: message} for modules whose pass failed (each passes its main
                     input through, transparent black if none)
        compiles     shader programs compiled for the loaded patch (loading compiles them all)
        runs         {instance id: passes run}, counting the warm-up run when the patch loaded
        clock        the master clock: {"leader", "bpm", "beat", "beats_per_bar",
                     "sources": [{"id", "kind", "alive", "bpm"}] in priority order}"""
        with self.lock:
            g = self.graph
            return {"renderer": self.renderer, "gpu_warning": self.gpu_warning,
                    "errors": g.errors if g is not None else {}, "compiles": g.compiles if g is not None else 0,
                    "runs": dict(g.runs) if g is not None else {}, "clock": self.clock.status(self.time)}

    def load_patch(self, patch):
        """Replace the running patch. Raises ManifestError (a ValueError) for a patch the host
        can't run: a newer format, an unknown module or version, a bad wire."""
        fmt = patch.get("format", PATCH_FORMAT)
        if not isinstance(fmt, int) or fmt > PATCH_FORMAT:
            raise ManifestError(f"the patch is format {fmt}; this host reads format {PATCH_FORMAT} and older")
        instances = {}
        for raw in patch.get("instances", []):
            iid = raw.get("id")
            if not iid or str(iid).lower() in {i.lower() for i in instances}:
                raise ManifestError(f"every instance needs its own id, ignoring case (got {iid!r})")
            m = self.registry.get(raw.get("module"), raw.get("version"))
            instances[iid] = Instance(iid, m, Values(m, raw.get("params"), raw.get("glide"), raw.get("depth"),
                                                raw.get("sync")))
        for wire in patch.get("wires", []):
            (src, out), (dst, inp) = wire["from"], wire["to"]
            if src not in instances or out not in {p.id for p in instances[src].manifest.outputs}:
                raise ManifestError(f"wire from unknown output {src}/{out}")
            m = instances[dst].manifest if dst in instances else None
            if m is None or inp not in {p.id for p in m.inputs} | {p.id for p in m.parameters if p.field}:
                raise ManifestError(f"wire to unknown input {dst}/{inp}")
            instances[dst].links[inp] = (src, out)
        graph = Graph(self.ctx, self.size, instances.values())
        graph.warm_up(self.time)            # off air: the running patch stays live until now
        with self.lock:
            if self.graph is not None:
                self.graph.release()
            self.graph = graph
            self.clock.load(patch.get("clock"))
        self._changed()

    def set_time(self, seconds):
        """Move the clock to `seconds`; the master clock and rate parameters advance with it."""
        seconds = float(seconds)
        with self.lock:
            beat = self.clock.beat
            self.clock.update(seconds)
            if self.graph is not None:
                self.graph.advance(seconds - self.time, self.clock.beat - beat)
            self.time = seconds

    def run_frame(self):
        if self.graph is None:
            raise RuntimeError("no patch loaded")
        with self.lock:
            c = self.clock
            self.graph.run(self.time, c.beat, c.bpm, c.beats_per_bar)

    # ------------------------------------------------------------ control path
    def _instance(self, name):
        if self.graph is None:
            return None
        return next((i for i in self.graph.instances.values() if i.id.lower() == name.lower()), None)

    def resolve(self, address):
        """(instance, parameter, suffix) for a control address, or None if the host has no such
        parameter. suffix is "", "norm" or "depth"."""
        parts = [p for p in address.lower().split("/") if p]
        if len(parts) not in (3, 4) or parts[0] != "lumensynth":
            return None
        suffix = parts[3] if len(parts) == 4 else ""
        inst = self._instance(parts[1])
        p = inst.manifest.parameter(parts[2]) if inst else None
        if p is None or suffix not in ("", "norm", "depth"):
            return None
        return inst, p, suffix

    def apply_control_message(self, address, args):
        """Apply one control message (see the module docstring); True if it changed something
        the host knows. This is the path the OSC server uses."""
        with self.lock:
            clock = self._clock_message(address, args)
            found = self.resolve(address) if clock is None else None
            if clock is not None:
                ok, why = clock, "not a value it takes"
            elif found is None:
                ok, why = False, "unknown address"
            else:
                inst, p, suffix = found
                if suffix == "depth":
                    ok = inst.values.set_depth(p.id, args)
                else:
                    ok = inst.values.set(p.id, args, norm=suffix == "norm")
                why = "not a value it takes"
        if not ok:
            log.warning("ignored control message %s %s: %s", address, list(args), why)
            return False
        self._changed()
        return True

    def _clock_message(self, address, args):
        """The master clock's messages: host-level addresses, then whatever a clock source
        takes (Pulse's /beat, ...). None if it isn't one, else whether it was applied."""
        name = address.lower().rstrip("/")
        if name == TAP:
            self.clock.tap.tap(self.time)
            return True
        if name == BEATS_PER_BAR:
            v = args[0] if args else None
            return isinstance(v, (int, float)) and not isinstance(v, bool) and v == int(v)                 and self.clock.set_beats_per_bar(v)
        if name == CLOCK_PRIORITY:
            if not args or not all(isinstance(a, str) for a in args):
                return False
            self.clock.set_priority(args)
            return True
        if self.clock.handle(address, args, self.time):
            return True
        return None

    def rename_instance(self, old, new):
        """Give an instance a new id; its control addresses follow. Ids are lowercase letters,
        digits and _, starting with a letter. Raises ValueError."""
        with self.lock:
            inst = self._instance(old)
            if inst is None:
                raise ValueError(f"no instance {old!r} in the patch")
            if not INSTANCE_ID.match(new):
                raise ValueError(f"an instance id is lowercase letters, digits and _, not {new!r}")
            if new != inst.id and self._instance(new) is not None:
                raise ValueError(f"there is already an instance {new!r}")
            self.graph.rename(inst.id, new)
        self._changed()

    def controls(self):
        """Every parameter's set value as [(address, [args])], in patch and manifest order and
        real units, with /norm for floats and /depth for field-driven ones: what feedback sends.
        A gliding float reports where it is going."""
        out = []
        with self.lock:
            for inst in (self.graph.instances.values() if self.graph else ()):
                for p in inst.manifest.parameters:
                    if p.type == "trigger":
                        continue
                    addr, v = f"/lumensynth/{inst.id}/{p.id}", inst.values.targets[p.id]
                    if p.type == "float":
                        out += [(addr, [float(v)]), (addr + "/norm", [float(to_norm(p, v))])]
                    elif p.type == "toggle":
                        out.append((addr, [int(v)]))
                    else:
                        out.append((addr, [v]))
                    if p.field:
                        out.append((addr + "/depth", [float(inst.values.depths[p.id])]))
        return out

    def _changed(self):
        for fn in list(self.listeners):
            fn()

    def read_output(self, instance_id, port=None):
        """An instance's output from the last frame (its main output unless `port` is given), as
        float32 (height, width, 4), top row first. Pictures are linear and premultiplied."""
        if self.graph is None:
            raise RuntimeError("no patch loaded")
        return self.graph.read(instance_id, port)

    def release(self):
        if self.graph is not None:
            self.graph.release()
            self.graph = None
        if self._own_ctx and self.ctx is not None:
            self.ctx.release()
            self.ctx = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
