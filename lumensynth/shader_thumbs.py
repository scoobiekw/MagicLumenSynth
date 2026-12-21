"""The Shader manager's thumbnails and compile check (scoobiekw/MagicLumenSynth#474; design: #267,
docs/adr/0012): a small picture of each shader, plugin and MilkDrop preset, rendered on demand.

Only the rows an open Shader manager shows are asked for (the page asks again while it waits, and
an ask lapses after ASK_HOLD s: a closed pane asks nothing). There is no pass over the whole
folder. They are rendered on the frame thread (the only GL thread, as preview.py's), at most one
per frame (ShaderThumbs.step, from the frame's each_frame), and none while any Output is on air
(the tally's on air: Graph.aired), so browsing never costs a show a frame.

Each is a stand-alone instance of the module (draw): a graph of its own at SIZE, at its default
values, on silence (a Measurements of its own), read at t = AT s. An effect (a picture main
input) is fed the test card (testcard.py). A MilkDrop preset runs AT s at MILK_FPS, as it builds
its picture frame on frame. An FFGL plugin renders with its file, module and THUMB_INSTANCE
written down (ffgl_sources.Plugins.loading) throughout, so one that kills the host is marked bad
on the next start, as one that does so as it loads.

Rendering is the compile check: a shader whose pass doesn't compile or run gets no thumbnail, and
its error is kept under its key for the Broken filter (#475). What may clear up without the file
changing (a plugin that fails or is marked bad: Reload tries it again; a module gone in a rescan)
is kept for this run only, not in the cache.

The cache: CACHE in the settings folder, <key>.png or <key>.error (the error's text). The key
(content_key) is a hash of the file's content with its companions (an ISF shader's .vs and
IMPORTED images; every file of a plugin bundle) and the host's version, so moving or renaming
the file, or its folder, renders nothing again, and a new version of the host renders afresh.
"""
import hashlib
import io
import logging
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import shader_folders
from . import shader_sources
from . import testcard
from .ffgl import Missing
from .ffgl_host import Pool
from .graph import Graph
from .graph import Instance
from .manifest import Manifest
from .manifest import Port
from .params import Values
from .preview import Previews
from .version import APP_VERSION

log = logging.getLogger("lumensynth.shaders")

SIZE = (160, 90)            # px a thumbnail
AT = 2.0                    # s: the time it is read at
MILK_FPS = 30               # a MilkDrop preset's frames a second, run up to AT
ASK_HOLD = 2.0              # s an ask for the rows shown holds (the page asks again sooner)
CACHE = "shader_thumbs"     # the cache's folder in the settings folder
THUMB_INSTANCE = "thumbnail"    # the instance an FFGL plugin's loading note names
SEED = 1                    # the stand-alone instance's seed (repeatable)
_THUMB, _CARD = "thumb", "card"     # the stand-alone graph's instance ids


class ThumbFailed(Exception):
    """A module that doesn't compile or run: no thumbnail; str(e) is why. kept: whether it is
    the file's for good (kept in the cache for #475), else for this run only."""

    def __init__(self, why, kept=True):
        super().__init__(why)
        self.kept = kept


# ------------------------------------------------------------------------------ the key
def companions(path, kind):
    """The files that go with a shader's `path` (a Path) and change what it draws: an ISF shader's
    .vs and IMPORTED images, those that exist; a plugin bundle (a folder) every file inside."""
    path = Path(path)
    if kind == "FFGL" and path.is_dir():
        return sorted(p for p in path.rglob("*") if p.is_file())
    if kind != "ISF":
        return []
    out = [p for p in path.parent.iterdir() if p.is_file() and p.suffix.lower() == ".vs"
           and p.stem.lower() == path.stem.lower()]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        out += [path.parent / rel for rel in shader_sources.imported_paths(text)]
    except (OSError, ValueError):
        pass
    return [p for p in out if p.is_file()]


