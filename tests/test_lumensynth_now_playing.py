"""Now playing (scoobiekw/MagicLumenSynth#905): the running Media with their run time and time
remaining. The list through the headless Host, against the play head it shows; the read-only page
others open (its own code, refused everywhere else) over HTTP; the lines as a browser draws them.

The clip is test_lumensynth_media.py's: 2 s at 10 frames a second."""
import http.client
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from test_lumensynth_media import FakeStream  # noqa: E402
from test_lumensynth_media import make_clip  # noqa: E402
from test_lumensynth_media import make_wav  # noqa: E402
from test_lumensynth_media import measures  # noqa: E402
from test_lumensynth_media import run  # noqa: E402
from test_lumensynth_media_transport import at  # noqa: E402
from test_lumensynth_media_transport import fade  # noqa: E402
from test_lumensynth_media_transport import free_port  # noqa: E402
from test_lumensynth_media_transport import play  # noqa: E402
from test_lumensynth_media_transport import tell  # noqa: E402
from test_lumensynth_media_transport import through_a_mixer  # noqa: E402
from test_lumensynth_media_transport import until  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import countdown  # noqa: E402
from lumensynth import layout as layout_module  # noqa: E402
from lumensynth import menu as menu_module  # noqa: E402
from lumensynth import now_playing  # noqa: E402
from lumensynth import now_playing_page  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import pairing  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import tcp_port  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402

VIEW, PLAY = "VWXY2345", "ABC234"           # the page's code, and the web controller's


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, monkeypatch):
    monkeypatch.setattr(MediaService, "audio_factory", FakeStream)
    with Host((16, 8), ctx=ctx) as h:
        yield h


@pytest.fixture
def clip(tmp_path):
    return make_clip(str(tmp_path / "opener.avi"))


def line(host):
    """The one line there is."""
    lines = now_playing.lines(host.graph)
    assert len(lines) == 1, lines
    return lines[0]


def show(host, word, *args):
    host.apply_control_message(f"/lumensynth/transport/{word}", list(args))


# ---------------------------------------------------------------- the times

@pytest.mark.parametrize("params, seconds, total, remaining", [
    ({"loop": "loop"}, 0.5, 2.0, 1.5),
    ({"loop": "loop"}, 2.5, 2.0, 1.5),                      # round again: to the end of this loop
    ({"loop": "once"}, 0.5, 2.0, 1.5),
    ({"loop": "ping_pong"}, 0.5, 2.0, 1.5),
    ({"loop": "ping_pong"}, 2.5, 2.0, 1.5),                 # on its way back: to where it turns
    ({"loop": "loop", "speed": 2}, 0.2, 1.0, 0.8),
    ({"loop": "once", "speed": 0.5}, 1.0, 4.0, 3.0),
    ({"loop": "loop", "speed": -1}, 0.5, 2.0, 1.5),         # backwards, to its start
    ({"loop": "once", "speed": -2}, 0.2, 1.0, 0.8),
    ({"loop": "ping_pong", "speed": -1}, 2.5, 2.0, 1.5),
    ({"loop": "once", "in_point": 0.25, "out_point": 0.75}, 0.2, 1.0, 0.8),
])
def test_time_remaining_is_the_time_until_the_play_head_gets_there(host, clip, params, seconds, total, remaining):
    through_a_mixer(host, file=clip, **params)
    play(host, seconds)
    got = line(host)
    assert (got["total"], got["remaining"], got["state"]) == (at(total), at(remaining), "playing")
    assert got["loop"] == params["loop"]
    # and it does get there then: the end of a once, the turn or the wrap of the others
    before = got["remaining"]
    play(host, before - 0.1)
    assert line(host)["remaining"] == at(0.1)
    play(host, 0.2)
    after = line(host)
    if params["loop"] == "once":
        assert (after["remaining"], after["state"]) == (0, "ended")
    else:
        assert after["remaining"] == at(total - 0.1)


def test_a_speed_changed_while_it_plays_changes_the_times_at_once(host, clip):
    through_a_mixer(host, file=clip)
    play(host, 1.0)
    tell(host, "speed", 0.5)
    play(host, 0.02)
    assert line(host)["total"] == at(4.0) and line(host)["remaining"] == pytest.approx(2.0, abs=0.05)
    tell(host, "speed", 0)
    play(host, 0.1)
    assert line(host)["state"] == "paused"              # it isn't going anywhere


