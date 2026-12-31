@echo off
setlocal EnableDelayedExpansion

set "AEGIS_DIR=%~dp0"
if "%AEGIS_DIR:~-1%"=="\" set "AEGIS_DIR=%AEGIS_DIR:~0,-1%"

echo ============================================================
echo   AEGIS - Spatial Intelligence Local Windows Launcher
echo ============================================================
echo Project root: %AEGIS_DIR%

if not exist "%AEGIS_DIR%\backend\.venv\Scripts\uvicorn.exe" (
    echo [SETUP] Creating Python virtual environment in backend\.venv...
    python -m venv "%AEGIS_DIR%\backend\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment. Make sure Python is installed.
        pause
        exit /b 1
    )
    echo [SETUP] Installing backend dependencies...
    set "PIP_CACHE_DIR=%AEGIS_DIR%\.cache\pip"
    "%AEGIS_DIR%\backend\.venv\Scripts\python.exe" -m pip install --upgrade pip
    "%AEGIS_DIR%\backend\.venv\Scripts\pip.exe" install -r "%AEGIS_DIR%\backend\requirements.txt"
    "%AEGIS_DIR%\backend\.venv\Scripts\pip.exe" install -e "%AEGIS_DIR%\backend"
    if errorlevel 1 (
        echo [ERROR] Failed to install backend dependencies.
        pause
        exit /b 1
    )
)

if not exist "%AEGIS_DIR%\frontend\node_modules\vite" (
    echo [SETUP] Installing frontend dependencies...
    set "NPM_CONFIG_CACHE=%AEGIS_DIR%\.cache\npm"
    pushd "%AEGIS_DIR%\frontend"
    call npm.cmd install
    if errorlevel 1 (
        popd
        echo [ERROR] Failed to install frontend dependencies.
        pause
        exit /b 1
    )
    popd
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
    start "AEGIS Backend (8000)" powershell -NoExit -Command "cd '%AEGIS_DIR%'; . .\scripts\env.ps1; $env:AEGIS_ROOT='%AEGIS_ROOT%'; cd '%AEGIS_DIR%\backend'; & '%AEGIS_DIR%\backend\.venv\Scripts\uvicorn.exe' aegis.main:app --host 127.0.0.1 --port 8000 --workers 1"
)

rem Check if frontend port 5173 is already listening
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if %errorlevel%==0 (
    echo [OK] Frontend already running on http://localhost:5173
) else (
    echo Starting AEGIS Vite frontend on http://localhost:5173 ...
    start "AEGIS Frontend (5173)" powershell -NoExit -Command "cd '%AEGIS_DIR%'; . .\scripts\env.ps1; cd '%AEGIS_DIR%\frontend'; npm.cmd run dev -- --port 5173"
)

echo Waiting for Backend (8000) and Frontend (5173) to become ready...
powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(60); $be=$false; $fe=$false; while ((Get-Date) -lt $deadline) { if (-not $be) { try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8000/api/v1/health; if ($r.StatusCode -eq 200) { $be=$true } } catch {} }; if (-not $fe) { try { $r2 = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:5173/; if ($r2.StatusCode -eq 200) { $fe=$true } } catch {} }; if ($be -and $fe) { Write-Host '[OK] Both servers are ready.' -ForegroundColor Green; exit 0 }; Start-Sleep -Milliseconds 500 }; Write-Host '[WARN] Timed out waiting for servers. Check the Backend/Frontend windows.' -ForegroundColor Yellow; exit 1"

start "" "http://localhost:5173/"

echo.
echo [READY] AEGIS UI:     http://localhost:5173/
echo [READY] Backend API:  http://127.0.0.1:8000/api/v1/health
echo To stop cleanly, run STOP_AEGIS.bat or close the Backend/Frontend windows.
exit /b 0
