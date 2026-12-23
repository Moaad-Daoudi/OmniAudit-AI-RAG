param(
    [switch]$Minimized
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$WindowStyle = if ($Minimized) { "Minimized" } else { "Normal" }

function Test-PortOpen([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return ($null -ne $conn)
}

function Start-ServiceWindow([string]$Title, [string]$Command) {
    $full = "`$Host.UI.RawUI.WindowTitle = '$Title'; Set-Location '$RepoRoot'; $Command"
    Start-Process powershell -WindowStyle $WindowStyle -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $full)
    Write-Host "[STARTED] $Title" -ForegroundColor Green
}

Write-Host "Starting VeriDoc AI stack from $RepoRoot ..." -ForegroundColor Cyan

# 1. rag_service (:8000)
if (Test-PortOpen 8000) {
    Write-Host "[SKIP] rag_service (:8000) already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - rag_service :8000" "`$env:CELERY_TASK_ALWAYS_EAGER = 'true'; uvicorn rag_service.app.main:app --host 127.0.0.1 --port 8000"
}

# 2. rag_service Celery worker
$celeryRunning = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*rag_service.app.tasks.celery_app*" }
if ($celeryRunning) {
    Write-Host "[SKIP] rag_service Celery worker already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - rag_worker" "celery -A rag_service.app.tasks.celery_app worker -Q rag_queue --concurrency=1 --pool=solo"
}

# 3. doc_service (:8001)
if (Test-PortOpen 8001) {
    Write-Host "[SKIP] doc_service (:8001) already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - doc_service :8001" "powershell -ExecutionPolicy Bypass -File doc_service\scripts\run-doc-service.ps1"
}

# 4. reconciliation_service (:8002)
if (Test-PortOpen 8002) {
    Write-Host "[SKIP] reconciliation_service (:8002) already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - reconciliation :8002" "python -m uvicorn reconciliation_service.app.main:app --host 127.0.0.1 --port 8002"
}

# 5. platform_api (:8003)
if (Test-PortOpen 8003) {
    Write-Host "[SKIP] platform_api (:8003) already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - platform_api :8003" ". .\scripts\load-env.ps1; `$env:PLATFORM_NO_AUTH = '1'; python -m uvicorn platform_api.main:create_app --factory --host 127.0.0.1 --port 8003 --no-access-log"
}

# 6. frontend (:5173)
if (Test-PortOpen 5173) {
    Write-Host "[SKIP] frontend (:5173) already running" -ForegroundColor Yellow
} else {
    Start-ServiceWindow "VeriDoc AI - frontend :5173" "Set-Location frontend; Remove-Item Env:VITE_API_MODE -ErrorAction SilentlyContinue; npm run dev"
}

Write-Host ""
Write-Host "All services launched! Open http://localhost:5173" -ForegroundColor Cyan
Write-Host "To stop all services later: .\scripts\stop-all.ps1" -ForegroundColor Gray
