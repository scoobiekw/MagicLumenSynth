"""MilkDrop presets as modules (docs/adr/0006): `.milk` files (MilkDrop 1 and 2, as NestDrop,
Winamp, projectM and BeatDrop play them) and MilkDrop 3's `.milk2` (its first preset), read from
the Shaders folder's MilkDrop (shader_folders.py). milkdrop_host.py draws them.

A preset is `key=value` lines under a `[preset00]` heading:
  base values      fDecay=0.98, zoom=1.01, nWaveMode=6, wave_r=1... (KEYS gives each its variable)
  equations        per_frame_init_<n>, per_frame_<n>, per_pixel_<n> (per-vertex), each line one
                   piece of the code in order (milkdrop_eel.py)
  custom waves     wavecode_<i>_<key> (enabled, samples, sep, bSpectrum, bUseDots, bDrawThick,
                   bAdditive, scaling, smoothing, r, g, b, a) and wave_<i>_init<n>,
                   wave_<i>_per_frame<n>, wave_<i>_per_point<n>, for i 0..3
  custom shapes    shapecode_<i>_<key> (enabled, sides, additive, thickOutline, textured,
                   num_inst, x, y, rad, ang, tex_ang, tex_zoom, r..a, r2..a2, border_r..border_a)
                   and shape_<i>_init<n>, shape_<i>_per_frame<n>
  shaders          warp_<n> and comp_<n>: HLSL, each line starting with a backquote
                   (MilkDrop 2: PSVERSION_WARP and PSVERSION_COMP 2 or more)

A preset's module:
  id         milkdrop_<name> (lowercase, other characters as _)
  version    1.<CONTROLS_VERSION>.<crc32 of its text>: a patch pins and carries the text (embedded /
             from_embedded); a pin to an earlier MINOR of the same text opens at this one (version)
  name       its file name ("Author - Title", as presets are named)
  parameters the base values its per-frame equations start from each frame (PARAMETERS: zoom,
             rot, warp, the centre and translation, stretch, decay, gamma, echo), through
             declared_inputs.py; its time's speed (`speed`, a rate, as ISF's TIME); how strongly
             it answers the audio (`audio`); how strongly the picture wired to its `source`
             input is drawn into its feedback (`source_mix`, as NestDrop's sprites); and NestDrop's
             deck controls (CONTROLS: milkdrop_controls.py): speeds, strobe, band gains, wave mode
             Marked for performance by default (PERFORM, performance_marks.py): Zoom, Rotation,
             Warp, Move x/y, Stretch x/y, Decay, Time speed and Audio response, the base values
             a NestDrop rig plays live.
Code that can't be read is left out (MilkDrop shows an error and runs the rest), and the
module's about says which.
"""
import logging
import os
import re
import sys
import zlib
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
from pathlib import Path

from . import milkdrop_controls as controls
from . import milkdrop_eel
from . import milkdrop_hlsl
from . import shader_folders
from .declared_inputs import DeclaredInput
from .declared_inputs import to_graph
from .manifest import DEFAULT_GLIDE
from .manifest import Manifest
from .manifest import ManifestError
from .manifest import Parameter
from .manifest import Port
from .milkdrop_textures import IMAGE_EXTENSIONS
from .milkdrop_textures import candidates
from .milkdrop_textures import reads
from .shader_host import RESULT

log = logging.getLogger("lumensynth.shaders")

EXTENSIONS = (".milk", ".milk2")
TEXTURES = "textures"              # the folder in Shaders/MilkDrop that File > Add shader keeps images in
OUTPUT = Port("picture", "picture", "Picture")
SOURCE = Port("source", "picture", "Picture in")
WAVES = SHAPES = 4
LARGEST = 1 << 20               # bytes: a preset bigger than this isn't one
CONTROLS_VERSION = 1            # a module's MINOR (version): 0 before NestDrop's controls (#535)

