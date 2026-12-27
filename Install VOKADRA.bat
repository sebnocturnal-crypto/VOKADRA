@echo off
setlocal EnableExtensions
chcp 65001 >nul
rem VOKADRA standalone bundle installer.
rem This script must only ever run the Python embedded in this bundle,
rem by its explicit path. Never use a bare python/py from PATH: a system
rem Python of a different version (for example 3.14) loading this
rem bundle's 3.13 DLLs crashes with a python313.dll conflict.
rem Clear inherited Python environment variables for the same reason.
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONSTARTUP="
title Install VOKADRA
set "SRC=%~dp0"
set "EMBEDDED_PYTHON=%SRC%python.exe"
set "TARGET=%LOCALAPPDATA%\VOKADRA"
if defined VOKADRA_TARGET set "TARGET=%VOKADRA_TARGET%"
echo.
echo   Installing VOKADRA
echo   ------------------
echo.
if not exist "%EMBEDDED_PYTHON%" goto no_bundle
if not exist "%SRC%Lib\site-packages\vokadra\__main__.py" goto no_bundle
echo   1 of 3: Checking the bundled runtime...
"%EMBEDDED_PYTHON%" -m vokadra version >nul
if errorlevel 1 goto failed
echo   2 of 3: Copying VOKADRA to %TARGET% ...
if /I "%SRC%"=="%TARGET%\app\" goto copied
if not exist "%TARGET%\app" mkdir "%TARGET%\app"
if not exist "%TARGET%\bin" mkdir "%TARGET%\bin"
robocopy "%SRC%." "%TARGET%\app" /E /NFL /NDL /NJH /NJS /NP /R:2 /W:1 >nul
if errorlevel 8 goto failed
:copied
if not exist "%TARGET%\bin" mkdir "%TARGET%\bin"
> "%TARGET%\bin\vokadra.bat" echo @echo off
>>"%TARGET%\bin\vokadra.bat" echo chcp 65001 ^>nul
>>"%TARGET%\bin\vokadra.bat" echo set "PYTHONPATH="
>>"%TARGET%\bin\vokadra.bat" echo set "PYTHONHOME="
>>"%TARGET%\bin\vokadra.bat" echo set "PYTHONSTARTUP="
>>"%TARGET%\bin\vokadra.bat" echo "%%~dp0..\app\python.exe" -m vokadra %%*
echo   3 of 3: Adding it to Windows...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$b='%TARGET%\bin'; $p=[Environment]::GetEnvironmentVariable('Path','User'); if (-not $p) { $p='' }; if (($p -split ';') -notcontains $b) { [Environment]::SetEnvironmentVariable('Path', (($p.TrimEnd(';') + ';' + $b).TrimStart(';')), 'User') }"
if errorlevel 1 goto failed
rem Language files are .vkd; .vk is kept as a legacy alias.
if not exist "%TARGET%\app\vokadra.ico" if exist "%SRC%\vokadra.ico" copy /y "%SRC%\vokadra.ico" "%TARGET%\app\vokadra.ico" >nul
if not exist "%TARGET%\app\vokadra.ico" if exist "%TARGET%\app\Lib\site-packages\vokadra\vokadra.ico" copy /y "%TARGET%\app\Lib\site-packages\vokadra\vokadra.ico" "%TARGET%\app\vokadra.ico" >nul
rem Delete any stale per-user choice first: a leftover UserChoice can
rem override the ProgId (and its DefaultIcon) below, leaving blank icons.
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.vkd\UserChoice" /f >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.vk\UserChoice" /f >nul 2>&1
reg add "HKCU\Software\Classes\.vkd" /ve /d "VOKADRA.Program" /f >nul
reg add "HKCU\Software\Classes\.vk" /ve /d "VOKADRA.Program" /f >nul
reg add "HKCU\Software\Classes\VOKADRA.Program" /ve /d "VOKADRA program" /f >nul
reg add "HKCU\Software\Classes\VOKADRA.Program\DefaultIcon" /ve /d "\"%TARGET%\app\vokadra.ico\",0" /f >nul
reg add "HKCU\Software\Classes\.vkd\DefaultIcon" /ve /d "\"%TARGET%\app\vokadra.ico\",0" /f >nul
rem Refresh Explorer icon cache so .vkd files show the V logo right away.
ie4uinit.exe -ClearIconCache
ie4uinit.exe -show >nul 2>&1
reg add "HKCU\Software\Classes\VOKADRA.Program\shell\open\command" /ve /d "\"%TARGET%\bin\vokadra.bat\" open \"%%1\"" /f >nul
"%TARGET%\app\python.exe" -m vokadra version
if errorlevel 1 goto failed
echo.
echo   VOKADRA is installed. Open a new terminal and type: vokadra version
echo   To remove it later, run "Uninstall VOKADRA.bat" from this bundle folder.
echo.
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 0
:no_bundle
echo   This installer only works inside the VOKADRA standalone bundle,
echo   next to its embedded python.exe. It will not use any Python
echo   installed on this PC, because mixing versions breaks VOKADRA.
echo   Please unzip the standalone bundle, open that folder, and run
echo   "Install VOKADRA.bat" from inside it.
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 1
:failed
echo.
echo   Installing VOKADRA did not finish. If a VOKADRA program is
echo   running, close it and try again.
if not defined VOKADRA_NO_PAUSE pause
endlocal & exit /b 1
