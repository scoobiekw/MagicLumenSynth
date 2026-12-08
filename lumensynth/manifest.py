"""Module manifests and the registry that finds them.

A module is a folder holding `manifest.json` and its GLSL. There is no per-module Python:
the host reads the manifest and runs the passes. A manifest says:

  id, version       "pattern", "0.1.0" (a patch pins the version it was made with)
  name              shown to the performer
  inputs, outputs   ports: [{"id", "kind", "name"}]; the first output is the main output.
                    A phase output may carry a pair (phases in R and G, as crossed gratings):
                    "pair": true, or {"parameter": "<choice id>", "in": [choices]} when that
                    depends on a choice. Modules reading the wire see it as pair_<input>.
  parameters        [{"id", "type", "unit", "range", "curve", "default", "group", ...}]
                    type: float, choice (with "choices"), toggle, trigger, color ("#rrggbb",
                    sRGB) or text (a name for the host, such as an Output's sender; not in the
                    shader). A trigger is a Trigger: a one-shot action rather than a value (no
                    default; the shader sees how many times it has fired, and a patch doesn't
                    keep it). "quantize" says when it lands on the master clock: "immediate"
                    (the next frame; the default), "next_beat", "next_bar", or the id of a
                    choice parameter whose choices are those, which picks one per instance.
                    "fade": {"parameter": "<float id>", "beats": "<choice id>"} makes a trigger
                    an Auto: as it lands, the host fades that float to the other end of its range
                    (the end it is further from) over as many beats of the master clock as the
                    choice says (its choices are numbers of beats). Setting the float stops it.
                    curve: linear or log, how a 0..1 control maps onto the range.
                    "glide": seconds a float takes to reach a new value (the suggested time; a
                    patch can override it per instance); DEFAULT_GLIDE when absent.
                    "rate": true marks a rate parameter (a speed, in unit per second); the host
                    accumulates it, and the shader's uniform of that name is the position.
                    "field": true marks a field-driven float: it also takes a wire (to the
                    parameter's id) and a depth, and the shader reads it per pixel through
                    drive_<id>(<id>) (graph.py).
                    "follows": "stage_white" marks a float that takes the host's Stage white
                    (Kelvin) until the instance sets its own value; `default` is then only the
                    value shown where there is no host.
  passes            [{"fragment": "x.frag", "include": ["MoireField.glsl"]}]; one for now.
  services          host services the module needs, by name (services.py), e.g. ["light"].

How the shader sees all this is the graph runner's business (graph.py).
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .services import SERVICES

KINDS = ("picture", "phase", "coordinates", "polarization")
PARAM_TYPES = ("float", "choice", "toggle", "trigger", "color", "text")
QUANTIZE = ("immediate", "next_beat", "next_bar")      # when a Trigger lands on the master clock
MAX_TEXT = 255                  # characters in a text parameter (a Spout sender name is < 256 bytes)
DEFAULT_GLIDE = 0.1          # seconds
CURVES = ("linear", "log")
FOLLOWS = ("stage_white",)      # host-wide values a parameter can follow
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

# Modules that were replaced: old id -> (the id and version that replaced it). Old patches name
# them and always will, so they stay accepted; they aren't modules, so never offered for a new
# instance. Spout Out and Syphon Out 0.1.0 were Video Out 0.1.0 tied to one platform.
RENAMED = {"spout_out": ("video_out", "0.1.0"), "syphon_out": ("video_out", "0.1.0")}

MODULES_DIR = Path(__file__).resolve().parent / "modules"
SHADERS_DIR = Path(__file__).resolve().parent.parent / "shaders"    # shared with Magic Moire Studio


class ManifestError(ValueError):
    """A manifest, or a patch's reference to a module, that the host can't use."""


def version_key(version):
    return tuple(int(p) for p in version.split("."))


@dataclass(frozen=True)
class Port:
    id: str
    kind: str
    name: str
    pair: object = False        # False, True or (choice parameter id, frozenset of choices)

    def carries_pair(self, params):
        """Whether this output's wire carries a phase pair, for an instance's parameters."""
        if isinstance(self.pair, tuple):
            return params[self.pair[0]] in self.pair[1]
        return self.pair


@dataclass(frozen=True)
class Parameter:
    id: str
    type: str
    default: object
    unit: str = ""
    range: tuple = None
    curve: str = "linear"
    group: str = ""
    choices: tuple = ()
    rate: bool = False
    glide: float = 0.0          # suggested seconds (floats only)
    field: bool = False         # field-driven (floats only)
    follows: str = None         # a host-wide value (FOLLOWS) it takes unless the instance sets it
    quantize: str = None        # triggers: a QUANTIZE mode, or the choice parameter that picks one
    fade: tuple = None          # triggers: (float id, choice id of its length in beats) for an Auto


@dataclass(frozen=True)
class Manifest:
    id: str
    version: str
    name: str
    inputs: tuple
    outputs: tuple
    parameters: tuple
    fragment: str               # the pass's GLSL, includes resolved (no #version: the host adds it)
    services: tuple = ()

    def parameter(self, pid):
        return next((p for p in self.parameters if p.id == pid), None)

    @property
    def triggers(self):
        """The module's Triggers (its "trigger" parameters), in manifest order."""
        return tuple(p for p in self.parameters if p.type == "trigger")