def content_key(path, kind, version=APP_VERSION):
    """The cache key of the shader or plugin at `path`: a hash of its content and its companions'
    (not their names or folder) and the host's `version`. Raises OSError for one that can't be read."""
    path = Path(path)
    h = hashlib.sha256(f"lumensynth {version}\n{kind}\n".encode())
    files = companions(path, kind) if path.is_dir() else [path, *companions(path, kind)]
    for f in files:
        rel = f.relative_to(path).as_posix() if path.is_dir() else ("" if f == path else f.suffix.lower())
        h.update(f"\n{rel}\n".encode())
        with open(f, "rb") as data:
            for chunk in iter(lambda: data.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()[:40]


# ---------------------------------------------------------------------------- the cache
class Cache:
    """The thumbnails and errors kept in `folder` (the settings folder's CACHE), by key."""

    def __init__(self, folder):
        self.dir = Path(folder)

    def _path(self, key, ext):
        return self.dir / f"{key}.{ext}"

    def png(self, key):
        """The thumbnail's PNG bytes, or None."""
        try:
            return self._path(key, "png").read_bytes()
        except OSError:
            return None

    def error(self, key):
        """Why it doesn't compile or run, or None."""
        try:
            return self._path(key, "error").read_text(encoding="utf-8")
        except OSError:
            return None

    def errors(self):
        """The keys of the errors kept: a frozenset (a listing of the folder, nothing read)."""
        try:
            return frozenset(p.stem for p in self.dir.glob("*.error"))
        except OSError:
            return frozenset()

    def has(self, key):
        return self._path(key, "png").is_file() or self._path(key, "error").is_file()

    def _write(self, path, data):
        self.dir.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_bytes(data)
        os.replace(part, path)

    def put_png(self, key, pixels):
        """Keep a thumbnail: uint8 (h, w, 3) sRGB, top row first."""
        buf = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(pixels), "RGB").save(buf, "PNG")
        self._write(self._path(key, "png"), buf.getvalue())

    def put_error(self, key, text):
        self._write(self._path(key, "error"), str(text).encode("utf-8"))


# ------------------------------------------------------------------------------ the asks
def on_air(host):
    """Whether any Output is on air (what the tally calls so, on the last frame)."""
    graph = host.graph
    return bool(graph is not None and graph.aired)


class ShaderThumbs:
    """The thumbnails the Shader manager asks for, and the one rendered each frame. render(host,
    module id, file, kind) -> uint8 (h, w, 3) sRGB, or raises ThumbFailed: the real one is
    render_thumbnail, a test's a stand-in. now: time.monotonic or a stand-in."""

    def __init__(self, folder, render=None, now=time.monotonic, hold=ASK_HOLD):
        self.cache = Cache(Path(folder) / CACHE)
        self.render = render if render is not None else render_thumbnail
        self.now, self.hold = now, hold
        self._keys = {}         # (kind, (path, size, mtime_ns) of the file and each companion) -> key
        self._passing = {}      # key -> an error kept for this run only (ThumbFailed.kept False)
        self._asked = []        # [(module id, file, kind, key)] without a thumbnail or error yet, in the rows' order
        self._until = 0.0       # when the last ask lapses
        self.paused = False     # an Output was on air at the last step: none rendered
        self.rendered = 0       # thumbnails (and errors) made

    def key(self, file, kind):
        """content_key, worked out again only when the file or a companion changes; None for one
        that can't be read."""
        try:
            stamp = (kind, *((os.path.normcase(os.path.abspath(f)), st.st_size, st.st_mtime_ns)
                             for f in [file, *companions(file, kind)] for st in [os.stat(f)]))
            if stamp not in self._keys:
                self._keys[stamp] = content_key(file, kind)
            return self._keys[stamp]
        except OSError:
            return None

    def ask(self, entries):
        """The rows the Shader manager shows now (shader_manager entries: "id", "file", "kind"):
        {id: {"key": ..} (a thumbnail: GET it by key), {"error": ..} (it doesn't compile or run),
        {} (not yet: asked for) or {"none": True} (nothing to render: not a file on disk)}.
        Those not yet are what the next steps render, in this order, while the ask holds."""
        out, asked = {}, []
        for e in entries:
            key = self.key(e["file"], e["kind"]) if e.get("file") else None
            if key is None:
                out[e["id"]] = {"none": True}
                continue
            error = self._passing.get(key) or self.cache.error(key)
            if error is not None:
                out[e["id"]] = {"error": error}
            elif self.cache.has(key):
                out[e["id"]] = {"key": key}
            else:
                out[e["id"]] = {}
                asked.append((e["id"], e["file"], e["kind"], key))
        self._asked, self._until = asked, self.now() + self.hold
        return out

    def keys(self, entries):
        """{id: its key} for the Shader manager's `entries` ("id", "file", "kind") on disk that can
        be read (a pass over every file: worked out once a scan, the App's)."""
        out = {}
        for e in entries:
            key = self.key(e["file"], e["kind"]) if e.get("file") else None
            if key is not None:
                out[e["id"]] = key
        return out

    def errors(self, keys, kept=None):
        """Why each module of `keys` ({id: key}, keys') doesn't compile or run, from the errors kept
        in the cache (the Broken list, #475): {id: error}. kept: the cache's error keys
        (Cache.errors), if read already. Those failing for this run only (a plugin marked bad,
        say) aren't: the Broken list has those from the plugins' own scan."""
        kept = self.cache.errors() if kept is None else kept
        out = {}
        for mid, key in keys.items():
            if key in kept:
                error = self.cache.error(key)
                if error is not None:
                    out[mid] = error
        return out

    def step(self, host):
        """On the frame thread, once a frame: render the first thumbnail asked for that isn't
        made yet, if the ask holds and no Output is on air. The module id it rendered, or None."""
        if not self._asked or self.now() > self._until:
            return None
        self.paused = on_air(host)
        if self.paused:
            return None
        while self._asked:
            mid, file, kind, key = self._asked.pop(0)
            if not self.cache.has(key) and key not in self._passing:
                break
        else:
            return None
        try:
            pixels = self.render(host, mid, file, kind)
        except ThumbFailed as e:
            if e.kept:
                self._keep(key, mid, error=str(e))
            else:
                self._passing[key] = str(e)
        except Exception as e:          # not to be tried again every frame, nor kept
            log.exception("the thumbnail of %s couldn't be rendered", mid)
            self._passing[key] = f"couldn't render it: {e}"
        else:
            self._keep(key, mid, pixels=pixels)
        self.rendered += 1
        return mid

    def _keep(self, key, mid, pixels=None, error=None):
        try:
            if error is not None:
                self.cache.put_error(key, error)
            else:
                self.cache.put_png(key, pixels)
        except OSError as e:
            log.warning("the thumbnail of %s can't be kept: %s", mid, e)