def test_a_paused_clip_on_air_says_so_and_a_stopped_one(host, clip):
    through_a_mixer(host, file=clip)
    play(host, 0.5)
    tell(host, "pause")
    play(host, 0.5)
    assert (line(host)["state"], line(host)["remaining"]) == ("paused", at(1.5))
    tell(host, "stop")
    play(host, 0.1)
    assert (line(host)["state"], line(host)["remaining"]) == ("stopped", at(2.0))


@pytest.mark.parametrize("rate, params, place, total, remaining, state", [
    (1, {}, 0.5, 2.0, 1.5, "playing"),
    (2, {}, 0.5, 1.0, 0.75, "playing"),                       # the show runs at double: so does the clip
    (-1, {}, 1.5, 2.0, 1.5, "playing"),                        # the show runs backwards: to the clip's start
    (1, {"start_at": 5}, 1.0, 2.0, 2.0, "waiting"),            # the show isn't there yet
    (1, {"loop": "once"}, 3.0, 2.0, 0.0, "ended"),
    (1, {"loop": "ping_pong"}, 2.5, 2.0, 1.5, "playing"),
])
def test_a_clip_that_follows_the_show_counts_as_the_others_do(host, clip, rate, params, place, total, remaining, state):
    through_a_mixer(host, file=clip, follow=True, **params)
    show(host, "rate", rate)
    show(host, "locate", place)
    run(host, host.time)
    show(host, "play")
    run(host, host.time)
    got = line(host)
    assert (got["total"], got["remaining"], got["state"]) == (at(total), at(remaining), state)
    assert measures(host)["remaining"] == at(remaining)         # Media's own bar says the same
    if state == "playing":
        play(host, 0.1)
        assert line(host)["remaining"] == at(remaining - 0.1)
    show(host, "pause")
    run(host, host.time)
    assert line(host)["state"] == {"ended": "ended", "waiting": "stopped"}.get(state, "paused")


@pytest.mark.parametrize("params, place, state", [
    ({"loop": "once"}, 10.0, "waiting"),                      # past its end: the show is on its way back to it
    ({"loop": "loop", "start_at": 5}, 4.0, "ended"),           # before its start, and heading away
    ({"loop": "once", "start_at": 5}, 4.0, "ended"),
])
def test_in_a_show_running_backwards_a_clip_it_is_outside_of_doesnt_count(host, clip, params, place, state):
    through_a_mixer(host, file=clip, follow=True, **params)
    show(host, "rate", -1)
    show(host, "locate", place)
    run(host, host.time)
    show(host, "play")
    run(host, host.time)
    before = line(host)
    play(host, 0.2)
    assert (before["state"], line(host)["state"], line(host)["remaining"]) == (state, state, before["remaining"])


# ---------------------------------------------------------------- which are listed, and where they show

def test_a_bypassed_clip_shows_nothing_so_it_isnt_on_air(host, clip):
    through_a_mixer(host, file=clip)
    play(host, 0.2)
    host.apply_control_message("/lumensynth/m1/bypass", [1])
    play(host, 0.1)
    assert (line(host)["on_air"], line(host)["where"], line(host)["state"]) == (False, [], "playing")


def test_a_clip_playing_on_off_air_is_listed_as_off_air_with_its_time_right(host, clip):
    through_a_mixer(host, file=clip, off_air="continue")
    play(host, 0.5)
    assert (line(host)["on_air"], line(host)["where"]) == (True, ["Side A", "out1"])
    fade(host, 1.0)
    play(host, 0.5)
    got = line(host)
    assert (got["on_air"], got["where"], got["remaining"]) == (False, [], at(1.0))


@pytest.mark.parametrize("off_air", ["stop", "pause"])
def test_a_clip_held_off_air_isnt_running(host, clip, off_air):
    through_a_mixer(host, file=clip, off_air=off_air)
    play(host, 0.5)
    fade(host, 1.0)
    play(host, 0.1)
    assert now_playing.lines(host.graph) == []
    fade(host, 0.5)
    play(host, 0.1)
    assert line(host)["on_air"] is True


def patch(host, instances, wires):
    host.load_patch({"format": 3, "instances": instances,
                     "wires": [{"from": a.split("."), "to": b.split(".")} for a, b in wires]})
    run(host, 0.0)
    for inst in host.graph.instances.values():
        for s in inst.services:
            if isinstance(s, MediaService):
                s.media.ready.wait(5)
    run(host, 0.0)


