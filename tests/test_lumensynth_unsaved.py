"""Unsaved changes (scoobiekw/MagicLumenSynth#400), headless through the Host: Host.unsaved is true
while the running patch differs from what was last opened or saved. Opening, a new patch, saving
to a file and Host.saved (the Patches library's Save) clear it; any edit sets it, and undoing back
to what was saved clears it again. The App's state and File menu use it (test_lumensynth_app.py)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402

PATCH = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}}], "wires": []}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def test_an_opened_patch_has_nothing_unsaved_until_it_is_edited_and_undoing_the_edit_clears_it(ctx):
    with Host((32, 24), ctx=ctx) as host:
        host.load_patch(PATCH)
        for _ in range(3):                              # running it changes nothing kept
            host.run_frame()
        assert host.unsaved() is False
        assert host.apply_control_message("/lumensynth/pattern1/spacing", [0.3])
        assert host.unsaved() is True
        assert host.apply_control_message("/lumensynth/pattern1/spacing", [0.1])
        assert host.unsaved() is False                  # back as it was opened
        host.apply_edits([{"op": "add_instance", "instance": {"module": "pattern", "id": "pattern2"}}])
        assert host.unsaved() is True
        host.undo()
        assert host.unsaved() is False


def test_saving_opening_and_a_new_patch_clear_it(ctx, tmp_path):
    with Host((32, 24), ctx=ctx) as host:
        host.load_patch(PATCH)
        host.apply_edits([{"op": "add_instance", "instance": {"module": "pattern", "id": "pattern2"}}])
        path = str(tmp_path / "mine.json")
        host.save_patch(path)                           # File > Save as file
        assert host.unsaved() is False
        host.apply_edits([{"op": "remove_instance", "id": "pattern2"}])
        assert host.unsaved() is True
        host.saved(host.patch())                        # the Patches library's Save (App.save_patch)
        assert host.unsaved() is False
        host.apply_edits([{"op": "add_instance", "instance": {"module": "pattern", "id": "pattern3"}}])
        host.new_patch()
        assert host.unsaved() is False                  # a fresh, untouched patch
        host.apply_edits([{"op": "add_instance", "instance": {"module": "pattern", "id": "pattern4"}}])
        host.open_patch(path)
        assert host.unsaved() is False
        assert host.unsaved(host.patch()) is False      # given a patch() just taken
