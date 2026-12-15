$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    python scripts/quality-check.py
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
