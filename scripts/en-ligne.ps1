# Montre la plateforme sur Internet, le temps d'une presentation :
#   powershell -ExecutionPolicy Bypass -File scripts\en-ligne.ps1
# Lancer d'abord scripts\demarrer.ps1. Ce PC doit rester allume et connecte.
# Options :
#   -Adresses "a@x.ma,b@y.ma"  seules ces personnes passent (code recu par e-mail, cloudflared 2026.9.2 ou plus)
#   -Local                     prepare tout sans ouvrir le tunnel, pour essayer sur ce PC
# Ctrl+C ferme l'acces.
param(
    [string]$Adresses,
    [switch]$Local
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
$port = 8010

function Test-Port([int]$Port) {
    $null -ne (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

foreach ($p in 8000, 8001, 8002, 8003) {
    if (-not (Test-Port $p)) { Write-Host "La plateforme n'est pas lancee (port $p). Lance d'abord scripts\demarrer.ps1." -ForegroundColor Red; exit 1 }
}
if (Test-Port $port) { Write-Host "Le port $port est deja pris : l'acces est peut-etre deja ouvert." -ForegroundColor Red; exit 1 }
$tunnel = Get-Command cloudflared -ErrorAction SilentlyContinue
if (-not $Local -and -not $tunnel) {
    Write-Host 'Il manque cloudflared, l''outil gratuit de Cloudflare. Lance : winget install --id Cloudflare.cloudflared' -ForegroundColor Yellow
    exit 1
}

Write-Host 'Construction de l''interface' -ForegroundColor Cyan
npm.cmd --prefix frontend run build
if ($LASTEXITCODE) { Write-Host 'La construction a echoue.' -ForegroundColor Red; exit 1 }

# Une seconde plateforme, sur les memes donnees, qui exige toujours le mot de passe.
. (Join-Path $PSScriptRoot 'load-env.ps1')
if (-not $env:MINIO_ACCESS_KEY) { $env:MINIO_ACCESS_KEY = $env:MINIO_ROOT_USER }
if (-not $env:MINIO_SECRET_KEY) { $env:MINIO_SECRET_KEY = $env:MINIO_ROOT_PASSWORD }
Remove-Item Env:PLATFORM_NO_AUTH -ErrorAction SilentlyContinue
$env:PLATFORM_SITE = Join-Path $root 'frontend\dist'
$server = Start-Process (Join-Path $root 'platform_api\.venv\Scripts\python.exe') -PassThru -WindowStyle Hidden -WorkingDirectory $root `
    -ArgumentList '-m', 'uvicorn', 'platform_api.main:create_app', '--factory', '--host', '127.0.0.1', '--port', "$port", '--no-access-log'
try {
    $limit = (Get-Date).AddSeconds(40)
    while (-not (Test-Port $port) -and (Get-Date) -lt $limit -and -not $server.HasExited) { Start-Sleep -Milliseconds 300 }
    if (-not (Test-Port $port)) { throw "La plateforme en ligne n'a pas demarre." }

    # Dernier controle avant d'ouvrir : sans mot de passe, rien ne doit repondre.
    $code = 0
    try { $code = (Invoke-WebRequest "http://127.0.0.1:$port/api/v1/dossiers" -UseBasicParsing -TimeoutSec 10).StatusCode }
    catch { $code = [int]$_.Exception.Response.StatusCode }
    if ($code -ne 401) { throw "Acces sans mot de passe possible (reponse $code) : tunnel non ouvert." }
    Write-Host 'Mot de passe exige : OK' -ForegroundColor Green

    if ($Local) {
        Write-Host "Essai sur ce PC : http://127.0.0.1:$port - Ctrl+C pour fermer." -ForegroundColor Cyan
        Wait-Process -Id $server.Id
    } else {
        $options = @('tunnel', '--url', "http://127.0.0.1:$port")
        if ($Adresses) { $options += @('--allowed-mail', $Adresses) }
        Write-Host "L'adresse en trycloudflare.com s'affiche ci-dessous. Elle change a chaque lancement. Ctrl+C ferme l'acces." -ForegroundColor Cyan
        $ErrorActionPreference = 'Continue'   # cloudflared ecrit son journal sur stderr
        & $tunnel.Source @options
    }
} finally {
    Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    Write-Host 'Acces ferme.' -ForegroundColor Yellow
}
