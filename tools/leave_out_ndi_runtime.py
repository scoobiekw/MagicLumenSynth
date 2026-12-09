"""Edits a PyInstaller spec so the build leaves out the NDI runtime that cyndilib's wheel carries.

    python tools/leave_out_ndi_runtime.py MagicLumenSynth.spec

build_lumensynth.bat writes the spec (pyi-makespec), runs this, then builds from the spec. The
app uses the NDI runtime installed on the computer instead (lumensynth/ndi_runtime.py says why):
NDI's SDK licence can't be combined with the GPL in one distributed build. After Analysis, the
spec drops every file whose name starts with one of NDI_FILES from the binaries and data.
"""
import sys

NDI_FILES = ("Processing.NDI.", "libndi")
MARK = "# leave_out_ndi_runtime"
FILTER = f"""{MARK}: the NDI runtime is the computer's own (lumensynth/ndi_runtime.py)
import os as _os
_ndi = lambda toc: [e for e in toc if not _os.path.basename(e[0]).startswith({NDI_FILES!r})]
a.binaries, a.datas = _ndi(a.binaries), _ndi(a.datas)
"""


def edit(spec):
    """The spec's text with FILTER put in after its Analysis (once)."""
    if MARK in spec:
        return spec
    at = spec.index("pyz = PYZ(")
    return spec[:at] + FILTER + spec[at:]


if __name__ == "__main__":
    path = sys.argv[1]
    with open(path, encoding="utf-8") as f:
        text = edit(f.read())
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{path}: the NDI runtime is left out")