def test_clips_on_air_come_first_and_name_the_side_the_bus_and_the_outputs(host, clip):
    media = [{"id": f"m{n}", "name": f"Media {n}", "module": "media", "params": {"file": clip}} for n in (1, 2, 3, 4)]
    patch(host, [*media, {"id": "r", "module": "router", "params": {"program": 2, "preview": 1}},
                 {"id": "mix", "module": "mixer", "params": {"crossfade": 0.5}},
                 {"id": "main", "name": "Main", "module": "video_out"},
                 {"id": "side", "name": "Side screen", "module": "video_out"}],
          [("m1.picture", "r.input1"), ("m2.picture", "r.input2"), ("r.program", "side.picture"),
           ("m3.picture", "mix.a"), ("m2.picture", "mix.b"), ("mix.picture", "main.picture")])
    play(host, 0.1)
    got = [(x["id"], x["on_air"], x["where"]) for x in now_playing.lines(host.graph)]
    assert got == [("m2", True, ["Side B", "Program", "Main", "Side screen"]), ("m3", True, ["Side A", "Main"]),
                   ("m1", False, []), ("m4", False, [])]


def test_a_line_is_called_what_the_instance_is_named_or_else_its_file_never_its_folder(host, clip, tmp_path):
    through_a_mixer(host, file=clip)
    play(host, 0.1)
    assert (line(host)["name"], line(host)["file"]) == ("opener", "opener.avi")         # "Media 1" says nothing
    host.graph.instances["m1"].name = "Walk-in"
    play(host, 0.1)
    assert (line(host)["name"], line(host)["file"]) == ("Walk-in", "opener.avi")
    assert str(tmp_path) not in json.dumps(line(host)).replace("\\\\", "\\")


def test_a_sound_file_playing_is_heard_so_it_is_on_air(host, tmp_path):
    wav = make_wav(str(tmp_path / "sting.wav"))
    patch(host, [{"id": "m1", "name": "Media 1", "module": "media", "params": {"file": wav}}, {"id": "o", "module": "video_out"}], [])
    play(host, 0.1)
    assert (line(host)["name"], line(host)["on_air"], line(host)["where"]) == ("sting", True, ["Sound"])


def test_a_still_and_a_file_that_wont_open_have_no_time_and_no_line(host, tmp_path):
    Image.new("RGB", (8, 4)).save(tmp_path / "card.png")
    through_a_mixer(host, file=str(tmp_path / "card.png"))
    play(host, 0.1)
    assert now_playing.lines(host.graph) == []
    through_a_mixer(host, file=str(tmp_path / "gone.avi"))
    play(host, 0.1)
    assert now_playing.lines(host.graph) == []


def test_the_times_are_read_once_for_everyone_without_the_hosts_lock(host, clip, monkeypatch):
    through_a_mixer(host, file=clip)
    calls, clock = [], [100.0]
    real = now_playing.lines
    monkeypatch.setattr(now_playing, "lines", lambda g: calls.append(1) or real(g))
    reader = now_playing.Reader(lambda: host, now=lambda: clock[0])
    assert reader.read()["lines"][0]["name"] == "opener" and len(calls) == 1
    for _ in range(50):
        reader.read()
    assert len(calls) == 1
    clock[0] += now_playing.EVERY * 0.6
    assert reader.read()["age"] == pytest.approx(now_playing.EVERY * 0.6) and len(calls) == 1
    clock[0] += now_playing.EVERY
    assert reader.read()["age"] == 0 and len(calls) == 2
    clock[0] += 1
    done = []
    with host.lock:                                 # a frame is being drawn: a viewer doesn't wait for it, nor it for them
        t = threading.Thread(target=lambda: done.append(reader.read()), daemon=True)
        t.start()
        t.join(5)
    assert done and len(calls) == 3


def test_with_no_host_there_is_nothing_playing():
    assert now_playing.Reader(lambda: None).read()["lines"] == []


# ---------------------------------------------------------------- the read-only page's server

@pytest.fixture
def served():
    lines = [{"id": "m1", "name": "opener"}]
    page = now_playing_page.NowPlayingPage(lambda: {"age": 0.0, "lines": lines}, VIEW)
    assert page.start(0, bind="127.0.0.1"), page.error
    yield page
    page.stop()


