@echo off
rem Запуск вотчера в фоне без окон: скрипт сам перезапускается после сбоя.
cd /d "%~dp0"
start "" wscript.exe "%~dp0start_hidden.vbs"
exit
