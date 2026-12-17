"""Magic Moire Studio, the reference some tests check against, lives in reference/ (folded in from
scoobiekw/MagicMoireStudio, #561): its moire_studio.py, blend.py and app_state.py are imported from
there, after this repo's own modules, so the host's Pattern and Mixer are compared with the app
whose shaders/MoireField.glsl they include. The app itself never imports them."""
import os
import sys

import pytest

# OMT In and OMT Out never download libomt in the tests (lumensynth/omt_runtime.py): they use a
# stand-in, or the copy tools/fetch_omt.py puts in libs/omt
os.environ["LUMENSYNTH_OMT_DOWNLOAD"] = "0"

REFERENCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reference")
sys.path.append(REFERENCE)

from lumensynth import quality  # noqa: E402
from lumensynth import settings  # noqa: E402


@pytest.fixture(autouse=True)
def exact_quality(monkeypatch):
    """A Host with a settings folder draws at High, not the app's own default (quality.py), so the
    tests' pictures are the numbers the modules give; a test of the default itself asks for it
    (settings.DEFAULT_QUALITY)."""
    monkeypatch.setattr(settings, "DEFAULT_QUALITY", {"level": quality.EXACT})
