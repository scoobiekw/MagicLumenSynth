"""Copy to…, Swap values with… and Reset to defaults (MagicLumenSynth#144): one instance's values
carried onto another instance of the same module, swapped with one, or put back to its module's
defaults, each one step of the node graph's Undo (Host.copy_values, swap_values, reset_to_defaults).

What copy and swap carry, an instance's state here, is what a Preset carries (presets.py): every
parameter's value, its field depths, its per-beat rates and its modulators. Never its wires, its name
or short label, its Ranges, Travels or glide times (the patch's narrowing of the controls, not how it looks), a
text parameter (an Output's sender, a name of its own), Bypass (what it does in the patch), Triggers,
or what routes a Matrix (its crosspoints and use_take, which a reset of #652 leaves too).

    {"params": {parameter id: value in real units, or FOLLOWS (None) following a host-wide value},
     "depth": {parameter id: depth}, "per_beat": [rate ids], "mods": {parameter id: settings},
     "ranges"?: {float id: [min, max]}, "travel"?: {float id: [from, to]}, "glide"?: {float id: seconds}}

Reset to defaults puts the instance back as a new one of its module starts (default below): its state
with "ranges", "travel" and "glide" empty too, so the patch's Ranges, Travels and glide times go with it. It is not
/lumensynth/<instance>/reset (Host.reset, #652), which puts it back to the patch as saved.

Copy settings and Paste settings (#866; Host.copy_settings, paste_settings) carry the same state onto
every selected box of the module at once: the Host keeps the state as it was copied, across patches.
For one parameter (Host.copy_parameter, paste_parameter) it is the state's part of that parameter,
"only": its id, with its Range (Min/Max) and Travel too, and pastes onto any parameter of its type:

    {"only": id, "params": {id: value}, "mods": {id: settings} or {}, "ranges": {id: [min, max]} or {},
     "travel": {id: [from, to]} or {}}
"""
from .manifest import BYPASS

COPY_TO = "copy_to"             # /lumensynth/<instance>/copy_to <other instance>
SWAP_WITH = "swap_with"         # /lumensynth/<instance>/swap_with <other instance>
DEFAULTS = "defaults"           # /lumensynth/<instance>/defaults
ACTIONS = (COPY_TO, SWAP_WITH, DEFAULTS)


def carried(manifest, routes=lambda p: False):
    """The parameters of `manifest` a state carries, in the order to set them: a rate before the
    parameter that absorbs it (presets.apply's order). routes(p): whether p routes a Matrix."""
    ps = [p for p in manifest.parameters
          if p.type not in ("trigger", "text") and p is not BYPASS and not routes(p)]
    return sorted(ps, key=lambda p: bool(p.absorbs))


def check_parameter(inst, p, pid, carried):
    """Raises ValueError unless p, inst's parameter called `pid`, is one of those `carried`."""
    if p is None:
        raise ValueError(f"{inst.name} has no parameter {pid!r}")
    if p not in carried:
        raise ValueError(f"{inst.name}'s {p.name or p.id} has no settings to copy or paste")


def default(manifest, routes=lambda p: False):
    """The state a new instance of `manifest`'s module starts with: every parameter its default
    (one that follows a host-wide value, following it), no depths, per-beat rates or modulators,
    and its module's whole range and glide times (no Ranges, Travels or glides of the patch's)."""
    return {"params": {p.id: None if p.follows else p.default for p in carried(manifest, routes)},
            "depth": {p.id: 0.0 for p in manifest.parameters if p.field}, "per_beat": [], "mods": {},
            "ranges": {}, "travel": {}, "glide": {}}


def check(a, b):
    """Raises ValueError unless instances a and b (graph.Instance) can copy or swap: two of them,
    of the same module."""
    if a is b:
        raise ValueError(f"{a.name} is the same instance")
    if a.manifest.id != b.manifest.id:
        raise ValueError(f"{a.name} is a {a.manifest.name} and {b.name} a {b.manifest.name}: "
                         "values go only between instances of the same module")


def menu_label(action, name, other=None):
    """The step's name in Edit > Undo: "Copy Pattern A to Pattern B", "Swap Pattern A with
    Pattern B", "Reset Pattern A to defaults"."""
    if action == COPY_TO:
        return f"Copy {name} to {other}"
    if action == SWAP_WITH:
        return f"Swap {name} with {other}"
    return f"Reset {name} to defaults"


def paste_label(source, names):
    """A paste's name in Edit > Undo: "Paste Deck A's settings onto Deck B", "... onto 3 boxes"."""
    return f"Paste {source}'s settings onto {names[0] if len(names) == 1 else f'{len(names)} boxes'}"


def parameter_label(source, target):
    """A parameter's paste in Edit > Undo: "Paste Deck A Zoom onto Deck B Zoom"."""
    return f"Paste {source} onto {target}"
