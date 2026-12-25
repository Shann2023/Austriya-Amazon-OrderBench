@echo off
rem Builds the app for computers without Python: dist\Austriya Amazon OrderBench.zip. Run on the owner's PC only.
cd /d "%~dp0"
.venv\Scripts\python -m pip install --quiet pyinstaller || goto :fail
.venv\Scripts\python -m unittest discover tests || goto :fail
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onedir --name "Austriya Amazon OrderBench" photolab_desk.py || goto :fail
copy /y products.csv "dist\Austriya Amazon OrderBench\" >nul
copy /y setup.bat "dist\Austriya Amazon OrderBench\Setup.bat" >nul
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\Austriya Amazon OrderBench' -DestinationPath 'dist\Austriya Amazon OrderBench.zip'"
echo.
echo Done: dist\Austriya Amazon OrderBench.zip  (config.json is NOT included - copy it to the lab computer separately)
pause
exit /b
:fail
echo Build failed - nothing was made. Read the messages above.
pause
