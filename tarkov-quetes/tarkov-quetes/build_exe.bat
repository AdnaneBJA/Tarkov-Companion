@echo off
setlocal
REM Cree QuetesEnCommun.exe (plus besoin de Python pour le lancer ensuite).
REM A lancer apres installer.bat. Resultat : dossier dist\QuetesEnCommun
cd /d "%~dp0"
set /p RUN=<python_path.txt
if not defined RUN (echo Run installer.bat first & pause & exit /b 1)
"%RUN%" -m pip install --upgrade pyinstaller || (echo PyInstaller installation failed & pause & exit /b 1)
"%RUN%" -m PyInstaller --noconfirm --clean --windowed --name QuetesEnCommun ^
  --icon quetes\icon.ico --paths quetes ^
  --hidden-import setup_quests --hidden-import quests_core ^
  --add-data "quetes\icon.ico;." ^
  --distpath dist --workpath build quetes\app.py || (echo Build failed & pause & exit /b 1)
REM Copie la liste des quetes deja telechargee et tes reglages a cote du .exe
if exist quetes\data xcopy /e /i /y /q quetes\data dist\QuetesEnCommun\data >nul
if exist quetes\config.json copy /y quetes\config.json dist\QuetesEnCommun\ >nul
echo.
echo Done! Your app: dist\QuetesEnCommun\QuetesEnCommun.exe
echo Send the whole dist\QuetesEnCommun folder to your friend (zip): nothing to install.
explorer dist\QuetesEnCommun
pause
