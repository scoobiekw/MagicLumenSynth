"""The laptop test that plays itself (tools/play_itself.py): what it moves, and what it reads from the app's logs."""
import argparse
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import play_itself  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402

LATE = [
    "== 2027-01-01 15:53:58  MagicLumenSynth 0.5.0, a card",
    "2027-01-01 15:53:59  frame 1: 1090.0 of 16.7 ms, CPU 263.7 | cause: Audio In 1 (audio_in1) 881.3 | slowest: it",
    "2027-01-01 15:55:00  frame 900: 74.1 of 33.3 ms, CPU 70.1 | cause: garbage collection 70.0 (usually 0.1) | slowest: it",
    "2027-01-01 15:55:10  frame 950: 40.2 of 33.3 ms, CPU 9.1 | cause: collecting the Viewers' pictures 28.0 | slowest: it",
    "2027-01-01 15:55  and 7 more late frames this minute: collecting the Viewers' pictures 6, garbage collection 1. "
    "The worst was frame 951",
]
PRESENT = [
    "2027-01-01 15:54:00,096 19084 projector on a display: 293 frames in 10.0 s, usually up 1 refresh; 151 uneven (51.5%): "
    "137 up 2; 60 never shown; 458 swaps 18.3 ms apart, 90 late, the longest 139.9 ms",
    "2027-01-01 15:55:10,096 19084 projector on a display: 300 frames in 10.0 s, usually up 2 refreshes; 3 uneven (1.0%): "
    "3 up 3; 1 never shown; 600 swaps 16.7 ms apart, 2 late, the longest 30.9 ms",
]
APP = ["2027-01-01 15:55:02,100 1 INFO frames lumensynth.app: Automatic: 30 fps, was 60 (a frame's work took 19.0 ms)"]


def test_the_figures_start_once_the_app_has_settled():
    f = play_itself.figures(LATE, PRESENT, APP, "2027-01-01 15:55:00")
    assert f["late"] == 9 and f["longest_ms"] == 74.1
    assert f["causes"] == [("collecting the Viewers' pictures", 7), ("garbage collection", 2)]
    assert (f["shown"], f["uneven"], f["never_shown"]) == (300, 3, 1)
    assert f["rate_changes"] == [("15:55:02", 30)]
    said = play_itself.sentence("auto", f, 3600)
    assert "3600 frames, 9 late (0.2%)" in said and "changed 1 times: 15:55:02 30" in said
    assert "no Full Screen" in play_itself.sentence("30", play_itself.figures(LATE, [], [], "2027-01-01 15:55:00"), 3600)


def test_the_crossfader_goes_from_end_to_end_and_holds_still_between():
    assert play_itself.position(5.0) is None
    at = [play_itself.position(play_itself.STILL + n / 30) for n in range(int(play_itself.FADE * 30))]
    assert min(at) == 0.0 and max(at) == pytest.approx(1.0) and max(abs(b - a) for a, b in zip(at, at[1:])) < 0.01


def test_the_crossfader_is_the_perform_control_of_that_name():
    patch = {"perform": [{"param": ["ndi", "bypass"]}, {"name": "Crossfader", "param": ["mix", "crossfade"]}]}     # one unnamed
    assert play_itself.crossfader(patch) == ("mix", "crossfade")
    assert play_itself.crossfader({"instances": [{"id": "crossfader2", "params": {"crossfade": 0}}]}) == ("crossfader2", "crossfade")
    with pytest.raises(SystemExit):
        play_itself.crossfader({"instances": []})


def test_what_it_sends_is_what_the_app_reads():
    assert [(a, list(v)) for a, v, *_ in parse_packet(play_itself.osc("/lumensynth/crossfader/crossfade", 0.25))] == [
        ("/lumensynth/crossfader/crossfade", [0.25])]


