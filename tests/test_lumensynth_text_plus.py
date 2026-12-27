"""The TextPlus source module (lumensynth/text_plus.py): several lines of text with simple rich-text
markup (**bold**, *italic*, __underline__, [colour]...[/], # headings) over a transparent canvas,
drawn by Pillow only when it changes, in an installed font (fonts.py). The GL tests skip without
an OpenGL 3.3 context."""
import os
import sys
import threading

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import fonts  # noqa: E402
from lumensynth import text_plus  # noqa: E402
from lumensynth.text_plus import Run  # noqa: E402
from lumensynth.text_plus import parse  # noqa: E402

WHITE, RED = (255, 255, 255), (255, 0, 0)


def runs(line):
    (only,) = parse(line)
    return list(only.runs)


# ---------------------------------------------------------------- the markup
def test_text_without_markup_is_one_plain_run_a_line():
    a, blank, b = parse("one two\n\nthree")
    assert a.runs == (Run("one two"),) and b.runs == (Run("three"),) and blank.runs == ()
    assert a.scale == 1.0


@pytest.mark.parametrize("line, want", [
    ("a **big** day", [Run("a "), Run("big", bold=True), Run(" day")]),
    ("*lean*", [Run("lean", italic=True)]),
    ("__under__", [Run("under", underline=True)]),
    ("***both***", [Run("both", bold=True, italic=True)]),
    ("**a *b* c**", [Run("a ", bold=True), Run("b", bold=True, italic=True), Run(" c", bold=True)]),
    ("[red]stop[/] go", [Run("stop", color=RED), Run(" go")]),
    ("[#f00]a[/]", [Run("a", color=RED)]),
    ("[white]a [red]b[/] c[/]", [Run("a ", color=WHITE), Run("b", color=RED), Run(" c", color=WHITE)]),
])
def test_markup_styles_what_it_wraps(line, want):
    assert runs(line) == want


@pytest.mark.parametrize("line", [
    "5 * 3 * 2", "a ** b", "**open", "open__", "[DJ] set", "[red]never closed", "closed only[/]",
    "****", "[]", "#hashtag", "a # b",
])
def test_what_isnt_a_pair_is_drawn_as_typed(line):
    assert runs(line) == [Run(line)]


def test_a_backslash_draws_the_mark_itself():
    assert runs(r"\*not\* \[red]a\[/] \\ \# x") == [Run(r"*not* [red]a[/] \ # x")]
    assert runs(r"\# not a heading") == [Run("# not a heading")]
    assert runs(r"C:\temp") == [Run(r"C:\temp")]


def test_hashes_before_a_line_make_it_bigger():
    big, medium, plain = parse("# Big\n## Medium\nplain")
    assert (big.scale, medium.scale, plain.scale) == (text_plus.HEADINGS["#"], text_plus.HEADINGS["##"], 1.0)
    assert big.runs == (Run("Big"),) and medium.runs == (Run("Medium"),)


# ---------------------------------------------------------------- drawing
def draw(text, px=40, color=WHITE, align="left", spacing=1.0, most=(4000, 4000)):
    return text_plus.render(parse(text), {}, px, color, align, spacing, most)


def ink(image):
    return image[..., 3].astype(float).sum()


def inked_columns(image):
    cols = np.nonzero(image[..., 3].max(axis=0) > 128)[0]
    return cols.min(), cols.max()


def inked_bands(image):
    """The runs of rows with ink, top down: one a line of text without descenders."""
    rows = image[..., 3].max(axis=1) > 128
    return [i for i in range(len(rows)) if rows[i] and (i == 0 or not rows[i - 1])]


def test_each_line_is_drawn_below_the_last():
    one, layout1 = draw("HI")
    three, layout3 = draw("HI\nHI\nHI")
    assert len(inked_bands(one)) == 1 and len(inked_bands(three)) == 3
    assert layout1["box"][1] == pytest.approx(40, rel=0.05)         # size is a line's height
    assert layout3["box"][1] == pytest.approx(3 * layout1["box"][1], rel=0.05)
    assert draw("HI\nHI", spacing=2.0)[1]["box"][1] == pytest.approx(3 * layout1["box"][1], rel=0.05)


