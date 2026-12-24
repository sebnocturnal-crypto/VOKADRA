@echo off
setlocal
title Install VOKADRA
cd /d "%~dp0"
set "TARGET=%LOCALAPPDATA%\VOKADRA"
set "PYTHON="

echo.
echo   Installing VOKADRA
echo   ------------------
echo.

if not exist "pyproject.toml" (
    echo   Please unzip VOKADRA first: right-click the zip file, choose "Extract All",
    echo   then open the new folder and run this again.
    goto failed
)

call :find_python
if defined PYTHON goto have_python

echo   VOKADRA needs Python 3.11 or newer, and this PC does not have it.
where winget >nul 2>nul
if errorlevel 1 goto python_by_hand
echo   It is free, and Windows can download it from Microsoft's winget store now.
echo.
choice /c YN /m "  Install Python"
if errorlevel 2 goto python_by_hand
winget install --id Python.Python.3.13 --exact --scope user --accept-package-agreements --accept-source-agreements
call :find_python
if defined PYTHON goto have_python

:python_by_hand
echo.
echo   Get Python from https://www.python.org/downloads/ and install it.
echo   Then run this again.
goto failed

:have_python
echo   1 of 3: Making a folder for VOKADRA...
%PYTHON% -m venv --clear "%TARGET%\env"
if errorlevel 1 (
    echo.
    echo   If a VOKADRA program is running, close it and try again.
    goto failed
)

echo   2 of 3: Downloading what it needs. This can take a minute...
"%TARGET%\env\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check .
if errorlevel 1 (
    echo.
    echo   Check your internet connection and try again.
    goto failed
)
if exist "build" rmdir /s /q "build"

echo   3 of 3: Adding it to Windows...
"%TARGET%\env\Scripts\python.exe" -m vokadra.windows install
if errorlevel 1 goto failed

echo.
echo   ============================
echo   DONE. This is now installed:
"%TARGET%\bin\vokadra.exe" version
echo   ============================
echo.
echo   You can now:
echo.
echo   - Double-click any .vkd file to run it. Try the ones in the "examples" folder.
echo   - Right-click a .vkd file and choose Edit to change it.
echo   - Use the vokadra command in any NEW terminal window.
echo.
if exist "%APPDATA%\vokadra\ai.json" goto finished
echo   The chatbot programs need an AI, and none is set up yet. Google Gemini is free.
choice /c YN /m "  Set one up now"
if errorlevel 2 goto later
echo.
"%TARGET%\bin\vokadra.exe" ai
echo.
goto finished

:later
echo   To do it later, open a new terminal and run: vokadra ai
echo.

:finished
pause
exit /b 0

:failed
echo.
echo   VOKADRA was not installed.
echo.
pause
exit /b 1

:find_python
call :try_python py -3
if not defined PYTHON call :try_python python
if not defined PYTHON call :try_python "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
exit /b 0

:try_python
%* -c "import sys, venv; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if not errorlevel 1 set "PYTHON=%*"
exit /b 0
