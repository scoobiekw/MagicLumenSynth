"""The Countdown source module (scoobiekw/MagicLumenSynth#571): a countdown to a local time drawn as
text, no unit it doesn't need, a pulse on each of the last ten seconds (scale, flash and a
Measurement a Trigger fires from), an end message at zero, in an installed font (fonts.py).
Drawn by Pillow only when its text changes; placed, coloured and pulsed by its shader."""
import datetime
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import countdown  # noqa: E402
from lumensynth import fonts  # noqa: E402
from lumensynth.countdown import envelope  # noqa: E402
from lumensynth.countdown import parse_target  # noqa: E402
from lumensynth.countdown import shown  # noqa: E402

D = datetime.datetime


# ---------------------------------------------------------------- what it shows

@pytest.mark.parametrize("remaining, text", [
    (2 * 86400 + 3 * 3600 + 4 * 60 + 5, "2d 03:04:05"),
    (86400, "1d 00:00:00"),
    (86399.5, "1d 00:00:00"),              # rounded up: 86400
    (86399, "23:59:59"),
    (3600, "1:00:00"),
    (3599.2, "1:00:00"),
    (3599, "59:59"),
    (600, "10:00"),
    (599, "9:59"),
    (60, "1:00"),
    (59.01, "1:00"),
    (59, "59"),
    (10, "10"),
    (9.5, "10"),
    (0.001, "1"),
])
def test_it_shows_no_unit_it_does_not_need_and_rounds_up(remaining, text):
    assert shown(remaining) == text


def test_at_and_after_zero_it_shows_nothing_so_the_message_takes_over():
    assert shown(0) is None and shown(-5) is None


# ---------------------------------------------------------------- its target

def test_new_year_is_the_coming_first_of_january_and_holds_through_the_night():
    assert parse_target("new_year", D(2026, 12, 15, 20, 0)) == D(2027, 1, 1)
    assert parse_target("New Year", D(2026, 12, 31, 23, 59, 50)) == D(2027, 1, 1)
    assert parse_target("new_year", D(2027, 1, 1, 0, 0, 5)) == D(2027, 1, 1)        # the message holds
    assert parse_target("new_year", D(2027, 1, 1, 11, 59)) == D(2027, 1, 1)
    assert parse_target("new_year", D(2027, 1, 1, 12, 1)) == D(2028, 1, 1)          # then moves on


def test_a_date_and_time_is_that_moment_as_a_datetime_local_input_or_typing_writes_it():
    now = D(2026, 12, 15, 12, 0)
    assert parse_target("2026-12-31 23:59:30", now) == D(2026, 12, 31, 23, 59, 30)
    assert parse_target("2026-12-31T23:59", now) == D(2026, 12, 31, 23, 59)
    assert parse_target(" 2026-12-31T23:59:30 ", now) == D(2026, 12, 31, 23, 59, 30)
    assert parse_target("2026-01-01 00:00", now) == D(2026, 1, 1)                   # past: held for good


def test_a_time_of_day_is_todays_until_it_is_more_than_twelve_hours_past():
    assert parse_target("23:00", D(2026, 12, 15, 22, 0)) == D(2026, 12, 15, 23, 0)
    assert parse_target("00:00", D(2026, 12, 15, 23, 0)) == D(2026, 12, 16, 0, 0)
    assert parse_target("22:00:30", D(2026, 12, 15, 22, 1)) == D(2026, 12, 15, 22, 0, 30)   # the message holds


def test_a_target_that_is_no_time_says_so():
    with pytest.raises(ValueError, match="isn't a time"):
        parse_target("soon", D(2026, 12, 15))


# ---------------------------------------------------------------- the pulses

