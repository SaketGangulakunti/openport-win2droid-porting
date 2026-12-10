@echo off
rem ------------------------------------------------------------------
rem  OpenPort — Build Once. Play Anywhere.
rem  Double-click to run interactively, or drag an .exe onto this file,
rem  or run from a terminal:
rem      OpenPort.bat C:\path\to\app.exe
rem      OpenPort.bat https://example.com
rem      OpenPort.bat C:\folder\full\of\exes
rem ------------------------------------------------------------------
setlocal
title OpenPort - Build Once. Play Anywhere.
cd /d "%~dp0"

"tools\python\python.exe" -E -s "openport\openport_main.py" %*
set RC=%ERRORLEVEL%

if not "%RC%"=="0" (
  echo.
  echo OpenPort finished with code %RC%. Details: logs\openport.log
  pause
)
endlocal
