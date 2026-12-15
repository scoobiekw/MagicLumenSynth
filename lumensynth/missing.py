"""A stand-in for a patch instance whose module the host can't supply (scoobiekw/MagicLumenSynth#430):
a shader module whose file isn't in the Shaders folder and whose text the patch doesn't carry
(or carries, but it can't be read), a shader whose file has changed since the patch was made and
whose text as it was the patch doesn't carry, a module this MagicLumenSynth doesn't have (not a
newer version of one it has: that patch needs MagicLumenSynth updated to open, manifest.NewerModule).
Rather than stop the patch from opening, the instance loads as a stand-in: bypassed
(graph.Graph.bypassed: its main input goes on to its main output, a source gives nothing), its
error (Manifest.missing) in the host's errors, the rest of the patch running.

It has the ports the patch's wires use: inputs in the patch's order, a picture input by a usual
name (MAIN_INPUTS) first, so that is the one it passes on; outputs in the patch's order, or one
called picture if nothing is wired from it. It has no parameters, not even the host's Bypass, as it
is always bypassed: the instance's saved values are kept as they are (host._kept), so saving the
patch keeps it. Once the module turns up (a shader added, imported or rescanned), the patch is
rebuilt and the instance becomes it (Host.rescan_plugins).

A missing FFGL plugin has its own placeholder (ffgl_sources.placeholder), which says how to find it.
"""
from .manifest import Manifest
from .manifest import Port

# a shader module's id prefix -> (its kind, as the Shaders folder names it, and its file's extension)
SHADERS = {"isf_": ("ISF", ".fs"), "shadertoy_": ("Shadertoy", ".json"), "milkdrop_": ("MilkDrop", ".milk")}
# the names a module's main picture input has (ISF's, Shadertoy's, the host's modules'): a stand-in
# passes on the first of these wired, ahead of a field's or a mask's wire listed before it
MAIN_INPUTS = ("inputImage", "iChannel0", "picture", "input", "in", "source")


def why(mid, version, error, unreadable=None, other_version=False):
    """What a stand-in says is missing: the shader file it would be (by its id), or the module;
    `error` the registry's ManifestError, `unreadable` why the shader the patch carries couldn't be
    read (Host.add_shaders), if it carried one; `other_version`: the host has the module, at
    another version (a shader's file changed since the patch was made)."""
    at = f" {version}" if isinstance(version, str) else ""
    for prefix, (kind, ext) in SHADERS.items():
        if isinstance(mid, str) and mid.startswith(prefix):
            name = mid[len(prefix):]
            if unreadable:
                return f"{mid}{at} is missing: the {kind} shader the patch carries can't be read ({unreadable})"
            if other_version:
                return (f"{mid}{at} is missing: the {kind} shader {name}{ext} has changed since the patch was made, "
                        f"and the patch doesn't carry its text as it was")
            return (f"{mid}{at} is missing: the {kind} shader {name}{ext} isn't in Shaders/{kind}, and the patch "
                    f"doesn't carry its text ({error})")
    return f"{mid}{at} is missing: {error}"


def placeholder(mid, version, reason, inputs=(), outputs=()):
    """The stand-in Manifest for an instance of module `mid` at `version` (None: the patch named
    none, and saving names none) that the host can't supply, `reason` its error (why());
    `inputs`, `outputs`: the port ids the patch wires to and from it, in the patch's order."""
    ins = sorted(dict.fromkeys(inputs), key=lambda p: p not in MAIN_INPUTS)    # stable: the patch's order
    ins = tuple(Port(p, "picture", p) for p in ins)
    outs = tuple(Port(p, "picture", p) for p in dict.fromkeys(outputs)) or (Port("picture", "picture", "Picture"),)
    return Manifest(str(mid), version if isinstance(version, str) else "", f"{mid} (missing)", ins, outs, (),
                    "", about=(("missing", reason),), missing=reason)
