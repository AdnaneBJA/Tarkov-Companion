@echo off
cd /d "%~dp0"
set /p RUN=<python_path.txt
if not defined RUN (echo Lance d'abord installer.bat & pause & exit /b 1)
set "RUNW=%RUN:python.exe=pythonw.exe%"
if exist "%RUNW%" (start "" "%RUNW%" tarkov_mapper\mapper.py) else (start "" "%RUN%" tarkov_mapper\mapper.py)
