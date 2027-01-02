"""The Countdown source module (scoobiekw/MagicLumenSynth#571): a countdown to a local time drawn as
text, no unit it doesn't need, a pulse on each of the last ten seconds (scale, flash and a
Measurement a Trigger fires from), an end message at zero, in an installed font (fonts.py).
Drawn by Pillow only when its text changes; placed, coloured and pulsed by its shader."""
import datetime
import math
import os
import sys

import moderngl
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
    with pytest.raises(ValueError, match="soon"):       # and again: what it read is kept, and that it was nothing too
        parse_target("soon", D(2026, 12, 16))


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
from lumensynth import performance_marks  # noqa: E402
from lumensynth.manifest import MAX_MULTILINE  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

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


class Sender:
    """An Output's video sender that sends nowhere (senders.py's interface)."""

    def send(self, *a):
        pass

    def release(self):
        pass


def make_host(ctx, size, **kwargs):
    return Host(size, ctx=ctx, senders=lambda system, name: Sender(), **kwargs)


@pytest.fixture
def host(ctx, clock):
    with make_host(ctx, (W, H)) as h:
        yield h


def load(host, extra=(), wires=(), **params):
    params = {"target": TARGET, "font": fonts.DEFAULT, **params}
    host.load_patch({"format": 4, "instances": [{"id": "c1", "name": "Countdown 1", "module": "countdown",
                                                 "params": params}, *extra], "wires": list(wires)})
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
    at(host, clock, 70.0)                                      # once its entrance is over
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


# ---------------------------------------------------------------- the entrance, on its own

ENTRANCES = ("pulse", "spin", "pulse_spin")
FRAMES = np.linspace(0, 1, 91)          # the frames of a 1.5 s entrance at 60 a second


def test_with_no_entrance_or_a_finished_one_the_message_is_exactly_still():
    for kind in ("none", *ENTRANCES):
        for u in (1.0, 1.2, 1000.0):
            assert countdown.entrance(kind, u) == (1.0, 0.0)
    assert all(countdown.entrance("none", u) == (1.0, 0.0) for u in FRAMES)


def test_a_pulse_grows_in_overshoots_slightly_and_settles_without_turning():
    got = [countdown.entrance("pulse", u) for u in FRAMES]
    grow = np.array([g for g, _ in got])
    assert grow[0] == pytest.approx(0, abs=1e-9)
    assert 1.05 < grow.max() < 1.15 and grow[-1] == 1.0
    assert all(turn == 0 for _, turn in got)


def test_a_spin_makes_two_whole_turns_and_lands_face_on():
    got = [countdown.entrance("spin", u) for u in FRAMES[:-1]]        # before it has landed
    turn = np.array([t for _, t in got])
    assert turn[0] == 0 and turn[-1] == pytest.approx(4 * math.pi, abs=0.001)
    assert np.all(np.diff(turn) >= 0)
    assert all(grow == 1 for grow, _ in got)


@pytest.mark.parametrize("kind", ENTRANCES)
def test_an_entrance_starts_fast_lands_softly_and_never_jumps(kind):
    got = [countdown.entrance(kind, u) for u in FRAMES]
    grow = np.abs(np.diff([g for g, _ in got]))
    turn = np.abs(np.angle(np.exp(1j * np.diff([t for _, t in got]))))    # 4 pi and 0 are one angle
    assert grow.max() < 0.07 and turn.max() < 0.45                    # no jump between frames
    moved = grow / 0.07 + turn / 0.45
    assert moved[0] > 0.5 and moved[-1] < 0.01


# ---------------------------------------------------------------- lines

def test_a_message_of_several_lines_is_each_line_a_line_high():
    _, one = countdown.render("WWWW", None, 40)
    _, two = countdown.render("WWWW\nI", None, 40)
    assert two["box"][0] == one["box"][0]                             # as wide as its widest
    assert two["box"][1] == pytest.approx(2 * one["box"][1])


