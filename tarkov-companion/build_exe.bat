@echo off
setlocal
REM Builds dist\TarkovCompanion\TarkovCompanion.exe (no Python needed to run it).
REM Usage: double-click, or run "build_exe.bat" from PyCharm's terminal.
REM Optional: build_exe.bat "C:\path\to\python.exe"   (otherwise uses py -3 / python)
cd /d "%~dp0"

set "PY="
if not "%~1"=="" set PY="%~1"
if not defined PY (py -3 -c "import PySide6" >nul 2>&1 && set "PY=py -3")
if not defined PY (python -c "import PySide6" >nul 2>&1 && set "PY=python")
if not defined PY (
  echo Could not find a Python with PySide6 installed.
  echo Run: build_exe.bat "C:\path\to\python.exe"
  pause & exit /b 1
)
echo Using:
%PY% -c "import sys; print(sys.executable, sys.version)"

%PY% -m pip install --upgrade pyinstaller || (echo PyInstaller installation failed & pause & exit /b 1)
%PY% -m PyInstaller --noconfirm --clean --windowed --name TarkovCompanion ^
  --icon tarkov_mapper\icon.ico --paths tarkov_mapper --paths quetes ^
  --hidden-import core --hidden-import setup_maps --hidden-import setup_data ^
  --hidden-import quests_core --hidden-import setup_quests --hidden-import wiki_guides ^
  --add-data "tarkov_mapper\extracts_snapshot.json;." ^
  --add-data "quetes\icon.ico;." ^
  --distpath dist --workpath build main.py || (echo Build failed & pause & exit /b 1)

REM Bundle the already-downloaded maps and quest list (NOT your config files:
REM those hold your name, friends' codes, screenshot folder, window position...)
if exist tarkov_mapper\maps_cache xcopy /e /i /y /q tarkov_mapper\maps_cache dist\TarkovCompanion\tarkov_mapper\maps_cache >nul
if exist quetes\data xcopy /e /i /y /q quetes\data dist\TarkovCompanion\quetes\data >nul

echo.
echo Done! Your app: dist\TarkovCompanion\TarkovCompanion.exe
echo To share it: zip the whole dist\TarkovCompanion folder and send the zip.
if "%NOPAUSE%"=="" (explorer dist\TarkovCompanion & pause)
