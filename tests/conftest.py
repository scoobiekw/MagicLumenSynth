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

# CI's compiled run (scoobiekw/MagicLumenSynth#699): LUMENSYNTH_COMPILED names a staging folder
# tools/compile_graph.py built, and the graph walk's modules come from it, the rest of lumensynth
# from the tree as always. Set before anything imports lumensynth. Copies of the app a test starts
# in a process of its own run plain Python.
if os.environ.get("LUMENSYNTH_COMPILED"):
    from compiled_build import use_compiled  # noqa: E402
    use_compiled(os.environ["LUMENSYNTH_COMPILED"])

from lumensynth import quality  # noqa: E402
from lumensynth import receives  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from parts import in_part  # noqa: E402

LATE = bool(os.environ.get("LUMENSYNTH_LATE"))      # the page's tests, as on a busy computer
if LATE:
    from late import is_page_test  # noqa: E402
    from late import late  # noqa: E402, F401

@pytest.fixture(autouse=True)
def exact_quality(monkeypatch):
    """A Host with a settings folder draws at High, not the app's own default (quality.py), so the
    tests' pictures are the numbers the modules give; a test of the default itself asks for it
    (settings.DEFAULT_QUALITY)."""
    monkeypatch.setattr(settings, "DEFAULT_QUALITY", {"level": quality.EXACT})


@pytest.fixture(autouse=True)
def sources_open_on_the_frame_that_asks(monkeypatch):
    """A test steps frames by hand, as --out does, so its stand-in sources, which open at once, are
    there on the frame that first asks (Receives.grace). In a show no frame waits: a test of that
    sets grace back to 0."""
    monkeypatch.setattr(receives.Receives, "grace", receives.OPEN_GRACE)


@pytest.fixture
def as_buttons(monkeypatch):
    """Layouts generated with every choice as buttons: what a page has where a choice can't be a
    dropdown (docs/touchosc-style.md rule 9), its grids and its rows, which these tests are of."""
    monkeypatch.setattr(touchosc_export, "BUTTONS_MOST", 99)


def pytest_collection_modifyitems(config, items):
    """CI's Linux jobs each run a part of the suite, TESTS_PART="2/3" (parts.py), and its late run the page's tests."""
    if LATE:
        config.hook.pytest_deselected(items=[item for item in items if not is_page_test(item.path)])
        items[:] = [item for item in items if is_page_test(item.path)]
    part = os.environ.get("TESTS_PART")
    if part:
        mine = in_part({item.path.name for item in items}, part)
        config.hook.pytest_deselected(items=[item for item in items if item.path.name not in mine])
        items[:] = [item for item in items if item.path.name in mine]
