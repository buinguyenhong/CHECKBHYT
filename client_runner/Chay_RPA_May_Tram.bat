@echo off
title CheckBHYT - Client RPA Runner (May Tram)
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

echo =======================================================
echo   CHECKBHYT - CLIENT RPA RUNNER (MAY TRAM)
echo   (Ket noi Local Bridge http://127.0.0.1:8765)
echo =======================================================
echo.

set PY_EXE=python
if exist ".venv\Scripts\python.exe" (
    set PY_EXE=.venv\Scripts\python.exe
) else if exist "..\.venv\Scripts\python.exe" (
    set PY_EXE=..\.venv\Scripts\python.exe
)

echo [*] Dang khoi dong Client RPA Runner...
"%PY_EXE%" client_agent.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [!] Khong the khoi chay bang %PY_EXE%, dang thu voi python he thong...
    python client_agent.py
)

pause
