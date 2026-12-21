"""Running the tests against a compiled graph walk (conftest.py, LUMENSYNTH_COMPILED;
scoobiekw/MagicLumenSynth#699)."""
import glob
import importlib.machinery
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _modules():
    """tools/compile_graph.py's MODULES, read without importing lumensynth (that would import the
    plain modules before the compiled ones could take their place)."""
    spec = importlib.util.spec_from_file_location("compile_graph", os.path.join(ROOT, "tools", "compile_graph.py"))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool.MODULES


MODULES = _modules()


class CompiledFinder:
    """Finds lumensynth's compiled modules in a staging folder, ahead of the .py files in the tree."""

    def __init__(self, paths):
        self.paths = paths                       # "lumensynth.graph" -> its .pyd or .so

    def find_spec(self, fullname, path=None, target=None):
        if fullname not in self.paths:
            return None
        loader = importlib.machinery.ExtensionFileLoader(fullname, self.paths[fullname])
        return importlib.util.spec_from_file_location(fullname, self.paths[fullname], loader=loader)


def use_compiled(staging):
    """Imports lumensynth's MODULES from staging/lumensynth from now on. Fails if staging doesn't
    hold every one of them compiled for this Python, so a broken build can't pass as plain Python."""
    package = os.path.join(os.path.abspath(staging), "lumensynth")
    paths = {}
    for name in MODULES:
        found = [f for suffix in importlib.machinery.EXTENSION_SUFFIXES
                 for f in glob.glob(os.path.join(package, name + suffix))]
        if not found:
            raise RuntimeError(f"LUMENSYNTH_COMPILED: no compiled {name} for this Python in {package}")
        paths[f"lumensynth.{name}"] = found[0]
    sys.meta_path.insert(0, CompiledFinder(paths))