def test_the_copy_of_the_settings_leaves_the_logs_behind(tmp_path):
    for p in ("frame_rate.json", "logs/a.log", "patches/logs/kept.json"):
        (tmp_path / "from" / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "from" / p).write_text("{}")
    play_itself.copy_settings(str(tmp_path / "from"), str(tmp_path / "to"))
    assert (tmp_path / "to/frame_rate.json").is_file() and (tmp_path / "to/patches/logs/kept.json").is_file()
    assert not (tmp_path / "to/logs").exists()


def test_a_run_changes_its_own_value_in_a_settings_file_and_leaves_the_rest(tmp_path):
    (tmp_path / "frame_rate.json").write_text('{"rate": "auto", "headroom": 0.2}', encoding="utf-8")
    play_itself.keep(str(tmp_path), "frame_rate.json", rate=30)
    play_itself.keep(str(tmp_path), "full_screen.json", spare=False)
    assert json.loads((tmp_path / "frame_rate.json").read_text(encoding="utf-8")) == {"rate": 30, "headroom": 0.2}
    assert json.loads((tmp_path / "full_screen.json").read_text(encoding="utf-8")) == {"spare": False}


def test_the_cards_readings_are_kept_while_a_run_plays_and_a_computer_without_the_reader_still_plays(tmp_path, capsys):
    path = tmp_path / "graphics card 30-card.csv"
    reader = (sys.executable, "-u", "-c", "import time; print('P0, 1290 MHz'); time.sleep(60)")
    with play_itself.watching(path, reader):
        end = time.monotonic() + 20
        while not path.read_text() and time.monotonic() < end:
            time.sleep(0.05)
    assert path.read_text().split() == ["P0,", "1290", "MHz"]
    with play_itself.watching(path, ("no-such-reader",)):
        pass
    assert "can't be read" in capsys.readouterr().out


def test_half_size_goes_on_for_imported_shaders_that_draw_from_nothing_only():
    def box(i, module, **params):
        return {"id": i, "module": module, "params": params}
    patch = {"instances": [box("worms", "isf_cosmic", half_size=False), box("bubbles", "shadertoy_bubbles", half_size=False),
                           box("melt", "isf_melt", half_size=False), box("circles", "pattern", half_size=False),
                           box("already", "isf_x", half_size=True), box("cannot", "isf_y")],
             "wires": [{"from": ["worms", "picture"], "to": ["melt", "picture"]}]}
    assert play_itself.halved(patch) == ["worms", "bubbles"]
    assert [i["params"].get("half_size") for i in patch["instances"]] == [True, True, False, False, True, None]


def test_the_cards_readings_say_how_warm_it_got_and_when_it_slowed(tmp_path):
    path, row = tmp_path / "card.csv", "2027/01/01 20:19:{:02d}.000, P0, {} MHz, 5620 MHz, 77 %, 69.00 W, {:.2f}, 0x20\n"
    path.write_text("timestamp, pstate\n" + "".join(row.format(n, 930 if n in (40, 41) else 1400, 86.4) for n in range(60)))
    said = play_itself.card_sentence(path)
    assert "77% busy, 1400 MHz, 69 W, up to 86 C; under three quarters of its clock in 2 of 50 readings, first at 20:19:40" in said
    path.write_text("".join(row.format(n, 1400, 70) for n in range(60)))
    assert "never dropped far" in play_itself.card_sentence(path)


def test_a_rate_can_say_what_else_differs():
    assert play_itself.rate_of("30-half-card") == "30-half-card"
    with pytest.raises(argparse.ArgumentTypeError):
        play_itself.rate_of("31")


def test_no_viewers_takes_out_the_wires_into_viewers_and_no_others():
    patch = {"instances": [{"id": "view_a", "module": "viewer"}, {"id": "view_p", "module": "viewer"}, {"id": "mix", "module": "mixer"}],
             "wires": [{"from": ["a", "picture"], "to": ["view_a", "picture"]}, {"from": ["a", "picture"], "to": ["mix", "a"]}]}
    assert play_itself.unwatched(patch) == ["view_a"]
    assert patch["wires"] == [{"from": ["a", "picture"], "to": ["mix", "a"]}]
    assert play_itself.rate_of("30-no-viewers-card") and play_itself.rate_of("30-half-no-viewers-card")
