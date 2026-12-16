"""tests/gl_context.py: checking for a GL context leaves the one a test already holds usable. Under
pytest-xdist a worker can hold one test module's context while another module's fixture checks for
GL; a check made on the worker's own thread left it no current context, and the held context's next
texture failed with "cannot create texture" (scoobiekw/MagicLumenSynth#587)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import check_context  # noqa: E402
from gl_context import standalone_context  # noqa: E402


def test_a_check_for_gl_leaves_a_context_already_held_working():
    held = standalone_context(330)
    try:
        held.texture((1, 1), 4, dtype="f4").release()
        check_context(330)
        held.texture((1, 1), 4, dtype="f4").release()
    finally:
        held.release()
