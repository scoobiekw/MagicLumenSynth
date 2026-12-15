"""The Shader manager's thumbnails and compile check (scoobiekw/MagicLumenSynth#474,
lumensynth/shader_thumbs.py): rendered on demand for the rows shown, at most one a frame, none
while an Output is on air, cached in the settings folder by content and the host's version."""
import json
import os
import shutil
import sys
import time
import urllib.error
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import milkdrop_sources  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth import shader_thumbs  # noqa: E402
from lumensynth import testcard  # noqa: E402
from lumensynth.shader_thumbs import ShaderThumbs  # noqa: E402
from lumensynth.shader_thumbs import ThumbFailed  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

ISF = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(%s, 0.25, 0.5, 1.0); }\n'
BROKEN = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(oops); }\n'
EFFECT = ('/*{"INPUTS": [{"NAME": "inputImage", "TYPE": "image"}]}*/\n'
          'void main() { gl_FragColor = IMG_THIS_PIXEL(inputImage); }\n')
CLOCK = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(vec3(TIME / 4.0), 1.0); }\n'
PRESET = "[preset00]\nzoom=1.01\nwave_r=1\nwave_g=1\nwave_b=1\nper_frame_1=rot = 0.1*sin(time);\n"
PIXELS = np.full((90, 160, 3), 128, np.uint8)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def shaders(tmp_path, n):
    """n ISF shaders in the Shaders folder, as the Shader manager's entries."""
    where = shader_folders.folders(tmp_path)
    return [{"id": f"isf_s{k}", "kind": "ISF", "file": str(write(where["ISF"] / f"S{k}.fs", ISF % (k / n)))}
            for k in range(n)]


class Stub:
    """A renderer counting what it renders, and on which frame."""

    def __init__(self, fail=()):
        self.frame, self.calls, self.fail = 0, [], set(fail)

    def __call__(self, host, mid, file, kind):
        self.calls.append((self.frame, mid))
        if mid in self.fail:
            raise ThumbFailed(f"{mid} didn't compile: oops")
        return PIXELS


def off_air():
    return SimpleNamespace(graph=SimpleNamespace(aired=set()))


def frames(thumbs, stub, host, n):
    for _ in range(n):
        stub.frame += 1
        thumbs.step(host)


def test_only_the_rows_shown_are_rendered_at_most_one_a_frame(tmp_path):
    entries = shaders(tmp_path, 10)
    stub = Stub()
    thumbs = ShaderThumbs(tmp_path, stub)
    shown = entries[2:5]
    assert thumbs.ask(shown) == {e["id"]: {} for e in shown}           # placeholders for now
    frames(thumbs, stub, off_air(), 6)
    assert [mid for _, mid in stub.calls] == [e["id"] for e in shown]   # those shown, in order
    assert [f for f, _ in stub.calls] == [1, 2, 3]                     # one a frame
    answer = thumbs.ask(shown)
    assert all(set(answer[e["id"]]) == {"key"} for e in shown)
    png = thumbs.cache.png(answer["isf_s2"]["key"])
    assert png.startswith(b"\x89PNG")


def test_none_is_rendered_while_an_output_is_on_air(tmp_path):
    entries = shaders(tmp_path, 3)
    stub = Stub()
    thumbs = ShaderThumbs(tmp_path, stub)
    thumbs.ask(entries)
    on_air = SimpleNamespace(graph=SimpleNamespace(aired={"out", "pattern"}))
    frames(thumbs, stub, on_air, 5)
    assert stub.calls == [] and thumbs.paused
    frames(thumbs, stub, off_air(), 1)                                 # off air again: on it goes
    assert len(stub.calls) == 1 and not thumbs.paused


def test_an_ask_lapses_so_a_closed_manager_renders_nothing(tmp_path):
    entries = shaders(tmp_path, 3)
    stub, clock = Stub(), [100.0]
    thumbs = ShaderThumbs(tmp_path, stub, now=lambda: clock[0])
    thumbs.ask(entries)
    clock[0] += shader_thumbs.ASK_HOLD + 0.1
    frames(thumbs, stub, off_air(), 3)
    assert stub.calls == []


