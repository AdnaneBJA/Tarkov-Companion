@echo off
setlocal
REM Cree TarkovMapperLocal.exe (plus besoin de Python pour le lancer ensuite).
REM A lancer apres installer.bat. Resultat : dossier dist\TarkovMapperLocal
cd /d "%~dp0"
set /p RUN=<python_path.txt
if not defined RUN (echo Lance d'abord installer.bat & pause & exit /b 1)
"%RUN%" -m pip install --upgrade pyinstaller || (echo Echec installation PyInstaller & pause & exit /b 1)
"%RUN%" -m PyInstaller --noconfirm --clean --windowed --name TarkovMapperLocal ^
  --icon tarkov_mapper\icon.ico --paths tarkov_mapper ^
  --hidden-import setup_maps --hidden-import setup_data ^
  --add-data "tarkov_mapper\extracts_snapshot.json;." ^
  --distpath dist --workpath build tarkov_mapper\mapper.py || (echo Echec de la compilation & pause & exit /b 1)
REM Copie les cartes deja telechargees et tes reglages a cote du .exe
if exist tarkov_mapper\maps_cache xcopy /e /i /y /q tarkov_mapper\maps_cache dist\TarkovMapperLocal\maps_cache >nul
if exist tarkov_mapper\config.json copy /y tarkov_mapper\config.json dist\TarkovMapperLocal\ >nul
echo.
echo Termine ! Ton application : dist\TarkovMapperLocal\TarkovMapperLocal.exe
echo Tu peux deplacer tout le dossier dist\TarkovMapperLocal ou tu veux et creer un raccourci vers le .exe.
explorer dist\TarkovMapperLocal
pause
