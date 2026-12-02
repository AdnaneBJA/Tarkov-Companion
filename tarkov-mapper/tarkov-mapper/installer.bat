@echo off
setlocal
REM Installation (une seule fois) : dependances + telechargement des cartes
cd /d "%~dp0"

REM 1) Trouver Python : d'abord le lanceur "py" (installation python.org), sinon "python"
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python est introuvable. Installe Python 3.10 ou plus recent depuis https://www.python.org/downloads/
  echo en cochant "Add python.exe to PATH", puis relance installer.bat.
  pause & exit /b 1
)
echo Python utilise :
%PY% -c "import sys; print(sys.executable, sys.version)"
%PY% -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" || (echo Python 3.10+ requis. & pause & exit /b 1)
%PY% -c "import sys; sys.exit(1 if 'WindowsApps' in sys.executable else 0)" || (
  echo.
  echo ATTENTION : c'est le Python du Microsoft Store, qui pose souvent probleme.
  echo Si l'installation echoue, installe Python depuis python.org.
  echo.
)

REM 2) Environnement isole (.venv). En cas d'echec, on se rabat sur une installation utilisateur.
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv >nul 2>&1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m pip --version >nul 2>&1 || ".venv\Scripts\python.exe" -m ensurepip --upgrade >nul 2>&1
  ".venv\Scripts\python.exe" -m pip --version >nul 2>&1 || (rmdir /s /q ".venv")
) else (
  if exist ".venv" rmdir /s /q ".venv"
)

if exist ".venv\Scripts\python.exe" (
  echo Environnement .venv cree.
  set "RUN=.venv\Scripts\python.exe"
) else (
  echo Le .venv n'a pas pu etre cree ^(ensurepip^). Installation pour ton utilisateur a la place.
  %PY% -m pip --version >nul 2>&1 || %PY% -m ensurepip --user >nul 2>&1
  %PY% -m pip --version >nul 2>&1 || (
    echo pip est absent de ce Python. Reinstalle Python depuis python.org ^(option pip cochee^).
    pause & exit /b 1
  )
  for /f "delims=" %%i in ('%PY% -c "import sys; print(sys.executable)"') do set "RUN=%%i"
)

"%RUN%" -m pip install --upgrade pip
"%RUN%" -m pip install -r requirements.txt || (echo Echec de l'installation de PySide6. & pause & exit /b 1)
> python_path.txt echo %RUN%

"%RUN%" tarkov_mapper\setup_maps.py
"%RUN%" tarkov_mapper\setup_data.py
echo.
echo Installation terminee. Lance "lancer.bat" pour demarrer Tarkov Mapper.
pause
