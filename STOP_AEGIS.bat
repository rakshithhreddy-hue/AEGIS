@echo off
setlocal
echo Stopping AEGIS local backend (port 8000) and frontend (port 5173)...

powershell -NoProfile -Command ^
  "$ports = 8000, 5173; " ^
  "foreach ($p in $ports) { " ^
  "  $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; " ^
  "  foreach ($c in $conns) { " ^
  "    try { Stop-Process -Id $c.OwningProcess -Force -ErrorAction Stop; Write-Host ('Stopped PID ' + $c.OwningProcess + ' on port ' + $p) } catch { Write-Host ('Could not stop PID ' + $c.OwningProcess) } " ^
  "  } " ^
  "}"

echo Done.
exit /b 0
