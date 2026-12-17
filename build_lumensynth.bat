@echo off
rem Build MagicLumenSynth.exe (Video Out and Texture In over Spout, NDI In and Out, OMT In and Out, Camera In, the window, USB MIDI). Output goes to .\dist
rem NDI In and Out use the NDI runtime installed on the computer: the build leaves cyndilib's copy out (lumensynth/ndi_runtime.py).
setlocal
cd /d "%~dp0"

rem Needs Python 3.12+. Uses the py launcher's 3.12 unless PYTHON is set.
if not defined PYTHON set PYTHON=py -3.12
%PYTHON% -c "import sys; assert sys.version_info >= (3, 12), 'Python 3.12+ needed'" || exit /b 1

%PYTHON% -m pip install -r requirements\app-windows.txt pyinstaller || exit /b 1

rem OMT In and Out's libomt (MIT, the pinned release, checked) and libvmx (MIT, built from source with MSVC: tools\build_libvmx.py), into libs\omt\windows, bundled as omt\.
%PYTHON% tools\fetch_omt.py || exit /b 1

rem --windowed: no console. The page, the modules' manifests and GLSL, the shared shaders (shaders/*.glsl),
rem the TouchOSC layout, the bundled patches (patches/*.json), the licence and the third-party notices travel inside the exe, where lumensynth/ finds them beside its code.
rem The spec is written first, so tools/leave_out_ndi_runtime.py can take the NDI runtime out of it.
%PYTHON% -m PyInstaller.utils.cliutils.makespec --onefile --windowed --name MagicLumenSynth --icon icon.ico ^
 --add-data "lumensynth/page.html;lumensynth" --add-data "lumensynth/modules;lumensynth/modules" --add-data "lumensynth/touchosc;lumensynth/touchosc" ^
 --add-data "shaders/MoireField.glsl;shaders" --add-data "shaders/LumenSource.glsl;shaders" --add-data "shaders/LumenLight.glsl;shaders" --add-data "shaders/LumenKey.glsl;shaders" --add-data "shaders/LumenMask.glsl;shaders" --add-data "THIRD_PARTY_NOTICES.md;." --add-data "LICENSE;." --add-data "patches/*.json;patches" ^
 --add-binary "libs/omt/windows/libomt.dll;omt" --add-binary "libs/omt/windows/libvmx.dll;omt" ^
 --collect-submodules lumensynth ^
 --collect-all SpoutGL --collect-all glfw --collect-all cyndilib --collect-all cv2 --collect-all cv2_enumerate_cameras --collect-all av --collect-all webview --collect-all glcontext --collect-all moderngl --collect-all rtmidi --collect-all sounddevice --collect-all soundcard --collect-all link --hidden-import _link ^
 --exclude-module tkinter --exclude-module matplotlib --exclude-module scipy --exclude-module pandas ^
 lumensynth_app.py || exit /b 1
%PYTHON% tools\leave_out_ndi_runtime.py MagicLumenSynth.spec || exit /b 1
rem A copy running from dist\ locks its exe, and PyInstaller would fail at its last step: move it
rem aside (Windows allows renaming a running exe) and leave that copy running.
powershell -NoProfile -Command "$p = Join-Path $PWD 'dist\MagicLumenSynth.exe'; if ((Test-Path $p) -and (Get-Process | Where-Object { $_.Path -eq $p })) { $a = 'MagicLumenSynth-running-' + (Get-Date -Format yyyyMMddHHmmss) + '.exe'; Rename-Item $p $a; 'Moved the running MagicLumenSynth.exe aside as dist\' + $a + '; delete it once that copy has quit.' }" || exit /b 1
%PYTHON% -m PyInstaller --noconfirm MagicLumenSynth.spec || exit /b 1
echo Built %~dp0dist\MagicLumenSynth.exe
