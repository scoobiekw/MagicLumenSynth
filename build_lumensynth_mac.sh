#!/bin/bash
# Build "Magic LumenSynth.app" for macOS (Video Out over Syphon, the window, USB MIDI).
# No NDI In yet: cyndilib's macOS modules link to the NDI runtime in its wheel, which the app may
# not ship (lumensynth/ndi_runtime.py), so cyndilib is left out.
# Magic Moire Studio's app is build_mac.sh's; the two products share nothing here.
#
#   ./build_lumensynth_mac.sh
#
# Needs Python 3.12+ (python.org installer or Homebrew) and macOS 12+.
# Builds for the Mac you run it on (Apple Silicon or Intel).
set -euo pipefail
cd "$(dirname "$0")"

PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 12), "Python 3.12+ needed"'

echo "==> Setting up build environment (.venv-lumensynth-mac)"
"$PY" -m venv .venv-lumensynth-mac
source .venv-lumensynth-mac/bin/activate
python -m pip install --upgrade pip >/dev/null
# moderngl 6 is a different API; syphon-python 0.2.0 is the one Video Out's Syphon send is written against.
python -m pip install numpy pillow "moderngl<6" glcontext "syphon-python[numpy]==0.2.0" opencv-python-headless cv2-enumerate-cameras pywebview python-rtmidi "LinkPython-extern==1.3.0" pyinstaller
python -c 'import moderngl, syphon, webview, rtmidi; print("moderngl, syphon, webview and rtmidi import OK")'

# The page, the modules' manifests and GLSL, the shared MoireField.glsl (vendor/MagicMoireStudio), the TouchOSC layout and
# the third-party notices travel inside the app, where lumensynth/ finds them beside its code.
echo "==> Building Magic LumenSynth.app"
pyinstaller --noconfirm --windowed --name "Magic LumenSynth" \
  --osx-bundle-identifier com.magiclumensynth.app --icon icon.icns \
  --add-data "lumensynth/page.html:lumensynth" --add-data "lumensynth/modules:lumensynth/modules" --add-data "lumensynth/touchosc:lumensynth/touchosc" \
  --add-data "vendor/MagicMoireStudio/shaders/MoireField.glsl:shaders" --add-data "shaders/LumenSource.glsl:shaders" --add-data "THIRD_PARTY_NOTICES.md:." --add-data "LICENSE:." \
  --collect-submodules lumensynth \
  --collect-all syphon --collect-all cv2 --collect-all cv2_enumerate_cameras --collect-all moderngl --collect-all glcontext --collect-all webview --collect-all rtmidi --collect-all link --hidden-import _link \
  --exclude-module cyndilib --exclude-module tkinter --exclude-module matplotlib --exclude-module scipy --exclude-module pandas \
  lumensynth_app.py

echo
echo "Done: $(pwd)/dist/Magic LumenSynth.app"
