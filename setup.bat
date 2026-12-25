@echo off
rem One-time setup on each computer: where orders are saved, desktop icons, and the 15-minute Amazon check.
cd /d "%~dp0"
if exist "PhotoLab Desk.exe" ("PhotoLab Desk.exe" --setup) else (.venv\Scripts\python photolab_desk.py --setup)
pause