def test_there_are_ten_pulses_one_as_each_of_the_last_ten_seconds_appears():
    steps = np.arange(15.0, -0.5, -0.01)
    env = np.array([envelope(r, 0.5) for r in steps])
    rises = [round(float(steps[i]), 2) for i in range(1, len(env)) if env[i - 1] < 0.5 <= env[i]]
    assert len(rises) == 10
    assert rises[0] == pytest.approx(9.96, abs=0.02) and rises[-1] == pytest.approx(0.96, abs=0.02)
    assert env.max() == pytest.approx(1.0, abs=0.05)
    assert envelope(10.0, 0.5) == 0 and envelope(11.0, 0.5) == 0         # starts as 10 appears, not before
    assert envelope(10.5, 0.5) == 0                                     # 11 shows: no pulse
    assert envelope(9.4, 0.5) == 0                                      # each lasts pulse_length


# ---------------------------------------------------------------- fonts

def test_a_face_is_named_by_its_family_and_style_unless_regular():
    assert fonts.face_name("Arial", "Regular") == "Arial"
    assert fonts.face_name("Arial", "Bold") == "Arial Bold"
    assert fonts.face_name("Segoe UI", "Semibold") == "Segoe UI Semibold"


def test_each_platform_has_its_font_folders_per_user_ones_included():
    win = fonts.folders("win32", {"WINDIR": r"C:\Windows", "LOCALAPPDATA": r"C:\Users\a\AppData\Local"})
    assert win == [os.path.join(r"C:\Windows", "Fonts"), os.path.join(r"C:\Users\a\AppData\Local", "Microsoft", "Windows", "Fonts")]
    mac = fonts.folders("darwin", {"HOME": "/Users/a"})
    assert "/System/Library/Fonts" in mac and "/Library/Fonts" in mac and os.path.join("/Users/a", "Library", "Fonts") in mac
    assert "/usr/share/fonts" in fonts.folders("linux", {"HOME": "/home/a"})


def test_the_font_list_is_the_systems_real_fonts():
    found = fonts.Fonts()
    names = found.names(wait=True)
    assert names[0] == fonts.DEFAULT
    if not fonts.files(found.dirs):
        pytest.skip("no fonts installed here")
    assert len(names) > 1
    path, index = found.find(names[1])
    assert os.path.isfile(path) and index >= 0
    if sys.platform.startswith("win") or sys.platform == "darwin":
        assert "Arial" in names and found.find("arial bold") is not None


def test_a_font_that_is_not_installed_is_none_and_draws_in_the_default():
    found = fonts.Fonts([])
    assert found.names(wait=True) == [fonts.DEFAULT]
    assert found.find("No Such Font") is None
    image, layout = countdown.render("10", None, 40)
    assert image.max() == 255 and layout["box"][1] > 30


def test_digits_of_equal_advance_draw_the_same_box_so_the_text_never_jumps():
    _, a = countdown.render("10", None, 80)
    _, b = countdown.render("18", None, 80)
    assert a["box"] == b["box"]


# ---------------------------------------------------------------- the module, through the Host

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402

W, H = 160, 90
NOW = D(2026, 12, 31, 23, 58).timestamp()
TARGET = "2026-12-31 23:59:00"            # a minute from NOW


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def clock(monkeypatch):
    t = [NOW]
    monkeypatch.setattr(countdown.CountdownService, "clock", staticmethod(lambda: t[0]))
    return t


@pytest.fixture
def host(ctx, clock):
    with Host((W, H), ctx=ctx) as h:
        yield h


def load(host, extra=(), **params):
    params = {"target": TARGET, "font": fonts.DEFAULT, **params}
    host.load_patch({"format": 4, "instances": [{"id": "c1", "name": "Countdown 1", "module": "countdown",
                                                 "params": params}, *extra], "wires": []})
    host.watch(["c1"])


def service(host):
    return next(s for s in host.graph.instances["c1"].services if isinstance(s, countdown.CountdownService))


def at(host, clock, t):
    clock[0] = NOW + t
    host.set_time(t)
    host.run_frame()


def measures(host):
    host.set_time(host.time)
    return {m["name"].split("/")[1]: m["value"] for m in host.measures() if m["name"].startswith("Countdown 1/")}


