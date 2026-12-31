# Dot-source this script to scope all AEGIS caches and temp files inside the project root.
$AegisRoot = Split-Path -Parent $PSScriptRoot
$env:AEGIS_ROOT = $AegisRoot
$env:PIP_CACHE_DIR = "$AegisRoot\.cache\pip"
$env:TORCH_HOME = "$AegisRoot\.cache\torch"
$env:HF_HOME = "$AegisRoot\.cache\hf"
$env:NPM_CONFIG_CACHE = "$AegisRoot\.cache\npm"
$env:TMP = "$AegisRoot\.cache\tmp"
$env:TEMP = "$AegisRoot\.cache\tmp"
Write-Host "AEGIS project-local cache environment configured under $AegisRoot\.cache" -ForegroundColor Cyan
