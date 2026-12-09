"""MagicLumenSynth: the host that runs LumenSynth modules (see GLOSSARY.md).

Nothing here imports Magic Moire Studio's Python; the only file the two share is its neutral
shaders/MoireField.glsl (from the vendor/MagicMoireStudio submodule), which Pattern and Mixer
include unchanged.
"""
from . import settings
from .host import PATCH_FORMAT, Host
from .manifest import ManifestError, Registry
from .rig import STARTER_PATCH

__all__ = ["Host", "ManifestError", "PATCH_FORMAT", "Registry", "STARTER_PATCH", "settings"]
