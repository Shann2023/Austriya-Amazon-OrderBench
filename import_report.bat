@echo off
rem Drag an order report onto this file. Double-clicked without one, it offers the newest report in Downloads.
cd /d "%~dp0"
if "%~1"=="" (.venv\Scripts\python photolab_desk.py) else (.venv\Scripts\python photolab_desk.py --report "%~1")
pause
