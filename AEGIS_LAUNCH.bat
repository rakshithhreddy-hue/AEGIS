@echo off
setlocal EnableDelayedExpansion

set "AEGIS_DIR=%~dp0"
if "%AEGIS_DIR:~-1%"=="\" set "AEGIS_DIR=%AEGIS_DIR:~0,-1%"

echo ============================================================
echo   AEGIS - Spatial Intelligence Local Windows Launcher
echo ============================================================
echo Project root: %AEGIS_DIR%

if not exist "%AEGIS_DIR%\backend\.venv\Scripts\uvicorn.exe" (
    echo [ERROR] Backend virtual environment not found at:
    echo         %AEGIS_DIR%\backend\.venv\Scripts\uvicorn.exe
    pause
    exit /b 1
)

if not exist "%AEGIS_DIR%\frontend\node_modules" (
    echo [ERROR] Frontend node_modules not found. Run "npm install" inside frontend\.
    pause
    exit /b 1
)

if "%AEGIS_ROOT%"=="" (
    if exist "%AEGIS_DIR%\.cache\demo_live\data\db\aegis.db" (
        set "AEGIS_ROOT=%AEGIS_DIR%\.cache\demo_live"
        echo Using isolated demo root: %AEGIS_ROOT%
    ) else (
        set "AEGIS_ROOT=%AEGIS_DIR%"
        echo Using project root: %AEGIS_ROOT%
    )
)

rem Check if backend port 8000 is already listening
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %errorlevel%==0 (
    echo [OK] Backend already running on http://127.0.0.1:8000
) else (
    echo Starting AEGIS FastAPI backend on http://127.0.0.1:8000 ...
    start "AEGIS Backend (8000)" powershell -NoExit -Command "cd '%AEGIS_DIR%'; . .\scripts\env.ps1; $env:AEGIS_ROOT='%AEGIS_ROOT%'; .\backend\.venv\Scripts\uvicorn.exe aegis.main:app --host 127.0.0.1 --port 8000"
)

rem Check if frontend port 5173 is already listening
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %errorlevel%==0 (
    echo [OK] Frontend already running on http://127.0.0.1:5173
) else (
    echo Starting AEGIS Vite frontend on http://127.0.0.1:5173 ...
    start "AEGIS Frontend (5173)" powershell -NoExit -Command "cd '%AEGIS_DIR%\frontend'; npm run dev -- --host 127.0.0.1 --port 5173"
)

echo Waiting briefly for services to initialize...
timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:5173/"

echo.
echo [READY] AEGIS UI:     http://127.0.0.1:5173/
echo [READY] Backend API:  http://127.0.0.1:8000/api/v1/health
echo To stop cleanly, close the two "AEGIS Backend" and "AEGIS Frontend" windows (or press Ctrl+C inside them).
exit /b 0
