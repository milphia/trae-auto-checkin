@echo off
setlocal EnableExtensions
chcp 65001 >nul

set "SCRIPT_DIR=%~dp0"
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"

if not exist "%SCRIPT_DIR%uninstall-windows.ps1" (
    echo [ERROR] uninstall-windows.ps1 not found next to this file.
    goto :fail_pause
)

echo Removing Trae CN auto check-in tasks...
echo.
"%POWERSHELL%" -NoProfile -ExecutionPolicy Bypass -NoLogo -File "%SCRIPT_DIR%uninstall-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo Press any key to close this window.
pause >nul
endlocal & exit /b %EXIT_CODE%

:fail_pause
echo.
echo Press any key to close this window.
pause >nul
endlocal & exit /b 1
