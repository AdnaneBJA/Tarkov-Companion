@echo off
cd /d "%~dp0"
set /p RUN=<python_path.txt
if not defined RUN (echo Run installer.bat first & pause & exit /b 1)
set "RUNW=%RUN:python.exe=pythonw.exe%"
if exist "%RUNW%" (start "" "%RUNW%" quetes\app.py) else (start "" "%RUN%" quetes\app.py)
