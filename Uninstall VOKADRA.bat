@echo off
setlocal EnableExtensions
chcp 65001 >nul
rem VOKADRA standalone bundle uninstaller.
rem Never run the installed env\Scripts\python.exe or a bare python/py
rem from PATH here: an old install may have built that env with a system
rem Python of a different version (for example 3.14), which crashes
rem loading this bundle's 3.13 DLLs with a python313.dll conflict.
rem Removal below needs no Python at all. The only Python this script
rem may run is the bundle's embedded one, by explicit path, and
rem inherited Python environment variables are cleared first.
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONSTARTUP="
title Uninstall VOKADRA
set "SRC=%~dp0"
set "EMBEDDED_PYTHON=%SRC%python.exe"
set "TARGET=%LOCALAPPDATA%\VOKADRA"
if defined VOKADRA_TARGET set "TARGET=%VOKADRA_TARGET%"
echo.
echo   Uninstall VOKADRA
echo   -----------------
echo.
if /I "%SRC%"=="%TARGET%\app\" goto from_installed
if exist "%EMBEDDED_PYTHON%" "%EMBEDDED_PYTHON%" -m vokadra version >nul 2>&1
if not exist "%TARGET%" goto not_installed
set "CONFIRM="
set /p "CONFIRM=  Remove VOKADRA from this PC? Your own .vkd files are kept [Y,N]? "
if /I not "%CONFIRM%"=="Y" goto cancelled
reg delete "HKCU\Software\Classes\.vkd" /f >nul 2>&1
reg delete "HKCU\Software\Classes\.vk" /f >nul 2>&1
reg delete "HKCU\Software\Classes\VOKADRA.Program" /f >nul 2>&1
ie4uinit.exe -show >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "$drop=@('%TARGET%\bin','%TARGET%','%TARGET%\env\Scripts','%SRC%','%SRC:~0,-1%'); $p=[Environment]::GetEnvironmentVariable('Path','User'); if ($p) { $keep=@($p -split ';' | Where-Object { $_ -and ($drop -notcontains $_) }); [Environment]::SetEnvironmentVariable('Path', ($keep -join ';'), 'User') }"
rmdir /s /q "%TARGET%"
if exist "%TARGET%" goto in_use
echo.
echo   VOKADRA has been removed. Your AI settings are still in %APPDATA%\vokadra
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 0
:not_installed
echo   VOKADRA is not installed in %TARGET%.
reg delete "HKCU\Software\Classes\.vkd" /f >nul 2>&1
reg delete "HKCU\Software\Classes\.vk" /f >nul 2>&1
reg delete "HKCU\Software\Classes\VOKADRA.Program" /f >nul 2>&1
ie4uinit.exe -show >nul 2>&1
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 0
:cancelled
echo   Nothing was removed.
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 0
:from_installed
echo   Please run "Uninstall VOKADRA.bat" from the downloaded bundle
echo   folder, not from the installed copy, so it can remove itself.
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 1
:in_use
echo   Some files are still in use. Close VOKADRA programs, then delete:
echo   %TARGET%
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 1