def test_a_second_open_reads_every_thumbnail_from_the_cache_and_a_move_renders_none(tmp_path):
    entries = shaders(tmp_path, 3)
    stub = Stub()
    first = ShaderThumbs(tmp_path, stub)
    first.ask(entries)
    frames(first, stub, off_air(), 3)
    assert len(stub.calls) == 3
    again = ShaderThumbs(tmp_path, stub)                                # the next start
    answer = again.ask(entries)
    assert all("key" in answer[e["id"]] for e in entries)
    moved = os.path.join(os.path.dirname(entries[0]["file"]), "Moved", "Renamed.fs")
    os.makedirs(os.path.dirname(moved))
    shutil.move(entries[0]["file"], moved)                             # another folder, another name
    assert "key" in again.ask([{**entries[0], "file": moved}])[entries[0]["id"]]
    frames(again, stub, off_air(), 3)
    assert len(stub.calls) == 3                                        # nothing rendered again


def test_the_key_follows_the_content_its_companions_and_the_hosts_version(tmp_path):
    fs = write(tmp_path / "A.fs", ISF % "0.5")
    key = shader_thumbs.content_key(fs, "ISF")
    assert shader_thumbs.content_key(fs, "ISF", version="0.0.01") != key       # another host version
    write(tmp_path / "A.vs", "void main() { isf_vertShaderInit(); }\n")
    with_vs = shader_thumbs.content_key(fs, "ISF")
    assert with_vs != key                                                      # its .vs counts
    write(tmp_path / "A.fs", ISF % "0.6")
    assert shader_thumbs.content_key(fs, "ISF") != with_vs                     # and its own text


def test_a_failed_compile_keeps_its_error_and_no_thumbnail(tmp_path):
    entries = shaders(tmp_path, 2)
    stub = Stub(fail={"isf_s0"})
    thumbs = ShaderThumbs(tmp_path, stub)
    thumbs.ask(entries)
    frames(thumbs, stub, off_air(), 2)
    answer = ShaderThumbs(tmp_path, stub).ask(entries)
    assert answer["isf_s0"] == {"error": "isf_s0 didn't compile: oops"}       # for the Broken filter (#475)
    key = shader_thumbs.content_key(entries[0]["file"], "ISF")
    assert thumbs.cache.png(key) is None and thumbs.cache.error(key)
    assert "key" in answer["isf_s1"]


def test_a_shader_not_on_disk_has_nothing_to_render(tmp_path):
    stub = Stub()
    thumbs = ShaderThumbs(tmp_path, stub)
    assert thumbs.ask([{"id": "isf_carried", "kind": "ISF", "file": None}]) == {"isf_carried": {"none": True}}
    frames(thumbs, stub, off_air(), 2)
    assert stub.calls == []


# ------------------------------------------------------------------ real rendering (GL)
@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def isf(text, name="Thumb"):
    return shader_sources.load_isf(text, name)


def test_a_shader_is_drawn_at_its_size_at_two_seconds(ctx):
    pixels = shader_thumbs.draw(ctx, isf(CLOCK))
    assert pixels.shape == (90, 160, 3) and pixels.dtype == np.uint8
    assert abs(int(pixels[45, 80, 0]) - 128) <= 2         # TIME / 4 at t = 2 s (ISF writes sRGB)


def test_an_isf_shader_with_a_glsl_error_fails_with_its_error(ctx):
    with pytest.raises(ThumbFailed) as failed:
        shader_thumbs.draw(ctx, isf(BROKEN, "Broken"))
    assert "oops" in str(failed.value)


def test_an_effect_is_fed_the_test_card(ctx):
    pixels = shader_thumbs.draw(ctx, isf(EFFECT, "Pass"))
    card = testcard.draw("Test card", shader_thumbs.SIZE)[..., :3].astype(int)
    assert np.abs(pixels.astype(int) - card).mean() < 4


def test_a_milkdrop_preset_runs_on_silence(ctx):
    pixels = shader_thumbs.draw(ctx, milkdrop_sources.load(PRESET, "Swirl"))
    assert pixels.shape == (90, 160, 3) and pixels.any()        # the default wave, at least


