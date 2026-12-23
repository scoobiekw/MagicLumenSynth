"""File > Settings > TouchOSC: the exported layout's colours (#568, touchosc_palette.py), kept in
the settings folder (touchosc.json, only those not the rig's) and used by the next export."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import settings  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_palette  # noqa: E402
from lumensynth.app import App as InProcess  # noqa: E402


def test_the_rigs_palette_round_trips_through_hex():
    rig = touchosc_palette.rig()
    assert rig["layers"][0] == "#ff0000" and len(rig["layers"]) == len(touchosc_palette.LAYER_COLOURS)
    assert len(rig["slots"]) == len(touchosc_palette.SLOT_COLOURS) and rig["perform"] == "#00a8ad"
    assert all(touchosc_palette.to_hex(touchosc_palette.from_hex(c)) == c for c in rig["layers"] + rig["slots"])


def test_a_palette_keeps_only_what_differs_from_the_rigs():
    """A list's colours left the rig's are kept as null, so a later rig colour still comes through."""
    rig = touchosc_palette.rig()
    assert touchosc_palette.check(rig) == {}
    got = touchosc_palette.check({**rig, "setup": "#ABCDEF", "layers": rig["layers"][:1] + ["123456"] + rig["layers"][2:]})
    assert got == {"setup": "#abcdef", "layers": [None, "#123456"] + [None] * 11}
    played = touchosc_palette.colours(got)
    assert played["setup"] == touchosc_palette.from_hex("#abcdef")
    assert played["layers"][:3] == [touchosc_palette.LAYER_COLOURS[0], touchosc_palette.from_hex("#123456"),
                                    touchosc_palette.LAYER_COLOURS[2]]          # the rig's own, not rounded through hex
    assert touchosc_palette.check({"slots": [None] * 10}) == {}


@pytest.mark.parametrize("doc, says", [
    ({"tabs": "#000000"}, "may have"),
    ({"setup": "red"}, "setup must be a colour"),
    ({"setup": 7}, "setup must be a colour"),
    ({"layers": []}, "list of 13 colours"),
    ({"layers": ["#000000"]}, "list of 13 colours"),
    ({"layers": "#000000"}, "list of 13 colours"),
    ({"slots": ["#000000", "#00000"] + [None] * 8}, "slots 2 must be a colour"),
    ([], "may have"),
])
def test_a_palette_that_wont_do_is_refused_saying_why(doc, says):
    with pytest.raises(ValueError, match=says):
        touchosc_palette.check(doc)


def test_the_setting_is_kept_and_a_damaged_file_reads_as_the_rigs(tmp_path):
    folder = str(tmp_path)
    assert settings.read_touchosc(folder) == {"palette": {}, "serve": {"on": False, "port": 6667}}
    kept = settings.write_touchosc(folder, {"palette": {"master": "#010203", "perform": touchosc_palette.rig()["perform"]}})
    assert kept == {"palette": {"master": "#010203"}, "serve": {"on": False, "port": 6667}} == settings.read_touchosc(folder)
    with open(os.path.join(folder, settings.TOUCHOSC), "w") as f:
        json.dump({"palette": {"master": "magenta"}}, f)
    assert settings.read_touchosc(folder) == {"palette": {}, "serve": {"on": False, "port": 6667}}
    with pytest.raises(ValueError):
        settings.check_touchosc({"colours": {}})


def test_file_settings_keeps_the_palette_and_the_export_takes_it(tmp_path, monkeypatch):
    app = InProcess(str(tmp_path), None, draw=False, advertise=False)
    st = app.settings_state()
    assert st["touchosc"] == {"palette": {}, "serve": {"on": False, "port": 6667}} and st["touchosc_rig"] == touchosc_palette.rig()
    assert app.save_settings({"touchosc": {"palette": {"setup": "#ff00ff"}}}) == {
        "ok": True, "touchosc": {"palette": {"setup": "#ff00ff"}, "serve": {"on": False, "port": 6667}},
        "touchosc_serving": None}                   # no frames running: no server
    refused = app.save_settings({"touchosc": {"palette": {"setup": "pink"}}})
    assert refused["ok"] is False and refused["field"] == "touchosc"
    assert app.settings_state()["touchosc"]["palette"] == {"setup": "#ff00ff"}     # kept as it was
    got = {}

    def xml_for_patch(patch, instances, title, palette=None, saved=None):
        got["palette"], got["saved"] = palette, saved
        return "layout", {}
    monkeypatch.setattr(touchosc_export, "xml_for_patch", xml_for_patch)
    app.host = SimpleNamespace(read=lambda fn: fn(), patch=lambda: {"instances": []},
                               saved_patch=lambda: {"instances": [], "saved": True},
                               graph=SimpleNamespace(instances={}))
    assert app.touchosc_layout()[0] == touchosc_export.packed("layout")    # no Layout document: the generator's, as it is
    assert got["palette"] == {"setup": (1.0, 0.0, 1.0)}
    assert got["saved"] == {"instances": [], "saved": True}        # its defaults: the patch as saved (#652)
