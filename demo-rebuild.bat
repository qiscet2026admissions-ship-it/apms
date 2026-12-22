@echo off
rem Rebuild the APMS demo data dated from today, then start the demo server.
rem Deletes everything in the DEMO database only (backend\var\demo.sqlite3); the dev database
rem and the APMS service are not touched. Run "demo-rebuild.bat full" for every Year, Branch and
rem Section (about 12,000 students; takes several minutes).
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

set "SIZE="
if /I "%~1"=="full" set "SIZE=--full"
call "%~dp0demo-stop.bat" quiet
cd /d "%APMS%"
echo Preparing the demo database ...
"%PY%" -X utf8 manage.py migrate -v0
if errorlevel 1 goto failed
echo Building the demo data, dated from today ...
"%PY%" -X utf8 manage.py create_demo_data --reset %SIZE% 2>"%APMS%\var\demo-rebuild.log"
if errorlevel 1 goto failed
call "%~dp0demo-start.bat"
endlocal
exit /b 0
:failed
echo.
echo The demo data could not be built. Details: %APMS%\var\demo-rebuild.log
pause
endlocal
exit /b 1
