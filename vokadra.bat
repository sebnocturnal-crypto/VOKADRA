@echo off
setlocal EnableExtensions
chcp 65001 >nul
rem VOKADRA standalone bundle launcher. Always run the Python embedded
rem in this bundle, by explicit path, never a bare python/py from PATH:
rem a system Python of a different version loading this bundle's DLLs
rem crashes with a python313.dll conflict. Clear inherited Python
rem environment variables for the same reason.
set "PYTHONPATH="
set "PYTHONHOME="
set "PYTHONSTARTUP="
if not exist "%~dp0python.exe" (
  echo VOKADRA's bundled runtime is missing. Run this from the unzipped standalone bundle folder.
  endlocal & exit /b 1
)
"%~dp0python.exe" -m vokadra %*
set "VOKADRA_EXIT=%ERRORLEVEL%"
endlocal & exit /b %VOKADRA_EXIT%
