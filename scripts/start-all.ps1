# Ancien nom, gardé pour ne pas casser une habitude : tout passe par demarrer.ps1,
# qui choisit le bon environnement Python de chaque service.
& (Join-Path $PSScriptRoot 'demarrer.ps1') @args
exit $LASTEXITCODE
