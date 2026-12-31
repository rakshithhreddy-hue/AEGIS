# Clean-room diagnostic & environment verification script for AEGIS — Spatial Intelligence.
$ErrorActionPreference = "Continue"
$AegisRoot = Split-Path -Parent $PSScriptRoot
. "$AegisRoot\scripts\env.ps1"

$failures = 0
function Check($Name, [scriptblock]$Test) {
    try {
        $res = & $Test
        Write-Host ("[PASS] {0}: {1}" -f $Name, $res) -ForegroundColor Green
    } catch {
        Write-Host ("[FAIL] {0}: {1}" -f $Name, $_.Exception.Message) -ForegroundColor Red
        $script:failures++
    }
}

Check "Project Root" {
    if (-not (Test-Path "$AegisRoot\AGENTS.md")) { throw "Missing AGENTS.md" }
    return $AegisRoot
}
Check "Host RAM" {
    $os = Get-CimInstance Win32_OperatingSystem
    return ("{0:N2} GB free / {1:N2} GB total" -f ($os.FreePhysicalMemory/1MB), ($os.TotalVisibleMemorySize/1MB))
}
$driveName = (Get-Item $AegisRoot).PSDrive.Name
Check "$($driveName): Disk Space" {
    $d = Get-PSDrive $driveName
    return ("{0:N2} GB free" -f ($d.Free/1GB))
}
Check "Backend venv Python" {
    $out = & "$AegisRoot\backend\.venv\Scripts\python.exe" --version 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Python missing" }
    return "$out"
}
Check "Backend core imports" {
    $out = & "$AegisRoot\backend\.venv\Scripts\python.exe" -c "import fastapi, sqlalchemy, cv2, numpy, PIL, sklearn, torch, torchvision; print(f'torch={torch.__version__} tv={torchvision.__version__} cuda={torch.cuda.is_available()}')" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "$out" }
    return "$out"
}
Check "Cached neural weights" {
    $ckpt = "$AegisRoot\.cache\torch\hub\checkpoints"
    if (-not (Test-Path $ckpt)) { return "none cached yet" }
    $files = Get-ChildItem $ckpt -File | ForEach-Object { "$($_.Name) ($([math]::Round($_.Length/1MB,2))MB)" }
    return ($files -join ", ")
}
Check "Node & npm" {
    $n = & node --version 2>&1
    $p = & npm.cmd --version 2>&1
    if ($LASTEXITCODE -ne 0) { throw "node/npm missing" }
    return "node=$n npm=$p"
}
Check "Frontend node_modules" {
    if (-not (Test-Path "$AegisRoot\frontend\node_modules\vite")) { throw "vite not installed" }
    return "present"
}
Check "SQLite data dir" {
    $db = "$AegisRoot\data\db\aegis.db"
    if (Test-Path $db) { return "aegis.db ($([math]::Round((Get-Item $db).Length/1KB,1)) KB)" }
    return "not initialized yet"
}
Check "Edge/Playwright E2E" {
    $edge = Test-Path "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    $pw = & "$AegisRoot\backend\.venv\Scripts\python.exe" -c "import playwright; print('ok')" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "playwright missing" }
    return "playwright=$pw msedge=$edge"
}

if ($failures -gt 0) {
    Write-Host "Doctor found $failures issue(s)." -ForegroundColor Red
    exit 1
}
Write-Host "AEGIS doctor passed all checks (exit 0)." -ForegroundColor Green
exit 0
