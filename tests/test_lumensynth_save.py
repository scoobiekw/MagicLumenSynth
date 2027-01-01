"""File > Save writes the running patch where it was opened from or last saved to, after a restart
too, and never over another patch; File > Save as asks in the system's own dialog.

The GL tests skip without an OpenGL 3.3 context."""
import contextlib
import json
import os
import time

import pytest

pytest.importorskip("moderngl")
from gl_context import check_context  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.window import WindowApi  # noqa: E402
from test_lumensynth_app import free_tcp_port  # noqa: E402
from test_lumensynth_app import free_udp_port  # noqa: E402
from test_lumensynth_touchosc import FileDialogWindow  # noqa: E402

UNNAMED = {"ok": False, "unnamed": True, "error": "this patch hasn't been saved yet"}


def patch(spacing=0.05):
    return {"format": 3, "canvas": [64, 48], "instances": [
        {"id": "pattern1", "module": "pattern", "params": {"spacing": spacing}}, {"id": "output1", "module": "video_out"}],
        "wires": [{"from": ["pattern1", "picture"], "to": ["output1", "picture"]}]}


@contextlib.contextmanager
def running(folder, **options):
    check_context(330)
    app = App(str(folder), (64, 48), port=free_tcp_port(), osc_port=free_udp_port(), feedback_port=free_udp_port(),
              rtpmidi_port=free_udp_port(2), oscquery_port=free_tcp_port(), controller_port=free_tcp_port(),
              dmx_ports={"artnet": 0, "sacn": 0}, fps=20, advertise=False, **options)
    app.start()
    try:
        yield app
    finally:
        app.stop()
        app.join()                                                  # the session is written as it closes


def sends_through(app, senders):
    """From now on the app's Outputs send through `senders`, a stand-in that opens on any platform. Swapped
    between frames: a real Spout still opening could fail after the swap (CI has none), and no Output would
    send again, as a system that won't open is asked only once."""
    def swap():
        app.host.sends.open_sender, app.host.sends.unavailable = senders, {}
    ok, why = app.on_frame_thread(swap)
    assert ok, why


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    (tmp_path / "settings" / "patches").mkdir(parents=True)
    return tmp_path / "settings"


def spacing(path):
    return next(i for i in json.loads(path.read_text(encoding="utf-8"))["instances"] if i["id"] == "pattern1")["params"]["spacing"]


def turn(app, value):
    app.host.apply_control_message("/lumensynth/pattern1/spacing", [value])


def test_save_knows_its_patch_after_a_restart_and_what_changed_since_it_was_saved(folder):
    gig = folder / "patches" / "Gig.json"
    with running(folder) as app:
        assert app.save_again() == UNNAMED                          # the starter rig, not saved yet
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        assert app.save_patch("Gig")["ok"]
        turn(app, 0.07)
    assert spacing(gig) == pytest.approx(0.05)
    with running(folder) as app:
        assert app.patch_name == "Gig" and app.host.unsaved()       # 0.07 was kept, but not in Gig
        assert app.save_again() == {"ok": True, "name": "Gig"} and not app.host.unsaved()
    assert spacing(gig) == pytest.approx(0.07)
    assert "kept_as" not in gig.read_text(encoding="utf-8")         # the session's own note stays out of it
    with running(folder) as app:
        assert app.patch_name == "Gig" and not app.host.unsaved()


def test_a_session_an_older_version_wrote_since_isnt_taken_for_the_patch_it_names(folder):
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        assert app.save_patch("Gig")["ok"]
    session = folder / "last_patch.json"
    assert json.loads(session.read_text(encoding="utf-8"))["kept_as"]["name"] == "Gig"
    later = time.time() + 60                                        # it kept the entry with another patch
    os.utime(session, (later, later))
    with running(folder) as app:
        assert app.patch_name is None and app.save_again() == UNNAMED


def test_a_patch_loaded_some_other_way_isnt_saved_over_the_one_open_before(folder, tmp_path):
    other = tmp_path / "other.json"
    other.write_text(json.dumps(patch(0.2)), encoding="utf-8")
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        assert app.save_patch("Gig")["ok"]
        app.host.apply_control_message("/lumensynth/patch/load", [str(other)])       # as OSC's
        app.on_frame_thread(lambda: None)
        until = time.monotonic() + 10
        while app.patch_name is not None and time.monotonic() < until:
            time.sleep(0.05)
        assert app.patch_name is None and app.save_again() == UNNAMED
    assert spacing(folder / "patches" / "Gig.json") == pytest.approx(0.05)
    with running(folder, patch=str(other)) as app:                  # nor is one named as the app starts
        assert app.patch_name is None and app.patch_file == str(other)


def test_a_patch_kept_elsewhere_is_saved_there_again(folder, tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        assert app.save_patch_file(str(usb / "Tour"))["ok"]         # the dialog can leave .json off
        assert app.patch_name is None and app.save_where() == (str(usb), "Tour.json")
        assert app.state()["patch_file"] == "Tour.json"             # the header names it
    with running(folder) as app:
        turn(app, 0.09)
        assert app.save_again()["ok"]
        assert spacing(usb / "Tour.json") == pytest.approx(0.09) and not (folder / "patches" / "Tour.json").exists()
        assert app.open_patch_file(str(folder / "last_patch.json"))["ok"]


def test_save_as_asks_in_the_systems_dialog_starting_at_the_patches(folder):
    webview = pytest.importorskip("webview")
    patches = folder / "patches"
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch()))
        api = WindowApi("http://127.0.0.1:1", patches=app)
        api._window = FileDialogWindow((str(patches / "Gig two.json"),))
        assert api.save_patch_file() == {"ok": True, "name": "Gig two"} and app.patch_name == "Gig two"
        kind, asked = api._window.asked[0]
        assert kind == webview.FileDialog.SAVE and asked["directory"] == str(patches) and asked["save_filename"] == "patch.json"
        api._window = FileDialogWindow(None)                        # cancelled
        assert api.save_patch_file() is None and api._window.asked[0][1]["save_filename"] == "Gig two.json"
        turn(app, 0.3)                                              # a name without .json, which the dialog
        refused = app.save_patch_file(str(patches / "Gig two"))     # didn't find, so it asked nothing
        assert not refused["ok"] and "Gig two.json" in refused["error"]
    assert spacing(patches / "Gig two.json") == pytest.approx(0.05)
