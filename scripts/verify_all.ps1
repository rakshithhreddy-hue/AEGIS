# Single reliable verification command for AEGIS — Spatial Intelligence.
# Exits with non-zero code immediately if any check fails.
$ErrorActionPreference = "Stop"
$AegisRoot = Split-Path -Parent $PSScriptRoot
. "$AegisRoot\scripts\env.ps1"

Set-Location $AegisRoot
Write-Host "[1/3] Running Ruff static checks..." -ForegroundColor Cyan
& "$AegisRoot\backend\.venv\Scripts\ruff.exe" check backend/src backend/tests
if ($LASTEXITCODE -ne 0) { Write-Error "Ruff failed with exit code $LASTEXITCODE"; exit $LASTEXITCODE }

Write-Host "[2/3] Running Pytest suite..." -ForegroundColor Cyan
& "$AegisRoot\backend\.venv\Scripts\pytest.exe" backend/tests -v
if ($LASTEXITCODE -ne 0) { Write-Error "Pytest failed with exit code $LASTEXITCODE"; exit $LASTEXITCODE }

Write-Host "[3/3] Running Frontend TypeScript + Vite production build..." -ForegroundColor Cyan
Set-Location "$AegisRoot\frontend"
& npm.cmd run build
if ($LASTEXITCODE -ne 0) { Write-Error "Frontend build failed with exit code $LASTEXITCODE"; exit $LASTEXITCODE }

Set-Location $AegisRoot
Write-Host "ALL AEGIS CHECKS PASSED (exit 0)." -ForegroundColor Green
exit 0
