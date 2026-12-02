@echo off
setlocal
REM Installation (une seule fois) : dependances + telechargement de la liste des quetes
cd /d "%~dp0"

REM 1) Trouver Python 3.10+ : lanceur "py", puis "python", puis une installation par utilisateur.
REM    S'il n'y en a pas, on l'installe automatiquement (winget, sinon python.org).
set "PY="
call :trypy py -3
if not defined PY call :trypy python
if not defined PY call :findlocal
if not defined PY (
  echo.
  echo Python 3.10+ not found. Installing Python 3.12 automatically...
  call :installpython
  call :findlocal
)
if not defined PY (
  echo.
  echo Automatic Python installation failed.
  echo Install Python manually from https://www.python.org/downloads/
  echo with "Add python.exe to PATH" checked, then run installer.bat again.
  pause & exit /b 1
)
echo Python used:
%PY% -c "import sys; print(sys.executable, sys.version)"
goto :pythonok

:trypy
REM Accepte seulement un Python 3.10+ qui n'est pas le raccourci du Microsoft Store
%* -c "import sys; sys.exit(0 if sys.version_info>=(3,10) and 'WindowsApps' not in sys.executable else 1)" >nul 2>&1 && set "PY=%*"
exit /b 0

:findlocal
for %%V in (313 312 311 310) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
)
exit /b 0

:installpython
where winget >nul 2>&1 && (
  echo Installing via winget...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" exit /b 0
)
echo Downloading the official installer from python.org...
set "PYSETUP=%TEMP%\python-3.12.8-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile $env:PYSETUP"
if not exist "%PYSETUP%" (echo Python download failed. & exit /b 1)
echo Silent Python install (for your user, 1 to 2 minutes)...
"%PYSETUP%" /quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_launcher=0 Include_test=0
del "%PYSETUP%" >nul 2>&1
exit /b 0

:pythonok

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
  echo .venv environment created.
  set "RUN=.venv\Scripts\python.exe"
) else (
  echo Could not create .venv ^(ensurepip^). Installing for your user instead.
  %PY% -m pip --version >nul 2>&1 || %PY% -m ensurepip --user >nul 2>&1
  %PY% -m pip --version >nul 2>&1 || (
    echo pip is missing from this Python. Reinstall Python from python.org ^(with the pip option checked^).
    pause & exit /b 1
  )
  %PY% -c "import sys; open('python_path.txt','w').write(sys.executable)"
  set /p RUN=<python_path.txt
)

"%RUN%" -m pip install --upgrade pip
"%RUN%" -m pip install -r requirements.txt || (echo PySide6 installation failed. & pause & exit /b 1)
> python_path.txt echo %RUN%

"%RUN%" quetes\setup_quests.py
echo.
echo Installation complete. Run "lancer.bat" to start Shared Quests.
pause
