# Launch AEGIS — Spatial Intelligence locally (Backend + Frontend).
$AegisRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\env.ps1"

Write-Host "Starting AEGIS FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process -FilePath "$AegisRoot\backend\.venv\Scripts\uvicorn.exe" `
  -ArgumentList "aegis.main:app", "--host", "127.0.0.1", "--port", "8000", "--workers", "1" `
  -WorkingDirectory "$AegisRoot\backend"

Write-Host "Starting AEGIS Vite frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev" `
  -WorkingDirectory "$AegisRoot\frontend"

Write-Host "AEGIS launched. Open http://localhost:5173" -ForegroundColor Green
