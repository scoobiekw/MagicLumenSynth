"""The app picks up where it left off (#10): the state is saved to the settings folder."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reference"))

from app_state import StateFile  # noqa: E402
from app_state import StateStore  # noqa: E402

PATTERNS = {"radial": {"count": 36}, "circles": {}, "spiral": {"count": 2}}


def started(path):
    """A store as the app starts one: the saved state put back, then saved on every change."""
    saved = StateFile(path, delay=0)
    store = StateStore(PATTERNS, on_change=saved.changed)
    saved.restore(store)
    return store, saved


def test_a_changed_look_and_output_come_back_after_a_restart(tmp_path):
    path = tmp_path / "state.json"
    store, saved = started(path)
    store.apply({"mode": "difference", "background": "black", "width": 1920, "height": 1080,
                 "name": "Stage left", "flip": True,
                 "layers": {"0": {"kind": "spiral", "spin": 12, "color": "#ff2200"}}}, "page")
    saved.flush()

    again, _ = started(path)

    st = again.snapshot()["state"]
    assert (st["mode"], st["background"], st["width"], st["height"]) == ("difference", "#000000", 1920, 1080)
    assert (st["name"], st["flip"]) == ("Stage left", True)
    assert {k: st["layers"][0][k] for k in ("kind", "spin", "color")} == \
        {"kind": "spiral", "spin": 12, "color": "#ff2200"}


def test_the_clock_and_the_live_output_switch_start_fresh(tmp_path):
    path = tmp_path / "state.json"
    store, saved = started(path)
    store.apply({"enabled": True, "playing": False, "t": 7.5}, "page")
    saved.flush()

    st = started(path)[0].snapshot()["state"]

    assert (st["enabled"], st["playing"]) == (False, True)
    assert st["t"] < 1.0                                   # running again from the start
    assert "t" not in json.loads(path.read_text())


def test_a_missing_or_broken_file_starts_from_the_defaults(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json")

    st = started(path)[0].snapshot()["state"]

    assert st["mode"] == "alpha" and st["layers"][0]["kind"] == "radial"
