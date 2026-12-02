@echo off
setlocal
cd /d "%~dp0\.."
title Dong goi Vocab1337 (.exe)

echo ===================================================
echo        DANG DONG GOI VOCAB1337 THANH FILE EXE
echo ===================================================

if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
) else (
    set "PY_CMD=python"
)

echo Su dung Python: %PY_CMD%
"%PY_CMD%" packaging\build_exe.py
if %ERRORLEVEL% neq 0 (
    echo.
    echo [LOI] Dong goi that bai!
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Mo thu muc ket qua: packaging\dist\Vocab1337
pause