@pytest.mark.parametrize("align, at_", [("left", 0.0), ("center", 0.5), ("right", 1.0)])
def test_its_lines_line_up_as_align_says(align, at_):
    image, layout = countdown.render("HHHHHH\nH\nHHH", None, 40, align=align)
    pad, line = round(layout["pad"]), round(layout["box"][1] / 3)
    edges = []
    for k in range(3):
        cols = np.nonzero(image[pad + k * line:pad + (k + 1) * line].max(axis=0) > 128)[0]
        edges.append((1 - at_) * cols.min() + at_ * cols.max())
    assert max(edges) - min(edges) <= 2


def rows(image):
    """The rows of `image` where each run of drawn rows starts: its lines' tops."""
    drawn = np.concatenate([[False], image.max(axis=1) > 128])
    return np.nonzero(drawn[1:] & ~drawn[:-1])[0]


@pytest.mark.parametrize("spacing", [0.7, 1.0, 1.5, 2.0])
def test_line_spacing_is_from_one_line_to_the_next_in_line_heights(spacing):
    _, one = countdown.render("HH", None, 80)
    image, layout = countdown.render("HH\nHH\nHH", None, 80, spacing=spacing)
    line = one["box"][1]
    assert np.diff(rows(image)) == pytest.approx([spacing * line] * 2, abs=1.01)
    assert layout["box"][1] == pytest.approx(line * (1 + 2 * spacing), abs=1)     # no space after the last


def test_line_spacing_of_1_draws_what_was_drawn_before_there_was_one():
    text = "Happy\nNew\nYear"
    for args in ({}, {"oversample": 1.3}, {"most_width": 150, "most_height": 90}):
        before, was = countdown.render(text, None, 53, align="center", **args)
        after, now = countdown.render(text, None, 53, align="center", spacing=1.0, **args)
        np.testing.assert_array_equal(before, after)
        assert was == now and was["box"][1] == pytest.approx(3 * (was["box"][1] / 3))


def test_a_block_spaced_past_the_canvas_is_shrunk_to_fit_and_one_line_never_changes():
    _, tall = countdown.render("10\n10\n10", None, 100, most_width=1000, most_height=300, spacing=2.0)
    assert tall["box"][1] <= 300.5
    _, close = countdown.render("10\n10\n10", None, 100, most_width=1000, most_height=300, spacing=0.7)
    assert close["box"][1] == pytest.approx(240, rel=0.03)            # closer lines leave the letters larger
    np.testing.assert_array_equal(countdown.render("10", None, 100)[0], countdown.render("10", None, 100, spacing=2.0)[0])


def test_a_block_too_wide_or_too_tall_is_shrunk_to_fit():
    _, wide = countdown.render("W" * 200, None, 40, most_width=300, most_height=300)
    assert wide["box"][0] <= 300.5
    _, tall = countdown.render("\n".join(["10"] * 10), None, 100, most_width=1000, most_height=500)
    assert tall["box"][1] == pytest.approx(500, rel=0.03)


# ---------------------------------------------------------------- the entrance and lines, through the Host

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
CANVASES = [(320, 180), (180, 320)]         # 16:9 and a portrait one
TWO = "Happy\nNew Year"
LONG = ("Happy New Year to every one of you, wherever you are tonight, " * 2).strip()     # one line
TEN = "\n".join(f"line {k}" for k in range(10))
MESSAGES = {"two": TWO, "long": LONG, "ten": TEN}
ZERO = 60.0                                  # at()'s time of the target
LANDED = ZERO + 10                           # well after any entrance
SOFT = 0.05                                  # Mesa's software GL (CI on Linux) rounds a letter's edge up to 1/12 off


