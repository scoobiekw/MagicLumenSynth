"""A text parameter that holds several lines (a manifest's "multiline"): the manifest, what reaches
the page, and its newlines through OSC in and feedback, a saved patch and Copy and Paste, every
line ending kept as \\n. The module is made up here: no bundled one is multiline. The page's text
box is in test_lumensynth_page_multiline_text.py. The GL tests skip without an OpenGL 3.3 context."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402

MESSAGE = {"id": "message", "type": "text", "default": "Hello", "multiline": True}
TITLE = {"id": "title", "type": "text", "default": "Hello"}
ADDRESS = "/lumensynth/words1/message"
PATCH = {"format": 5, "instances": [{"id": "words1", "module": "words", "name": "Words"}]}


def write_module(folder, *parameters):
    """A module "words" with `parameters`, under `folder`: its own folder's path."""
    module = folder / "words"
    module.mkdir()
    (module / "words.frag").write_text("layout(location = 0) out vec4 picture;\nvoid main() { picture = vec4(0.0); }\n")
    (module / "manifest.json").write_text(json.dumps({
        "id": "words", "version": "1.0.0", "name": "Words (tests only)", "outputs": [{"id": "picture", "kind": "picture"}],
        "passes": [{"fragment": "words.frag"}], "parameters": list(parameters)}))
    return module


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    write_module(tmp_path, MESSAGE, TITLE)
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, str(tmp_path)]) as h:
        h.load_patch(json.loads(json.dumps(PATCH)))
        h.run_frame()
        yield h


def value(host, pid="message", iid="words1"):
    return host.graph.instances[iid].values.targets[pid]


# ---------------------------------------------------------------- the manifest
def test_a_text_parameter_is_one_line_unless_the_manifest_says(tmp_path):
    m = load_manifest(write_module(tmp_path, MESSAGE, TITLE))
    assert m.parameter("message").multiline is True
    assert m.parameter("title").multiline is False


@pytest.mark.parametrize("raw", [
    {"id": "p", "type": "text", "default": "a", "multiline": "yes"},
    {"id": "p", "type": "text", "default": "a", "multiline": 1},
    {"id": "p", "type": "float", "range": [0, 1], "default": 0, "multiline": True},
    {"id": "p", "type": "float", "range": [0, 1], "default": 0, "multiline": False},
    {"id": "p", "type": "choice", "choices": ["a"], "default": "a", "multiline": True}])
def test_multiline_is_true_or_false_and_only_on_text(tmp_path, raw):
    with pytest.raises(ManifestError, match="multiline"):
        load_manifest(write_module(tmp_path, raw))


def test_a_multiline_default_keeps_its_lines_ended_one_way(tmp_path):
    m = load_manifest(write_module(tmp_path, {**MESSAGE, "default": "one\r\ntwo\rthree"}))
    assert m.parameter("message").default == "one\ntwo\nthree"


def test_the_page_is_told_which_text_is_multiline(tmp_path):
    m = load_manifest(write_module(tmp_path, MESSAGE, TITLE))
    assert parameter(m.parameter("message"), "a\nb")["multiline"] is True
    assert parameter(m.parameter("message"), "a\nb")["value"] == "a\nb"
    assert "multiline" not in parameter(m.parameter("title"), "a")


# ---------------------------------------------------------------- in and out
@pytest.mark.parametrize("sent", ["one\ntwo\nthree", "one\r\ntwo\r\nthree", "one\rtwo\rthree"])
def test_osc_in_and_feedback_keep_the_lines(host, sent):
    (address, args), = parse_packet(build_message(ADDRESS, sent))
    assert host.apply_control_message(address, args)
    assert value(host) == "one\ntwo\nthree"
    assert (ADDRESS, ["one\ntwo\nthree"]) in host.controls()


def test_a_multiline_text_holds_2000_characters_a_line_end_counting_once(host):
    assert host.apply_control_message(ADDRESS, ["x" * 999 + "\r\n" + "y" * 1000])      # 2001 sent, 2000 kept
    assert value(host) == "x" * 999 + "\n" + "y" * 1000
    assert not host.apply_control_message(ADDRESS, ["x" * 1000 + "\n" + "y" * 1000])
    assert not host.apply_control_message("/lumensynth/words1/title", ["x" * 256])


def test_only_lines_is_no_text(host):
    assert not host.apply_control_message(ADDRESS, ["\r\n\r\n"])
    assert value(host) == "Hello"


def test_a_one_line_text_is_taken_as_it_is_sent(host):
    assert host.apply_control_message("/lumensynth/words1/title", ["a\r\nb"])
    assert value(host, "title") == "a\r\nb"


# ---------------------------------------------------------------- kept and copied
def test_a_saved_patch_reopens_with_its_lines(host, tmp_path):
    assert host.apply_control_message(ADDRESS, ["one\r\n\r\nthree"])
    path = tmp_path / "words.json"
    host.save_patch(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["instances"][0]["params"]["message"] == "one\n\nthree"
    assert host.apply_control_message(ADDRESS, ["other"])
    host.open_patch(path)
    assert value(host) == "one\n\nthree"


def test_a_patch_with_windows_line_ends_opens_with_newlines(host):
    patch = json.loads(json.dumps(PATCH))
    patch["instances"][0]["params"] = {"message": "one\r\ntwo"}
    host.load_patch(patch)
    assert value(host) == "one\ntwo"


def test_a_copied_box_pastes_with_its_lines(host):
    assert host.apply_control_message(ADDRESS, ["one\ntwo"])
    (pasted,) = node_graph.paste(host, node_graph.copy_text(host, ["words1"]))
    assert pasted != "words1"
    assert value(host, iid=pasted) == "one\ntwo"


def test_paste_settings_still_leaves_text_alone(host):
    """Copy settings carries no text parameter (instance_values.py), of one line or several."""
    (other,) = node_graph.paste(host, node_graph.copy_text(host, ["words1"]))
    assert host.apply_control_message(ADDRESS, ["one\ntwo"])
    host.copy_settings("words1")
    host.paste_settings([other])
    assert value(host, iid=other) == "Hello"
