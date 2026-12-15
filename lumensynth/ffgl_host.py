"""The FFGL host's runtime (scoobiekw/MagicLumenSynth#175): a plugin run as a module, in-process.

ffgl_sources.py builds a plugin's module; its pass is shader_host's RESULT, and the work is done
by its host service, "ffgl" (FfglService), before that pass, each frame the instance runs:
  1. each picture input's wire (linear light, premultiplied, RGBA32F) becomes what a plugin gets
     from Resolume by default: 8-bit RGBA holding sRGB-encoded values with straight alpha
     (MoirePattern reads its input as straight colour and alpha, and writes it so). An unwired
     input is a 1x1 transparent black texture;
  2. in the instance's own GL context (ffgl_gl.PluginContext, sharing textures with the host's),
     the plugin is sent the master clock's time, its tempo and bar phase, the parameters that
     changed, and draws into an RGBA8 texture at the canvas size;
  3. RESULT decodes that back to linear light, premultiplied, onto the module's output.
An FFT buffer's audio input (ffgl_sources.fft_ports) isn't a texture the plugin gets: before it
draws, its elements are sent (only those that changed). Wired from an Audio In (audio_host.py)
they are its spectrum, every bin of the window from 0 Hz to half the rate (0..1, -60..0 dBFS, as
its Spectrum output), each element the loudest bin in its stretch, and the plugin is told the
device's sample rate; wired from its Wave, the Wave's samples; wired from any other picture, its
middle row's red across (AUDIO_CONVERT); unwired, silence (zeros). The SDK's helpers spread the
elements evenly from 0 Hz to half the sample rate, as these are.
After drawing, the plugin's parameter events (FFGL 2.1) are followed: a value it sets becomes the
parameter's value; its visibility, display name and an option's elements change what the page
shows (the instance's manifest, Instance.manifest, adjusted: its parameter ids never change).

Plugin instances live in the host's Pool, by instance id, so a live edit (a new graph) carries on
with the same plugin instance instead of making a new one. A call that fails (FF_FAIL, or a crash
inside the plugin: ctypes raises OSError) disables that instance: its context is released, the
host never calls it again, and the graph shows the error and passes its main input through.
Reload (Pool.renew, then a rebuild: Host.reload_plugin) makes a fresh instance.

While an instance starts and draws its first frames (GUARDED_FRAMES), the Pool's guard (the host's
ffgl_sources.Plugins.loading) has the plugin's file, module and instance written down, so a plugin
that kills the host there (an abort, a fail-fast, a stack overflow: nothing ctypes can catch) is
skipped on the next start, and its patch opens with a placeholder that says so
(scoobiekw/MagicLumenSynth#182, scoobiekw/MagicLumenSynth#210). After those frames nothing is written as it draws.
"""
import colorsys
import contextlib
import logging
from dataclasses import replace

import moderngl
import numpy as np

from . import ffgl
from . import ffgl_gl
from .audio_host import AudioInService
from .ffgl import CRASHED
from .ffgl import NOT_FOUND
from .ffgl import Missing
from .ffgl import strip_component
from .shader_host import AUDIO_CONVERT
from .shader_host import CONVERT
from .shader_host import FULL_SCREEN

log = logging.getLogger("lumensynth.ffgl")

GUARDED_FRAMES = 3      # an instance's first draws, written down as they run (module docstring)
READ_ACROSS = 1024      # samples read across a picture wired to an FFT buffer (module docstring)


class PluginFailed(RuntimeError):
    """An instance the host has stopped calling."""


