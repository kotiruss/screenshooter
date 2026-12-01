@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
title ScreenShoter shortcut

set "APP_DIR=%~dp0"
set "ICON=%~dp0assets\icon.ico"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$desk = [Environment]::GetFolderPath('Desktop');" ^
  "$lnk = $ws.CreateShortcut((Join-Path $desk 'ScreenShoter.lnk'));" ^
  "$lnk.TargetPath = (Join-Path $env:APP_DIR 'start.bat');" ^
  "$lnk.WorkingDirectory = $env:APP_DIR;" ^
  "$lnk.Description = 'ScreenShoter screenshot tool';" ^
  "if (Test-Path (Join-Path $env:APP_DIR 'assets\icon.ico')) { $lnk.IconLocation = (Join-Path $env:APP_DIR 'assets\icon.ico') };" ^
  "$lnk.Save()"

if errorlevel 1 (
    echo.
    echo [ERROR] Failed to create the shortcut.
    pause
    exit /b 1
)

echo.
echo Shortcut ScreenShoter.lnk has been created on the Desktop.
echo.
pause
endlocal
