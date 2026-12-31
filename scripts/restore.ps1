# Safe AEGIS data restoration script with SHA-256 check.
# Defaults to restoring into a staging directory so live data/ is never overwritten.
param(
    [Parameter(Mandatory=$true)][string]$BackupZip,
    [string]$TargetDir = "",
    [switch]$ForceOverwrite
)
$ErrorActionPreference = "Stop"
$AegisRoot = Split-Path -Parent $PSScriptRoot
if (-not $TargetDir) { $TargetDir = Join-Path $AegisRoot ".cache\restore_staging" }
$ResolvedZip = (Resolve-Path $BackupZip).Path
if (-not $ResolvedZip.StartsWith($AegisRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    Write-Error "Refusing backup outside authorised root: $ResolvedZip"
    exit 1
}
$ResolvedTarget = [System.IO.Path]::GetFullPath($TargetDir)
if (-not $ResolvedTarget.StartsWith($AegisRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    Write-Error "Refusing restore target outside authorised root: $ResolvedTarget"
    exit 1
}
$LiveData = [System.IO.Path]::GetFullPath("$AegisRoot\data")
if ($ResolvedTarget.Equals($LiveData, [System.StringComparison]::OrdinalIgnoreCase) -and -not $ForceOverwrite) {
    Write-Error "Refusing to overwrite live data/ without -ForceOverwrite."
    exit 1
}

$HashFile = "$ResolvedZip.sha256"
if (Test-Path $HashFile) {
    $Expected = (Get-Content $HashFile -Raw).Trim().Split(" ")[0]
    $Actual = (Get-FileHash -Path $ResolvedZip -Algorithm SHA256).Hash
    if ($Expected -ne $Actual) {
        Write-Error "Backup SHA-256 mismatch! Expected=$Expected Actual=$Actual"
        exit 1
    }
    Write-Host "Backup SHA-256 verified." -ForegroundColor Green
}

New-Item -ItemType Directory -Force -Path $ResolvedTarget | Out-Null
Expand-Archive -Path $ResolvedZip -DestinationPath $ResolvedTarget -Force
Write-Host "Restored backup safely to: $ResolvedTarget" -ForegroundColor Green
exit 0
