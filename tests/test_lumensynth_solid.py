"""The Solid source module (#140): one colour at an opacity, filling the canvas, as a Picture (linear,
premultiplied). Under a second alpha Mixer it is Magic Moire Studio's background: the Studio patch's
agreement with render_frame is in tests/test_lumensynth_patches.py. Listed in the add menu under
Sources, and its search finds it."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from test_lumensynth_add_search import run_js  # noqa: E402

# sRGB 0x80 = 128/255, decoded to linear light by the sRGB curve: ((0.50196 + 0.055) / 1.055) ** 2.4
HALF_GREY_LINEAR = 0.2158605


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def solid(**params):
    return {"format": 4, "instances": [{"id": "solid1", "module": "solid", "params": params}], "wires": []}


def drawn(ctx, **params):
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch(solid(**params))
        host.run_frame()
        return host.read_output("solid1")


def test_a_solid_fills_the_canvas_with_its_colour_at_its_opacity_premultiplied(ctx):
    got = drawn(ctx, color="#ff8000", opacity=0.5)
    assert got.shape == (6, 8, 4)
    np.testing.assert_allclose(got.reshape(-1, 4), [[0.5, HALF_GREY_LINEAR * 0.5, 0.0, 0.5]] * 48, atol=1e-3)


def test_at_opacity_0_a_solid_is_transparent(ctx):
    np.testing.assert_array_equal(drawn(ctx, color="#ffffff", opacity=0), 0.0)


def test_a_new_solid_is_opaque_black(ctx):
    np.testing.assert_allclose(drawn(ctx).reshape(-1, 4), [[0.0, 0.0, 0.0, 1.0]] * 48, atol=1e-6)


def test_the_add_menu_lists_solid_under_sources_and_its_search_finds_it(ctx):
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch(solid())
        shown = node_graph.describe(host)
    sources = next(g for g in shown["menu"] if g["label"] == "Sources")
    assert {"label": "Solid", "module": "solid"}.items() <= next(i for i in sources["items"] if i["module"] == "solid").items()
    # the page's own search, on the add menu's real items
    menu = [{"label": g["label"], "items": [{"label": i["label"], "title": i.get("title", i["label"])}
                                             for i in g["items"] if "items" not in i]}
            for g in shown["menu"] if g["label"] != "Shaders"]
    found = run_js(f"""
      menubar.popup({json.dumps(menu)}.map(g => ({{...g, items: g.items.map(i => ({{...i, fn: () => added.push(i.label)}}))}})),
                    10, 10, {{search: true}});
      type("solid");
      return shown();
    """)
    assert found[0] == "Solid", found
