@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title ScreenShoter setup

echo Preparing ScreenShoter. This may take a few minutes.
echo.

call "%~dp0start.bat" --setup-only

echo.
pause
endlocal
