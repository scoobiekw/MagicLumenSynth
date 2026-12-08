@echo off
rem PROTOTYPE #63: builds dist\ViewerPrototype63.exe (a console app). Needs Python 3.12+ (PYTHON, else py -3.12).
setlocal
cd /d "%~dp0\..\.."
if not defined PYTHON set PYTHON=py -3.12
%PYTHON% -m pip install -q numpy pillow "moderngl<6" glcontext glfw SpoutGL pywebview pyinstaller || exit /b 1
%PYTHON% -m PyInstaller --noconfirm --onefile --console --name ViewerPrototype63 ^
 --add-data "lumensynth/page.html;lumensynth" --add-data "lumensynth/modules;lumensynth/modules" ^
 --add-data "shaders/MoireField.glsl;shaders" ^
 --collect-submodules lumensynth ^
 --collect-all SpoutGL --collect-all webview --collect-all glcontext --collect-all moderngl --collect-all glfw ^
 --exclude-module tkinter --exclude-module matplotlib --exclude-module scipy --exclude-module pandas ^
 prototypes\viewers_63\viewers_63.py || exit /b 1
echo Built dist\ViewerPrototype63.exe