# ini key (lowercase) -> (the per-frame variable it sets, MilkDrop 2's default)
KEYS = {
    "fgammaadj": ("gamma", 2.0), "fdecay": ("decay", 0.98), "fvideoechozoom": ("echo_zoom", 2.0),
    "fvideoechoalpha": ("echo_alpha", 0.0), "nvideoechoorientation": ("echo_orient", 0.0),
    "nwavemode": ("wave_mode", 0.0), "badditivewaves": ("wave_additive", 0.0), "bwavedots": ("wave_usedots", 0.0),
    "bwavethick": ("wave_thick", 0.0), "bmodwavealphabyvolume": ("wave_modbyvolume", 0.0),
    "bmaximizewavecolor": ("wave_brighten", 1.0), "btexwrap": ("wrap", 1.0), "bdarkencenter": ("darken_center", 0.0),
    "bredbluestereo": ("red_blue", 0.0), "bbrighten": ("brighten", 0.0), "bdarken": ("darken", 0.0),
    "bsolarize": ("solarize", 0.0), "binvert": ("invert", 0.0), "fwavealpha": ("wave_a", 0.8),
    "fwavescale": ("wave_scale", 1.0), "fwavesmoothing": ("wave_smoothing", 0.75), "fwaveparam": ("wave_mystery", 0.0),
    "fmodwavealphastart": ("wave_modstart", 0.75), "fmodwavealphaend": ("wave_modend", 0.95),
    "fwarpanimspeed": ("warpanimspeed", 1.0), "fwarpscale": ("warpscale", 1.0), "fzoomexponent": ("zoomexp", 1.0),
    "fshader": ("fshader", 0.0), "zoom": ("zoom", 1.0), "rot": ("rot", 0.0), "cx": ("cx", 0.5), "cy": ("cy", 0.5),
    "dx": ("dx", 0.0), "dy": ("dy", 0.0), "warp": ("warp", 1.0), "sx": ("sx", 1.0), "sy": ("sy", 1.0),
    "wave_r": ("wave_r", 1.0), "wave_g": ("wave_g", 1.0), "wave_b": ("wave_b", 1.0), "wave_x": ("wave_x", 0.5),
    "wave_y": ("wave_y", 0.5), "ob_size": ("ob_size", 0.01), "ob_r": ("ob_r", 0.0), "ob_g": ("ob_g", 0.0),
    "ob_b": ("ob_b", 0.0), "ob_a": ("ob_a", 0.0), "ib_size": ("ib_size", 0.01), "ib_r": ("ib_r", 0.25),
    "ib_g": ("ib_g", 0.25), "ib_b": ("ib_b", 0.25), "ib_a": ("ib_a", 0.0), "nmotionvectorsx": ("mv_x", 12.0),
    "nmotionvectorsy": ("mv_y", 9.0), "mv_dx": ("mv_dx", 0.0), "mv_dy": ("mv_dy", 0.0), "mv_l": ("mv_l", 0.9),
    "mv_r": ("mv_r", 1.0), "mv_g": ("mv_g", 1.0), "mv_b": ("mv_b", 1.0), "mv_a": ("mv_a", 0.0),
    "b1n": ("blur1_min", 0.0), "b2n": ("blur2_min", 0.0), "b3n": ("blur3_min", 0.0), "b1x": ("blur1_max", 1.0),
    "b2x": ("blur2_max", 1.0), "b3x": ("blur3_max", 1.0), "b1ed": ("blur1_edge_darken", 0.25),
}
DEFAULTS = {var: v for var, v in KEYS.values()}
# per-frame variables a preset may also give under their own names (wave_a, echo_zoom...)
BY_NAME = {var: var for var in DEFAULTS}
WAVE_KEYS = {"enabled": 0.0, "samples": 512.0, "sep": 0.0, "bspectrum": 0.0, "busedots": 0.0, "bdrawthick": 0.0,
             "badditive": 0.0, "scaling": 1.0, "smoothing": 0.5, "r": 1.0, "g": 1.0, "b": 1.0, "a": 1.0}
SHAPE_KEYS = {"enabled": 0.0, "sides": 4.0, "additive": 0.0, "thickoutline": 0.0, "textured": 0.0, "num_inst": 1.0,
              "x": 0.5, "y": 0.5, "rad": 0.1, "ang": 0.0, "tex_ang": 0.0, "tex_zoom": 1.0, "r": 1.0, "g": 0.0,
              "b": 0.0, "a": 1.0, "r2": 0.0, "g2": 1.0, "b2": 0.0, "a2": 0.0, "border_r": 1.0, "border_g": 1.0,
              "border_b": 1.0, "border_a": 0.1}
# their names in equations (MilkDrop's): bSpectrum is `spectrum`, thickOutline `thick`...
WAVE_VARS = {"bspectrum": "spectrum", "busedots": "usedots", "bdrawthick": "thick", "badditive": "additive"}
SHAPE_VARS = {"thickoutline": "thick"}

