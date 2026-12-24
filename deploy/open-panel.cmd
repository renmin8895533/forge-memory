@echo off
pwsh.exe -NoLogo -NoProfile -STA -File "%~dp0panel-key.ps1" -Mode Open
if errorlevel 1 pause
