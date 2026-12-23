"""Sert l'interface construite (``frontend/dist``) avec l'API, à la même adresse.

Sert à la mise en ligne : un seul port à exposer, et aucun code source ni outil de développement
visible. Actif seulement si ``PLATFORM_SITE`` indique ce dossier.
"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .security import refuse

# Rien ne vient d'un autre site ; les images de pages et les PDF passent par des adresses « blob: ».
POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' blob: data:; connect-src 'self' blob: data:; font-src 'self' data:; "
    "worker-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'self'"
)


def install(app: FastAPI) -> None:
    folder = os.getenv("PLATFORM_SITE")
    if not folder:
        return
    root = Path(folder).resolve()
    if not (root / "index.html").is_file():
        raise RuntimeError(
            "PLATFORM_SITE : index.html absent. Construire l'interface avec « npm run build »."
        )

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str):
        if path.startswith(("api/", "auth/")):
            raise refuse(404, "introuvable", "Route inconnue.")
        file = (root / path).resolve()
        found = file.is_file() and file.is_relative_to(root)
        if not found and "." in Path(path).name:
            raise refuse(404, "introuvable", "Fichier absent.")
        # Les fichiers d'« assets » portent leur empreinte dans leur nom : ils ne changent jamais.
        cache = (
            "max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        )
        return FileResponse(
            file if found else root / "index.html",
            headers={"Content-Security-Policy": POLICY, "Cache-Control": cache},
        )
