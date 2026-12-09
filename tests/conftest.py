"""Magic Moire Studio, the reference some tests check against, comes from the vendor/MagicMoireStudio
submodule (clone with --recurse-submodules): its moire_studio.py, blend.py and app_state.py are imported
from there, after this repo's own modules, so the host's Pattern and Mixer are compared with the app
whose shaders/MoireField.glsl they include."""
import os
import sys

MMS_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vendor", "MagicMoireStudio")
if not os.path.isfile(os.path.join(MMS_ROOT, "moire_studio.py")):
    raise RuntimeError("vendor/MagicMoireStudio is empty: run `git submodule update --init`")
sys.path.append(MMS_ROOT)
