# Smart Registration Advisor — Local Windows Launcher (no Docker required)
# Binds to 0.0.0.0 so LAN teammates can reach http://192.168.100.181:3000
$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")

Write-Host "Starting Smart Registration Advisor Backend (FastAPI on http://0.0.0.0:8000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$RepoRoot\backend'; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"

Write-Host "Starting Smart Registration Advisor Frontend (Next.js on http://0.0.0.0:3000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$RepoRoot\frontend'; npx next dev -H 0.0.0.0 -p 3000"

Write-Host "Both servers launched!" -ForegroundColor Green
Write-Host "  Local: http://localhost:3000" -ForegroundColor Green
Write-Host "  LAN:   http://192.168.100.181:3000" -ForegroundColor Green
