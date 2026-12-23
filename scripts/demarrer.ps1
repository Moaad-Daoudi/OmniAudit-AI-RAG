# Demarre Trivium AI en une seule commande, depuis la racine du depot :
#   powershell -ExecutionPolicy Bypass -File scripts\demarrer.ps1
# Options :
#   -Verifier      controle les prerequis sans rien lancer
#   -Simule        remplace les modeles par des reponses fixes (PC sans Ollama)
#   -Modele NOM    modele Ollama a utiliser (par defaut : TRIVIUM_LLM, sinon qwen2.5:7b)
# Pour tout arreter : scripts\stop-all.ps1
param(
    [switch]$Verifier,
    [switch]$Simule,
    [string]$Modele
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if (-not $Modele) { $Modele = if ($env:TRIVIUM_LLM) { $env:TRIVIUM_LLM } else { 'qwen2.5:7b' } }
$ollama = 'http://127.0.0.1:11434'
$problemes = New-Object System.Collections.Generic.List[string]

function Show-Check([string]$Nom, [bool]$Ok, [string]$Aide) {
    if ($Ok) { Write-Host "  [OK]      $Nom" -ForegroundColor Green }
    else {
        Write-Host "  [MANQUE]  $Nom" -ForegroundColor Red
        Write-Host "            $Aide" -ForegroundColor Yellow
        $problemes.Add($Nom)
    }
}

function Test-Port([int]$Port) {
    $null -ne (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

# ------------------------------------------------------------------ 1. prerequis
Write-Host "`nTrivium AI - verification du poste" -ForegroundColor Cyan
Show-Check 'Fichier .env' (Test-Path '.env') 'Copie .env.example en .env, puis remplis les valeurs.'
foreach ($env_dir in '.venv', 'doc_service\.venv', 'reconciliation_service\.venv', 'platform_api\.venv') {
    Show-Check "Environnement Python $env_dir" (Test-Path "$env_dir\Scripts\python.exe") 'Voir la partie Installation du README.'
}
Show-Check 'Interface (node_modules)' (Test-Path 'frontend\node_modules') 'Lance : npm ci --prefix frontend'

$previous = $ErrorActionPreference; $ErrorActionPreference = 'SilentlyContinue'
docker info --format '{{.ServerVersion}}' 1>$null 2>$null
$docker = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $previous
Show-Check 'Docker Desktop demarre' $docker 'Ouvre Docker Desktop et attends que son moteur soit pret.'

if (-not $Simule) {
    $models = $null
    try { $models = (Invoke-RestMethod "$ollama/api/tags" -TimeoutSec 5).models.name } catch { }
    Show-Check 'Ollama demarre' ($null -ne $models) 'Ouvre Ollama, ou relance avec -Simule.'
    if ($null -ne $models) {
        $installed = ($models -contains $Modele) -or ($models -contains "${Modele}:latest")
        Show-Check "Modele $Modele" $installed "Lance : ollama pull $Modele"
    }
    Show-Check 'Modele de recherche (.model-cache)' (Test-Path '.model-cache') 'Lance : python scripts\setup_embedding_model.py'
}

# Facultatif : sans ce modele, les factures sont lues par les regles seules.
$lecteur = Join-Path $root '.model-cache\lilt-factures'
if (Test-Path "$lecteur\model.onnx") {
    & doc_service\.venv\Scripts\python.exe -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('tokenizers') is None)"
    if ($LASTEXITCODE) {
        Write-Host '  [INFO]    Modele de lecture LiLT non utilise. Lance : doc_service\.venv\Scripts\python.exe -m pip install tokenizers==0.23.3' -ForegroundColor Yellow
        $lecteur = ''
    } else { Write-Host '  [OK]      Modele de lecture des factures (LiLT)' -ForegroundColor Green }
} else {
    Write-Host '  [INFO]    Modele de lecture LiLT absent : regles seules (doc_service\docs\layout_model.md).' -ForegroundColor Yellow
    $lecteur = ''
}

# Facultatif : sans LangGraph, le contrat est lu par les etapes fixes au lieu de l'agent.
if (-not $Simule) {
    & reconciliation_service\.venv\Scripts\python.exe -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('langgraph') is None)"
    if ($LASTEXITCODE) {
        Write-Host '  [INFO]    Agent d''audit non installe. Lance : reconciliation_service\.venv\Scripts\python.exe -m pip install -r ia\requirements.txt' -ForegroundColor Yellow
    } else { Write-Host '  [OK]      Agent d''audit (LangGraph)' -ForegroundColor Green }
}

# Facultatif : sans ce modele, les questions au contrat gardent la premiere recherche.
if (-not $Simule) {
    if (Test-Path '.model-cache\models--onnx-community--bge-reranker-v2-m3-ONNX\snapshots\*\onnx\model_int8.onnx') {
        Write-Host '  [OK]      Second modele de recherche (questions au contrat)' -ForegroundColor Green
    } else {
        Write-Host '  [INFO]    Second modele de recherche absent. Lance : .venv\Scripts\python.exe scripts\setup_reranker.py' -ForegroundColor Yellow
    }
}

# Ollama garde en memoire vive les textes deja lus, jusqu'a 8 Go : on repart d'un modele neuf.
if ($models -and -not $Verifier) {
    foreach ($m in @((Invoke-RestMethod "$ollama/api/ps" -TimeoutSec 5).models)) {
        if ($m.name) { $null = Invoke-RestMethod "$ollama/api/generate" -Method Post -TimeoutSec 60 -Body (@{ model = $m.name; keep_alive = 0 } | ConvertTo-Json) }
    }
    Start-Sleep 2
}

$free = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
if ($free -lt 4) {
    Write-Host "  [ALERTE]  Memoire libre : $free Go. Ferme des onglets : en dessous de 4 Go, tout sera lent." -ForegroundColor Yellow
}
if ($problemes.Count) {
    Write-Host "`n$($problemes.Count) point(s) a regler avant de demarrer." -ForegroundColor Red
    exit 1
}
if ($Verifier) { Write-Host "`nTout est pret." -ForegroundColor Green; exit 0 }

# ------------------------------------------------------------------ 2. base de donnees
Write-Host "`nBase de donnees" -ForegroundColor Cyan
. (Join-Path $PSScriptRoot 'load-env.ps1')
if (-not $env:MINIO_ACCESS_KEY) { $env:MINIO_ACCESS_KEY = $env:MINIO_ROOT_USER }
if (-not $env:MINIO_SECRET_KEY) { $env:MINIO_SECRET_KEY = $env:MINIO_ROOT_PASSWORD }

# docker et alembic ecrivent leur progression sur stderr : seul le code de sortie compte.
$ErrorActionPreference = 'Continue'
docker compose up -d --wait postgres redis minio
if ($LASTEXITCODE) { Write-Host 'Les conteneurs ne demarrent pas (voir ci-dessus).' -ForegroundColor Red; exit 1 }
& platform_api\.venv\Scripts\python.exe -m alembic -c platform_api\alembic.ini upgrade head
if ($LASTEXITCODE) { Write-Host 'La mise a jour de la base a echoue.' -ForegroundColor Red; exit 1 }
# Le schema des contrats n'utilise que CREATE ... IF NOT EXISTS : le rejouer est sans effet.
Get-Content rag_service\app\retrieval\sql\schema.sql |
    docker compose exec -T postgres sh -c 'psql -q -v ON_ERROR_STOP=1 -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\"'
if ($LASTEXITCODE) { Write-Host 'Le schema des contrats n''a pas pu etre cree.' -ForegroundColor Red; exit 1 }

# Une base neuve n'a pas encore le dossier de stockage des contrats.
& .venv\Scripts\python.exe -c "import os; from minio import Minio; c = Minio(os.environ['MINIO_ENDPOINT'], os.environ['MINIO_ACCESS_KEY'], os.environ['MINIO_SECRET_KEY'], secure=False); b = os.environ['MINIO_BUCKET']; c.bucket_exists(b) or c.make_bucket(b)"
if ($LASTEXITCODE) { Write-Host 'Le stockage des contrats n''est pas disponible.' -ForegroundColor Red; exit 1 }

$count = & platform_api\.venv\Scripts\python.exe -c "from sqlalchemy import func, select; from platform_api.db import database; from platform_api.models import User; print(database().connect().scalar(select(func.count()).select_from(User)))"
if ("$count".Trim() -eq '0') {
    Write-Host 'Premier demarrage : choisis le mot de passe des trois comptes locaux.' -ForegroundColor Yellow
    $secret = Read-Host 'Mot de passe' -AsSecureString
    $env:PLATFORM_SEED_PASSWORD = [Net.NetworkCredential]::new('', $secret).Password
    try { & platform_api\.venv\Scripts\python.exe -m platform_api.seed } finally { Remove-Item Env:PLATFORM_SEED_PASSWORD }
    if ($LASTEXITCODE) { Write-Host 'Les comptes n''ont pas pu etre crees.' -ForegroundColor Red; exit 1 }
}
$ErrorActionPreference = 'Stop'

# ------------------------------------------------------------------ 3. services
# Les fenetres ouvertes ci-dessous heritent de ces variables.
$profil = if ($Simule) { 'local' } else { 'production' }
$env:RAG_PROFILE = $profil
$env:RECON_PROFILE = $profil
$env:LLM_OLLAMA_TAG = $Modele
$env:LLM_LABEL = $Modele
$env:OLLAMA_MODEL = $Modele
$env:OLLAMA_BASE_URL = $ollama
$env:OLLAMA_URL = $ollama
$env:EMBEDDING_CACHE_DIR = Join-Path $root '.model-cache'
$env:EMBEDDING_LOCAL_FILES_ONLY = 'true'
$env:HF_HUB_OFFLINE = '1'
$env:CELERY_TASK_ALWAYS_EAGER = 'true'
$env:DOC_SERVICE_LAYOUT_MODEL = $lecteur
$env:DOC_SERVICE_STORAGE = 'minio'   # le texte des pieces survit a un redemarrage
$env:PLATFORM_NO_AUTH = '1'   # poste local uniquement : tous les services ecoutent sur 127.0.0.1

$services = @(
    @{ Nom = 'contrats'; Port = 8000; Commande = '& .venv\Scripts\python.exe -m uvicorn ia.contract_app:app --host 127.0.0.1 --port 8000' },
    @{ Nom = 'documents'; Port = 8001; Commande = '& doc_service\scripts\run-doc-service.ps1' },
    @{ Nom = 'rapprochement'; Port = 8002; Commande = '& reconciliation_service\.venv\Scripts\python.exe -m uvicorn ia.audit_app:app --host 127.0.0.1 --port 8002' },
    @{ Nom = 'plateforme'; Port = 8003; Commande = '& platform_api\.venv\Scripts\python.exe -m uvicorn platform_api.main:create_app --factory --host 127.0.0.1 --port 8003 --no-access-log' },
    @{ Nom = 'interface'; Port = 5173; Commande = 'Set-Location frontend; npm run dev' }
)

Write-Host "`nServices" -ForegroundColor Cyan
foreach ($s in $services) {
    if (Test-Port $s.Port) {
        # Un service deja lance garde son ancien mode : melanger les deux fausserait l'ecran d'etat.
        Write-Host "  Le port $($s.Port) est deja pris. Lance scripts\stop-all.ps1, puis recommence." -ForegroundColor Red
        exit 1
    }
}
foreach ($s in $services) {
    $line = "`$Host.UI.RawUI.WindowTitle = 'Trivium AI - $($s.Nom)'; $($s.Commande)"
    Start-Process powershell -WindowStyle Minimized -WorkingDirectory $root -ArgumentList '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $line
}
$limit = (Get-Date).AddSeconds(90)
foreach ($s in $services) {
    while (-not (Test-Port $s.Port) -and (Get-Date) -lt $limit) { Start-Sleep -Milliseconds 500 }
    if (Test-Port $s.Port) { Write-Host "  [OK]      $($s.Nom)" -ForegroundColor Green }
    else { Write-Host "  [ECHEC]   $($s.Nom) : regarde sa fenetre dans la barre des taches." -ForegroundColor Red }
}
if (-not $Simule) {
    # Le modele se charge maintenant, pas pendant la premiere question.
    try {
        $null = Invoke-RestMethod "$ollama/api/generate" -Method Post -TimeoutSec 90 -Body (@{ model = $Modele; keep_alive = '30m'; options = @{ num_ctx = 8192 } } | ConvertTo-Json)
        $null = Invoke-RestMethod 'http://127.0.0.1:8000/prechauffer' -Method Post -TimeoutSec 60
        Write-Host '  [OK]      modeles charges' -ForegroundColor Green
    } catch { Write-Host '  [INFO]    Le modele se chargera a la premiere question.' -ForegroundColor Yellow }
}
$mode = if ($Simule) { 'IA simulee' } else { "IA reelle ($Modele)" }
Write-Host "`n$mode. Ouvre http://localhost:5173 - l'ecran Etat du systeme confirme le mode." -ForegroundColor Cyan