# the base values a module offers as parameters: (variable, label, group, range, tip)
PARAMETERS = (
    ("zoom", "Zoom", "Motion", (0.5, 2.0), "How much the picture zooms in each frame (1: none; above 1 in, below out)"),
    ("rot", "Rotation", "Motion", (-1.0, 1.0), "How far the picture turns each frame, in radians (positive anticlockwise)"),
    ("warp", "Warp", "Motion", (0.0, 5.0), "How strongly the picture wobbles each frame"),
    ("cx", "Centre x", "Motion", (0.0, 1.0), "The centre of zoom and rotation, across (0..1)"),
    ("cy", "Centre y", "Motion", (0.0, 1.0), "The centre of zoom and rotation, down (0..1)"),
    ("dx", "Move x", "Motion", (-0.2, 0.2), "How far the picture moves across each frame"),
    ("dy", "Move y", "Motion", (-0.2, 0.2), "How far the picture moves down each frame"),
    ("sx", "Stretch x", "Motion", (0.5, 2.0), "How much the picture stretches across each frame (1: none)"),
    ("sy", "Stretch y", "Motion", (0.5, 2.0), "How much the picture stretches down each frame (1: none)"),
    ("decay", "Decay", "Feedback", (0.5, 1.0), "How much of the last frame stays each frame (1: all of it)"),
    ("gamma", "Gamma", "Feedback", (0.5, 4.0), "How much the picture is brightened as it is shown"),
    ("echo_alpha", "Echo", "Feedback", (0.0, 1.0), "How strongly a zoomed copy of the picture is shown over it"),
    ("echo_zoom", "Echo zoom", "Feedback", (0.25, 4.0), "How much the echo is zoomed"),
)
# the base values marked for performance by default (Manifest "perform"; the rest stay off)
PERFORM = ("zoom", "rot", "warp", "dx", "dy", "sx", "sy", "decay")
SPEED = Parameter("speed", "float", 1.0, unit="x", range=(-4.0, 4.0), rate=True, group="Time", glide=DEFAULT_GLIDE,
                  name="Time speed", tip=("The preset's time runs at this speed on the master clock: 1 is real "
                                          "time, 0 stops it; set it per beat to keep it in step with the bar"),
                  perform=True)
AUDIO = Parameter("audio", "float", 1.0, range=(0.0, 2.0), group="Audio", glide=DEFAULT_GLIDE, name="Audio response",
                  tip=("How strongly the preset answers the audio it listens to (Audio In): 1 as MilkDrop does, "
                       "0 not at all, as if the music were steady"), perform=True)
AUDIO_IN = Parameter("audio_in", "text", "", group="Audio", name="Audio In",
                     tip=("The Audio In it listens to, by name (scoobiekw/MagicLumenSynth#384). Empty: the patch's "
                          "first Audio In, or the Audio settings' device where there is none"))
SOURCE_MIX = Parameter("source_mix", "float", 0.25, range=(0.0, 1.0), group="Picture in", glide=DEFAULT_GLIDE,
                       name="Picture in", tip=("How strongly the picture wired to Picture in is drawn into the "
                                               "preset's feedback each frame (its shaders read it as sampler_source)"))
# NestDrop's deck controls (milkdrop_controls.py, scoobiekw/MagicLumenSynth#535), whose defaults change nothing
SPEED_PARAMETERS = tuple(
    Parameter(pid, "float", 1.0, unit="x", range=(-2.0, 2.0), group="Speeds", glide=DEFAULT_GLIDE, name=label,
              tip=(f"How fast the preset's own {what} runs, whatever its equations set: 1 as the preset has it, "
                   f"2 twice as fast, 0 stopped, below 0 the other way"))
    for pid, label, _, what in controls.SPEEDS)
STROBE = Parameter(controls.STROBE, "toggle", False, group="Strobe", name="Strobe",
                   tip="Flash the preset on and off in time with the master clock (what it keeps drawing runs on)")
STROBE_BEATS = Parameter(controls.STROBE_BEATS, "float", 1.0, unit="beats", range=(0.125, 8.0), group="Strobe",
                         name="Strobe speed", shown_by=controls.STROBE,
                         tip="How long one flash and the dark after it last, in beats of the master clock")