class Running:
    """One plugin instance and everything it keeps between frames (and graphs)."""

    def __init__(self, manifest):
        self.module = (manifest.id, manifest.version)
        self.plugin = manifest.plugin
        self.context = None             # ffgl_gl.PluginContext
        self.instance = None            # ffgl.PluginInstance
        self.failed = None              # why it was disabled
        self.sent = {}                  # FFGL index -> the value last sent
        self.fired = {}                 # an event parameter's trigger count as last sent
        self.labels = {}                # parameter id -> its display name now
        self.hidden = set()             # parameter ids the plugin has hidden
        self.choices = {}               # option parameter id -> ((names), (values)) now
        self.version = 0                # bumped whenever labels, hidden or choices change
        self.buffers = {}               # FFT buffer's FFGL index -> its elements as last sent (float32)
        self.sizes = {}                 # FFT buffer's FFGL index -> its element count
        self.rate = None                # the sample rate last sent
        self.frames = 0
        self.owner = None               # the service using it now (Pool)

    def release(self):
        if self.context is None:
            return
        try:
            if self.failed is None and self.instance is not None:
                with self.context.current():
                    self.instance.release()
        except Exception as e:                      # a plugin that fails as it goes: let it go
            log.warning("FFGL plugin %s didn't close cleanly: %s", self.plugin.info.name, e)
        finally:
            self.context.release(tidy=self.failed is None)
            self.context = self.instance = None


class Pool:
    """The host's running plugin instances, by instance id (see the module docstring). Each
    Running has an owner, the service using it now: a live edit's new graph claims it from the
    old one, so the old one's release leaves it be. Everything here runs on the GL thread."""

    def __init__(self):
        self.running = {}               # instance id -> Running
        self.stale = set()              # instance ids whose next claim makes a fresh instance
        self.guard = None               # (path, module id, instance id) -> a context manager around an
                                        # instance's first draws (module docstring)

    def claim(self, iid, manifest, owner):
        """The Running for instance `iid` of `manifest`, made if there is none, or if the one there
        is runs another module or version or was renewed (it stays with its owner, who releases
        it); `owner` is the service using it now."""
        r = self.running.get(iid)
        if r is not None and (r.module != (manifest.id, manifest.version) or iid in self.stale):
            r = None
        self.stale.discard(iid)
        if r is None:
            r = self.running[iid] = Running(manifest)
        r.owner = owner
        return r

    def drop(self, iid, r, owner):
        """`owner` is done with `r`: released, unless another service has claimed it since."""
        if r.owner is owner:
            r.owner = None
            if self.running.get(iid) is r:
                del self.running[iid]
            r.release()

    def renew(self, iids=None):
        """Make the instances `iids` (default: all) fresh at their next claim (Reload, or the
        patch loaded again)."""
        self.stale |= set(self.running if iids is None else iids)

    def checkpoint(self):
        """What restore puts back: which Running each instance id has, and which are stale."""
        return dict(self.running), set(self.stale)

    def restore(self, saved):
        """Put back a checkpoint, after a patch load that failed: the running patch's instances
        carry on as they were (scoobiekw/MagicLumenSynth#180). The failed graph's own instances
        must have been dropped first (its release)."""
        running, stale = saved
        self.running, self.stale = dict(running), set(stale)

    def failures(self):
        return {iid: r.failed for iid, r in self.running.items() if r.failed}


