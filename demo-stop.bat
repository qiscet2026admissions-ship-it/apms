@echo off
rem Stop the APMS demo server on port 8081. The dev server and the APMS service keep running.
rem demo-stop.ps1 stops only the demo's own processes. It never closes windows by title: Windows Terminal runs the
rem demo's window and every PowerShell tab in one process, and a title match once closed them all.
setlocal
if not defined DEMO_PORT set "DEMO_PORT=8081"
set "FOUND=1"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0demo-stop.ps1" -Port %DEMO_PORT%
if errorlevel 1 set "FOUND="
if /I not "%~1"=="quiet" (
  if defined FOUND (echo Demo server stopped.) else (echo The demo server was not running.)
  ping -n 3 127.0.0.1 >nul
)
endlocal
