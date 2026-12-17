#!/bin/bash
# Build "Magic LumenSynth.app" for macOS (Video Out over Syphon, OMT In and Out, the window, USB MIDI).
# No NDI In yet: cyndilib's macOS modules link to the NDI runtime in its wheel, which the app may
# not ship (lumensynth/ndi_runtime.py), so cyndilib is left out.
# Magic Moire Studio's app is build_mac.sh's; the two products share nothing here.
#
#   ./build_lumensynth_mac.sh
#
# Needs Python 3.12+ (python.org installer or Homebrew) and macOS 14+.
# Builds for the Mac you run it on (Apple Silicon or Intel). The app needs macOS 14 or later too
# (MIN_MACOS below): PyAV's Apple Silicon wheel, which Media plays video and audio with, is built for it.
set -euo pipefail
cd "$(dirname "$0")"

PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 12), "Python 3.12+ needed"'

echo "==> Setting up build environment (.venv-lumensynth-mac)"
"$PY" -m venv .venv-lumensynth-mac
source .venv-lumensynth-mac/bin/activate
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements/app-macos.txt pyinstaller
python -c 'import moderngl, syphon, webview, rtmidi, av; print("moderngl, syphon, webview, rtmidi and av import OK")'

# OMT In and Out's libomt and libvmx (MIT, universal: arm64 and x86_64): the pinned release, checked,
# into libs/omt/macos, bundled as omt/ (lumensynth/omt_runtime.py).
python tools/fetch_omt.py

# The page, the modules' manifests and GLSL, the shared shaders (shaders/*.glsl), the TouchOSC layout, the bundled patches and
# the third-party notices travel inside the app, where lumensynth/ finds them beside its code.
echo "==> Building Magic LumenSynth.app"
pyinstaller --noconfirm --windowed --name "Magic LumenSynth" \
  --osx-bundle-identifier com.magiclumensynth.app --icon icon.icns \
  --add-data "lumensynth/page.html:lumensynth" --add-data "lumensynth/modules:lumensynth/modules" --add-data "lumensynth/touchosc:lumensynth/touchosc" \
  --add-data "shaders/MoireField.glsl:shaders" --add-data "shaders/LumenSource.glsl:shaders" --add-data "shaders/LumenLight.glsl:shaders" --add-data "shaders/LumenKey.glsl:shaders" --add-data "shaders/LumenMask.glsl:shaders" --add-data "THIRD_PARTY_NOTICES.md:." --add-data "LICENSE:." --add-data "patches/*.json:patches" \
  --add-binary "libs/omt/macos/libomt.dylib:omt" --add-binary "libs/omt/macos/libvmx.dylib:omt" \
  --collect-submodules lumensynth \
  --collect-all syphon --collect-all cv2 --collect-all cv2_enumerate_cameras --collect-all av --collect-all moderngl --collect-all glcontext --collect-all webview --collect-all rtmidi --collect-all sounddevice --collect-all link --hidden-import _link \
  --exclude-module cyndilib --exclude-module tkinter --exclude-module matplotlib --exclude-module scipy --exclude-module pandas \
  lumensynth_app.py

# macOS stops a bundled app that opens a camera or a microphone unless its Info.plist says why
# (Camera In and the Tracker; audio in, which any input device counts as). PyInstaller, run without a .spec, writes no such key, so it is added here,
# and the app signed again (ad hoc, as PyInstaller signed it): the signature covers Info.plist.
# --deep signs every binary inside again too, PyAV's FFmpeg dylibs (av/.dylibs) among them.
# LSMinimumSystemVersion makes an older macOS refuse to open the app, saying which version it needs.
# Sealing the whole bundle fails, for PyInstaller too (it only warns): the Syphon.framework it
# collects has unsealed files at its root. 0.2.1 shipped that way and runs, so a failed seal warns
# here as well and the build carries on; each binary inside keeps its own signature.
APP="dist/Magic LumenSynth.app"
CAMERA_USAGE="Magic LumenSynth uses the camera for Camera In, to bring live video into your patch."
MICROPHONE_USAGE="Magic LumenSynth listens to the audio input you choose in its Audio settings, so the picture can follow the sound."
MIN_MACOS="14.0"
echo "==> Adding the camera and microphone usage descriptions and the minimum macOS, and signing again"
plutil -replace NSCameraUsageDescription -string "$CAMERA_USAGE" "$APP/Contents/Info.plist"
plutil -replace NSMicrophoneUsageDescription -string "$MICROPHONE_USAGE" "$APP/Contents/Info.plist"
plutil -replace LSMinimumSystemVersion -string "$MIN_MACOS" "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP" || echo "warning: the bundle couldn't be sealed (Syphon.framework), as before 0.2.2"

echo
echo "Done: $(pwd)/$APP"
