@echo off
rem Double-click me to install (or update) Ivaren.
title Ivaren setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
echo.
pause
