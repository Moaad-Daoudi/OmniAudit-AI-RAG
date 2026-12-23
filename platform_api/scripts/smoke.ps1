$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"
& platform_api\.venv\Scripts\python.exe -B -m platform_api.scripts.smoke
if ($LASTEXITCODE -ne 0) { throw "Echec de la verification des services Trivium AI." }