@pytest.fixture(params=CANVASES, ids=["wide", "portrait"])
def canvas(ctx, clock, request):
    with make_host(ctx, request.param, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def frame(host, clock, t):
    at(host, clock, t)
    return host.read_output("c1").copy()


def box(out):
    """(left, right, top, bottom) of what the frame shows."""
    ys, xs = np.nonzero(out[..., 3] > 0.25)
    assert len(xs), "nothing drawn"
    return xs.min(), xs.max(), ys.min(), ys.max()


def turned(angle):
    """The share of the entrance's length at which a spin has turned by `angle` (ease-out cubic)."""
    return 1 - (1 - angle / (4 * math.pi)) ** (1 / 3)


def test_its_manifest_offers_the_entrance_and_keeps_test_entrance_off_controllers():
    m = Registry().get("countdown")
    entrance = m.parameter("entrance")
    assert entrance.choices == ("none", "pulse", "spin", "pulse_spin") and entrance.default == "pulse_spin"
    assert m.parameter("entrance_length").default == 1.5
    assert m.parameter("test_entrance").type == "trigger"
    assert "test_entrance" not in performance_marks.marked(m, {})           # what a TouchOSC layout takes
    assert m.parameter("fill_message").default is True and m.parameter("fill_numbers").default is False
    assert m.version != "0.1.0"


def test_its_message_is_a_text_box_and_keeps_the_lines_typed_in_it(host, clock):
    assert Registry().get("countdown").parameter("message").multiline
    assert not Registry().get("countdown", "0.1.0").parameter("message").multiline     # released with one line
    load(host)
    assert host.apply_control_message("/lumensynth/c1/message", ["Happy\r\nNew Year"])
    assert host.graph.instances["c1"].values.targets["message"] == "Happy\nNew Year"


@pytest.mark.parametrize("message", ["W" * 255, "\n".join(["W" * (MAX_MULTILINE // 10 - 1)] * 10)], ids=["one line", "ten lines"])
def test_a_very_long_message_is_still_drawn_inside_the_canvas(canvas, clock, message):
    load(canvas, message=message, size=1.0)                          # on one line its letters are a px or two
    out = frame(canvas, clock, LANDED)
    cols = np.nonzero(out[..., 3].max(axis=0) > 0.01)[0]
    assert len(cols) and cols.min() > 0 and cols.max() < canvas.graph.size[0] - 1
    assert service(canvas).report()["error"] is None


@pytest.mark.parametrize("message", MESSAGES.values(), ids=MESSAGES)
def test_every_line_is_inside_the_canvas(canvas, clock, message):
    load(canvas, message=message, size=1.0)
    out = frame(canvas, clock, LANDED)
    w, h = canvas.graph.size
    left, right, top, bottom = box(out)
    assert left > 0 and right < w - 1 and top > 0 and bottom < h - 1
    assert service(canvas).report()["error"] is None


def test_size_is_one_lines_height_and_the_block_stands_on_its_position(canvas, clock):
    load(canvas, message="HH\nHH", size=0.1)
    out = frame(canvas, clock, LANDED)
    h = canvas.graph.size[1]
    assert service(canvas).layout["box"][1] == pytest.approx(0.2 * h, rel=0.05)
    _, _, top, bottom = box(out)
    assert abs((top + bottom) / 2 - h / 2) <= 0.02 * h


def test_line_spacing_moves_the_messages_lines_about_its_position_and_leaves_the_numbers(canvas, clock):
    heights = []
    for spacing in (0.7, 1.0, 1.8):
        load(canvas, message="HH\nHH", size=0.1, line_spacing=spacing)
        out = frame(canvas, clock, LANDED)
        _, _, top, bottom = box(out)
        h = canvas.graph.size[1]
        assert abs((top + bottom) / 2 - h / 2) <= 0.02 * h            # it still stands on its position
        heights.append(bottom - top)
    assert heights[0] < heights[1] < heights[2]
    before = frame(canvas, clock, 30.0)
    renders = service(canvas).renders
    canvas.apply_control_message("/lumensynth/c1/line_spacing", [0.7])
    np.testing.assert_array_equal(before, frame(canvas, clock, 30.0))
    assert service(canvas).renders == renders                         # nor draws them again


def test_a_patch_from_before_line_spacing_opens_with_its_lines_as_they_were(host, clock):
    p = Registry().get("countdown", "0.2.0").parameter("line_spacing")
    assert p.default == 1.0 and p.range[0] < 1 < p.range[1]
    load(host, message="Happy\nNew\nYear")
    assert host.graph.values(host.graph.instances["c1"])["line_spacing"] == 1.0


@pytest.mark.parametrize("kind", ("none", *ENTRANCES))
def test_an_empty_message_draws_nothing_whatever_the_entrance(canvas, clock, kind):
    load(canvas, entrance=kind)
    canvas.graph.instances["c1"].values.targets["message"] = ""    # a control can't set "", a patch can't either
    for t in (ZERO, ZERO + 0.2, LANDED):
        assert frame(canvas, clock, t)[..., 3].max() == 0
    assert service(canvas).report()["error"] is None


@pytest.mark.parametrize("message", MESSAGES.values(), ids=MESSAGES)
@pytest.mark.parametrize("kind", ENTRANCES)
def test_once_landed_it_is_drawn_exactly_as_with_no_entrance(canvas, clock, kind, message):
    load(canvas, message=message, entrance="none")
    still = frame(canvas, clock, LANDED)
    assert still[..., 3].max() > 0.3
    load(canvas, message=message, entrance=kind)
    for t in (ZERO + 1.5, ZERO + 1.6, LANDED):
        np.testing.assert_array_equal(frame(canvas, clock, t), still)


@pytest.mark.parametrize("kind", ENTRANCES)
def test_it_lands_without_a_snap(canvas, clock, kind):
    load(canvas, message=TWO, entrance=kind)
    landed = frame(canvas, clock, ZERO + 1.5)
    nearly = frame(canvas, clock, ZERO + 1.5 - 1 / 60)
    assert np.abs(nearly - landed).max() < 0.1 + SOFT


def test_the_length_is_how_long_the_entrance_takes(canvas, clock):
    load(canvas, message=TWO, entrance="pulse", entrance_length=3.0)
    still = frame(canvas, clock, LANDED)
    assert np.abs(frame(canvas, clock, ZERO + 1.7) - still).max() > 0.3
    np.testing.assert_array_equal(frame(canvas, clock, ZERO + 3.0), still)


def test_a_pulse_entrance_grows_the_message_in_and_overshoots(canvas, clock):
    load(canvas, message=TWO, entrance="pulse")
    start = frame(canvas, clock, ZERO + 0.03)
    peak = frame(canvas, clock, ZERO + 0.87)                        # ease-out-back's peak, u = 0.58
    still = frame(canvas, clock, LANDED)

    def width(out):
        left, right, _, _ = box(out)
        return right - left
    assert width(start) < 0.35 * width(still)
    assert 1.03 * width(still) < width(peak) < 1.15 * width(still)


def test_the_entrance_goes_by_the_time_since_zero_not_by_when_the_patch_opened(canvas, clock):
    load(canvas, message=TWO)
    for t in (ZERO - 1, ZERO - 0.5, ZERO, ZERO + 0.2):
        at(canvas, clock, t)
    ran = frame(canvas, clock, ZERO + 0.4)
    load(canvas, message=TWO)                                        # opened in the middle of it
    np.testing.assert_array_equal(frame(canvas, clock, ZERO + 0.4), ran)
    load(canvas, message=TWO)                                        # opened after: settled
    opened = frame(canvas, clock, LANDED)
    load(canvas, message=TWO, entrance="none")
    np.testing.assert_array_equal(opened, frame(canvas, clock, LANDED))


@pytest.mark.parametrize("message", ["LLL", "LLLLLL\nLL"])
def test_the_back_of_a_spin_shows_the_message_mirrored(canvas, clock, message):
    load(canvas, message=message, entrance="spin")
    back = frame(canvas, clock, ZERO + 1.5 * turned(math.pi))
    still = frame(canvas, clock, LANDED)
    np.testing.assert_allclose(back, still[:, ::-1], atol=0.05 + SOFT)      # half a turn: no perspective
    assert np.abs(back - still).max() > 0.5


def test_a_spin_turns_about_the_text_blocks_upright_middle_line(canvas, clock):
    load(canvas, message="LLL", entrance="spin", align="left", offset_x=-0.8, size=0.15)
    back = frame(canvas, clock, ZERO + 1.5 * turned(math.pi))
    still = frame(canvas, clock, LANDED)
    # left aligned: the box starts at its position, so its middle line is half the box further on
    middle = (0.5 - 0.4) * canvas.graph.size[0] + service(canvas).layout["box"][0] / 2
    left, right, top, bottom = box(still)
    mirrored = 2 * middle - right - 1, 2 * middle - left - 1, top, bottom
    assert np.abs(np.array(box(back)) - np.array(mirrored)).max() <= 1.5


def test_a_spin_has_real_perspective(canvas, clock):
    load(canvas, message="HHHHHHHH", entrance="spin", size=0.2)
    out = frame(canvas, clock, ZERO + 1.5 * turned(math.pi / 3))
    still = frame(canvas, clock, LANDED)
    left, right, _, _ = box(out)
    wide = still[..., 3].max(axis=0) > 0.25
    assert right - left < 0.75 * np.ptp(np.nonzero(wide)[0])         # foreshortened

    def height(cols):
        rows = np.nonzero(out[:, cols, 3].max(axis=1) > 0.25)[0]
        return rows.max() - rows.min()
    sides = height(slice(left, left + 3)), height(slice(right - 2, right + 1))
    assert max(sides) > 1.2 * min(sides)                             # the near side looms


@pytest.mark.parametrize("kind", ["spin", "pulse_spin"])
def test_a_flip_keeps_a_tall_block_on_the_canvas(canvas, clock, kind):
    load(canvas, message=TEN, size=0.2, entrance=kind)
    for k in range(91):                                              # the whole entrance at 60 fps
        alpha = frame(canvas, clock, ZERO + k / 60)[..., 3]
        assert max(alpha[0].max(), alpha[-1].max()) <= 0.25, f"frame {k}"


def test_edge_on_the_message_all_but_vanishes(canvas, clock):
    load(canvas, message=TWO, entrance="spin")
    edge = frame(canvas, clock, ZERO + 1.5 * turned(math.pi / 2))
    still = frame(canvas, clock, LANDED)
    assert np.isfinite(edge).all()
    assert edge[..., 3].sum() < 0.05 * still[..., 3].sum()


@pytest.mark.parametrize("message", MESSAGES.values(), ids=MESSAGES)
def test_all_the_way_through_an_entrance_it_draws_sound_pixels(canvas, clock, message):
    load(canvas, message=message, size=1.0)
    for k in range(0, 100, 7):
        out = frame(canvas, clock, ZERO + k / 60)
        assert np.isfinite(out).all() and out[..., 3].min() >= 0 and out[..., 3].max() <= 1 + 1e-3
        assert service(canvas).report()["error"] is None


# ---------------------------------------------------------------- Test entrance

OUT = {"id": "o1", "name": "Out", "module": "video_out", "params": {}}
TO_OUT = {"from": ["c1", "picture"], "to": ["o1", "picture"]}


def press(host):
    assert host.apply_control_message("/lumensynth/c1/test_entrance", [])


def text(host):
    return service(host).state["text"]


def test_test_entrance_plays_the_message_then_goes_back_to_the_count(canvas, clock):
    load(canvas, message=TWO)
    at(canvas, clock, 10.0)
    assert text(canvas) == "50"
    press(canvas)
    at(canvas, clock, 10.1)
    assert text(canvas) == TWO
    start = frame(canvas, clock, 10.13)                              # its entrance, from the press
    pressed = 10.1                                                   # the frame the press landed on
    landed = frame(canvas, clock, pressed + 1.5 + 2.9)
    assert text(canvas) == TWO
    assert np.abs(start - landed).max() > 0.3
    at(canvas, clock, pressed + 1.5 + 3.1)
    assert text(canvas) == "46"
    load(canvas, message=TWO, entrance="none")
    np.testing.assert_array_equal(landed, frame(canvas, clock, LANDED))


def test_a_second_press_starts_the_test_again(host, clock):
    load(host)
    at(host, clock, 1.0)
    press(host)
    at(host, clock, 1.1)
    press(host)
    at(host, clock, 4.0)
    at(host, clock, 4.0 + 4.4)                                        # 1.5 + 3 s after the second
    assert text(host) == "Happy New Year"
    at(host, clock, 4.0 + 4.6)
    assert text(host) != "Happy New Year"


def test_a_test_leaves_the_measurements_to_the_real_clock(host, clock):
    load(host)
    at(host, clock, 52.0)                                             # 8 s left: a pulse
    press(host)
    at(host, clock, 52.01)
    assert text(host) == "Happy New Year"
    assert measures(host) == {"remaining": pytest.approx(7.99, abs=0.01), "pulse": 1, "ended": 0}
    at(host, clock, 52.6)
    assert measures(host)["pulse"] == 0 and measures(host)["ended"] == 0


def test_test_entrance_does_nothing_while_the_countdown_is_on_air(host, clock):
    load(host, extra=[OUT], wires=[TO_OUT])
    at(host, clock, 10.0)
    press(host)
    at(host, clock, 10.1)
    assert text(host) == "50"
    host.apply_edits([{"op": "remove_wire", "to": ["o1", "picture"]}])
    at(host, clock, 10.2)
    assert text(host) == "50"                                        # nor later: the press isn't kept


def test_a_test_ends_at_once_when_the_countdown_goes_on_air(host, clock):
    load(host, extra=[OUT])
    at(host, clock, 10.0)
    press(host)
    at(host, clock, 10.1)
    assert text(host) == "Happy New Year"
    host.apply_edits([{"op": "add_wire", **TO_OUT}])
    at(host, clock, 10.2)
    assert text(host) == "50"
    host.apply_edits([{"op": "remove_wire", "to": ["o1", "picture"]}])
    at(host, clock, 10.3)
    assert text(host) == "50"                                        # and doesn't come back


def test_the_real_zero_takes_over_from_a_test(canvas, clock):
    load(canvas, message=TWO)
    at(canvas, clock, ZERO - 1.0)
    press(canvas)
    at(canvas, clock, ZERO - 0.9)
    ran = frame(canvas, clock, ZERO + 0.4)                            # the entrance from zero
    load(canvas, message=TWO)
    np.testing.assert_array_equal(frame(canvas, clock, ZERO + 0.4), ran)
    at(canvas, clock, ZERO + 20)
    assert text(canvas) == TWO


def test_a_test_carries_on_over_a_live_edit_and_never_plays_again_by_itself(host, clock):
    load(host)
    at(host, clock, 10.0)
    press(host)
    at(host, clock, 10.1)
    host.apply_edits([{"op": "add_instance", "instance": {"id": "s1", "module": "solid"}}])
    at(host, clock, 10.2)
    assert text(host) == "Happy New Year"
    at(host, clock, 20.0)
    assert text(host) == "40"
    host.apply_edits([{"op": "remove_instance", "id": "s1"}])
    at(host, clock, 20.1)
    assert text(host) == "40"
    load(host)                                                        # a patch opened afresh
    at(host, clock, 20.2)
    assert text(host) == "40"


# ---------------------------------------------------------------- a picture in the letters

def swatch(**params):
    return {"id": "p1", "name": "P", "module": "swatch", "params": params}


def into(host, clock, source, t=LANDED, **params):
    """A frame of the countdown with `source` wired into its Picture."""
    params = {"size": 0.3, "message": "HH", "entrance": "none", "pulse_flash": False, "pulse_scale": False, **params}
    load(host, extra=[source], wires=[{"from": [source["id"], "picture"], "to": ["c1", "picture"]}], **params)
    return frame(host, clock, t)


def letters(out):
    """The colours of the pixels the letters fill whole."""
    solid = out[..., 3] > 0.99
    assert solid.sum() > 20
    return out[solid][:, :3]


@pytest.mark.parametrize("red, alpha", [(1, 1.0), (1, 0.5), (0, 0.0)], ids=["opaque", "half", "clear"])
def test_the_picture_fills_the_message_laid_over_color(canvas, clock, red, alpha):
    out = into(canvas, clock, swatch(r=red, g=0, b=0, a=alpha), color="#008000")     # linear (0, .2159, 0)
    want = np.array([red, 0, 0]) * alpha + np.array([0, 0.2158605, 0]) * (1 - alpha)    # premultiplied, over
    got = letters(out)
    np.testing.assert_allclose(got, np.broadcast_to(want, got.shape), atol=0.01)


def test_with_nothing_wired_the_letters_show_color(canvas, clock):
    load(canvas, message="HH", size=0.3, color="#ff0000", entrance="none")
    got = letters(frame(canvas, clock, LANDED))
    np.testing.assert_allclose(got, np.broadcast_to([1, 0, 0], got.shape), atol=0.01)


def test_fill_message_off_leaves_the_message_in_color(canvas, clock):
    out = into(canvas, clock, swatch(r=1, g=0, b=0), fill_message=False, fill_numbers=True, color="#0000ff")
    assert letters(out)[:, 0].max() < 0.01 and letters(out)[:, 2].min() > 0.99


def test_the_numbers_are_filled_only_when_fill_numbers_is_on(canvas, clock):
    plain = into(canvas, clock, swatch(r=1, g=0, b=0), t=10.0, color="#0000ff")
    assert letters(plain)[:, 0].max() < 0.01
    filled = into(canvas, clock, swatch(r=1, g=0, b=0), t=10.0, color="#0000ff", fill_numbers=True)
    assert letters(filled)[:, 0].min() > 0.99


@pytest.mark.parametrize("message", [TWO, TEN, "HHHHHHHHHHHHHH"], ids=["two", "ten", "wide"])
def test_the_picture_is_fitted_to_the_text_blocks_box_cropped_never_stretched(canvas, clock, message):
    out = into(canvas, clock, {"id": "p1", "name": "P", "module": "testcard", "params": {}}, message=message, size=0.4)
    w, h = canvas.graph.size
    bw, bh = service(canvas).layout["box"]
    zoom = max(bw / w, bh / h)                                          # box px per picture px: it covers the box
    ys, xs = np.nonzero(out[..., 3] > 0.5)
    fill = out[ys, xs, :3] / out[ys, xs, 3:]                            # premultiplied: the letters' own color
    px = w / 2 + (xs + 0.5 - w / 2) / zoom                              # where in the picture each letter pixel is
    py = h / 2 + (ys + 0.5 - h / 2) / zoom
    disc = np.hypot(px - 0.35 * w, py - 0.5 * h) < 0.2 * h + 2
    assert (~disc).sum() > 20

    def linear(c):
        return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    np.testing.assert_allclose(fill[~disc, 0], linear(px / w)[~disc], atol=0.02)
    np.testing.assert_allclose(fill[~disc, 1], linear(1 - py / h)[~disc], atol=0.02)


def test_the_picture_turns_with_the_text(canvas, clock):
    source = {"id": "p1", "name": "P", "module": "testcard", "params": {}}
    back = into(canvas, clock, source, t=ZERO + 1.5 * turned(math.pi), entrance="spin", message="LLL")
    still = into(canvas, clock, source, entrance="none", message="LLL")
    np.testing.assert_allclose(back, still[:, ::-1], atol=0.05 + SOFT)


def test_a_bypassed_countdown_gives_nothing_even_with_a_picture_wired(canvas, clock):
    into(canvas, clock, swatch(r=1, g=0, b=0))
    canvas.apply_control_message("/lumensynth/c1/bypass", [1])
    assert frame(canvas, clock, LANDED + 1)[..., 3].max() == 0


def test_the_picture_is_not_its_main_input_so_it_stays_a_source():
    m = Registry().get("countdown")
    assert [p.id for p in m.inputs] == ["picture"] and m.inputs[0].kind == "picture"
    assert node_graph.category(m) == "Sources"
    assert node_graph.main_ports(m) == (None, "picture")             # nothing to insert on a wire


# ---------------------------------------------------------------- a patch made with the released 0.1.0

def pinned(host, **params):
    """A patch pinned to Countdown 0.1.0 (modules/countdown_0_1_0), which has no entrance or Picture."""
    params = {"target": TARGET, "font": fonts.DEFAULT, **params}
    host.load_patch({"format": 4, "instances": [{"id": "c1", "name": "Countdown 1", "module": "countdown",
                                                 "version": "0.1.0", "params": params}]})
    host.watch(["c1"])
    return host


def sound(host):
    """The pinned instance opened as it was saved, with nothing wrong to report."""
    assert host.patch()["instances"][0]["version"] == "0.1.0"
    return host.graph.instances["c1"].error is None and service(host).report()["error"] is None


def test_a_new_countdown_is_0_2_0(host):
    load(host)
    assert host.patch()["instances"][0]["version"] == "0.2.0"


def test_a_patch_pinned_to_0_1_0_draws_its_numbers_as_it_did(host, clock):
    params = {"size": 0.3, "align": "left", "offset_x": -0.6, "offset_y": 0.2, "opacity": 0.5,
              "color": "#ff8000", "pulse_scale": False}
    pinned(host, **params)
    at(host, clock, 25.0)
    assert sound(host)
    np.testing.assert_allclose(host.read_output("c1"), placed("35", params), atol=0.02)


@pytest.mark.parametrize("t", [25.0, 51.06, 51.5], ids=["calm", "peak", "after"])
def test_a_patch_pinned_to_0_1_0_samples_its_text_without_mipmaps(host, clock, t):
    pinned(host)
    at(host, clock, t)
    assert sound(host)
    assert service(host).texture.filter == (moderngl.LINEAR, moderngl.LINEAR)    # they would soften it
    assert service(host).texture.anisotropy == 1.0
    assert measures(host)["pulse"] in (0.0, 1.0)


def test_a_patch_pinned_to_0_1_0_shows_its_message_at_once_with_new_lines_as_spaces(canvas, clock):
    params = {"size": 0.3, "align": "left", "offset_x": -0.6, "offset_y": 0.2, "opacity": 0.5,
              "color": "#ff8000", "pulse_scale": False}
    pinned(canvas, message="Happy\nNew Year", **params)
    first = frame(canvas, clock, ZERO + 0.05)                    # 0.2.0 would be arriving still
    assert sound(canvas)
    np.testing.assert_array_equal(first, frame(canvas, clock, LANDED))
    pinned(canvas, message="Happy New Year", **params)
    np.testing.assert_array_equal(first, frame(canvas, clock, LANDED))
    assert not canvas.apply_control_message("/lumensynth/c1/test_entrance", [])


def test_a_live_edit_leaves_no_texture_behind(host, clock, monkeypatch):
    """The one the new graph's warm-up drew is released as it takes the old one's over."""
    load(host)
    at(host, clock, 0)
    kept, made = service(host).texture, []
    upload = countdown.CountdownService._upload

    def spied(self, *args, **kwargs):
        upload(self, *args, **kwargs)
        made.append(self.texture)
    monkeypatch.setattr(countdown.CountdownService, "_upload", spied)
    host.add_instance({"id": "other", "module": "pattern"})
    assert service(host).texture is kept
    assert all(type(t.mglo).__name__ == "InvalidObject" for t in made if t is not kept)
