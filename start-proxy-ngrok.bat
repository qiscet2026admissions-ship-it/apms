@echo off
setlocal
netstat -ano | findstr /C:":8099 " | findstr /C:"LISTENING" >nul
if errorlevel 1 (
  start "APMS proxy" cmd /k C:\apm\backend\.venv\Scripts\python.exe C:\apm\portal-proxy.py
  ping -n 3 127.0.0.1 >nul
) else (
  echo Proxy is already running on port 8099.
)
netstat -ano | findstr /C:":4040 " | findstr /C:"LISTENING" >nul
if errorlevel 1 (
  start "ngrok" cmd /k C:\ngrok\ngrok.exe http 8099
) else (
  echo ngrok is already running.
)
endlocal