def ask(port, path, method="GET", body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_the_page_and_its_times_need_the_code(served):
    status, page = ask(served.port, f"/?k={VIEW}")
    assert status == 200 and b"Now playing" in page
    assert json.loads(ask(served.port, f"/now?k={VIEW.lower()}")[1])["lines"][0]["name"] == "opener"
    for path in ("/", "/?k=", "/?k=WRONG234", "/now", "/now?k=WRONG234", f"/now?k={PLAY}", "/timer", f"/timer?k={PLAY}"):
        assert ask(served.port, path)[0] == 403, path


def test_nothing_but_the_page_and_its_times_is_served_and_nothing_can_be_sent(served):
    for path in ("/ws", "/viewers", "/manifest.json", "/thumb/m1", "/api/state", "/api/control", "/now/x"):
        assert ask(served.port, f"{path}?k={VIEW}")[0] == 404, path
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        for path in ("/", "/now", "/timer", "/api/control", "/ws"):
            # no body: it is refused unread, and Windows may then drop the connection before the answer is read
            assert ask(served.port, f"{path}?k={VIEW}", method)[0] == 501
    for text in (page_source.now_playing_text(), page_source.timer_text()):
        assert "WebSocket" not in text and "POST" not in text


def test_the_controller_refuses_this_pages_code_on_every_path_and_its_sockets(host, served):
    osc = OscServer(host)
    wc = web_controller.WebController(host, osc, PLAY)
    assert wc.start(0, bind="127.0.0.1"), wc.error
    try:
        for path in ("/", "/manifest.json", "/thumb/m1", "/ws", "/viewers"):
            assert ask(wc.port, f"{path}?k={VIEW}")[0] == 403, path
        for path in ("/ws", "/viewers", "/ws"):
            for more in ("", "&host=1", "&host=play"):
                with wc.lock:
                    wc.pairing.forget()             # each refused for its code, not for the guesses before it
                c = http.client.HTTPConnection("127.0.0.1", wc.port, timeout=5)
                c.request("GET", f"{path}?k={VIEW}{more}", headers={"Upgrade": "websocket", "Connection": "Upgrade",
                                                                    "Sec-WebSocket-Key": "AAAAAAAAAAAAAAAAAAAAAA=="})
                assert c.getresponse().status == 403, path + more
                c.close()
        assert wc.clients == [] and served.status()["viewers"] == 0
    finally:
        wc.stop()


def test_the_two_codes_can_never_be_the_same(tmp_path):
    kept = settings.read_now_playing(tmp_path)
    assert kept["on"] is False and len(kept["code"]) == settings.VIEW_CODE_LENGTH != settings.CONTROLLER_CODE_LENGTH
    assert settings.read_now_playing(tmp_path) == kept                  # made once, and kept
    with pytest.raises(ValueError):
        settings.check_now_playing({"code": settings.read_controller(tmp_path)["code"]})
    with pytest.raises(ValueError):
        settings.check_controller({"code": kept["code"]})


@pytest.mark.parametrize("doc", [{"on": 1}, {"port": 80}, {"port": True}, {"port": "x"}, {"code": "short"}, {"other": 1}, []])
def test_a_setting_that_wont_do_is_refused(doc):
    with pytest.raises(ValueError):
        settings.check_now_playing(doc)


def test_an_address_that_keeps_guessing_is_refused_for_a_while(served):
    for n in range(pairing.FAILS):
        assert ask(served.port, f"/now?k=GUESS{n:03}")[0] == 403
    assert ask(served.port, f"/now?k={VIEW}")[0] == 403


def test_a_new_code_refuses_the_old_link_which_never_counts_as_a_guess(served):
    served.set_code("NEWC2345")
    for _ in range(30):                             # a page left open, asking on
        assert ask(served.port, f"/now?k={VIEW}")[0] == 403
    assert ask(served.port, "/now?k=NEWC2345")[0] == 200


def test_switched_off_a_connection_kept_open_gets_nothing_more(served):
    c = http.client.HTTPConnection("127.0.0.1", served.port, timeout=5)
    c.request("GET", f"/now?k={VIEW}")
    assert c.getresponse().read()
    served.stop()
    with pytest.raises((OSError, http.client.HTTPException)):
        c.request("GET", f"/now?k={VIEW}")
        r = c.getresponse()
        r.read()
        assert r.status != 200, "served after it was switched off"
        raise http.client.HTTPException
    assert served.status() == {"running": False, "port": None, "error": "", "urls": [], "viewers": 0}


def test_connections_past_the_most_are_closed_and_free_their_place(served, monkeypatch):
    monkeypatch.setattr(now_playing_page, "MAX_CONNECTIONS", 3)
    held = [socket.create_connection(("127.0.0.1", served.port), timeout=5) for _ in range(3)]
    time.sleep(0.2)
    with pytest.raises((OSError, http.client.HTTPException)):
        ask(served.port, f"/now?k={VIEW}")
    for s in held:
        s.close()
    end = time.monotonic() + 5
    while True:
        try:
            assert ask(served.port, f"/now?k={VIEW}")[0] == 200
            break
        except (OSError, http.client.HTTPException):
            assert time.monotonic() < end
            time.sleep(0.05)


def test_a_port_taken_says_so(served):
    other = now_playing_page.NowPlayingPage(lambda: {}, VIEW)
    assert not other.start(served.port, bind="127.0.0.1")
    assert "Now playing" in other.status()["error"]


@pytest.mark.parametrize("script, sep", [("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")])
def test_the_builds_bundle_the_page(script, sep):
    assert f'--add-data "lumensynth/page{sep}lumensynth/page"' in Path(ROOT, script).read_text(encoding="utf-8")
    assert os.path.dirname(page_source.NOW_PLAYING) == page_source.SCRIPT_DIR


# ---------------------------------------------------------------- the stage timer: a Countdown, filling a screen

def a_countdown(host, monkeypatch, **params):
    """A Countdown at 20:00:00 on 31 December, on a clock of the test's own: [seconds since the epoch]."""
    clock = [time.mktime((2026, 12, 31, 20, 0, 0, 0, 0, -1))]
    monkeypatch.setattr(countdown.CountdownService, "clock", staticmethod(lambda: clock[0]))
    host.load_patch({"format": 3, "instances": [{"id": "c1", "name": "Doors", "module": "countdown", "params": params}], "wires": []})
    run(host, 0.0)
    return clock


def test_a_countdown_is_a_timer_with_its_time_left_and_its_message_and_not_a_clip(host, monkeypatch):
    clock = a_countdown(host, monkeypatch, target="20:01:30", message="Go")
    want = {"id": "c1", "name": "Doors", "remaining": 90.0, "message": "Go"}
    assert now_playing.timers(host.graph) == [want] and now_playing.lines(host.graph) == []
    clock[0] += 30.5                                # no frame since: held up, it still says the right time
    assert now_playing.Reader(lambda: host).read()["timers"] == [{**want, "remaining": 59.5}]
    clock[0] += 600
    assert now_playing.timers(host.graph)[0]["remaining"] == 0


def test_the_time_of_day_is_this_computers():
    at = time.mktime((2026, 12, 31, 22, 5, 7, 0, 0, -1)) + 0.25
    assert now_playing.time_of_day(at) == pytest.approx(22 * 3600 + 5 * 60 + 7.25)
    assert abs(now_playing.Reader(lambda: None).read()["clock"] - now_playing.time_of_day()) % 86399 < 1


def test_a_countdown_to_nothing_is_no_timer_and_a_target_changed_is_the_new_time(host, monkeypatch):
    a_countdown(host, monkeypatch, target="soon")
    assert now_playing.timers(host.graph) == [] == now_playing.timers(None)
    host.apply_control_message("/lumensynth/c1/target", ["20:00:10"])
    run(host, 0.1)
    assert now_playing.timers(host.graph)[0]["remaining"] == 10


def test_the_settings_have_a_code_straight_to_each_countdowns_stage_timer(host, tmp_path, monkeypatch):
    a_countdown(host, monkeypatch, target="20:01:30")
    app = App(str(tmp_path / "settings"), (320, 180), port=0, osc_port=0, feedback_port=0, advertise=False)
    app.host, app.now_playing_page = host, now_playing_page.NowPlayingPage(app.now_playing.read, VIEW)
    monkeypatch.setattr(now_playing_page, "addresses", lambda: ["127.0.0.1", "10.0.0.2"])
    assert app.now_playing_status()["timers"] == []                 # not serving: no link to give
    assert app.now_playing_page.start(0, bind="127.0.0.1")
    try:
        port, (timer,) = app.now_playing_page.port, app.now_playing_status()["timers"]
        assert timer["name"] == "Doors" and timer["urls"] == [f"http://{ip}:{port}/timer?k={VIEW}&of=c1" for ip in ("127.0.0.1", "10.0.0.2")]
        assert [q[:4] for q in timer["qrs"]] == ["<svg", "<svg"] and timer["qrs"][0] != timer["qrs"][1]
        status, page = ask(port, timer["urls"][0].split(str(port), 1)[1])
        assert status == 200 and b"<title>Stage timer</title>" in page
        host.load_patch({"format": 3, "instances": [{"id": "c" * 200, "module": "countdown", "params": {"target": "20:01:30"}}], "wires": []})
        run(host, 0.0)
        assert app.now_playing_status()["timers"] == [] and app.now_playing_status()["qrs"]     # too long for a code: the rest stays
    finally:
        app.now_playing_page.stop()
        app.host = None


# ---------------------------------------------------------------- the pane and its menu

def test_the_pane_is_one_of_every_patchs_and_starts_hidden():
    lay = layout_module.default(layout_module.panes_for([]))
    assert "now_playing" in layout_module.hidden(lay) and layout_module.PANE_NAMES["now_playing"] == "Now playing"
    view = next(m for m in menu_module.build("main", {})["menus"] if m["label"] == "View")
    item = next(i for i in view["items"] if i.get("label") == "Now playing")
    assert item["action"] == "show_pane" and item["args"] == {"pane": "now_playing", "show": True}


# ---------------------------------------------------------------- as a browser draws it

def a_line(**more):
    return {"id": "m1", "name": "opener", "file": "opener.mov", "on_air": True, "where": ["Side A", "Main"], "total": 120.0,
            "remaining": 75.0, "state": "playing", "loop": "once", "backwards": False, **more}


browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")


@browser
def test_the_page_at_phone_size(monkeypatch):
    """Drawn from a list of the test's own, held still: the page counts on from it by itself."""
    lines = [a_line(), a_line(id="m2", name="A very long name for a clip that has to fit on a phone held upright", remaining=28.5, loop="loop"),
             a_line(id="m3", remaining=9.5), a_line(id="m4", state="paused", remaining=5),
             a_line(id="m5", on_air=False, where=[], loop="loop", total=8, remaining=4)]
    answer = {"age": 0.0, "lines": lines}
    page = now_playing_page.NowPlayingPage(lambda: answer, VIEW)
    assert page.start(0, bind="127.0.0.1")
    try:
        with page_probe.Browser(f"http://127.0.0.1:{page.port}/?k={VIEW}", gpu=False) as b:
            until(b, "document.querySelectorAll('.np-line').length", 5)
            # a phone's viewport: a headless window is never narrower than about 490. Set once the page is
            # there: set before its viewport tag is read, it could stay 981 wide (#923)
            b.call("Emulation.setDeviceMetricsOverride", width=375, height=812, deviceScaleFactor=2, mobile=True)
            until(b, "innerWidth", 375)
            marks = b.evaluate("[...document.querySelectorAll('.np-line')].map(l => l.querySelector('.np-last').textContent)")
            assert marks == ["", "LAST 30", "LAST 10", "", ""]     # words, not colour alone; not a paused one, nor a loop that short
            said = b.evaluate("[...document.querySelectorAll('.np-line')].map(l => l.querySelector('.np-state').textContent)")
            assert said[1] == "Loops" and "Paused" in said[3] and "Off air" in said[4]
            size = b.evaluate("(() => { const f = e => parseFloat(getComputedStyle(document.querySelector(e)).fontSize);"
                              " return [f('.np-remaining'), f('.np-name'), f('.np-total'), document.documentElement.scrollWidth - innerWidth]; })()")
            assert size[0] > 2 * max(size[1:3]) and size[0] >= 48 and size[3] <= 0
            assert b.evaluate("document.querySelector('.np-remaining').textContent") in ("1:15", "1:14")
            page.stop()                             # the app gone: it says so, and in time shows no time it can't know
            until(b, "document.getElementById('lost').hidden", False)
            until(b, "document.querySelector('.np-remaining').textContent", "–:––", 30)
    finally:
        page.stop()


@browser
def test_the_pane_and_the_page_agree_with_the_media_and_a_viewer_changes_nothing(tmp_path, clip, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    app = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
              feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
              oscquery_port=free_port(), controller_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=20, advertise=False)
    app.start()
    try:
        saved = tmp_path / "np.json"
        saved.write_text(json.dumps({"format": 3, "instances": [
            {"id": "m1", "name": "Media 1", "module": "media", "params": {"file": clip, "speed": 0.02}},     # 100 s long
            {"id": "out1", "name": "Main", "module": "video_out"}],
            "wires": [{"from": ["m1", "picture"], "to": ["out1", "picture"]}]}), encoding="utf-8")
        assert app.open_patch_file(str(saved))["ok"]
        state = app.settings_state()
        assert state["now_playing"]["on"] is False and state["now_playing_serving"]["running"] is False        # off as it comes
        for _ in range(5):                      # a port free when picked can be taken before the app opens it
            port = free_port()
            on = app.save_settings({"now_playing": {"on": True, "port": port}})
            if tcp_port.TAKEN not in str(on["now_playing_serving"]):
                break
        assert on["ok"] and on["now_playing_serving"]["running"], on
        serving = on["now_playing_serving"]
        code = on["now_playing"]["code"]
        assert serving["urls"][0].endswith(f":{port}/?k={code}") and serving["qrs"][0].startswith("<svg")
        assert app.web_controller.server is None                                        # the controller stays off
        with page_probe.Browser(app.url, gpu=False) as b:
            page_probe.settle(b, 2)
            b.evaluate("api('/api/layout', {op: 'show', pane: 'now_playing'})")
            seen = "(document.querySelector('#now_playing .np-remaining') || {}).textContent"
            until(b, f"/^1:[23]\\d$/.test({seen})", True)
            both = b.evaluate(f"[{seen}, STATE.measures.find(m => m.name === 'Media 1/remaining').value]")
            minutes, seconds = both[0].split(":")
            assert abs(int(minutes) * 60 + int(seconds) + 0.5 - both[1]) <= 1.0, both
        before = app.host.patch()
        for _ in range(5):
            assert ask(port, f"/now?k={code}")[0] == 200
        assert app.host.patch() == before and app.settings_state()["now_playing_serving"]["viewers"] == 1
        fresh = app.new_now_playing_code()
        assert fresh["ok"] and fresh["now_playing"]["code"] != code
        assert ask(port, f"/now?k={code}")[0] == 403 and ask(port, f"/now?k={fresh['now_playing']['code']}")[0] == 200
        assert app.save_settings({"now_playing": {"on": False}})["ok"]
        with pytest.raises(OSError):
            ask(port, f"/now?k={fresh['now_playing']['code']}")
        assert app.settings_state()["now_playing"]["port"] == port              # kept
    finally:
        app.stop()
        app.join()


@browser
def test_the_stage_timer_fills_the_screen_and_counts_on_with_the_network_gone():
    """It says what countdown.shown does, at each of these, and only the time is on the screen."""
    zero = [time.time() + 3725.5]
    timers = lambda: [{"id": "c1", "name": "Doors", "remaining": max(0.0, zero[0] - time.time()), "message": "Happy\nNew Year"}]  # noqa: E731
    day = lambda: (now_playing.time_of_day() + 5 * 3600) % 86400        # noqa: E731  this computer five hours on from the device
    page = now_playing_page.NowPlayingPage(lambda: {"age": 0.0, "lines": [], "timers": timers(), "clock": day()}, VIEW)
    assert page.start(0, bind="127.0.0.1")
    text, state = "(document.getElementById('time') || {}).textContent", "document.body.className"
    try:
        with page_probe.Browser(f"http://127.0.0.1:{page.port}/?k={VIEW}", gpu=False) as b:
            until(b, "(document.querySelector('#timers a') || {}).textContent", "Stage timer: Doors")
            b.evaluate("document.querySelector('#timers a').click()")
            until(b, "location.pathname + document.readyState", "/timercomplete")
            for left, what in ((3725.5, ""), (600.5, ""), (25.5, "soon"), (8.5, "last")):
                zero[0] = time.time() + left
                until(b, f"[{countdown.shown(left)!r}, {countdown.shown(left - 1)!r}].includes({text})", True, 5)
                assert b.evaluate(state) == what
                wide, high, w, h = b.evaluate("(() => { const r = document.createRange(); r.selectNodeContents(document.getElementById('time'));"
                                              " const q = r.getBoundingClientRect(); return [q.width, q.height, innerWidth, innerHeight]; })()")
                assert wide <= w and high <= h and (wide > 0.85 * w or high > 0.8 * h), (left, wide, high, w, h)
            assert b.evaluate("document.getElementById('said').hidden") is True
            seen = b.evaluate("[document.getElementById('clock').textContent, ...[0, -1].map(s => timeOfDay((%r + s) * 1000))]" % day())
            assert seen[0] in seen[1:], seen                            # this computer's time, not the device's
            apart = b.evaluate("document.getElementById('clock').getBoundingClientRect().top - document.getElementById('time').getBoundingClientRect().bottom")
            assert apart >= 0
            page.stop()                                                 # the network gone: on it goes, to its message, and says so
            until(b, text, "Happy\nNew Year", 12)
            assert time.time() - zero[0] == pytest.approx(0, abs=0.7)
            until(b, "document.getElementById('said').textContent", "Not connected: counting on by itself")
    finally:
        page.stop()


IPAD = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"      # its Safari's own


@browser
@pytest.mark.parametrize("size", [(1180, 820), (820, 1180)])
def test_the_stage_timer_opens_on_an_ipad_with_how_to_keep_its_screen_on(size):
    """At the side, or along the bottom held upright, over nothing, until its OK; a computer isn't told."""
    timer = {"id": "c1", "name": "Doors", "remaining": 3725.5, "message": ""}
    page = now_playing_page.NowPlayingPage(lambda: {"age": 0.0, "lines": [], "timers": [timer], "clock": 0.0}, VIEW)
    assert page.start(0, bind="127.0.0.1")
    edge = lambda name, side: f"document.getElementById('{name}').getBoundingClientRect().{side}"      # noqa: E731
    try:
        with page_probe.Browser(f"http://127.0.0.1:{page.port}/timer?k={VIEW}&of=c1", size=size, gpu=False) as b:
            until(b, "!!(document.getElementById('time') || {}).textContent", True)
            assert b.evaluate("document.getElementById('awake').hidden") is True
            whole = f"[{edge('time', 'width')}, {edge('time', 'height')}, {edge('clock', 'bottom')}]"
            alone = b.evaluate(whole)
            b.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
            b.call("Emulation.setUserAgentOverride", userAgent=IPAD)
            b.evaluate("window.old = 1")
            b.call("Page.reload")
            until(b, "!window.old && !!(document.getElementById('time') || {}).textContent", True)
            said = b.evaluate("document.getElementById('awake').textContent")
            assert "iPad's Settings > Display & Brightness > Auto-Lock, choose Never" in said and "Low Power Mode" in said
            wide = size[0] > size[1]
            for name in ("time", "clock"):
                assert b.evaluate(f"{edge(name, 'right')} - {edge('awake', 'left')}" if wide else f"{edge(name, 'bottom')} - {edge('awake', 'top')}") <= 0.5, name
            assert b.evaluate(f"{edge('awake', 'width')} / innerWidth" if wide else f"{edge('awake', 'height')} / innerHeight") < 0.3
            assert b.evaluate("(a => a.scrollHeight <= a.clientHeight && a.scrollWidth <= a.clientWidth)(document.getElementById('awake'))") is True
            wide, high = b.evaluate("(() => { const r = document.createRange(); r.selectNodeContents(document.getElementById('time'));"
                                    " const q = r.getBoundingClientRect(); return [q.width - document.getElementById('time').clientWidth, q.height - document.getElementById('time').clientHeight]; })()")
            assert wide <= 0 and high <= 0
            b.evaluate("document.querySelector('#awake button').click()")
            assert b.evaluate("document.getElementById('awake').hidden") is True and b.evaluate(whole) == alone
    finally:
        page.stop()


@browser
def test_a_timer_that_isnt_there_says_so():
    page = now_playing_page.NowPlayingPage(lambda: {"age": 0.0, "lines": [], "timers": []}, VIEW)
    assert page.start(0, bind="127.0.0.1")
    try:
        with page_probe.Browser(f"http://127.0.0.1:{page.port}/timer?k={VIEW}&of=gone", gpu=False) as b:
            until(b, "(document.getElementById('said') || {}).textContent", "No countdown is running")
    finally:
        page.stop()
