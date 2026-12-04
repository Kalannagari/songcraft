$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
    if (!(Test-Path '.venv/Scripts/python.exe')) {
        py -3.12 -m venv .venv
        if ($LASTEXITCODE) { throw 'Python 3.12 is required.' }
    }
    & .venv/Scripts/python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
    if ($LASTEXITCODE) { throw 'Python dependency installation failed.' }
    Push-Location web
    try {
        npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Frontend build failed.' }
    } finally { Pop-Location }
    & .venv/Scripts/python.exe -m uvicorn songcraft.app:app --host 127.0.0.1 --port 8091
} finally { Pop-Location }
