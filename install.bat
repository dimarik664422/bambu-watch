@echo off
setlocal
cd /d "%~dp0"
title Bambu Watch setup

echo.
echo  ============================================================
echo   Bambu Watch -^> Telegram setup
echo  ============================================================
echo.

set "PY="
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto havepython

python -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto havepython

echo Python not found, downloading Python 3.12 (1-2 minutes)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $o=Join-Path $env:TEMP 'pyinstall.exe'; Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $o -UseBasicParsing; Start-Process $o -Wait -ArgumentList '/quiet','InstallAllUsers=0','PrependPath=1','Include_pip=1','Include_test=0'"

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto havepython

echo.
echo  Automatic Python install failed.
echo  Install Python manually from https://www.python.org/downloads/
echo  (check "Add python.exe to PATH"), then run install.bat again.
echo.
pause
exit /b 1

:havepython
echo Using Python: %PY%
echo.
%PY% "setup_kit.py"
echo.
pause
