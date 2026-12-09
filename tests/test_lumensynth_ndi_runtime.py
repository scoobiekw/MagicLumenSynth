"""NDI In uses the NDI runtime installed on the computer (ndi_runtime.py), and the Windows build
leaves cyndilib's copy of it out (tools/leave_out_ndi_runtime.py)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from leave_out_ndi_runtime import MARK, edit  # noqa: E402
from lumensynth import ndi_runtime  # noqa: E402


def present(*paths):
    return lambda p: p in paths


def test_the_runtime_is_found_where_its_installer_says_first():
    env = {"NDI_RUNTIME_DIR_V6": r"D:\NDI\v6"}
    found = present(os.path.join(r"D:\NDI\v6", ndi_runtime.DLL),
                    os.path.join(ndi_runtime.FOLDERS[0], ndi_runtime.DLL))
    assert ndi_runtime.runtime_folder(env, found) == r"D:\NDI\v6"


def test_without_the_variable_the_standard_folders_are_looked_in():
    found = present(os.path.join(ndi_runtime.FOLDERS[1], ndi_runtime.DLL))
    assert ndi_runtime.runtime_folder({}, found) == ndi_runtime.FOLDERS[1]


def test_a_variable_naming_a_folder_without_the_runtime_is_passed_over():
    assert ndi_runtime.runtime_folder({"NDI_RUNTIME_DIR_V6": r"D:\gone"}, present()) is None


def test_without_a_runtime_ndi_in_says_where_to_get_one():
    assert ndi_runtime.RUNTIME_URL in ndi_runtime.missing() or "macOS" in ndi_runtime.missing()


SPEC = """a = Analysis(['lumensynth_app.py'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas)
"""


def test_the_build_spec_drops_the_ndi_runtime_and_keeps_the_rest():
    spec = edit(SPEC)
    assert edit(spec) == spec                                   # once
    assert spec.index(MARK) > spec.index("Analysis") and spec.index(MARK) < spec.index("pyz = PYZ(")

    class A:
        binaries = [("cyndilib/wrapper/bin/Processing.NDI.Lib.x64.dll", "x", "BINARY"),
                    ("cyndilib/receiver.cp312-win_amd64.pyd", "x", "EXTENSION"),
                    ("cyndilib/.dylibs/libndi.dylib", "x", "BINARY")]
        datas = [("cyndilib/wrapper/bin/Processing.NDI.Lib.Licenses.txt", "x", "DATA"),
                 ("lumensynth/page.html", "x", "DATA")]
    names = {"a": A, "PYZ": lambda *a: None, "EXE": lambda *a: None, "Analysis": None}
    exec(spec.split("pyz = PYZ(")[0].split("\n", 1)[1], names)   # the filter, after Analysis
    assert [e[0] for e in A.binaries] == ["cyndilib/receiver.cp312-win_amd64.pyd"]
    assert [e[0] for e in A.datas] == ["lumensynth/page.html"]


def test_a_runtime_too_old_for_cyndilib_is_named_as_such(monkeypatch):
    monkeypatch.setattr(ndi_runtime, "_prepared", r"C:\Program Files\NDI\NDI 6 Tools\Runtime")
    monkeypatch.setattr(sys, "platform", "win32")
    why = ndi_runtime.missing(ImportError("DLL load failed while importing receiver: "
                                          "The specified procedure could not be found."))
    assert "newer NDI runtime" in why and ndi_runtime.MIN_VERSION in why and ndi_runtime.RUNTIME_URL in why