def _ports(raw, where):
    ports = []
    for p in raw:
        if not _ID.match(str(p.get("id", ""))):
            raise ManifestError(f"{where}: bad port id {p.get('id')!r}")
        if p.get("kind") not in KINDS:
            raise ManifestError(f"{where}: port {p['id']} has unknown kind {p.get('kind')!r}")
        pair = p.get("pair", False)
        if isinstance(pair, dict):
            pair = (pair.get("parameter"), frozenset(pair.get("in", ())))
        elif not isinstance(pair, bool):
            raise ManifestError(f"{where}: port {p['id']}'s pair must be true/false or {{parameter, in}}")
        if pair and p["kind"] != "phase":
            raise ManifestError(f"{where}: port {p['id']} carries a pair but isn't a phase")
        ports.append(Port(p["id"], p["kind"], p.get("name", p["id"]), pair))
    return tuple(ports)


def _check_pairs(outputs, params, where):
    for port in outputs:
        if isinstance(port.pair, tuple):
            choice = next((p for p in params if p.id == port.pair[0] and p.type == "choice"), None)
            if choice is None or not port.pair[1] <= set(choice.choices):
                raise ManifestError(f"{where}: port {port.id}'s pair names an unknown choice parameter or choice")


def _parameter(raw, where):
    pid, ptype = raw.get("id", ""), raw.get("type")
    if not _ID.match(str(pid)):
        raise ManifestError(f"{where}: bad parameter id {pid!r}")
    if ptype not in PARAM_TYPES:
        raise ManifestError(f"{where}: parameter {pid} has unknown type {ptype!r}")
    default = raw.get("default")
    glide, field = raw.get("glide", DEFAULT_GLIDE), bool(raw.get("field", False))
    if (field or "glide" in raw) and ptype != "float":
        raise ManifestError(f"{where}: only float parameters glide or are field-driven ({pid} is a {ptype})")
    if not isinstance(glide, (int, float)) or glide < 0:
        raise ManifestError(f"{where}: parameter {pid}'s glide must be seconds, 0 or more")
    follows = raw.get("follows")
    if follows is not None and (follows not in FOLLOWS or ptype != "float"):
        raise ManifestError(f"{where}: parameter {pid} can't follow {follows!r} (floats follow one of {FOLLOWS})")
    rng, curve, choices = raw.get("range"), raw.get("curve", "linear"), tuple(raw.get("choices", ()))
    if ptype == "float":
        if not (isinstance(rng, list) and len(rng) == 2 and rng[0] < rng[1]):
            raise ManifestError(f"{where}: float parameter {pid} needs a range [low, high]")
        if curve not in CURVES:
            raise ManifestError(f"{where}: parameter {pid} has unknown curve {curve!r}")
        if curve == "log" and rng[0] <= 0:
            raise ManifestError(f"{where}: log parameter {pid} needs a range above 0")
        if not isinstance(default, (int, float)) or not rng[0] <= default <= rng[1]:
            raise ManifestError(f"{where}: parameter {pid}'s default {default!r} is outside its range")
        rng, default = (float(rng[0]), float(rng[1])), float(default)
    elif ptype == "choice":
        if not choices or default not in choices:
            raise ManifestError(f"{where}: choice parameter {pid} needs choices including its default")
    elif ptype == "toggle":
        if not isinstance(default, bool):
            raise ManifestError(f"{where}: toggle parameter {pid} needs a true/false default")
    elif ptype == "trigger":
        default = 0
    elif ptype == "text":
        if not isinstance(default, str) or not 0 < len(default.strip()) <= MAX_TEXT:
            raise ManifestError(f"{where}: text parameter {pid} needs a default of 1 .. {MAX_TEXT} characters")
    elif not (isinstance(default, str) and _COLOR.match(default)):
        raise ManifestError(f"{where}: color parameter {pid} needs a '#rrggbb' default")
    quantize = raw.get("quantize")
    if quantize is not None and ptype != "trigger":
        raise ManifestError(f"{where}: only triggers are quantized ({pid} is a {ptype})")
    if ptype == "trigger" and quantize is None:
        quantize = QUANTIZE[0]
    fade = raw.get("fade")
    if fade is not None:
        if ptype != "trigger" or not isinstance(fade, dict):
            raise ManifestError(f"{where}: only a trigger fades, with {{parameter, beats}} ({pid})")
        fade = (fade.get("parameter"), fade.get("beats"))
    return Parameter(pid, ptype, default, raw.get("unit", ""), tuple(rng) if rng else None, curve,
                     raw.get("group", ""), choices, bool(raw.get("rate", False)),
                     float(glide) if ptype == "float" else 0.0, field, follows, quantize, fade)