def test_the_real_renderer_keeps_a_broken_shaders_error_through_the_cache(tmp_path, ctx):
    folder = tmp_path / "settings"
    where = shader_folders.folders(folder)
    write(where["ISF"] / "Broken.fs", BROKEN)
    write(where["ISF"] / "Fine.fs", ISF % "1.0")
    host = Host((64, 36), ctx=ctx, folder=folder)
    try:
        thumbs = ShaderThumbs(folder)
        entries = [{"id": mid, "kind": "ISF", "file": str(host.registry.file(mid))} for mid in ("isf_broken", "isf_fine")]
        thumbs.ask(entries)
        for _ in range(2):
            thumbs.step(host)
        answer = thumbs.ask(entries)
    finally:
        host.release()
    assert "didn't compile" in answer["isf_broken"]["error"] and "key" in answer["isf_fine"]
    assert json.dumps(answer)                                   # as the page gets it


def test_the_app_renders_the_rows_asked_for_and_serves_them_by_key(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    where = shader_folders.folders(settings)
    write(where["ISF"] / "Fine.fs", ISF % "1.0")
    write(where["ISF"] / "Broken.fs", BROKEN)
    app = App(settings)
    try:
        app.post("/api/patch/new", {})                          # no Output on air
        ask = {"ids": ["isf_fine", "isf_broken", "isf_nothing"]}
        deadline = time.monotonic() + 30
        while True:
            answer = app.post("/api/shader_thumbs", ask)
            thumbs = answer["thumbs"]
            if all(thumbs.get(i) for i in ("isf_fine", "isf_broken")) or time.monotonic() > deadline:
                break
            time.sleep(0.1)
        assert answer["ok"] and not answer["paused"] and set(thumbs) == {"isf_fine", "isf_broken"}
        assert "didn't compile" in thumbs["isf_broken"]["error"]
        png, headers = app.get(f"/api/shader_thumb/{thumbs['isf_fine']['key']}.png")
        assert png.startswith(b"\x89PNG") and "immutable" in headers["Cache-Control"]
        with pytest.raises(urllib.error.HTTPError):
            app.get("/api/shader_thumb/../settings.png")
        assert app.post("/api/shader_thumbs", {"ids": "isf_fine"})["ok"] is False
    finally:
        app.close()


def test_the_pane_asks_for_the_rows_in_view_and_shows_a_placeholder_meanwhile():
    page = open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8").read()
    pane = page[page.index("const shaderManagerPanel"):]
    assert 'api("/api/shader_thumbs", {ids})' in pane and "inView = rows.slice(top, bottom)" in pane
    assert "/api/shader_thumb/${t.key}.png" in pane and "Thumbnails wait while an Output is on air" in pane


def test_a_failure_that_may_clear_up_is_kept_for_this_run_only(tmp_path):
    entries = shaders(tmp_path, 2)

    def flaky(host, mid, file, kind):
        if mid == "isf_s0":
            raise ThumbFailed("the plugin failed: FF_FAIL", kept=False)
        raise RuntimeError("gone in a rescan")

    thumbs = ShaderThumbs(tmp_path, flaky)
    thumbs.ask(entries)
    for _ in range(3):
        thumbs.step(off_air())
    answer = thumbs.ask(entries)
    assert answer["isf_s0"] == {"error": "the plugin failed: FF_FAIL"} and "gone" in answer["isf_s1"]["error"]
    assert thumbs.rendered == 2                                         # not tried again every frame
    assert ShaderThumbs(tmp_path, Stub()).ask(entries) == {e["id"]: {} for e in entries}    # the next run tries again


def test_a_changed_companion_changes_the_key_without_the_file_changing(tmp_path):
    fs = write(tmp_path / "A.fs", ISF % "0.5")
    vs = write(tmp_path / "A.vs", "void main() { isf_vertShaderInit(); }\n")
    thumbs = ShaderThumbs(tmp_path / "settings", Stub())
    before = thumbs.key(str(fs), "ISF")
    vs.write_text("void main() { isf_vertShaderInit(); /* fixed */ }\n", encoding="utf-8")
    os.utime(vs, ns=(1, 1))
    assert thumbs.key(str(fs), "ISF") != before
