@echo off
rem Builds the app for computers without Python: dist\PhotoLab Desk.zip. Run on the owner's PC only.
cd /d "%~dp0"
.venv\Scripts\python -m pip install --quiet pyinstaller || goto :fail
.venv\Scripts\python -m unittest discover tests || goto :fail
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onedir --name "PhotoLab Desk" photolab_desk.py || goto :fail
copy /y products.csv "dist\PhotoLab Desk\" >nul
copy /y setup.bat "dist\PhotoLab Desk\Setup.bat" >nul
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\PhotoLab Desk' -DestinationPath 'dist\PhotoLab Desk.zip'"
echo.
echo Done: dist\PhotoLab Desk.zip  (config.json is NOT included - copy it to the lab computer separately)
pause
exit /b
:fail
echo Build failed - nothing was made. Read the messages above.
pause
