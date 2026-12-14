"""Declared inputs -> the graph: what a hosted shader or plugin says it takes, as a module's Ports
and Parameters. The ISF loader (shader_sources.py) builds on this, and so can any other host of
outside code (FFGL plugins, scoobiekw/MagicLumenSynth#175), so they map inputs one way.

A DeclaredInput is dialect-neutral: an id (kept as declared: control addresses are matched
ignoring case, Manifest.parameter), a kind, a label and its default, range and choices:
  image             a Picture input port (the first is the module's main input)
  audio, audioFFT   a Picture input port for an Audio In's Wave or Spectrum (scoobiekw/MagicLumenSynth#384);
                    the host reads it in its own layout (shader_host.py)
  float             a float parameter, its range [min, max] (0..1 around the default if absent)
  bool              a toggle
  event             a Trigger: true for the one frame it lands
  long              a choice: values (whole numbers) shown as labels; the shader sees the value
  color             a colour (#rrggbb, sRGB) and <id>.alpha, a 0..1 float: the host's colours
                    carry no alpha, so the alpha has a home of its own
  point2D           two floats, <id>.x and <id>.y (no max: the canvas in px, as ISF hosts give)
  integer           a float of whole numbers over [min, max] (0..1 if absent)
  option            a choice of labels (an FFGL option's element names), each standing for the
                    number at its place in values: the plugin is sent that number
  hsb               a colour as `color`, sent as hue, saturation and brightness (an FFGL plugin's)
  text              a text parameter (default: the text, "" allowed), sent as it is
A colour's alpha (<id>.alpha) is left out when `alpha` is false (an FFGL red, green, blue with
no alpha after them). `group` puts an input in a group of its own (an FFGL 2 parameter group)
instead of the one to_graph is given.
Ids are checked: a GLSL identifier (an ISF NAME is a uniform's name), not a GLSL reserved word,
and unique ignoring case, the derived ones (.x, .y, .alpha) and the host's own (`taken`) included.
"""
import re
from dataclasses import dataclass

from .manifest import DEFAULT_GLIDE
from .manifest import GLSL_RESERVED
from .manifest import MAX_TEXT
from .manifest import ManifestError
from .manifest import Parameter
from .manifest import Port
from .shader_host import Input

KINDS = ("image", "audio", "audioFFT", "float", "bool", "event", "long", "color", "point2D", "integer", "option",
         "hsb", "text")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class DeclaredInput:
    id: str
    kind: str
    label: str = ""
    default: object = None       # float/bool/long: a value; color: [r, g, b, a]; point2D: [x, y]
    min: object = None           # float/long: a number; point2D: [x, y]
    max: object = None
    values: tuple = ()           # long, option
    labels: tuple = ()           # long, option
    tip: str = ""
    group: str = ""              # its own group, else to_graph's
    alpha: bool = True           # color, hsb: with <id>.alpha


def number(v, default):
    """`v` as a float (a list's first number), else `default`."""
    if isinstance(v, (bool, int, float)):
        return float(v)
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (int, float)):
        return float(v[0])
    return float(default)


def _range(lo, hi, default):
    lo = number(lo, min(0.0, default))
    hi = number(hi, max(1.0, default))
    if not lo < hi:
        lo, hi = min(lo, default, 0.0), max(hi, default, lo + 1.0)
    return lo, hi


def _hex(rgba):
    rgb = [min(max(number(c, 0.0), 0.0), 1.0) for c in (list(rgba) + [0, 0, 0])[:3]]
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def _choices(labels, values):
    """A choice's choices: `labels` (else the values), each one unique."""
    labels = list(labels)
    choices = []
    for lab, v in zip(labels + list(values[len(labels):]), values):
        c = str(lab)
        while c in choices:
            c += f" ({v:g})" if isinstance(v, float) else f" ({v})"
        choices.append(c)
    return choices


