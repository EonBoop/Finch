@echo off
rem Build the standalone Windows executable: dist\finch.exe
rem Run on Windows (double-click, cmd or PowerShell). Also works from WSL:
rem   cmd.exe /c "$(wslpath -w build-windows.bat)"
rem The build venv lives in %LOCALAPPDATA%\finch-build, so it never clashes with a Linux .venv.
setlocal
pushd "%~dp0" || exit /b 1

set "VENV=%LOCALAPPDATA%\finch-build\venv"
if not exist "%VENV%\Scripts\python.exe" (
    echo creating build venv in %VENV%
    where py >nul 2>&1 && (py -3 -m venv "%VENV%") || (python -m venv "%VENV%")
    if errorlevel 1 goto :fail
)
"%VENV%\Scripts\python.exe" -m pip install -q -e .[build]
if errorlevel 1 goto :fail
"%VENV%\Scripts\python.exe" scripts\build_exe.py
if errorlevel 1 goto :fail
popd
exit /b 0

:fail
echo build failed
popd
exit /b 1
