@echo off
setlocal
cd /d "%~dp0"
set "PYEXE="

where pythonw >nul 2>nul
if %errorlevel%==0 set "PYEXE=pythonw"

if not defined PYEXE if exist "D:\programs\python3.11.8\pythonw.exe" set "PYEXE=D:\programs\python3.11.8\pythonw.exe"

if not defined PYEXE (
    echo [Ошибка] pythonw не найден. Установите Python или укажите путь в start.bat.
    pause
    exit /b 1
)

start "" %PYEXE% "%~dp0main.py"
exit