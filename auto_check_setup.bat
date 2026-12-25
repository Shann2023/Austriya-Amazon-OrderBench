@echo off
rem Checks Amazon every 15 minutes (and soon after the PC starts) with no window. Run once per computer.
rem Also sets up the orderbench: link, so the "Check Amazon now" button on the worklist can start the same check.
powershell -NoProfile -Command "$d='%~dp0'; $a=New-ScheduledTaskAction -Execute ($d+'.venv\Scripts\pythonw.exe') -Argument 'photolab_desk.py --check' -WorkingDirectory $d; $t=New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 15); $s=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10); Register-ScheduledTask -TaskName 'Austriya Amazon OrderBench - check Amazon' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Done: Amazon is now checked every 15 minutes.'"
reg add "HKCU\Software\Classes\orderbench" /ve /d "URL:Austriya Amazon OrderBench" /f >nul
reg add "HKCU\Software\Classes\orderbench" /v "URL Protocol" /d "" /f >nul
reg add "HKCU\Software\Classes\orderbench\shell\open\command" /ve /d "conhost.exe --headless schtasks.exe /run /tn \"Austriya Amazon OrderBench - check Amazon\"" /f >nul
echo Done: the "Check Amazon now" button on the worklist works on this computer.
pause
