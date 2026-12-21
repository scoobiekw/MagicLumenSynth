"""The graph walk compiled for the release builds (scoobiekw/MagicLumenSynth#699): the build step
falls back to plain Python without a compiler and never writes into the tree, and the app says
which form it runs. CI's compiled run (LUMENSYNTH_COMPILED, conftest.py) checks it really ran
the compiled modules."""
import importlib.util
import os

import pytest

from lumensynth import compiled

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("compile_graph", os.path.join(ROOT, "tools", "compile_graph.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_tool_compiles_the_modules_the_app_reports_on(tool):
    assert tuple(tool.MODULES) == compiled.MODULES


def test_the_app_says_which_form_its_graph_walk_runs_in():
    expected = "compiled" if os.environ.get("LUMENSYNTH_COMPILED") else "python"
    assert compiled.form() == expected


def test_without_a_compiler_the_build_goes_on_in_plain_python_and_says_so(tool, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool, "no_compiler", lambda: "no compiler here")
    out = tmp_path / "compiled"
    assert tool.main([str(out)]) == 0
    assert "plain Python, not compiled: no compiler here" in capsys.readouterr().out
    package = out / "lumensynth"
    assert (out / "lumensynth_app.py").is_file()
    assert all((package / f"{name}.py").is_file() for name in compiled.MODULES)
    assert not tool.built(str(package))
    assert not list(package.rglob("__pycache__"))


def test_ci_fails_rather_than_test_plain_python_as_compiled(tool, tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "no_compiler", lambda: "no compiler here")
    assert tool.main([str(tmp_path / "compiled"), "--require"]) == 1


def test_it_refuses_to_empty_a_folder_it_did_not_make(tool, tmp_path):
    # refusal() only: nothing here ever asks stage() to empty the tree
    assert tool.refusal(ROOT) and tool.refusal(os.path.dirname(ROOT))
    assert tool.refusal(os.path.join(ROOT, "lumensynth", "staging"))
    assert tool.refusal(str(tmp_path))                     # exists, and the tool didn't make it
    assert tool.refusal(str(tmp_path / "new")) is None
    (tmp_path / tool.MARKER).write_text("")
    assert tool.refusal(str(tmp_path)) is None
