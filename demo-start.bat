@echo off
rem Start the APMS demo server on http://127.0.0.1:8081/ and open it in the browser.
rem Uses its own database (backend\var\demo.sqlite3), never the dev database or the APMS service.
setlocal
set "APMS=C:\apm\backend"
set "PY=%APMS%\.venv\Scripts\python.exe"
if not defined DEMO_PORT set "DEMO_PORT=8081"
if not defined DEMO_DB set "DEMO_DB=C:/apm/backend/var/demo.sqlite3"
if not defined DEMO_FILES set "DEMO_FILES=C:\apm\backend\var\demo-files"
set "DJANGO_SETTINGS_MODULE=config.settings.dev"
set "DJANGO_DEBUG=true"
set "DATABASE_URL=sqlite:///%DEMO_DB%"
set "APMS_FILE_ROOT=%DEMO_FILES%"
set "APMS_FEEDBACK_ENABLED=true"
rem Similar project ideas: read with the OpenRouter key in backend\var\openrouter.key, as on the live server.
set "APMS_SIMILARITY_ENABLED=true"

if exist "%DEMO_DB%" (
  rem Bring the demo database up to date with the code, so new models never meet a missing table.
  pushd "%APMS%"
  "%PY%" -X utf8 manage.py migrate -v0
  if errorlevel 1 (
    popd
    echo The demo database could not be updated. Run demo-rebuild.bat.
    pause
    exit /b 1
  )
  popd
)
call :listening
if not errorlevel 1 (
  echo The demo server is already running on port %DEMO_PORT%.
  goto open
)
if not exist "%DEMO_DB%" (
  echo No demo data yet. Run demo-rebuild.bat first.
  pause
  exit /b 1
)
start "APMS demo server %DEMO_PORT%" /D "%APMS%" cmd /k ""%PY%" -X utf8 manage.py runserver 127.0.0.1:%DEMO_PORT% --noreload"
echo Starting the demo server ...
set /a TRIES=0
:wait
ping -n 2 127.0.0.1 >nul
call :listening
if not errorlevel 1 goto open
set /a TRIES+=1
if %TRIES% lss 30 goto wait
echo The demo server did not start. See the "APMS demo server %DEMO_PORT%" window.
pause
exit /b 1
:open
echo Demo: http://127.0.0.1:%DEMO_PORT%/   Password for every demo user: Demo@2026
if not defined DEMO_NO_BROWSER start "" "http://127.0.0.1:%DEMO_PORT%/"
endlocal
exit /b 0

:listening
netstat -ano | findstr /C:"127.0.0.1:%DEMO_PORT% " | findstr /C:"LISTENING" >nul
exit /b %errorlevel%
