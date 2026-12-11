$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Error "Virtual environment not found at $Py. Run: uv venv .venv --python 3.12"
    exit 1
}

Write-Host "Starting The Fog Library at http://127.0.0.1:8000 ..."
& $Py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
