"""The camera, NDI and PTZ settings kept for the bundled patches in a local build (devices.py)."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumensynth import app  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import devices  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

NAME = "Performance instrument: two sides, a crossfader and mirrors"
REGISTRY = Registry()


def default(module, pid):
    return REGISTRY.get(module).parameter(pid).default


def instance(patch, iid):
    return next(i for i in patch["instances"] if i["id"] == iid)


def played():
    """The instrument as it runs with this computer's devices set, and its look played."""
    patch = bundled.read(NAME)
    instance(patch, "uvc1_cam")["params"].update(device="A camera", size="1080p", fit="fit")
    instance(patch, "ndi_ptz_ndi")["params"].update(source="CAMERA (Cam, 192.0.2.7)", pan=0.4)
    instance(patch, "ndi_ptz_head").update(ptz_profile={"name": "Mine"}, range={"pan": [-0.5, 0.5]})
    instance(patch, "ndi_ptz_head")["params"].update(address="192.0.2.7", profile="Mine", pan=0.3, preset=4)
    instance(patch, "side_a_edges")["params"]["mix"] = 1.0
    return patch


def test_a_bundled_patch_opened_again_has_its_devices_back_and_nothing_else(tmp_path):
    devices.remember(tmp_path, played(), default)
    again, ships = devices.restore(tmp_path, bundled.read(NAME)), bundled.read(NAME)
    assert instance(again, "uvc1_cam")["params"] == {"device": "A camera", "size": "1080p", "fit": "fill"}
    assert instance(again, "ndi_ptz_ndi")["params"] == {"source": "CAMERA (Cam, 192.0.2.7)", "fit": "fill"}
    head = instance(again, "ndi_ptz_head")
    assert head["params"] == {"address": "192.0.2.7", "profile": "Mine"}         # not where it points
    assert head["ptz_profile"] == {"name": "Mine"} and head["range"] == {"pan": [-0.5, 0.5]}
    touched = {"uvc1_cam", "ndi_ptz_ndi", "ndi_ptz_head"}
    assert [i for i in again["instances"] if i["id"] not in touched] \
        == [i for i in ships["instances"] if i["id"] not in touched]
    assert bundled.read(NAME) == ships                                           # the patch itself is as it ships


def test_a_device_put_back_to_the_patchs_own_is_forgotten(tmp_path):
    devices.remember(tmp_path, played(), default)
    devices.remember(tmp_path, bundled.read(NAME), default)
    assert devices.restore(tmp_path, bundled.read(NAME)) == bundled.read(NAME)
    assert json.loads((tmp_path / devices.FILE).read_text(encoding="utf-8")) == {}


def test_no_address_is_not_kept_over_the_patchs_own(tmp_path):
    patch = bundled.read(NAME)
    instance(patch, "ndi_ptz_head")["params"]["address"] = "none"      # as it shipped before "auto"
    devices.remember(tmp_path, patch, default)
    assert devices.restore(tmp_path, bundled.read(NAME)) == bundled.read(NAME)


def test_your_own_patch_keeps_nothing_and_a_damaged_file_stops_nothing(tmp_path):
    devices.remember(tmp_path, {**played(), "name": "My show"}, default)
    assert not (tmp_path / devices.FILE).exists()
    for damaged in ("{", "[]", json.dumps({NAME: {"uvc1_cam": 3}})):
        (tmp_path / devices.FILE).write_text(damaged, encoding="utf-8")
        assert devices.restore(tmp_path, bundled.read(NAME)) == bundled.read(NAME)
    devices.remember(tmp_path, played(), default)
    assert instance(devices.restore(tmp_path, bundled.read(NAME)), "uvc1_cam")["params"]["device"] == "A camera"


@pytest.mark.parametrize("local", [True, False])
def test_the_app_keeps_them_as_another_patch_loads_and_only_in_a_local_build(tmp_path, monkeypatch, local):
    monkeypatch.setattr(devices, "local_build", lambda: local)
    loaded = []
    host = SimpleNamespace(graph=object(), patch=played, registry=REGISTRY, load_patch=loaded.append,
                           check_unlocked=lambda: None)
    a = SimpleNamespace(folder=tmp_path, host=host, frame=1, patch_name=None,
                        on_frame_thread=lambda run: (True, run()))
    a._patch_kept = lambda name, file: None
    a._load = lambda load, name: app.App._load(a, load, name)
    assert app.App.open_patch(a, NAME, from_bundled=True)["ok"]
    assert instance(loaded[0], "uvc1_cam")["params"]["device"] == ("A camera" if local else "any")
    assert (tmp_path / devices.FILE).exists() == local


def test_a_release_is_not_a_local_build(tmp_path, monkeypatch):
    assert devices.local_build()                                        # running from source
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert not devices.local_build()
    (tmp_path / devices.MARKER).write_text("", encoding="utf-8")
    assert devices.local_build()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "build_lumensynth.bat"), encoding="utf-8") as f:
        build = f.read()
    assert devices.MARKER in build and "if not defined LUMENSYNTH_RELEASE" in build
    for releases in ("release.ps1", os.path.join(".github", "workflows", "host-release.yml")):
        with open(os.path.join(root, releases), encoding="utf-8") as f:
            assert "LUMENSYNTH_RELEASE" in f.read(), releases
