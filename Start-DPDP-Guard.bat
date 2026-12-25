@echo off
rem Double-click to start DPDP Guard on Windows. It never deletes your scans or settings.
title DPDP Guard
cd /d "%~dp0"

if not exist ".git" goto start
where git >nul 2>nul
if errorlevel 1 goto start
echo Looking for a newer version ...
git pull --ff-only
if errorlevel 1 echo No update this time. The version on this computer is started.

:start
rem The folder that "Files, A folder on the list" offers. Put CSV, Excel, JSON and log files into it.
set "FILES=%USERPROFILE%\Desktop\DPDP files to scan"
if not exist "%FILES%" mkdir "%FILES%"
if not defined DPDP_FILE_FOLDERS set "DPDP_FILE_FOLDERS=%FILES%"

echo The first start takes a few minutes. The browser opens by itself.
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\start-local.ps1" -NoUpdate
echo.
echo DPDP Guard has stopped.
pause