def _one(d, group):
    """(ports, parameters, Input) for one DeclaredInput."""
    name, kind, label = d.id, d.kind, d.label or d.id
    group = d.group or group
    tip = d.tip or f"input {name}"
    if kind in ("image", "audio", "audioFFT"):
        port_name = label if kind == "image" else f"{label} ({'Spectrum' if kind == 'audioFFT' else 'Wave'})"   # Audio In's
        return [Port(name, "picture", port_name)], [], Input(name, kind)
    if kind == "float":
        dv = number(d.default, 0.0)
        lo, hi = _range(d.min, d.max, dv)
        return [], [Parameter(name, "float", min(max(dv, lo), hi), range=(lo, hi), group=group,
                              glide=DEFAULT_GLIDE, name=label, tip=tip)], Input(name, kind, (name,))
    if kind == "bool":
        return [], [Parameter(name, "toggle", bool(d.default), group=group, name=label, tip=tip)], \
            Input(name, kind, (name,))
    if kind == "event":
        return [], [Parameter(name, "trigger", 0, group=group, quantize="immediate", name=label, tip=tip)], \
            Input(name, kind, (name,))
    if kind == "long":
        values = [int(number(v, 0)) for v in d.values]
        if not values:
            lo, hi = int(number(d.min, 0)), int(number(d.max, 1))
            values = list(range(lo, max(hi, lo) + 1))
        choices = _choices(d.labels, values)
        dv = int(number(d.default, values[0]))
        default = choices[values.index(dv)] if dv in values else choices[0]
        return [], [Parameter(name, "choice", default, group=group, choices=tuple(choices), name=label, tip=tip)], \
            Input(name, kind, (name,), tuple(values))
    if kind == "integer":
        dv = number(d.default, 0.0)
        lo, hi = _range(d.min, d.max, dv)
        lo, hi = float(round(lo)), float(max(round(hi), round(lo) + 1))
        return [], [Parameter(name, "float", float(round(min(max(dv, lo), hi))), range=(lo, hi), group=group,
                              whole=True, name=label, tip=tip)], Input(name, kind, (name,))
    if kind == "option":
        values = tuple(float(number(v, n)) for n, v in enumerate(d.values))
        if not values:
            raise ManifestError(f"input {name} is an option with no choices")
        choices = _choices(d.labels, values)
        dv = number(d.default, values[0])
        at = min(range(len(values)), key=lambda n: abs(values[n] - dv))
        return [], [Parameter(name, "choice", choices[at], group=group, choices=tuple(choices), name=label,
                              tip=tip)], Input(name, kind, (name,), values)
    if kind == "text":
        default = d.default if isinstance(d.default, str) else ""
        return [], [Parameter(name, "text", default[:MAX_TEXT], group=group, name=label, tip=tip)], \
            Input(name, kind, (name,))
    if kind in ("color", "hsb"):
        rgba = list(d.default) if isinstance(d.default, (list, tuple)) else [0, 0, 0, 1]
        params = [Parameter(name, "color", _hex(rgba), group=group, name=label, tip=tip)]
        if d.alpha:
            alpha = min(max(number(rgba[3] if len(rgba) > 3 else 1.0, 1.0), 0.0), 1.0)
            params.append(Parameter(name + ".alpha", "float", alpha, range=(0.0, 1.0), group=group,
                                    glide=DEFAULT_GLIDE, name=label + " alpha", tip=tip + "'s alpha"))
        return [], params, Input(name, kind, tuple(p.id for p in params))
    if kind == "point2D":
        dv = list(d.default) if isinstance(d.default, (list, tuple)) else [0, 0]
        lo = list(d.min) if isinstance(d.min, (list, tuple)) else []
        hi = list(d.max) if isinstance(d.max, (list, tuple)) else []
        params = []
        for i, axis in enumerate("xy"):
            v = number(dv[i] if len(dv) > i else 0.0, 0.0)
            a, b = _range(lo[i] if len(lo) > i else None, hi[i] if len(hi) > i else None, v)
            if len(hi) <= i or hi[i] is None:          # no max: pixels, as ISF hosts give the canvas
                b = max(b, 1920.0 if axis == "x" else 1080.0, v)
            params.append(Parameter(f"{name}.{axis}", "float", min(max(v, a), b), range=(a, b), group=group,
                                    glide=DEFAULT_GLIDE, name=f"{label} {axis}", tip=tip))
        return [], params, Input(name, kind, (name + ".x", name + ".y"))
    raise ManifestError(f"input {name} is of a kind the host doesn't know ({kind!r})")


def to_graph(declared, group="Inputs", taken=()):
    """(ports, parameters, inputs) for the DeclaredInputs `declared`, in their order. `taken`: the
    ids the host gives the module itself (TIME, mix...), which no input may have. Raises
    ManifestError for an id that can't be one (see the module docstring)."""
    ports, params, inputs = [], [], []
    seen = {t.lower(): t for t in taken}
    for n, d in enumerate(declared):
        if not isinstance(d.id, str) or not _IDENTIFIER.match(d.id):
            raise ManifestError(f"input {n + 1} has no usable name ({d.id!r})")
        if d.id in GLSL_RESERVED or d.id.startswith("gl_") or "__" in d.id:
            raise ManifestError(f"input {d.id!r} is a GLSL reserved word")
        p, q, i = _one(d, group)
        for x in [*p, *q]:
            if x.id.lower() in seen:
                raise ManifestError(f"two inputs are called {x.id!r} (ignoring case: {seen[x.id.lower()]!r})")
            seen[x.id.lower()] = x.id
        ports += p
        params += q
        inputs.append(i)
    return ports, params, inputs
