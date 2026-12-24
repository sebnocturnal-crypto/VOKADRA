@echo off
setlocal
title Uninstall VOKADRA
set "TARGET=%LOCALAPPDATA%\VOKADRA"

echo.
if not exist "%TARGET%\env\Scripts\python.exe" (
    echo   VOKADRA is not installed.
    goto finish
)
choice /c YN /m "  Remove VOKADRA from this PC? Your own .vkd files are kept"
if errorlevel 2 goto finish

"%TARGET%\env\Scripts\python.exe" -m vokadra.windows uninstall
if errorlevel 1 goto finish
rmdir /s /q "%TARGET%"
echo.
if exist "%TARGET%" (
    echo   Some files are still in use. Close VOKADRA programs, then delete this folder:
    echo   %TARGET%
) else (
    echo   VOKADRA has been removed. Your AI settings are still in %APPDATA%\vokadra
)

:finish
echo.
pause