STROBE_WIDTH = Parameter(controls.STROBE_WIDTH, "float", 0.5, range=(0.0, 1.0), group="Strobe", glide=DEFAULT_GLIDE,
                         name="Pulse width", shown_by=controls.STROBE,
                         tip="How much of each flash's time the preset shows (the rest is black): 1 always, 0 never")
GAIN_PARAMETERS = tuple(
    Parameter(pid, "float", 1.0, unit="x", range=(0.0, 4.0), group="Audio", glide=DEFAULT_GLIDE, name=label,
              tip=f"A gain on the {label.split()[0].lower()} the preset hears ({band} and {band}_att): 1 as it is, "
                  f"2 twice as loud, 0 silent")
    for pid, label, band in controls.GAINS)
WAVE_MODE = Parameter(controls.WAVE_MODE, "choice", controls.WAVE_MODES[0], group="Wave", choices=controls.WAVE_MODES,
                      name="Wave mode",
                      tip="The default wave's shape: the preset's own (what its equations set), or one of MilkDrop's")
CONTROLS = (*SPEED_PARAMETERS, STROBE, STROBE_BEATS, STROBE_WIDTH, *GAIN_PARAMETERS, WAVE_MODE)


@dataclass(frozen=True)
class Wave:
    """A custom wave: its values (WAVE_KEYS, by their names in equations) and its code."""
    index: int
    values: dict
    init: object = None             # milkdrop_eel trees, or None
    per_frame: object = None
    per_point: object = None


@dataclass(frozen=True)
class Shape:
    index: int
    values: dict
    init: object = None
    per_frame: object = None


@dataclass(frozen=True)
class Preset:
    """A preset as read: its base values (per-frame variables), code (milkdrop_eel trees, None
    where there is none) and shaders (HLSL, None where there is none)."""
    values: dict
    init: object = None
    per_frame: object = None
    per_pixel: object = None
    waves: tuple = ()               # the enabled ones
    shapes: tuple = ()
    warp: str = None
    comp: str = None
    left_out: tuple = ()            # what couldn't be read: [(where, why)]


@dataclass(frozen=True)
class MilkShader:
    """Manifest.shader of a MilkDrop module (shader_folders.kind reads its dialect)."""
    preset: Preset
    folder: str = None              # where its file is (images its shaders read are looked for there)
    dirs: tuple = ()                # the MilkDrop folders (and their textures folders)
    dialect: str = "milkdrop"
    source: dict = field(default=None, compare=False)   # what a patch carries (embedded)


# --------------------------------------------------------------------------------- reading
def _number(text, default=0.0):
    try:
        return float(text.strip().split()[0])
    except (ValueError, IndexError):
        return default


def sections(text):
    """The `[presetNN]` sections of a preset's text, in order: [{key (lowercase): value}]; lines
    before any heading (MILKDROP_PRESET_VERSION, PSVERSION...) are a section of their own, first,
    if they hold keys (in MilkDrop 1's files, that is the whole preset)."""
    out, current = [], {}
    for line in text.splitlines():
        line = line.strip("﻿ \t\r")
        if line.startswith("[") and line.endswith("]"):
            if current:
                out.append(current)
            current = {}
            continue
        key, eq, value = line.partition("=")
        if eq and key.strip():
            current.setdefault(key.strip().lower(), value)
    if current:
        out.append(current)
    return out


def _lines(entries, prefix):
    """The code in numbered keys `prefix`1, `prefix`2... (or prefix_1...), in number order, as one text."""
    pattern = re.compile(re.escape(prefix) + r"_?(\d+)$")
    found = sorted((int(m[1]), v) for k, v in entries.items() if (m := pattern.match(k)))
    return "\n".join(v for _, v in found)


def _shader(entries, prefix):
    code = _lines(entries, prefix)
    if not code.strip():
        return None
    return "\n".join(line[1:] if line.startswith("`") else line for line in code.split("\n"))


def _code(entries, prefix, where, left_out):
    text = _lines(entries, prefix)
    if not text.strip():
        return None
    try:
        return milkdrop_eel.parse(text)
    except milkdrop_eel.EelError as e:
        left_out.append((where, str(e)))
        return None