def test_it_counts_down_then_shows_the_message_and_publishes_remaining_and_ended(host, clock):
    load(host)
    at(host, clock, 0.0)
    assert service(host).state["text"] == "1:00"
    assert measures(host) == {"remaining": pytest.approx(60), "pulse": 0, "ended": 0}
    at(host, clock, 0.5)
    assert service(host).state["text"] == "1:00"        # 59.5 s rounds up
    at(host, clock, 1.0)
    assert service(host).state["text"] == "59"
    at(host, clock, 59.5)
    assert service(host).state["text"] == "1"
    at(host, clock, 60.0)
    assert service(host).state["text"] == "Happy New Year"
    assert measures(host) == {"remaining": 0, "pulse": 0, "ended": 1}
    assert host.measured.clocked("Countdown 1/pulse")
    assert service(host).report()["status"].startswith("Reached Thu 31 Dec 2026 23:59:00")


def test_it_draws_its_text_only_when_that_changes(host, clock):
    load(host)
    at(host, clock, 10.0)
    drawn = service(host).renders
    for k in range(1, 10):
        at(host, clock, 10.0 + k * 0.09)
    assert service(host).renders == drawn
    at(host, clock, 11.0)
    assert service(host).renders == drawn + 1


def test_its_pulse_fires_a_trigger_ten_times_and_ended_once(host, clock):
    feedback = {"id": "f1", "name": "Feedback 1", "module": "feedback", "params": {}}
    load(host, extra=[feedback])
    host.apply_control_message("/lumensynth/measure/trigger/add", ["Countdown 1/pulse", "/lumensynth/f1/reset"])
    host.apply_control_message("/lumensynth/measure/trigger/add", ["Countdown 1/ended", "/lumensynth/f1/freeze"])
    f1 = host.graph.instances["f1"]
    reset0, freeze0 = host.graph.values(f1)["reset"], host.graph.values(f1)["freeze"]
    t = 40.0
    while t < 62:
        at(host, clock, t)
        t = round(t + 1 / 30, 4)
    values = host.graph.values(host.graph.instances["f1"])
    assert values["reset"] - reset0 == 10
    assert values["freeze"] - freeze0 == 1


def test_pulse_trigger_off_keeps_its_pulse_at_zero(host, clock):
    load(host, pulse_trigger=False)
    at(host, clock, 50.05)
    assert service(host).state["envelope"] > 0.3
    assert measures(host)["pulse"] == 0


def placed(text, params):
    """The reference: the text drawn by countdown.render, placed as the shader places it, sampled
    at the canvas's pixel centres with bilinear filtering, coloured; (H, W, 4) top row first."""
    px = params["size"] * H
    image, layout = countdown.render(text, None, px, 1.0, most_width=countdown.FIT * W)
    cov = image.astype(np.float64) / 255
    bw, bh = layout["box"]
    align = ["left", "center", "right"].index(params["align"])
    ax, ay = (0.5 + 0.5 * params["offset_x"]) * W, (0.5 - 0.5 * params["offset_y"]) * H
    ox, oy = ax - 0.5 * align * bw, ay - 0.5 * bh
    ys, xs = np.mgrid[0:H, 0:W] + 0.5
    tx, ty = xs - ox + layout["pad"] - 0.5, ys - oy + layout["pad"] - 0.5     # texel-centre coordinates
    th, tw = cov.shape
    inside = (tx >= -0.5) & (tx <= tw - 0.5) & (ty >= -0.5) & (ty <= th - 0.5)
    x0, y0 = np.floor(tx).astype(int), np.floor(ty).astype(int)
    fx, fy = tx - x0, ty - y0

    def tap(y, x):
        return cov[np.clip(y, 0, th - 1), np.clip(x, 0, tw - 1)]
    a = ((1 - fx) * (1 - fy) * tap(y0, x0) + fx * (1 - fy) * tap(y0, x0 + 1)
         + (1 - fx) * fy * tap(y0 + 1, x0) + fx * fy * tap(y0 + 1, x0 + 1))
    a = np.where(inside, a, 0.0) * params["opacity"]
    rgb = np.array([1.0, 0.2158605, 0.0])                     # #ff8000, linear
    return np.dstack([a[..., None] * rgb, a])


