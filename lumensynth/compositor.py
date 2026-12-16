"""The Compositor (#202): 1 to 16 pictures composited into one, each layer with its own place in
the stack, opacity and blend mode.

A Compositor (lumensynth/modules/compositor) has a growing row of picture inputs, layer1, layer2,
... (manifest "grows", keeping one spare, "most" 16: the samplers every fragment shader is sure
of), and per layer (manifest "per_port") an opacity<n> (0..1) and a mode<n>, the Mixer's blend
modes (Magic Moire Studio's blend.py, through MoireField.glsl's blendLayers(), then LumenSynth's
own mask modes, masks.py, where the layer masks everything beneath it). Those are ordinary
parameters: OSC, MIDI learn, modulators and Presets reach them.

Its z order is the instance's "order" (graph.Instance.extra, kept in the patch): the layer port
ids, bottom first. Ports it doesn't name go on top in number order, so a newly wired layer lands
on top; ids that aren't layers are passed over. It changes in place (edits.py's order edit, or
/lumensynth/<compositor>/order <n> <n> ..., layer numbers bottom first): nothing compiles.

Its pass composites bottom to top in linear, premultiplied light, as wires carry it: each wired
layer's straight colour, at its alpha x its opacity, is blended onto what is beneath it by its own
mode (the bottom one onto transparent black). An unwired layer is passed over. The compositor
service (services.py) binds the wired layers in this order.
"""
SERVICE = "compositor"  # its host service's name, and its LumenSynth module's id
LAYER = "layer"         # its growing input row: layer1, layer2, ...
OPACITY = "opacity"     # per-layer parameters (per_port): opacity<n>, mode<n>
MODE = "mode"
ORDER = "order"         # the patch's field of an instance (graph.Instance.extra): its z order
MOST = 16               # layers (the manifest's "most"; the shader's layer_1 .. layer_16)


def is_compositor(inst):
    """Whether an instance (graph.Instance) is a Compositor."""
    return SERVICE in inst.manifest.services


def layer_port(n):
    """The id of a Compositor's layer n (counting from 1)."""
    return f"{LAYER}{n}"


def layers(manifest):
    """A Compositor's layer port ids (its grown input row), in number order."""
    return [p.id for p in manifest.inputs if p.row == LAYER]


def arrange(ports, raw):
    """The z order, bottom first, of the layer `ports` (in number order) by `raw`, an order as a
    patch keeps it: those it names in its order, then the rest in number order. Anything that
    isn't one of `ports`, or names one again, is passed over."""
    named = []
    for pid in raw if isinstance(raw, (list, tuple)) else ():
        if pid in ports and pid not in named:
            named.append(pid)
    return named + [p for p in ports if p not in named]


def order(inst):
    """A Compositor instance's (graph.Instance) z order: all its layer ports, bottom first."""
    return arrange(layers(inst.manifest), inst.extra.get(ORDER))


def check_order(value):
    """An order edit's order: a list of layer port ids (strings). Raises ValueError."""
    if not (isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value)
            and len(value) <= MOST + 1):
        raise ValueError(f"an order is a list of layer ports, bottom first, not {value!r}")
    return list(value)


def ports_from_numbers(args):
    """/lumensynth/<compositor>/order's arguments (layer numbers, bottom first, or port ids) as
    port ids, or None if one isn't either."""
    out = []
    for a in args:
        if isinstance(a, str) and a.startswith(LAYER):
            out.append(a)
        elif isinstance(a, str) and a.isdigit():
            out.append(layer_port(int(a)))
        elif isinstance(a, (int, float)) and not isinstance(a, bool) and float(a).is_integer() and a >= 1:
            out.append(layer_port(int(a)))
        else:
            return None
    return out


def stack(inst, instances):
    """A Compositor's layers as the Parameters pane lists them, top first: [{"port", "number",
    "wired", "source"}], source the display name of the instance wired in (None: unwired)."""
    out = []
    for pid in reversed(order(inst)):
        source = inst.wires.get(pid)
        name = None
        if source:
            src = instances.get(source[0])
            name = src.name if src is not None else source[0]
        out.append({"port": pid, "number": int(pid[len(LAYER):]), "wired": source is not None, "source": name})
    return out
