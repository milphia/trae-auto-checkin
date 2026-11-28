@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
set "CHECK_CODE=1"
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "PYTHON="
where python >nul 2>nul
if not errorlevel 1 (
    for /f "delims=" %%P in ('where python') do if not defined PYTHON set "PYTHON=%%P"
)
if not defined PYTHON (
    for /d %%D in ("%ProgramFiles%\Python3*") do if not defined PYTHON if exist "%%~fD\python.exe" set "PYTHON=%%~fD\python.exe"
)
if not defined PYTHON (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if not defined PYTHON if exist "%%~fD\python.exe" set "PYTHON=%%~fD\python.exe"
)
if not defined PYTHON (
    where py >nul 2>nul
    if not errorlevel 1 set "PYTHON=py"
)

where git >nul 2>nul
if errorlevel 1 (
    goto :no_git
)

echo Updating Trae CN auto check-in...
echo.
git pull --ff-only
if errorlevel 1 (
    echo.
    echo Git update failed. Fix the message above and try again.
    set "CHECK_CODE=1"
    goto :finish
)
goto :check_tasks

:no_git
echo Git not found, updating from the latest Release...
echo.
"%POWERSHELL%" -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%update-no-git.ps1"
if errorlevel 1 (
    echo.
    echo Download update failed. Download the Release zip manually.
    set "CHECK_CODE=1"
    goto :finish
)
goto :check_tasks

:check_tasks
echo.
echo Checking scheduled tasks...
if not defined PYTHON (
    echo Python not found. Install Python 3.10+ and run update.bat again.
    set "CHECK_CODE=1"
    goto :finish
)
"%PYTHON%" .\checkin.py doctor --dry-run
set "CHECK_CODE=%ERRORLEVEL%"
echo.
if "%CHECK_CODE%"=="0" (
    echo Update check finished.
) else if "%CHECK_CODE%"=="4" (
    echo The scheduled task does not point to this folder.
    echo Run install.bat to update it.
) else (
    echo Check did not complete. Read the message above.
)
goto :finish

:finish
echo.
echo Press any key to close this window.
pause >nul
endlocal & exit /b %CHECK_CODE%
