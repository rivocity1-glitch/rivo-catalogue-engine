$ErrorActionPreference = "Stop"

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Run .\scripts\setup.ps1 first."
}
if (-not (Test-Path ".env")) {
    throw ".env is missing. Copy .env.example to .env and configure production secrets."
}

$env:APP_ENV = "production"
$env:APP_HOST = "127.0.0.1"
$env:APP_PORT = "8000"

& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
