@echo off
setlocal
cd /d "%~dp0"
echo Bambu Watch - PC uninstall
echo.
echo This will:
echo  - stop bambu_watch.py if running
echo  - remove BambuWatch autostart
echo  - delete config.json, watch state, frames and log
echo.
set /p "ANS=Continue? [y/n]: "
if /i not "%ANS%"=="y" if /i not "%ANS%"=="yes" goto cancel

powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*bambu_watch.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v BambuWatch /f >nul 2>&1
del /q "config.json" 2>nul
del /q "watch_state_*.json" 2>nul
del /q "bambu_watch.log" 2>nul
if exist "frames" rmdir /s /q "frames" 2>nul
if exist "__pycache__" rmdir /s /q "__pycache__" 2>nul

echo.
echo Done: watcher stopped, autostart removed, local data deleted.
echo Program files remain in this folder; you can delete the folder manually.
pause
exit /b 0

:cancel
echo Cancelled.
pause
exit /b 0
