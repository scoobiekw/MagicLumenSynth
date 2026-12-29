#!/bin/bash
# Build "Magic LumenSynth.app" for macOS (Video Out over Syphon, NDI In and Out, the window, USB MIDI).
# NDI In and Out use the NDI runtime installed on the Mac: the build leaves cyndilib's copy out and
# points its modules at the installed one (lumensynth/ndi_runtime.py).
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
python -m pip install -r requirements/app-macos.txt -r requirements/build.txt
python -c 'import moderngl, syphon, webview, rtmidi, av; print("moderngl, syphon, webview, rtmidi and av import OK")'

# The page, the modules' manifests and GLSL, the shared shaders (shaders/*.glsl), the TouchOSC layout, the bundled patches, their clips
# (patches/media) and the third-party notices travel inside the app, where lumensynth/ finds them beside its code.
# The graph walk (graph, params, routers, on_air) compiled with Cython, in a staging copy of the
# package, never in the tree (#699): PyInstaller builds from build/compiled/lumensynth_app.py, so it
# collects that copy. Without Xcode's command-line tools it stays plain Python, and says so.
echo "==> Compiling the graph walk"
python tools/compile_graph.py build/compiled

echo "==> Building Magic LumenSynth.app"
pyinstaller --noconfirm --windowed --name "Magic LumenSynth" \
  --osx-bundle-identifier com.magiclumensynth.app --icon icon.icns \
  --add-data "lumensynth/page.html:lumensynth" --add-data "lumensynth/page:lumensynth/page" --add-data "lumensynth/web_controller.html:lumensynth" --add-data "lumensynth/controller_page:lumensynth/controller_page" --add-data "lumensynth/web_controller_icon.png:lumensynth" --add-data "lumensynth/modules:lumensynth/modules" --add-data "lumensynth/touchosc:lumensynth/touchosc" \
  --add-data "shaders/MoireField.glsl:shaders" --add-data "shaders/LumenSource.glsl:shaders" --add-data "shaders/LumenLight.glsl:shaders" --add-data "shaders/LumenKey.glsl:shaders" --add-data "shaders/LumenMask.glsl:shaders" --add-data "shaders/LumenBlend.glsl:shaders" --add-data "shaders/LumenReveal.glsl:shaders" --add-data "shaders/LumenPaint.glsl:shaders" --add-data "THIRD_PARTY_NOTICES.md:." --add-data "LICENSE:." --add-data "patches/*.json:patches" --add-data "patches/media/*.mp4:patches/media" --add-data "patches/media/*.png:patches/media" \
  --collect-submodules lumensynth \
  --collect-all syphon --collect-all cyndilib --collect-all cv2 --collect-all cv2_enumerate_cameras --collect-all av --collect-all moderngl --collect-all glcontext --collect-all webview --collect-all rtmidi --collect-all sounddevice --collect-all link --hidden-import _link \
  --exclude-module tkinter --exclude-module matplotlib --exclude-module scipy --exclude-module pandas \
  build/compiled/lumensynth_app.py

# macOS stops a bundled app that opens a camera or a microphone unless its Info.plist says why
# (Camera In and the Tracker; audio in, which any input device counts as). PyInstaller, run without a .spec, writes no such key, so it is added here,
# and the app signed again (ad hoc, as PyInstaller signed it): the signature covers Info.plist.
# --deep signs every binary inside again too, PyAV's FFmpeg dylibs (av/.dylibs) among them.
# LSMinimumSystemVersion makes an older macOS refuse to open the app, saying which version it needs.
APP="dist/Magic LumenSynth.app"

# Syphon.framework comes in syphon-python's wheel, and a wheel can't hold symlinks: its
# Versions/Current and the framework's root are full copies of Versions/A. codesign won't seal a
# framework with files at its root, so up to 0.3.01 the app's signature was broken, and macOS
# called a downloaded copy "damaged" with no way to open it. So the copy in the app is laid out
# as a framework should be: Versions/A, Versions/Current a link to it, and the root's entries
# links into Current. syphon loads it from beside its own code: sys._MEIPASS, Contents/Frameworks.
echo "==> Laying out Syphon.framework with its symlinks, so the app can be sealed"
SYPHON_SRC="$(python -c 'import pathlib, syphon; print(pathlib.Path(syphon.__file__).parent / "libs" / "Syphon.framework")')"
LIBS="$APP/Contents/Frameworks/syphon/libs"
# PyInstaller splits a collected folder between Frameworks (code) and Resources (data), linking
# one to the other: clear out both, and any linked folder on the way, before putting it back.
[ -L "$APP/Contents/Frameworks/syphon" ] && rm "$APP/Contents/Frameworks/syphon"
[ -L "$LIBS" ] && rm "$LIBS"
rm -rf "$LIBS/Syphon.framework" "$APP/Contents/Resources/syphon/libs/Syphon.framework"
[ -d "$APP/Contents/Resources/syphon" ] && find "$APP/Contents/Resources/syphon" -type d -empty -delete
FW="$LIBS/Syphon.framework"
mkdir -p "$FW/Versions"
cp -R "$SYPHON_SRC/Versions/A" "$FW/Versions/A"
for f in "$SYPHON_SRC/Resources/"*; do          # License.txt is only in the root's Resources
  [ -e "$f" ] || continue
  [ -e "$FW/Versions/A/Resources/$(basename "$f")" ] || cp -R "$f" "$FW/Versions/A/Resources/"
done
ln -s A "$FW/Versions/Current"
for entry in "$FW/Versions/A/"*; do              # a signature stays in its version, never at the root
  [ "$(basename "$entry")" = _CodeSignature ] || ln -s "Versions/Current/$(basename "$entry")" "$FW/$(basename "$entry")"
done

CAMERA_USAGE="Magic LumenSynth uses the camera for Camera In, to bring live video into your patch."
MICROPHONE_USAGE="Magic LumenSynth listens to the audio input you choose in its Audio settings, so the picture can follow the sound."
MIN_MACOS="14.0"
echo "==> Adding the camera and microphone usage descriptions and the minimum macOS, and signing again"
plutil -replace NSCameraUsageDescription -string "$CAMERA_USAGE" "$APP/Contents/Info.plist"
plutil -replace NSMicrophoneUsageDescription -string "$MICROPHONE_USAGE" "$APP/Contents/Info.plist"
plutil -replace LSMinimumSystemVersion -string "$MIN_MACOS" "$APP/Contents/Info.plist"

# NDI In and Out: cyndilib's modules are pointed at the NDI runtime installed on the Mac
# (/usr/local/lib/libndi.dylib) and its own copy is left out, which NDI's SDK licence requires
# (tools/link_ndi_runtime_mac.sh says how; lumensynth/ndi_runtime.py why).
echo "==> Pointing cyndilib at the NDI runtime installed on the Mac, and leaving its own copy out"
bash tools/link_ndi_runtime_mac.sh "$APP"

codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"        # a broken seal: macOS calls the downloaded app "damaged"

echo
echo "Done: $(pwd)/$APP"
