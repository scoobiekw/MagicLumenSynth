"""The ports File > Settings keeps (settings.read_ports, write_ports), how a launch picks its ports
(__main__.launch_ports: the kept ones, a command-line flag winning) and how an update's restart
passes the launch on (updater.Updater.restart). No GL, no network."""
import argparse
import json

import pytest

from lumensynth import menu
from lumensynth import settings
from lumensynth.__main__ import launch_ports
from lumensynth.app import HTTP_PORT
from lumensynth.feedback import FEEDBACK_PORT
from lumensynth.midi import RTPMIDI_PORT
from lumensynth.osc import OSC_PORT
from lumensynth.oscquery import OSCQUERY_PORT
from lumensynth.updater import Updater
from lumensynth.web_controller import PORT as CONTROLLER_PORT


def flags(port=None, osc_port=None, feedback_port=None, rtpmidi_port=None, oscquery_port=None, controller_port=None):
    """The command line's port flags as argparse gives them (None: not given)."""
    return argparse.Namespace(port=port, osc_port=osc_port, feedback_port=feedback_port, rtpmidi_port=rtpmidi_port,
                              oscquery_port=oscquery_port, controller_port=controller_port)


def test_the_ports_as_they_come_are_the_ones_each_part_listens_on():
    assert settings.DEFAULT_PORTS == {"http": HTTP_PORT, "osc": OSC_PORT, "feedback": FEEDBACK_PORT,
                                      "rtpmidi": RTPMIDI_PORT, "oscquery": OSCQUERY_PORT, "controller": CONTROLLER_PORT}


def test_without_settings_the_ports_are_as_they_come(tmp_path):
    assert settings.read_ports(tmp_path) == {"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}


def test_ports_kept_are_read_at_the_next_start(tmp_path):
    kept = settings.write_ports(tmp_path, {"http": "8800", "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9013})

    assert kept == {"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9013}       # typed text becomes numbers
    assert settings.read_ports(tmp_path) == kept


@pytest.mark.parametrize("ports, why", [
    ({"http": 8775, "osc": 9010, "feedback": 9011}, "ports must be"),                      # one missing
    ({"http": 80, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "from 1024 to 65535"),
    ({"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 65535, "oscquery": 9012, "controller": 9013}, "from 1024 to 65534"),  # its data port is next
    ({"http": 8775, "osc": "nine", "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "whole number"),
    ({"http": 8775, "osc": 9010.5, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "whole number"),
    ({"http": 8775, "osc": True, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "whole number"),
    ({"http": 8775, "osc": 9010, "feedback": 9010, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "different ports"),
    ({"http": 8775, "osc": 5005, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9013}, "different ports"),   # rtpMIDI's data port
    ({"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 8790, "controller": 9013}, "outside the page's"),
    ({"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 8780}, "outside the page's"),
    ({"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004, "oscquery": 9012, "controller": 9012}, "different ports"),
])
def test_ports_that_wont_do_are_refused_and_nothing_is_kept(tmp_path, ports, why):
    with pytest.raises(ValueError, match=why):
        settings.write_ports(tmp_path, ports)

    assert not (tmp_path / settings.PORTS).exists()


def test_ports_kept_before_the_web_controller_are_kept_when_its_default_would_clash(tmp_path):
    old = {"http": 9000, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9020}     # 9013 is in 9000-9019
    (tmp_path / settings.PORTS).write_text(json.dumps(old), encoding="utf-8")

    assert settings.read_ports(tmp_path) == {**old, "controller": 9021}


@pytest.mark.parametrize("text", ["not json", '{"osc": 9011}', '["a list"]'])
def test_a_damaged_or_wrong_ports_file_leaves_the_ports_as_they_come(tmp_path, text):
    (tmp_path / settings.PORTS).write_text(text, encoding="utf-8")       # 9011 clashes with feedback

    assert settings.read_ports(tmp_path) == settings.DEFAULT_PORTS


def test_a_launch_uses_the_kept_ports_and_a_flag_wins_for_that_run(tmp_path):
    settings.write_ports(tmp_path, {"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9013})

    assert launch_ports(flags(), tmp_path) == ({"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9013}, set())
    assert launch_ports(flags(osc_port=9200), tmp_path) == (
        {"http": 8800, "osc": 9200, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9013}, {"osc"})
    assert launch_ports(flags(oscquery_port=9300), tmp_path) == (
        {"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9300, "controller": 9013}, {"oscquery"})
    assert launch_ports(flags(controller_port=9400), tmp_path) == (
        {"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9012, "controller": 9400}, {"controller"})


def test_an_updates_restart_starts_the_new_exe_as_this_one_was_started(tmp_path):
    exe = tmp_path / "MagicLumenSynth.exe"
    updater = Updater(tmp_path, exe=str(exe), platform="win32")
    updater.restart_exe = str(exe)                                       # an update was installed
    started = []

    updater.restart(["--osc-port", "9200"], popen=lambda args, **kw: started.append(args))

    assert started == [[str(exe), "--osc-port", "9200"]]


def test_the_file_menu_has_settings():
    file_menu = next(m for m in menu.build("main", {})["menus"] if m["id"] == "file")

    assert any(i.get("action") == "settings" for i in file_menu["items"])
