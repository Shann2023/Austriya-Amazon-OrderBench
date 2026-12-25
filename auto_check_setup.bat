@echo off
rem Checks Amazon every 15 minutes (and soon after the PC starts) with no window. Run once per computer.
powershell -NoProfile -Command "$d='%~dp0'; $a=New-ScheduledTaskAction -Execute ($d+'.venv\Scripts\pythonw.exe') -Argument 'photolab_desk.py --check' -WorkingDirectory $d; $t=New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 15); $s=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10); Register-ScheduledTask -TaskName 'Austriya Amazon OrderBench - check Amazon' -Action $a -Trigger $t -Settings $s -Force | Out-Null; 'Done: Amazon is now checked every 15 minutes.'"
pause
