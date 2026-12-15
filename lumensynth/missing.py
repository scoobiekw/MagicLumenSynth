"""A stand-in for a patch instance whose module the host can't supply (scoobiekw/MagicLumenSynth#430):
a shader module whose file isn't in the Shaders folder and whose text the patch doesn't carry
(or carries, but it can't be read), a shader at a version the patch didn't carry, a module this
MagicLumenSynth doesn't have (not a newer version of one it has: that patch needs this
MagicLumenSynth updated to open, manifest.NewerModule). Rather than stop the patch from opening,
the instance loads as a placeholder: bypassed (graph.Graph.bypassed: its main input goes on to its main output, a source
gives nothing), its error (Manifest.missing) in the host's errors, the rest of the patch running.

It has the ports the patch's wires use (its main input and output the first of each, in the
patch's order; an output called picture if nothing is wired from it) and no parameters of its own:
the instance's saved values are kept as they are (host._kept), so saving the patch keeps it. Once
the module turns up (a shader added, imported or rescanned), the patch is rebuilt and the instance
becomes it (Host.rescan_plugins).

A missing FFGL plugin has its own placeholder (ffgl_sources.placeholder), which says how to find it.
"""
from .manifest import Manifest
from .manifest import Port

# a shader module's id prefix -> (its kind, as the Shaders folder names it, and its file's extension)
SHADERS = {"isf_": ("ISF", ".fs"), "shadertoy_": ("Shadertoy", ".json"), "milkdrop_": ("MilkDrop", ".milk")}


def why(mid, version, error, unreadable=None):
    """What a placeholder says is missing: the shader file it would be (by its id), or the module;
    `error` the registry's ManifestError, `unreadable` why the shader the patch carries couldn't be
    read (Host.add_shaders), if it carried one."""
    at = f" {version}" if isinstance(version, str) else ""
    for prefix, (kind, ext) in SHADERS.items():
        if isinstance(mid, str) and mid.startswith(prefix):
            name = mid[len(prefix):]
            if unreadable:
                return f"{mid}{at} is missing: the {kind} shader the patch carries can't be read ({unreadable})"
            return (f"{mid}{at} is missing: the {kind} shader {name}{ext} isn't in Shaders/{kind}, and the patch "
                    f"doesn't carry its text ({error})")
    return f"{mid}{at} is missing: {error}"


def placeholder(mid, version, reason, inputs=(), outputs=()):
    """The stand-in Manifest for an instance of module `mid` at `version` that the host can't
    supply, `reason` its error (why()); `inputs`, `outputs`: the port ids the patch wires to and
    from it, in the patch's order."""
    ins = tuple(Port(p, "picture", p) for p in dict.fromkeys(inputs))
    outs = tuple(Port(p, "picture", p) for p in dict.fromkeys(outputs)) or (Port("picture", "picture", "Picture"),)
    return Manifest(str(mid), version if isinstance(version, str) else "0.0.0", f"{mid} (missing)", ins, outs, (),
                    "", about=(("missing", reason),), missing=reason)
