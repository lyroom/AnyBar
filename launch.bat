@echo off
setlocal

cd /d "%~dp0"
set "ANYBAR_DIR=%~dp0"
set "MAIN_PY=%~dp0main.py"

rem 1. Stop existing AnyBar.exe and python/pythonw processes running this main.py
taskkill /F /IM AnyBar.exe /T >nul 2>&1
powershell -NoProfile -WindowStyle Hidden -Command "$d = $env:ANYBAR_DIR.TrimEnd('\'); Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe') -and $_.CommandLine -and (($_.CommandLine -like ('*' + $d + '*main.py*')) -or ($_.CommandLine -like '*main.py*' -and $_.ExecutablePath -like '*touchbarcopy*')) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>&1

rem Wait briefly for single-instance mutex and taskbar host window cleanup
ping -n 2 127.0.0.1 >nul

rem 2. Locate pythonw.exe in the project conda environment (no console window)
set "PYW="
if defined ANYBAR_PYTHON (
    for %%I in ("%ANYBAR_PYTHON%") do (
        if exist "%%~dpIpythonw.exe" set "PYW=%%~dpIpythonw.exe"
    )
)
if not defined PYW if exist "D:\Environment\conda_env\envs\touchbarcopy\pythonw.exe" set "PYW=D:\Environment\conda_env\envs\touchbarcopy\pythonw.exe"
if not defined PYW if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\pythonw.exe" set "PYW=%CONDA_PREFIX%\pythonw.exe"
if not defined PYW if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\pythonw.exe" set "PYW=%VIRTUAL_ENV%\Scripts\pythonw.exe"
if not defined PYW (
    for /f "delims=" %%I in ('where pythonw 2^>nul') do (
        if not defined PYW set "PYW=%%I"
    )
)

rem 3. Launch AnyBar silently in background
if defined PYW (
    start "" /D "%~dp0" "%PYW%" "%MAIN_PY%"
    goto :done
)

start "AnyBar" /D "%~dp0" /min python "%MAIN_PY%"

:done
endlocal
exit /b 0