def read(text):
    """The Preset in a preset's text (a .milk2's first). Raises ManifestError for text that
    isn't a preset (no keys MilkDrop reads)."""
    found = sections(text)
    entries = next((s for s in found if any(k in KEYS or k.startswith(("per_frame", "per_pixel", "warp_", "comp_"))
                                            for k in s)), None)
    if entries is None:
        raise ManifestError("not a MilkDrop preset (no preset values or code)")
    if found and entries is not found[0] and not text.lstrip("\ufeff \t\r\n").startswith("["):
        entries = {**found[0], **entries}                       # the lines before the heading (PSVERSION)
    values = dict(DEFAULTS)
    for k, v in entries.items():
        if k in KEYS:
            values[KEYS[k][0]] = _number(v, values[KEYS[k][0]])
        elif k in BY_NAME:
            values[k] = _number(v, values[k])
    left = []
    waves, shapes = [], []
    for i in range(WAVES):
        w = {WAVE_VARS.get(k, k): _number(entries.get(f"wavecode_{i}_{k}", str(d)), d) for k, d in WAVE_KEYS.items()}
        if w["enabled"]:
            waves.append(Wave(i, w, _code(entries, f"wave_{i}_init", f"wave {i} init", left),
                              _code(entries, f"wave_{i}_per_frame", f"wave {i} per-frame", left),
                              _code(entries, f"wave_{i}_per_point", f"wave {i} per-point", left)))
    for i in range(SHAPES):
        s = {SHAPE_VARS.get(k, k): _number(entries.get(f"shapecode_{i}_{k}", str(d)), d) for k, d in SHAPE_KEYS.items()}
        if s["enabled"]:
            shapes.append(Shape(i, s, _code(entries, f"shape_{i}_init", f"shape {i} init", left),
                                _code(entries, f"shape_{i}_per_frame", f"shape {i} per-frame", left)))
    per_pixel = _code(entries, "per_pixel", "per-pixel", left)
    if per_pixel is not None and milkdrop_eel.uses_cpu_only(per_pixel):
        left.append(("per-pixel", "it uses loop, while or megabuf, which run only on the CPU"))
        per_pixel = None
    ps_warp = _number(entries.get("psversion_warp", entries.get("psversion", "0")))
    ps_comp = _number(entries.get("psversion_comp", entries.get("psversion", "0")))
    return Preset(values, _code(entries, "per_frame_init", "per-frame init", left),
                  _code(entries, "per_frame", "per-frame", left), per_pixel, tuple(waves), tuple(shapes),
                  _shader(entries, "warp") if ps_warp >= 2 else None, _shader(entries, "comp") if ps_comp >= 2 else None,
                  tuple(left))


def _slug(name):
    """`name` as an id's part; a name with letters outside ASCII (another script, accents) has a
    hash of it added, so two such names stay apart."""
    s = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    if s and str(name).isascii():
        return s
    return f"{s or 'preset'}_{zlib.crc32(str(name).encode('utf-8')):08x}"


def module_id(name):
    return f"milkdrop_{_slug(name)}"


def version(text):
    """A preset module's version: MINOR is the controls this host gives every preset (1: NestDrop's,
    #535), PATCH the crc32 of its text. A patch pinned to an earlier MINOR of the same text opens
    with this one (Registry.get), its new controls at their defaults, which change nothing."""
    return f"1.{CONTROLS_VERSION}.{zlib.crc32(text.encode('utf-8'))}"


