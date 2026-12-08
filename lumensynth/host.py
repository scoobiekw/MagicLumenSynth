"""The headless Host: MagicLumenSynth's core and its test seam.

It owns the GL context (its own standalone one, or one it is given), the loaded patch and the
clock. The window, the OSC server and the clock sources are thin shells around it.

    with Host((1920, 1080)) as host:
        host.load_patch(patch)
        host.set_time(1.5)
        host.run_frame()
        picture = host.read_output("pattern1")     # float32 (height, width, 4), top row first

A patch is JSON:
    {"format": 1,
     "instances": [{"id": "pattern1", "module": "pattern", "version": "0.1.0", "params": {...}}],
     "wires": [{"from": ["pattern1", "picture"], "to": ["other1", "beam_a"]}],
     "stage_white": 5200}
`version` pins the module version the patch was made with (the newest when absent); params are
in the manifest's real units, and missing ones take their defaults, except that a parameter
that follows the Stage white (White's temperature) keeps following it unless the patch sets it.
`stage_white` (K) sets the host's Stage white; without it the host keeps its own.
"""
import moderngl

from .graph import STAGE_WHITE, Graph, Instance
from .manifest import ManifestError, Registry

PATCH_FORMAT = 1
STAGE_WHITE_RANGE = (1800.0, 10000.0)       # K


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
        self._stage_white = STAGE_WHITE

    @property
    def stage_white(self):
        """The host's colour temperature for white light (K), set to match the venue's
        lighting rig: every White follows it unless its instance overrides it."""
        return self._stage_white

    @stage_white.setter
    def stage_white(self, kelvin):
        self._stage_white = min(max(float(kelvin), STAGE_WHITE_RANGE[0]), STAGE_WHITE_RANGE[1])
        if self.graph is not None:
            self.graph.stage_white = self._stage_white

    @property
    def renderer(self):
        """The GL renderer the host draws with (worth logging: Optimus laptops)."""
        return self.ctx.info["GL_RENDERER"]

    def load_patch(self, patch):
        """Replace the running patch. Raises ManifestError (a ValueError) for a patch the host
        can't run: a newer format, an unknown module or version, a bad wire."""
        fmt = patch.get("format", PATCH_FORMAT)
        if not isinstance(fmt, int) or fmt > PATCH_FORMAT:
            raise ManifestError(f"the patch is format {fmt}; this host reads format {PATCH_FORMAT} and older")
        instances = {}
        for raw in patch.get("instances", []):
            iid = raw.get("id")
            if not iid or iid in instances:
                raise ManifestError(f"every instance needs its own id (got {iid!r})")
            m = self.registry.get(raw.get("module"), raw.get("version"))
            params = {p.id: p.default for p in m.parameters}
            for k, v in raw.get("params", {}).items():
                if m.parameter(k) is not None:              # unknown ones are ignored for now
                    params[k] = v
            instances[iid] = Instance(iid, m, params, set(params) & set(raw.get("params", {})))
        for wire in patch.get("wires", []):
            (src, out), (dst, inp) = wire["from"], wire["to"]
            if src not in instances or out not in {p.id for p in instances[src].manifest.outputs}:
                raise ManifestError(f"wire from unknown output {src}/{out}")
            if dst not in instances or inp not in {p.id for p in instances[dst].manifest.inputs}:
                raise ManifestError(f"wire to unknown input {dst}/{inp}")
            instances[dst].links[inp] = (src, out)
        graph = Graph(self.ctx, self.size, instances.values())
        if self.graph is not None:
            self.graph.release()
        self.graph = graph
        self.stage_white = patch.get("stage_white", self.stage_white)

    def set_time(self, seconds):
        """Move the clock to `seconds`; rate parameters advance with it."""
        seconds = float(seconds)
        if self.graph is not None:
            self.graph.advance(seconds - self.time)
        self.time = seconds

    def run_frame(self):
        if self.graph is None:
            raise RuntimeError("no patch loaded")
        self.graph.run(self.time)

    def service(self, instance_id, name):
        """An instance's host service (services.py) by name, e.g. its "light" (for counters)."""
        if self.graph is None or instance_id not in self.graph.instances:
            raise KeyError(f"no instance {instance_id!r} in the patch")
        inst = self.graph.instances[instance_id]
        return inst.services[inst.manifest.services.index(name)]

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
