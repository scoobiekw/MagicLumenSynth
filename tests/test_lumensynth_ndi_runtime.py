"""NDI In and NDI Out use the NDI runtime installed on the computer (ndi_runtime.py), and the
Windows build leaves cyndilib's copy of it out (tools/leave_out_ndi_runtime.py)."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from leave_out_ndi_runtime import MARK  # noqa: E402
from leave_out_ndi_runtime import edit  # noqa: E402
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


def test_without_a_runtime_ndi_in_says_where_to_get_one(monkeypatch):
    monkeypatch.setattr(ndi_runtime, "_prepared", None)     # an NDI In of a test before may have found one
    assert ndi_runtime.runtime_url() in ndi_runtime.missing()


def test_on_a_mac_the_runtime_is_the_one_ndis_installer_puts_in_usr_local_lib():
    """NDI's SDK docs: the macOS redistributable installs in /usr/local/lib (no variable names it)."""
    assert ndi_runtime.MAC_LIBRARY == "/usr/local/lib/libndi.dylib"
    assert ndi_runtime.mac_runtime(present(ndi_runtime.MAC_LIBRARY)) == "/usr/local/lib"
    assert ndi_runtime.mac_runtime(present()) is None


@pytest.fixture
def mac(monkeypatch):
    """This process as the Mac app: no runtime looked for yet."""
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(ndi_runtime, "_prepared", ndi_runtime._UNSET)


def test_the_mac_app_without_a_runtime_points_at_the_macos_download(mac, monkeypatch):
    monkeypatch.setattr(ndi_runtime, "mac_runtime", lambda: None)
    assert ndi_runtime.prepare() is None
    why = ndi_runtime.missing(ImportError("Library not loaded: /usr/local/lib/libndi.dylib"), "NDI Out")
    assert why.startswith("NDI Out") and ndi_runtime.MAC_RUNTIME_URL in why and "macOS app yet" not in why


def test_the_mac_app_finds_the_runtime_without_touching_the_dll_search_path(mac, monkeypatch):
    def no_dll_directories(folder):
        raise AttributeError("macOS has no os.add_dll_directory")
    monkeypatch.setattr(os, "add_dll_directory", no_dll_directories, raising=False)
    monkeypatch.setattr(ndi_runtime, "mac_runtime", lambda: "/usr/local/lib")
    assert ndi_runtime.prepare() == "/usr/local/lib"


def test_a_mac_runtime_that_is_there_but_wont_load_says_what_to_check(mac, monkeypatch):
    monkeypatch.setattr(ndi_runtime, "_prepared", "/usr/local/lib")
    why = ndi_runtime.missing(ImportError("dlopen(...): no suitable image found"))
    assert "/usr/local/lib" in why and "readable" in why and ndi_runtime.MAC_RUNTIME_URL in why


def test_a_mac_runtime_with_something_else_failing_passes_the_error_on(mac, monkeypatch):
    monkeypatch.setattr(ndi_runtime, "_prepared", "/usr/local/lib")
    why = ndi_runtime.missing(ModuleNotFoundError("No module named 'cyndilib'"))
    assert "readable" not in why and "No module named 'cyndilib'" in why


def test_running_from_source_on_a_mac_uses_cyndilibs_own_copy(mac, monkeypatch):
    monkeypatch.setattr(sys, "frozen", False)
    monkeypatch.setattr(ndi_runtime, "mac_runtime", lambda: "/usr/local/lib")
    assert ndi_runtime.prepare() is None


def test_a_mac_runtime_too_old_for_cyndilib_is_named_as_such(mac, monkeypatch):
    monkeypatch.setattr(ndi_runtime, "_prepared", "/usr/local/lib")
    why = ndi_runtime.missing(ImportError("Symbol not found: _NDIlib_recv_get_source_name"))
    assert "newer NDI runtime" in why and ndi_runtime.MIN_VERSION in why and ndi_runtime.MAC_RUNTIME_URL in why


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


def test_a_module_that_cant_have_ndi_names_itself():
    assert ndi_runtime.missing(module="NDI Out").startswith("NDI Out")


# Three threads opening NDI at once, as NDI In's finder (the page's thread), its receivers and
# NDI Out's senders (threads of their own, the frame thread) do. Run in a fresh interpreter: the
# race is in cyndilib's first import.
THREADS = """
import threading
from lumensynth import ndi_runtime
errors = []
def use(name):
    try:
        ndi_runtime.load()
        __import__(name, fromlist=["x"])
    except Exception as e:
        errors.append(repr(e))
threads = [threading.Thread(target=use, args=(n,)) for n in ("cyndilib.finder", "cyndilib.receiver", "cyndilib.sender")]
[t.start() for t in threads]
[t.join() for t in threads]
print(errors)
"""


def test_threads_opening_ndi_at_once_each_get_whole_modules():
    pytest.importorskip("cyndilib")
    done = subprocess.run([sys.executable, "-c", THREADS], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"