class FfglService:
    """Runs an instance's plugin before its pass; see the module docstring."""
    watched = False

    def __init__(self, graph):
        self.graph, self.ctx = graph, graph.ctx
        self.instance = None
        self.running = None
        self.host = None                # ffgl_gl.HostContext
        self.converted = {}             # input port -> RGBA8 texture
        self.read_across = {}           # FFT buffer's port -> the row read from a picture (R32F)
        self.audio_convert = self.audio_convert_vao = None
        self.output = None              # RGBA8 texture the plugin draws into
        self.black = None
        self.convert = self.convert_vao = None
        self.sampler = None
        self.applied = -1               # the Running.version applied to the instance's manifest
        self.unit = 0

    @property
    def pool(self):
        """The host's Pool (Host gives the graph one); a graph without a host (tests) makes its own."""
        if self.graph.ffgl is None:
            self.graph.ffgl = Pool()
        return self.graph.ffgl

    def _find_instance(self):
        if self.instance is None:
            self.instance = next(i for i in self.graph.instances.values() if self in i.services)
        return self.instance

    # -------------------------------------------------------------------------- each frame
    def uniforms(self, params, unit):
        inst = self._find_instance()
        if inst.error is not None:      # failed: the graph's pass-through runs, which reads nothing of ours
            return {}
        m = inst.manifest
        if isinstance(m.plugin, Missing):
            if m.plugin.crash:
                where = f", in instance {m.plugin.crash['instance']}" if m.plugin.crash.get("instance") else ""
                raise PluginFailed(f"{CRASHED.format(name=m.plugin.name)} last time{where}: Reload to try it again")
            raise PluginFailed(NOT_FOUND.format(name=m.plugin.name))
        r = self.pool.claim(inst.id, m, self)
        if self.running is not None and self.running is not r:
            self.pool.drop(inst.id, self.running, self)
            self.applied = -1
        self.running = r
        if r.failed is not None:
            raise PluginFailed(f"disabled ({r.failed}): Reload to try it again")
        try:
            self._setup()
            self._convert_inputs(inst, unit)
            self._draw(inst, r, params, self._audio_inputs(inst, unit))
        except (ffgl.PluginError, OSError, ffgl_gl.GLError) as e:
            self._fail(r, e)
            raise PluginFailed(f"disabled ({r.failed}): Reload to try it again") from None
        self._apply(inst, r)
        self.output.use(unit)
        self.sampler.use(unit)
        self.unit = unit
        return {"shader_result": unit, "shader_opaque": 0}

    def _fail(self, r, e):
        what = "it crashed" if isinstance(e, OSError) else str(e)
        r.failed = what
        log.warning("FFGL plugin %s disabled: %s", r.plugin.info.name, e)
        if self.host is not None:
            try:
                self.host.make_current()
            except ffgl_gl.GLError:
                pass
        if r.instance is not None:
            r.instance.abandon()                    # never called again: no FF_DEINSTANTIATE_GL
        if r.context is not None:
            r.context.release(tidy=False)
            r.context = r.instance = None

    def _setup(self):
        if self.convert is not None:
            return
        ctx = self.ctx
        self.convert = self.graph.program(vertex_shader=FULL_SCREEN, fragment_shader=CONVERT)
        self.convert_vao = ctx.vertex_array(self.convert, [])
        self.audio_convert = self.graph.program(vertex_shader=FULL_SCREEN, fragment_shader=AUDIO_CONVERT)
        self.audio_convert_vao = ctx.vertex_array(self.audio_convert, [])
        self.black = ctx.texture((1, 1), 4, dtype="f1", data=bytes(4))
        self.sampler = ctx.sampler(filter=(moderngl.NEAREST, moderngl.NEAREST), repeat_x=False, repeat_y=False)

    def _convert_inputs(self, inst, unit):
        """Each wired picture input as sRGB straight alpha, 8 bits (CONVERT)."""
        size = self.graph.size
        audio = _fft_ports(inst.manifest)
        for port in inst.manifest.inputs:
            if port.kind != "picture" or port.id in audio:
                continue
            wire = self.graph.wire_texture(inst, port.id)
            tex = self.converted.get(port.id)
            if wire is None:
                if tex is not None:
                    tex.release()
                    self.converted.pop(port.id)
                continue
            if tex is None or tex.size != size:
                if tex is not None:
                    tex.release()
                tex = self.converted[port.id] = self.ctx.texture(size, 4, dtype="f1")
            fbo = self.ctx.framebuffer(color_attachments=[tex])
            wire[0].use(unit)
            self.convert["wire"].value = unit
            self.convert["wire_kind"].value = wire[1]
            self.convert["wire_plug"].value = 1
            fbo.use()
            self.convert_vao.render(moderngl.TRIANGLES, vertices=3)
            fbo.release()

    def _audio_inputs(self, inst, unit):
        """{FFT buffer's FFGL index: (values, peak, rate)} for this frame (module docstring):
        values None for silence, peak whether an element takes its stretch's loudest (a spectrum)
        or reads across (anything else), rate the sample rate or None."""
        out = {}
        for port, index in _fft_ports(inst.manifest).items():
            source = inst.wires.get(port)
            if source is None:
                out[index] = (None, False, None)
                continue
            service = next((s for s in self.graph.instances[source[0]].services if isinstance(s, AudioInService)),
                           None)
            if service is not None and (inst.id, port) not in self.graph.feedback \
                    and not self.graph.bypassed(self.graph.instances[source[0]]):      # (bypassed: it gives nothing)
                layout = "wave" if source[1] == "wave" else "spectrum"
                got = service.buffer(layout)
                out[index] = (got[0], layout == "spectrum", got[1]) if got is not None else (None, False, None)
                continue
            wire = self.graph.wire_texture(inst, port)
            tex = self.read_across.get(port)
            if tex is None:
                tex = self.read_across[port] = self.ctx.texture((READ_ACROSS, 1), 1, dtype="f4")
            fbo = self.ctx.framebuffer(color_attachments=[tex])
            wire[0].use(unit)
            self.audio_convert["wire"].value = unit
            self.audio_convert["wire_plug"].value = 1
            self.audio_convert["target_size"].value = (float(READ_ACROSS), 1.0)
            fbo.use()
            self.audio_convert_vao.render(moderngl.TRIANGLES, vertices=3)
            out[index] = (np.frombuffer(fbo.read(components=1, dtype="f4"), np.float32), False, None)
            fbo.release()
        for port in [p for p in self.read_across if p not in _fft_ports(inst.manifest) or p not in inst.wires]:
            self.read_across.pop(port).release()
        return out

    def _send_audio(self, r, audio):
        """Send each FFT buffer its elements (those that changed), and the sample rate."""
        for index, (values, peak, rate) in audio.items():
            n = r.sizes.get(index)
            if n is None:
                n = r.sizes[index] = r.instance.buffer_size(index)
            if not n:
                continue
            elements = fit(values, n, peak)
            r.instance.set_buffer(index, elements, r.buffers.get(index))
            r.buffers[index] = elements
            if rate and rate != r.rate:
                r.instance.set_samplerate(rate)
                r.rate = rate

    def _draw(self, inst, r, params, audio):
        size = self.graph.size
        if self.output is None or self.output.size != size:
            if self.output is not None:
                self.output.release()
            self.output = self.ctx.texture(size, 4, dtype="f1")
        if self.host is None:
            self.host = ffgl_gl.HostContext()
        first = r.context is None
        if first:
            r.context = ffgl_gl.PluginContext(self.host)
        inputs = []
        skip = _fft_ports(inst.manifest)
        for port in inst.manifest.inputs:
            if port.kind != "picture" or port.id in skip:
                continue
            tex = self.converted.get(port.id, self.black)
            inputs.append((tex.glo, tex.size))
        clock = self.graph.clock
        time = float(self.graph.frame_time or 0.0)
        bar = max(int(clock.beats_per_bar), 1)
        phase = (float(clock.beat) % bar) / bar
        sync = self.host.fence()
        guarded = r.frames < GUARDED_FRAMES and self.pool.guard is not None
        guard = self.pool.guard(r.plugin.info.path, r.module[0], inst.id) if guarded else contextlib.nullcontext()
        with guard, r.context.current():
            r.context.wait(sync)
            if first:
                r.instance = ffgl.PluginInstance(ffgl.Library.load(r.plugin.info.path), r.plugin.info, size)
                self._read_names(r)
            elif r.instance.size != tuple(size):
                r.instance.resize(size)
            r.instance.set_time(time)
            r.instance.set_beat(clock.bpm, phase)
            self._send(inst, r, params)
            self._send_audio(r, audio)
            fbo = r.context.target(self.output.glo, size)
            r.instance.process(inputs, fbo)
            self._events(inst, r)
            sync = r.context.fence()
        self.host.wait(sync)
        r.frames += 1

    # -------------------------------------------------------------------------- parameters
    def _send(self, inst, r, params):
        """Send the plugin the parameters that changed since they were last sent."""
        manifest = inst.manifest
        for s in r.plugin.sends:
            if s.kind == "event":
                count = inst.values.targets.get(s.params[0], 0)
                was = r.fired.get(s.params[0], count)     # a fresh instance (Reload): only presses from now
                r.fired[s.params[0]] = count
                self._set(r, s.indices[0], 1.0 if count != was else 0.0)
                continue
            if s.params[0] not in params:
                continue
            v = params[s.params[0]]
            if s.kind == "float":
                self._set(r, s.indices[0], float(v))
            elif s.kind == "bool":
                self._set(r, s.indices[0], 1.0 if v else 0.0)
            elif s.kind == "option":
                p = manifest.parameter(s.params[0])
                names, values = r.choices.get(p.id, (p.choices, s.values))
                at = names.index(v) if v in names else 0
                self._set(r, s.indices[0], values[at] if at < len(values) else 0.0)
            elif s.kind == "text":
                if r.sent.get(s.indices[0]) != v:
                    r.instance.set_text(s.indices[0], v)
                    r.sent[s.indices[0]] = v
            elif s.kind in ("color", "hsb"):
                rgb = [int(v[k:k + 2], 16) / 255.0 for k in (1, 3, 5)]
                comps = list(colorsys.rgb_to_hsv(*rgb)) if s.kind == "hsb" else rgb
                if len(s.params) > 1:
                    comps.append(float(params[s.params[1]]))
                for index, c in zip(s.indices, comps):
                    self._set(r, index, c)

    @staticmethod
    def _set(r, index, value):
        if r.sent.get(index) != value:
            r.instance.set_float(index, value)
            r.sent[index] = value

    def _read_names(self, r):
        """Each parameter's display name and visibility as the new instance reports them."""
        for s in r.plugin.sends:
            if s.kind == "fft":
                continue
            index, pid = s.indices[0], s.params[0]
            self._label(r, s, index, pid)
            if not r.instance.visible(index):
                r.hidden.update(s.params)
        r.version += 1

    @staticmethod
    def _label(r, s, index, pid):
        name = r.instance.display_name(index)
        if not name:
            return
        if s.kind in ("color", "hsb"):
            name = strip_component(name, "red" if s.kind == "color" else "hue")
        r.labels[pid] = name

    def _events(self, inst, r):
        """Follow the plugin's parameter events (see the module docstring)."""
        events = r.instance.events()
        if not events:
            return
        by_index = {}
        for s in r.plugin.sends:
            if s.kind == "fft":
                continue
            for k, index in enumerate(s.indices):
                by_index[index] = (s, k)
        for index, flags in events:
            if index not in by_index:
                continue
            s, k = by_index[index]
            pid = s.params[0]
            if flags & ffgl.FF_EVENT_FLAG_VISIBILITY:
                if r.instance.visible(index):
                    r.hidden.difference_update(s.params)
                else:
                    r.hidden.update(s.params)
                r.version += 1
            if flags & ffgl.FF_EVENT_FLAG_DISPLAY_NAME and k == 0:
                self._label(r, s, index, pid)
                r.version += 1
            if flags & ffgl.FF_EVENT_FLAG_ELEMENTS and s.kind == "option":
                elements = r.instance.elements(index)
                if elements:
                    r.choices[pid] = (_unique([n for n, _ in elements]), tuple(v for _, v in elements))
                    r.version += 1
            if flags & ffgl.FF_EVENT_FLAG_VALUE:
                self._take_value(inst, r, s, k, index)

    def _take_value(self, inst, r, s, k, index):
        """A value the plugin set itself: it becomes the parameter's (no glide), and isn't sent back."""
        if s.kind == "text":
            v = r.instance.get_text(index)
            r.sent[index] = v
            if v.strip():
                inst.values.set(s.params[0], [v])
            return
        v = r.instance.get_float(index)
        r.sent[index] = v
        values = inst.values
        if s.kind in ("float", "bool"):
            values.set(s.params[0], [bool(v >= 0.5) if s.kind == "bool" else v])
            glide = values.glides.get(s.params[0])
            if glide is not None:
                glide.set(values.targets[s.params[0]], 0.0)
        elif s.kind == "option":
            p = inst.manifest.parameter(s.params[0])
            names, vals = r.choices.get(p.id, (p.choices, s.values))
            at = min(range(len(vals)), key=lambda n: abs(vals[n] - v)) if vals else 0
            if at < len(names):
                values.set(s.params[0], [names[at]])
        elif s.kind in ("color", "hsb"):
            comps = [r.sent.get(i, 0.0) for i in s.indices]
            if k == 3 and len(s.params) > 1:
                values.set(s.params[1], [v])
                values.glides[s.params[1]].set(v, 0.0)
                return
            rgb = comps[:3] if s.kind == "color" else list(colorsys.hsv_to_rgb(*comps[:3]))
            values.set(s.params[0], rgb)

    def _apply(self, inst, r):
        """Show the plugin's labels, visibility and option elements on the instance's manifest."""
        if self.applied == r.version or not (r.labels or r.hidden or r.choices):
            self.applied = r.version
            return
        params = []
        for p in inst.manifest.parameters:
            changes = {}
            label = r.labels.get(p.id)
            if label is None and p.id.endswith(".alpha") and p.id[:-6] in r.labels:
                label = r.labels[p.id[:-6]] + " alpha"
            if label and label != p.name:
                changes["name"] = label
            if (p.id in r.hidden) != p.hidden:
                changes["hidden"] = p.id in r.hidden
            if p.id in r.choices and tuple(r.choices[p.id][0]) != p.choices:
                names = tuple(r.choices[p.id][0])
                changes["choices"] = names
                if p.default not in names:
                    changes["default"] = names[0]
            params.append(replace(p, **changes) if changes else p)
        m = replace(inst.manifest, parameters=tuple(params))
        inst.manifest = m
        inst.values.adopt(m)
        for p in m.parameters:
            if p.type == "choice" and inst.values.targets.get(p.id) not in p.choices:
                inst.values.targets[p.id] = p.choices[0]
        self.applied = r.version

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        if self.sampler is not None:
            self.sampler.clear(self.unit)

    def idle(self, inst):
        pass

    def reset(self):
        pass

    def take_over(self, old):
        pass

    def release(self):
        if self.instance is not None and self.running is not None:
            self.pool.drop(self.instance.id, self.running, self)
        for obj in (*self.converted.values(), *self.read_across.values(), self.output, self.black,
                    self.convert_vao, self.audio_convert_vao, self.sampler):
            if obj is not None:
                obj.release()
        self.graph.give_back(self.convert, self.audio_convert)
        self.converted, self.read_across, self.output, self.black, self.sampler = {}, {}, None, None, None
        self.convert = self.convert_vao = self.audio_convert = self.audio_convert_vao = None


def _fft_ports(manifest):
    """{audio input port: its FFT buffer's FFGL index} (ffgl_sources.fft_ports)."""
    plugin = manifest.plugin
    sends = getattr(plugin, "sends", ())
    return {s.params[0]: s.indices[0] for s in sends if s.kind == "fft"}


def fit(values, n, peak):
    """`values` (None: silence) as n floats spread across the same span: with `peak`, each the
    loudest of those in its stretch (fewer than there are), else read across, linearly."""
    if values is None or not len(values):
        return np.zeros(n, np.float32)
    v = np.asarray(values, np.float32)
    m = len(v)
    if peak and n < m:
        return np.maximum.reduceat(v, (np.arange(n) * m) // n).astype(np.float32)
    at = (np.arange(n) + 0.5) * m / n - 0.5
    return np.interp(at, np.arange(m), v).astype(np.float32)


def _unique(names):
    out = []
    for n in names:
        c = str(n)
        while c in out:
            c += " (again)"
        out.append(c)
    return tuple(out)
