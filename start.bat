@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>nul
cd /d "%~dp0"

set "BOOTSTRAP=%~dp0scripts\bootstrap.py"
if not exist "%BOOTSTRAP%" (
    echo [ERROR] scripts\bootstrap.py not found next to start.bat.
    if exist "%~dp0bootstrap.py" (
        echo         This folder is only partially updated: the old bootstrap.py
        echo         is still in the root, the new scripts\bootstrap.py is missing.
    )
    echo         Download the latest release and unpack it into a new empty folder:
    echo         https://github.com/kotiruss/screenshooter/releases
    pause
    exit /b 1
)
if not exist "%~dp0src\main.py" (
    echo [ERROR] src\main.py not found next to start.bat.
    echo         The folder is incomplete. Unpack the whole release archive into a
    echo         new empty folder: https://github.com/kotiruss/screenshooter/releases
    pause
    exit /b 1
)

set "PYEXE="
set "PYARGS="

rem 1. Existing virtual environment (only if it works).
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYEXE=%~dp0.venv\Scripts\python.exe"
)

rem 2. The py launcher installed by python.org.
if not defined PYEXE (
    py -3 -c "import sys" >nul 2>nul
    if not errorlevel 1 (
        set "PYEXE=py"
        set "PYARGS=-3"
    )
)

rem 3. Regular python / python3 commands (skip the Microsoft Store stub).
if not defined PYEXE (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PYEXE (
            echo %%P | find /i "\WindowsApps\" >nul
            if errorlevel 1 (
                "%%P" -c "import sys" >nul 2>nul
                if not errorlevel 1 set "PYEXE=%%P"
            )
        )
    )
)
if not defined PYEXE (
    for /f "delims=" %%P in ('where python3 2^>nul') do (
        if not defined PYEXE (
            echo %%P | find /i "\WindowsApps\" >nul
            if errorlevel 1 (
                "%%P" -c "import sys" >nul 2>nul
                if not errorlevel 1 set "PYEXE=%%P"
            )
        )
    )
)

rem 4. Common installation folders.
if not defined PYEXE (
    for /d %%D in (
        "%LOCALAPPDATA%\Programs\Python\Python3*"
        "%ProgramFiles%\Python3*"
        "%ProgramFiles(x86)%\Python3*"
        "%SystemDrive%\Python3*"
    ) do (
        if not defined PYEXE (
            if exist "%%~fD\python.exe" (
                "%%~fD\python.exe" -c "import sys" >nul 2>nul
                if not errorlevel 1 set "PYEXE=%%~fD\python.exe"
            )
        )
    )
)

if not defined PYEXE (
    echo.
    echo [ERROR] Python 3.11 or newer was not found.
    echo.
    echo Install Python from https://www.python.org/downloads/windows/
    echo Select these options during installation:
    echo   [x] Add python.exe to PATH
    echo   [x] tcl/tk and IDLE
    echo.
    echo See README.md for details.
    pause
    exit /b 1
)

if defined PYARGS (
    %PYEXE% %PYARGS% "%BOOTSTRAP%" %*
) else (
    "%PYEXE%" "%BOOTSTRAP%" %*
)
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo Startup failed with exit code %RC%.
    echo See the messages above and logs\setup.log.
    pause
)

exit /b %RC%
