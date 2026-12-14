"""MagicLumenSynth: the host that runs LumenSynth modules (see GLOSSARY.md).

Nothing here imports Magic Moire Studio's Python; the only file the two share is its neutral
shaders/MoireField.glsl (from the vendor/MagicMoireStudio submodule), which Pattern and Mixer
include unchanged.
"""
import os

# One BLAS thread, set before anything imports numpy (this package runs first, also in the built
# exe: lumensynth_app.py imports lumensynth.__main__). The frame thread's matrix products are tiny
# (4x4, 3x3, a few hundred points), and OpenBLAS's worker threads make them 20-200x slower when the
# computer is busy, which costs frames (scoobiekw/MagicLumenSynth#373). A user's own value still
# wins; an empty one doesn't, since OpenBLAS reads it as every core.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    if not os.environ.get(_name):
        os.environ[_name] = "1"
del _name

from . import settings
from .host import PATCH_FORMAT
from .host import Host
from .manifest import ManifestError
from .manifest import Registry
from .rig import STARTER_PATCH

__all__ = ["Host", "ManifestError", "PATCH_FORMAT", "Registry", "STARTER_PATCH", "settings"]
