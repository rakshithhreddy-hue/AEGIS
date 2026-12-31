# Non-destructive local backup of AEGIS runtime data inside .cache/backups/.
param(
    [string]$Label = "manual",
    [switch]$ExcludeDatasets
)
$ErrorActionPreference = "Stop"
$AegisRoot = Split-Path -Parent $PSScriptRoot
$BackupDir = "$AegisRoot\.cache\backups"
$DataDir = "$AegisRoot\data"

if (-not (Test-Path $DataDir)) {
    Write-Error "Data directory not found: $DataDir"
    exit 1
}
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$SafeLabel = ($Label -replace "[^a-zA-Z0-9_-]", "_")
$ZipPath = Join-Path $BackupDir "aegis_data_${Stamp}_${SafeLabel}.zip"

if ($ExcludeDatasets) {
    $Items = Get-ChildItem -Path $DataDir -Force | Where-Object { $_.Name -ne "datasets" } | Select-Object -ExpandProperty FullName
    Compress-Archive -Path $Items -DestinationPath $ZipPath -Force
} else {
    Compress-Archive -Path "$DataDir\*" -DestinationPath $ZipPath -Force
}
$Hash = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash
"$Hash  $(Split-Path $ZipPath -Leaf)" | Set-Content -Path "$ZipPath.sha256" -Encoding ASCII
Write-Host "Backup created: $ZipPath" -ForegroundColor Green
Write-Host "SHA-256: $Hash" -ForegroundColor Cyan
exit 0
