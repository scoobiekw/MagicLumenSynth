@echo off
rem Build HappyMagic.exe, the window that converts clips to HAP (happymagic\), into .\dist: one file, with ffmpeg inside.
rem   set FFMPEG=C:\path\to\ffmpeg.exe      an ffmpeg that writes HAP (gyan.dev's full build does); default: the one on the PATH
rem   set PYTHON=...                        Python 3.12+ with PyInstaller; default: py -3.12, and it is installed
rem The exe carries ffmpeg, which is GPL: give ffmpeg's licence and where its source is along with a copy you hand on.
setlocal
cd /d "%~dp0"
if not defined PYTHON (
  set PYTHON=py -3.12
  py -3.12 -m pip install pyinstaller || exit /b 1
)
if not defined FFMPEG for /f "delims=" %%f in ('where ffmpeg.exe') do if not defined FFMPEG set FFMPEG=%%f
if not exist "%FFMPEG%" echo No ffmpeg.exe: put it on the PATH, or set FFMPEG.& exit /b 1
"%FFMPEG%" -v quiet -encoders | findstr /r /c:" hap " >nul || (echo %FFMPEG% can't write HAP.& exit /b 1)
%PYTHON% -m PyInstaller --noconfirm --log-level WARN --onefile --windowed --name HappyMagic --icon "%CD%\happymagic\happymagic.ico" ^
 --specpath build --workpath build\happymagic --paths "%CD%" --add-data "%CD%\happymagic\happymagic.ico;happymagic" --add-binary "%FFMPEG%;." ^
 --exclude-module numpy --exclude-module PIL --exclude-module lumensynth ^
 happymagic\__main__.py || exit /b 1
start /wait "" dist\HappyMagic.exe --self-test "%CD%\build\happymagic\self-test.json"
if errorlevel 1 type build\happymagic\self-test.json & exit /b 1
echo Built dist\HappyMagic.exe, and it converts.