def load(text, name, folder=None, dirs=(), key=None):
    """The module for a preset's text, named `name` (its file name); `folder` is where it was
    found and `dirs` the MilkDrop folders (where the images its shaders read are looked for).
    Its id is made from `key` (find: the name, or with its folder when another preset found
    first has that name), else the name. Raises ManifestError for one the host can't read."""
    try:
        preset = read(text)
    except ManifestError as e:
        raise ManifestError(f"{name}: {e}") from None
    declared = []
    for var, label, group, (lo, hi), tip in PARAMETERS:
        v = preset.values[var]
        declared.append(DeclaredInput(var, "float", label, v, min(lo, v), max(hi, v), tip=tip, group=group))
    _, params, _ = to_graph(declared, taken=(SPEED.id, AUDIO.id, AUDIO_IN.id, SOURCE_MIX.id, SOURCE.id,
                                             *(c.id for c in CONTROLS)))
    params = [replace(p, perform=p.id in PERFORM) for p in params] + [SPEED, AUDIO, AUDIO_IN, SOURCE_MIX, *CONTROLS]
    about = []
    if " - " in name:
        about.append(("credit", name.split(" - ", 1)[0].strip()))
    what = []
    if preset.warp or preset.comp:
        what.append("its " + " and ".join(k for k, v in (("warp", preset.warp), ("composite", preset.comp)) if v)
                    + " shader translated from HLSL (MilkDrop's fixed one where it doesn't compile)")
    if preset.waves:
        what.append(f"{len(preset.waves)} custom wave{'s' if len(preset.waves) > 1 else ''}")
    if preset.shapes:
        what.append(f"{len(preset.shapes)} custom shape{'s' if len(preset.shapes) > 1 else ''}")
    if what:
        about.append(("description", "A MilkDrop preset: " + "; ".join(what)))
    if preset.left_out:
        about.append(("needs", "; ".join(f"{w} code left out ({why})" for w, why in preset.left_out)))
    source = {"dialect": "milkdrop", "name": name, "text": text}
    if key is not None and key != name:
        source["key"] = key
    shader = MilkShader(preset, str(folder) if folder else None, tuple(str(d) for d in dirs), source=source)
    return Manifest(module_id(key or name), version(text), name, (SOURCE,), (OUTPUT,),
                    tuple(params), RESULT, ("milkdrop",), False, shader=shader, about=tuple(about))


def load_file(path, dirs=(), key=None):
    path = Path(path)
    if path.stat().st_size > LARGEST:
        raise ManifestError(f"{path.name}: too big for a preset")
    return load(path.read_text(encoding="utf-8", errors="replace"), path.stem, path.parent, dirs, key)


def find(dirs):
    """Every preset module in the MilkDrop folders `dirs`, each with its submenus under its folder
    (shader_folders.place); a file that isn't one is logged and passed over. Packs often hold
    presets of the same name: one whose name a preset found before it has gets its folder in
    its id too, so both are offered."""
    found, taken = [], set()
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for path in sorted(p for p in d.rglob("*") if p.suffix.lower() in EXTENSIONS and p.is_file()):
            key = path.stem
            if module_id(key) in taken:
                key = " ".join([*path.relative_to(d).parent.parts, path.stem])
            try:
                m = load_file(path, dirs, key)
            except (ManifestError, OSError, ValueError) as e:
                log.info("passed over %s: %s", path, e)
                continue
            taken.add(m.id)
            found.append(replace(m, folder=shader_folders.place(path, d), file=str(path)))
    return found


def _subfolder(parent, *names):
    """parent/names..., each name matched ignoring case (as Windows does, and presets are packed
    on Windows), or None where one is missing."""
    here = Path(parent)
    for name in names:
        try:
            here = next(p for p in here.iterdir() if p.is_dir() and p.name.lower() == name.lower())
        except (OSError, StopIteration):
            return None
    return here


def standard_dirs(home=None, environ=None):
    """The usual places presets are found, those there are: [(name, folder)] for File > Import
    shaders. NestDrop's (Plugins/Milkdrop2/Presets in each NestDrop folder, as its zips unpack, in
    Program Files, the home folder, Documents, Desktop or Downloads), Winamp's MilkDrop 2 presets,
    and projectM's."""
    home = Path(home) if home is not None else Path.home()
    env = os.environ if environ is None else environ
    out = []
    roots = [home, home / "Documents", home / "Desktop", home / "Downloads"]
    programs = [Path(env[k]) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if env.get(k)]
    for parent in [*programs, *roots]:
        try:
            nests = sorted(p for p in Path(parent).iterdir() if p.is_dir() and p.name.lower().startswith("nestdrop"))
        except OSError:
            continue
        for nest in nests:
            presets = _subfolder(nest, "Plugins", "Milkdrop2", "Presets")
            if presets is not None:
                out.append((nest.name if nest.name.lower() != "nestdrop" else "NestDrop", presets))
    for parent in programs:
        winamp = _subfolder(parent, "Winamp", "Plugins", "Milkdrop2", "Presets")
        if winamp is not None:
            out.append(("Winamp", winamp))
    projectm = [home / ".projectM" / "presets", home / ".local" / "share" / "projectM" / "presets"]
    projectm += [p / "projectM" / "presets" for p in programs]
    if sys.platform == "darwin":
        projectm += [Path("/Applications/projectM.app/Contents/Resources/presets"),
                     Path("/opt/homebrew/share/projectM/presets"), Path("/usr/local/share/projectM/presets")]
    elif sys.platform != "win32":
        projectm += [Path("/usr/share/projectM/presets"), Path("/usr/local/share/projectM/presets")]
    for d in projectm:
        if d.is_dir():
            out.append(("projectM", d))
    named, seen = [], {}
    for name, d in out:                                         # two NestDrops: NestDrop, NestDrop 2
        seen[name] = seen.get(name, 0) + 1
        named.append((name if seen[name] == 1 else f"{name} {seen[name]}", d))
    return named


