@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "SCRIPT_DIR=%~dp0"
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if not exist "%SCRIPT_DIR%install-windows.ps1" (
    echo [ERROR] install-windows.ps1 not found next to this file.
    echo Keep all files in the same folder and run install.bat again.
    goto :fail_pause
)

if not exist "%SCRIPT_DIR%checkin.py" (
    echo [ERROR] checkin.py not found next to this file.
    echo Keep all files in the same folder and run install.bat again.
    goto :fail_pause
)

echo Installing Trae CN auto check-in...
echo.
"%POWERSHELL%" -NoProfile -ExecutionPolicy Bypass -NoLogo -File "%SCRIPT_DIR%install-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if "%EXIT_CODE%"=="0" goto :install_ok
if "%EXIT_CODE%"=="2" goto :login_failed
if "%EXIT_CODE%"=="3" goto :elevation_required
goto :install_failed

:install_ok
echo Installation finished.
goto :finish

:login_failed
echo Installation stopped.
echo Read the message above, fix the problem and run install.bat again.
goto :finish

:elevation_required
echo Installation was blocked by Windows permissions.
echo.
echo Right-click install.bat and choose "Run as administrator".
goto :finish

:install_failed
echo Installation did not complete (exit code %EXIT_CODE%).
echo.
echo Read the message above, fix the problem and run install.bat again.
goto :finish

:finish
echo.
echo Press any key to close this window.
pause >nul
endlocal & exit /b %EXIT_CODE%

:fail_pause
echo.
echo Press any key to close this window.
pause >nul
endlocal & exit /b 1
