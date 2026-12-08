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
     "wires": [{"from": ["pattern1", "picture"], "to": ["other1", "beam_a"]}]}
`version` pins the module version the patch was made with (the newest when absent); params are
in the manifest's real units, and missing ones take their defaults.
"""
import logging
import re

import moderngl

from .graph import Graph, Instance
from .manifest import ManifestError, Registry

PATCH_FORMAT = 1
log = logging.getLogger(__name__)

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
        self.gpu_warning = gpu_warning(self.renderer)
        log.info("GL renderer: %s (%s)", self.renderer, self.ctx.info.get("GL_VENDOR", "unknown vendor"))
        if self.gpu_warning:
            log.warning(self.gpu_warning)

    @property
    def renderer(self):
        """The GL renderer the host draws with (worth logging: Optimus laptops)."""
        return self.ctx.info["GL_RENDERER"]

    def status(self):
        """What the performer should know about the host:
        renderer     the GL renderer it draws with
        gpu_warning  why that isn't the discrete GPU, or None
        errors       {instance id: message} for modules whose pass failed (each passes its main
                     input through, transparent black if none)"""
        return {"renderer": self.renderer, "gpu_warning": self.gpu_warning,
                "errors": self.graph.errors if self.graph is not None else {}}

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
            instances[iid] = Instance(iid, m, params)
        for wire in patch.get("wires", []):
            (src, out), (dst, inp) = wire["from"], wire["to"]
            if src not in instances or out not in {p.id for p in instances[src].manifest.outputs}:
                raise ManifestError(f"wire from unknown output {src}/{out}")
            if dst not in instances or inp not in {p.id for p in instances[dst].manifest.inputs}:
                raise ManifestError(f"wire to unknown input {dst}/{inp}")
            instances[dst].links[inp] = (src, out)
        graph = Graph(self.ctx, self.size, instances.values())
        graph.warm_up(self.time)            # off air: the running patch stays live until now
        if self.graph is not None:
            self.graph.release()
        self.graph = graph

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