# ---------------------------------------------------------------------------- rendering
def render_thumbnail(host, module_id, file, kind):
    """The thumbnail of `module_id` (the registry's), from `file`: draw on the host's context; an
    FFGL plugin with its loading note written throughout (module docstring)."""
    with host.lock:
        m = host.registry.get(module_id)
    if shader_folders.kind(m) != kind:
        raise ThumbFailed(f"{module_id} isn't the {kind} module of {file}", kept=False)
    if m.missing or isinstance(m.plugin, Missing):      # a stand-in, a plugin marked bad or gone
        raise ThumbFailed(m.missing or f"{module_id} can't be loaded now", kept=False)
    if m.plugin is not None:
        with host.plugins.loading(file, module=module_id, instance=THUMB_INSTANCE):
            return draw(host.ctx, m)
    return draw(host.ctx, m)


CARD_UNIT = 15              # the texture unit the card's pass reads it from (GL 3.3 has 16 at least)


def _card_manifest():
    """A source whose pass copies the test card from the texture on CARD_UNIT (draw binds it)."""
    return Manifest(_CARD, "", "Test card", (), (Port("picture", "picture", "Picture"),), (),
                    "uniform sampler2D thumb_card;\nlayout(location = 0) out vec4 picture;\n"
                    "void main() { picture = texelFetch(thumb_card, ivec2(gl_FragCoord.xy), 0); }\n")


def draw(ctx, m, size=SIZE, at=AT):
    """A stand-alone instance of module `m` at its default values, at `size`, read at `at` s (see
    the module docstring): uint8 (h, w, 3) sRGB, top row first. Raises ThumbFailed with why its
    pass didn't compile or run. Run it on the thread that owns `ctx`."""
    inst = Instance(_THUMB, m, Values(m, seed=SEED), name=m.name, seed=SEED)
    instances = [inst]
    effect = bool(m.inputs) and m.inputs[0].kind == "picture"
    if effect:
        card = _card_manifest()
        instances.insert(0, Instance(_CARD, card, Values(card), name="Test card"))
        inst.wires[m.inputs[0].id] = (_CARD, "picture")
    graph = Graph(ctx, size, instances)
    previews = card = None
    try:
        graph.ffgl = Pool()             # its own: the patch's plugin instances aren't touched
        graph.on_air = False            # sends nothing
        graph.watching = {_THUMB}
        if effect:                      # the graph doesn't know its sampler: set here, bound before each frame
            pixels = testcard.linear(testcard.draw("Test card", size))[::-1]     # GL: bottom row first
            card = ctx.texture(size, 4, np.ascontiguousarray(pixels).tobytes(), dtype="f2")
            graph.instances[_CARD].program["thumb_card"].value = CARD_UNIT
        frames = max(1, round(at * MILK_FPS)) if "milkdrop" in m.services else 1
        t = 0.0
        for n in range(frames + 1):         # its first frame at 0 (a shader's TIME counts from it), then on to `at`
            dt = at * n / frames - t
            t += dt
            graph.advance(dt)
            if card is not None:
                card.use(CARD_UNIT)
            graph.run(t)
            failed = graph.errors.get(_THUMB) or graph.ffgl.failures().get(_THUMB)
            if failed:                  # a plugin's failure may be its state's: Reload tries it again
                raise ThumbFailed(failed, kept=m.plugin is None)
        previews = Previews(ctx)
        previews.request(graph, {_THUMB: (_THUMB, None)}, 0)
        return previews.collect()[_THUMB][0]
    finally:
        for obj in (previews, card):
            if obj is not None:
                obj.release()
        graph.release()
