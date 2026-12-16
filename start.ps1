$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Error "Virtual environment not found at $Py. Run: uv venv .venv --python 3.12"
    exit 1
}

function Test-OllamaUp {
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 1
        return $true
    } catch {
        return $false
    }
}

if (-not (Test-OllamaUp)) {
    $ollamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($ollamaCmd) {
        Write-Host "Starting local Ollama server for Transformer chat..."
        Start-Process -FilePath $ollamaCmd.Source -ArgumentList "serve" -WindowStyle Hidden | Out-Null
        for ($i = 0; $i -lt 6; $i++) {
            Start-Sleep -Milliseconds 500
            if (Test-OllamaUp) { break }
        }
    }
}

Write-Host "Starting The Fog Library at http://127.0.0.1:8000 ..."
& $Py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
