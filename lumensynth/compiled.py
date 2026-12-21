"""Which form the graph walk runs in: compiled with Cython (a release build, tools/compile_graph.py,
scoobiekw/MagicLumenSynth#699) or plain Python (running from source, and a build made without a
C compiler). --self-test reports it in self-test.json as "graph_walk"."""
import importlib
import importlib.machinery

# the modules a release build compiles: tools/compile_graph.py's MODULES (a test keeps them alike)
MODULES = ("graph", "params", "routers", "on_air")


def is_compiled(module):
    """Whether a module was loaded from an extension module (.pyd, .so), not from Python."""
    return isinstance(getattr(module, "__loader__", None), importlib.machinery.ExtensionFileLoader)


def form():
    """"compiled" when every one of MODULES runs compiled, "python" when none does, else
    "mixed: <the compiled ones>" (a build that shouldn't happen)."""
    compiled = [name for name in MODULES if is_compiled(importlib.import_module(f"lumensynth.{name}"))]
    if not compiled:
        return "python"
    return "compiled" if len(compiled) == len(MODULES) else "mixed: " + ", ".join(compiled)