def test_it_draws_its_text_where_and_as_its_reference_does(host, clock):
    params = {"size": 0.3, "align": "left", "offset_x": -0.6, "offset_y": 0.2, "opacity": 0.5,
              "color": "#ff8000", "pulse_scale": False}
    load(host, **params)
    at(host, clock, 25.0)                                      # 35 s left, no pulse
    got = host.read_output("c1")
    want = placed("35", params)
    assert got[..., 3].max() == pytest.approx(0.5, abs=0.01)   # the text is there, at its opacity
    np.testing.assert_allclose(got, want, atol=0.02)
    assert np.abs(got - want).mean() < 0.002


def test_a_pulse_grows_and_brightens_the_numbers(host, clock):
    load(host)
    at(host, clock, 51.5)                                      # 8.5 s left, 9 shows: between pulses
    calm = host.read_output("c1")
    at(host, clock, 51.06)                                     # 8.94 s left, 9 shows: at its pulse's peak
    peak = host.read_output("c1")
    assert (peak[..., 3] > 0.5).sum() > 1.3 * (calm[..., 3] > 0.5).sum()    # grown
    assert peak[..., 0].max() > 1.2 and calm[..., 0].max() <= 1.0 + 1e-3


def test_the_message_is_transparent_round_its_text_and_fits_the_canvas(host, clock):
    load(host, size=0.5)
    at(host, clock, 61.0)
    out = host.read_output("c1")
    assert out[0, 0, 3] == 0 and out[-1, -1, 3] == 0
    cols = np.nonzero(out[..., 3].max(axis=0) > 0.05)[0]
    assert cols.min() > 0 and cols.max() < W - 1                # fitted inside, not cut off


def test_a_target_that_is_no_time_shows_nothing_and_says_why(host, clock):
    load(host, target="soon")
    at(host, clock, 0.0)
    assert host.read_output("c1")[..., 3].max() == 0
    assert "isn't a time" in service(host).report()["error"]


def test_the_add_menu_lists_countdown_under_sources(host):
    load(host)
    shown_ = node_graph.describe(host)
    sources = next(g for g in shown_["menu"] if g["label"] == "Sources")
    assert any(i.get("module") == "countdown" and i["label"] == "Countdown" for i in sources["items"])


def test_its_pulse_fires_all_ten_even_at_a_low_frame_rate_and_the_shortest_pulse(host, clock):
    feedback = {"id": "f1", "name": "Feedback 1", "module": "feedback", "params": {}}
    load(host, extra=[feedback], pulse_length=0.1)
    host.apply_control_message("/lumensynth/measure/trigger/add", ["Countdown 1/pulse", "/lumensynth/f1/reset"])
    f1 = host.graph.instances["f1"]
    reset0 = host.graph.values(f1)["reset"]
    t = 45.013
    while t < 62:                                              # 4 fps, landing late in each second's pulse
        at(host, clock, t)
        t = round(t + 0.25, 4)
    assert host.graph.values(f1)["reset"] - reset0 == 10


def test_a_message_with_newlines_draws_on_one_line(host, clock):
    load(host, message="Happy\nNew Year")
    at(host, clock, 61.0)
    assert host.read_output("c1")[..., 3].max() > 0.5
    assert service(host).report()["error"] is None


def test_size_is_the_line_height_and_a_huge_line_is_drawn_no_taller_than_most_px():
    _, layout = countdown.render("10", None, 200)
    assert layout["box"][1] == pytest.approx(200, rel=0.03)
    image, layout = countdown.render("10", None, 2000, oversample=1.3)
    assert image.shape[0] <= countdown.MOST_PX * (1 + 2 * countdown.PAD) + 4
    assert layout["oversample"] == pytest.approx(countdown.MOST_PX / 2000)
    assert layout["box"][1] == pytest.approx(2000, rel=0.03)


def test_the_numbers_leave_room_to_grow_in_a_pulse(host, clock):
    load(host, size=1.0, bump=1.0)
    at(host, clock, 50.06)                                     # 10 at its pulse's peak: twice as large
    cols = np.nonzero(host.read_output("c1")[..., 3].max(axis=0) > 0.05)[0]
    assert cols.min() > 0 and cols.max() < W - 1
