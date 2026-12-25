@echo off
rem One-time setup on each computer: where orders are saved, desktop icons, the 15-minute Amazon check and the Check Amazon now button.
cd /d "%~dp0"
if exist "Austriya Amazon OrderBench.exe" ("Austriya Amazon OrderBench.exe" --setup) else (.venv\Scripts\python photolab_desk.py --setup)
pause