def textures_beside(presets):
    """The textures folder MilkDrop keeps beside its presets folder (Milkdrop2/textures), or None."""
    return _subfolder(Path(presets).parent, "textures")


def images(text):
    """The names of the images a preset's shaders read (sampler_<name>, texsize_<name>): those
    MilkDrop doesn't make itself (main, blur1..3, noise...), in order. [] for one that can't be read."""
    try:
        preset = read(text)
    except ManifestError:
        return []
    out = []
    for code in (preset.warp, preset.comp):
        if code:
            out += [name for name, _, _ in milkdrop_hlsl.samplers(code).values()]
            out += milkdrop_hlsl.texsizes(code)
    return list(dict.fromkeys(n for n in out if n not in milkdrop_hlsl.BUILT_IN))


LOOK_UP = 4                         # folders above a preset that linked looks in for its images


def linked(path):
    """The images a preset file's shaders read, found as MilkDrop finds them: beside it, in the
    folders above it (presets/<pack>/x.milk with Milkdrop2/textures), or in a textures folder of
    one of those: {file name: bytes}. A random one (rand<NN>) is looked for only in those
    textures folders, so a preset in Downloads doesn't bring every image there. Raises OSError
    if the preset can't be read."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    dirs = [path.parent, *list(path.parent.parents)[:LOOK_UP]]
    textures = [t for d in dirs if (t := _subfolder(d, TEXTURES)) is not None]
    files = {}
    for name in images(text):
        found, rand = candidates(name, dirs)
        if rand:
            found, _ = candidates(name, textures)
        for f in found:
            files.setdefault(f.name, f.read_bytes())
    return files


def keep(folder, filename, text, extra=None):
    """File > Add shader for a preset: keep `text` as Shaders/MilkDrop/<name>.milk (or .milk2) in
    the settings folder `folder`, after checking it loads, and the images in `extra` ({file name:
    bytes}) its shaders read in Shaders/MilkDrop/textures, where every preset (and a patch that
    carries one) finds them. An image already kept under that name is left as it is. Returns
    (its module, [names of images it reads that are neither picked nor kept]). Raises
    ManifestError (a different preset is kept under its name, or it isn't one) or OSError."""
    extra = {Path(k).name: v for k, v in (extra or {}).items() if Path(k).suffix.lower() in IMAGE_EXTENSIONS}
    stem, suffix = Path(filename).stem, Path(filename).suffix.lower()
    safe = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" .") or "preset"
    target = shader_folders.folders(folder)["MilkDrop"]
    textures = _subfolder(target, TEXTURES) or target / TEXTURES
    m = load(text, safe, target, (str(target),))
    path = target / (safe + suffix)
    if path.exists() and path.read_text(encoding="utf-8", errors="replace") != text:
        raise ManifestError(f"there is a different preset called {safe} already: give this one another name")
    wanted = images(text)
    keeping = {k: v for k, v in extra.items() if any(reads(n, k) for n in wanted)}
    textures.mkdir(parents=True, exist_ok=True)
    for k, data in keeping.items():
        if not (textures / k).exists():
            (textures / k).write_bytes(data)
    missing = [n for n in wanted if not candidates(n, [str(target)])[0]]
    path.write_text(text, encoding="utf-8")
    return m, missing


def looks_like(data):
    """Whether the bytes `data` (a whole file) are a MilkDrop preset (Scan and Import)."""
    if len(data) > LARGEST:
        return False
    try:
        read(data.decode("utf-8", errors="replace"))
    except ManifestError:
        return False
    return True


def from_embedded(raw, dirs=()):
    """The module a patch carries (embedded: {"dialect": "milkdrop", "name", "text"}); the
    images its shaders read are looked for in the MilkDrop folders `dirs`."""
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        raise ManifestError("a patch's preset needs its text")
    key = raw.get("key")
    return load(raw["text"], str(raw.get("name") or "preset"), None, dirs, str(key) if key else None)
