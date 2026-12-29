@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0antigravity.ps1" stop
if errorlevel 1 pause