def test_a_shorter_line_sits_where_align_says():
    def second_line(align):
        image, _ = draw("MMMMMMMM\nM", align=align)
        return inked_columns(image[image.shape[0] // 2:])
    left, centre, right = second_line("left"), second_line("center"), second_line("right")
    assert left[0] < centre[0] < right[0]


def test_bold_is_heavier_underline_draws_a_line_and_italic_leans():
    plain, _ = draw("IIII")
    assert ink(draw("**IIII**")[0]) > 1.2 * ink(plain)
    under, _ = draw("__IIII__")
    assert ink(under) > ink(plain) and len(inked_bands(under)) == 2
    lean, _ = draw("*I*")
    upright, _ = draw("I")
    def top_and_bottom(image):
        rows = np.nonzero(image[..., 3].max(axis=1) > 128)[0]
        return [np.average(np.arange(image.shape[1]), weights=image[r, :, 3]) for r in (rows[1], rows[-2])]
    top, bottom = top_and_bottom(lean)
    assert top > bottom + 3
    top, bottom = top_and_bottom(upright)
    assert abs(top - bottom) < 1.5


def test_a_colour_tag_colours_only_what_it_wraps():
    image, _ = draw("HH [red]HH[/]", color=(0, 255, 0))
    solid = image[image[..., 3] == 255]
    assert {tuple(c) for c in solid[:, :3]} == {(0, 255, 0), (255, 0, 0)}
    assert (image[..., :3].max(axis=2) <= image[..., 3]).all()          # premultiplied


def test_a_block_too_big_for_its_room_is_drawn_smaller():
    _, free = draw("MMMMMMMMMM\nM", px=100)
    _, narrow = draw("MMMMMMMMMM\nM", px=100, most=(200, 4000))
    assert free["box"][0] > 200 and narrow["box"][0] == pytest.approx(200, rel=0.03)
    _, low = draw("M\nM\nM\nM", px=100, most=(4000, 120))
    assert low["box"][1] == pytest.approx(120, rel=0.05)


def test_a_fonts_bold_and_italic_faces_are_used_when_installed():
    faces = {"Sans": ("s", 0), "Sans Bold": ("b", 0), "Sans Italic": ("i", 0), "Sans Bold Italic": ("bi", 0),
             "Mono Bold": ("mb", 0)}

    def pick(name):
        return text_plus.faces(faces.get, name)

    assert pick("Sans") == {(False, False): ("s", 0), (True, False): ("b", 0), (False, True): ("i", 0),
                            (True, True): ("bi", 0)}
    assert pick("Sans Bold")[(False, False)] == ("b", 0) and pick("Sans Bold")[(False, True)] == ("bi", 0)
    assert (True, False) in pick("Mono Bold") and (False, True) not in pick("Mono Bold")   # faked
    assert pick("Missing") == {}


# ---------------------------------------------------------------- the module
pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402

W, H = 160, 90


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((W, H), ctx=ctx) as h:
        yield h


def load(host, **params):
    params = {"font": fonts.DEFAULT, "size": 0.3, **params}
    host.load_patch({"format": 4, "instances": [{"id": "t1", "name": "TextPlus 1", "module": "text_plus",
                                                 "params": params}], "wires": []})
    host.watch(["t1"])
    host.run_frame()


def service(host):
    return next(s for s in host.graph.instances["t1"].services if isinstance(s, text_plus.TextPlusService))


def settle(host):
    """A frame or two, until a change to a text already shown is on the canvas."""
    host.run_frame()
    service(host).wait()
    host.run_frame()


def held_drawing(monkeypatch):
    """Every drawing from here on waits for .set() on what this returns."""
    held, draw_now = threading.Event(), text_plus.render

    def slow(*args):
        held.wait(20)
        return draw_now(*args)

    monkeypatch.setattr(text_plus, "render", slow)
    return held


def test_a_change_to_a_shown_text_is_drawn_without_holding_up_the_frames(host, monkeypatch):
    load(host, text="I")
    before = host.read_output("t1")
    held = held_drawing(monkeypatch)
    assert host.apply_control_message("/lumensynth/t1/text", ["MMMM"])
    for _ in range(3):
        host.run_frame()                                    # each comes back though the drawing is held
    assert not held.is_set() and np.array_equal(host.read_output("t1"), before)
    held.set()
    service(host).wait()
    host.run_frame()
    assert not np.array_equal(host.read_output("t1"), before)


def test_a_text_changed_off_air_is_ready_when_it_is_shown(host):
    load(host, text="MMMM")
    host.watch([])
    assert host.apply_control_message("/lumensynth/t1/text", ["I"])
    host.run_frame()
    assert "t1" not in host.graph.ran
    service(host).wait()
    host.run_frame()
    host.watch(["t1"])
    host.run_frame()
    cols = np.nonzero(host.read_output("t1")[..., 3].max(axis=0) > 0.5)[0]
    assert cols.max() - cols.min() < W / 4          # the I, not the MMMM it last showed on air


def test_it_draws_its_lines_over_a_transparent_canvas_in_its_colour(host):
    load(host, text="HHH\nHHH", color="#ff8000")
    out = host.read_output("t1")
    assert out[0, 0, 3] == 0 and out[-1, -1, 3] == 0
    solid = out[out[..., 3] > 0.99]
    assert len(solid) and np.allclose(solid[:, :3], [1.0, 0.2158605, 0.0], atol=0.02)     # linear
    rows = out[..., 3].max(axis=1) > 0.5
    assert sum(1 for i in range(H) if rows[i] and (i == 0 or not rows[i - 1])) == 2


def test_it_is_centred_and_opacity_and_offset_move_it(host):
    load(host, text="HH")
    cols = np.nonzero(host.read_output("t1")[..., 3].max(axis=0) > 0.5)[0]
    assert (cols.min() + cols.max()) / 2 == pytest.approx(W / 2, abs=2)
    load(host, text="HH", offset_x=-0.5, opacity=0.5)
    out = host.read_output("t1")
    cols = np.nonzero(out[..., 3].max(axis=0) > 0.25)[0]
    assert (cols.min() + cols.max()) / 2 == pytest.approx(W / 4, abs=2)
    assert out[..., 3].max() == pytest.approx(0.5, abs=0.01)


def test_it_draws_only_when_something_it_shows_changes(host):
    load(host, text="one")
    drawn = service(host).renders
    for _ in range(3):
        host.run_frame()
    assert service(host).renders == drawn
    assert host.apply_control_message("/lumensynth/t1/text", ["one\r\ntwo"])
    settle(host)
    assert service(host).renders == drawn + 1
    assert host.graph.values(host.graph.instances["t1"])["text"] == "one\ntwo"


def test_a_message_holds_more_than_a_one_line_text_does(host):
    load(host)
    assert host.apply_control_message("/lumensynth/t1/text", ["word " * 200])
    assert not host.apply_control_message("/lumensynth/t1/text", ["x" * 2001])
    host.run_frame()
    assert service(host).report()["error"] is None


def test_a_font_that_is_not_installed_draws_in_the_default_and_says_so(host, monkeypatch):
    monkeypatch.setattr(fonts, "SYSTEM", fonts.Fonts([]))
    fonts.SYSTEM.wait()
    load(host, text="HH", font="No Such Font")
    assert host.read_output("t1")[..., 3].max() > 0.5
    assert "isn't installed" in service(host).report()["error"]


def test_the_add_menu_lists_textplus_under_sources(host):
    load(host)
    sources = next(g for g in node_graph.describe(host)["menu"] if g["label"] == "Sources")
    assert any(i.get("module") == "text_plus" and i["label"] == "TextPlus" for i in sources["items"])


def test_a_live_edit_neither_draws_the_text_again_nor_leaves_a_texture_behind(host, monkeypatch):
    """Each edit builds the graph anew and carries the picture over: drawing it again would hold up a
    frame of the show, and a texture made and dropped would stay on the GPU."""
    load(host, text="HHH")
    kept, drawn = service(host).texture, []
    draw = text_plus.render
    monkeypatch.setattr(text_plus, "render", lambda *a: drawn.append(1) or draw(*a))
    for n in range(2):
        host.add_instance({"id": f"other{n}", "module": "pattern"})
        host.run_frame()
    assert drawn == [] and service(host).texture is kept
    assert host.read_output("t1")[..., 3].max() > 0.9
    host.add_instance({"id": "t2", "module": "text_plus", "params": {"font": fonts.DEFAULT}})     # a new one draws its own
    assert drawn == [1]