def _beats(choice):
    """A choice's choices as numbers of beats (all above 0), or None if they aren't."""
    try:
        beats = [float(c) for c in choice.choices]
    except ValueError:
        return None
    return beats if all(b > 0 for b in beats) else None


def _check_fades(params, where):
    """A trigger's fade names a float parameter and a choice of numbers of beats."""
    for p in params:
        if p.fade is None:
            continue
        target = next((c for c in params if c.id == p.fade[0] and c.type == "float"), None)
        length = next((c for c in params if c.id == p.fade[1] and c.type == "choice"), None)
        if target is None or length is None or _beats(length) is None:
            raise ManifestError(f"{where}: trigger {p.id}'s fade needs a float parameter and a choice "
                                f"parameter of numbers of beats, not {p.fade!r}")


def _check_quantize(params, where):
    """A trigger's quantize is a mode, or a choice parameter whose choices are modes."""
    for p in params:
        if p.type != "trigger" or p.quantize in QUANTIZE:
            continue
        choice = next((c for c in params if c.id == p.quantize and c.type == "choice"), None)
        if choice is None or not set(choice.choices) <= set(QUANTIZE):
            raise ManifestError(f"{where}: trigger {p.id}'s quantize must be one of {QUANTIZE} or a choice "
                                f"parameter of them, not {p.quantize!r}")


def _include(name, folder):
    for d in (folder, SHADERS_DIR):
        if (d / name).is_file():
            return (d / name).read_text(encoding="utf-8")
    raise ManifestError(f"{folder.name}: include {name!r} not found")


def load_manifest(folder):
    """The module in `folder` (its manifest.json and GLSL), checked."""
    folder = Path(folder)
    where = str(folder / "manifest.json")
    try:
        raw = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ManifestError(f"{where}: {e}") from e
    if not _ID.match(str(raw.get("id", ""))):
        raise ManifestError(f"{where}: bad module id {raw.get('id')!r}")
    if not _VERSION.match(str(raw.get("version", ""))):
        raise ManifestError(f"{where}: version must be MAJOR.MINOR.PATCH, not {raw.get('version')!r}")
    outputs = _ports(raw.get("outputs", []), where)
    if not outputs:
        raise ManifestError(f"{where}: a module needs at least one output")
    params = tuple(_parameter(p, where) for p in raw.get("parameters", []))
    _check_pairs(outputs, params, where)
    _check_quantize(params, where)
    _check_fades(params, where)
    ids = [p.get("id") for p in raw.get("inputs", []) + raw.get("parameters", [])]
    if len(set(ids)) != len(ids):
        raise ManifestError(f"{where}: input and parameter ids must be unique")
    passes = raw.get("passes", [])
    if len(passes) != 1:
        raise ManifestError(f"{where}: a module has exactly one pass (multi-pass modules aren't supported yet)")
    src = [_include(name, folder) for name in passes[0].get("include", [])]
    try:
        src.append((folder / passes[0]["fragment"]).read_text(encoding="utf-8"))
    except (KeyError, OSError) as e:
        raise ManifestError(f"{where}: pass fragment: {e}") from e
    services = tuple(raw.get("services", []))
    unknown = [s for s in services if s not in SERVICES]
    if unknown:
        raise ManifestError(f"{where}: unknown host service {unknown[0]!r}")
    return Manifest(raw["id"], raw["version"], raw.get("name", raw["id"]), _ports(raw.get("inputs", []), where),
                    outputs, params, "\n".join(src), services)


class Registry:
    """The modules the host can run: every folder with a manifest.json under the given folders
    (the host's own modules by default), by ID and version."""

    def __init__(self, folders=(MODULES_DIR,)):
        self._modules = {}
        for root in folders:
            for path in sorted(Path(root).glob("*/manifest.json")):
                m = load_manifest(path.parent)
                self._modules.setdefault(m.id, {})[m.version] = m

    def get(self, module_id, version=None):
        """The module, at `version` if given (a patch's pin), else the newest. A replaced
        module's id (RENAMED), at any version, gives the module that replaced it."""
        if module_id in RENAMED:
            module_id, version = RENAMED[module_id]
        versions = self._modules.get(module_id)
        if not versions:
            raise ManifestError(f"unknown module {module_id!r}")
        if version is None:
            return versions[max(versions, key=version_key)]
        if version not in versions:
            have = ", ".join(sorted(versions, key=version_key))
            if _VERSION.match(str(version)) and version_key(version) > version_key(max(versions, key=version_key)):
                raise ManifestError(f"this patch needs {module_id} {version}, newer than this MagicLumenSynth's "
                                    f"({have}). Update MagicLumenSynth to open it")
            raise ManifestError(f"module {module_id!r} has no version {version} (this host has {have})")
        return versions[version]
