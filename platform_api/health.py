"""État mesuré des services et des modèles : ce que l'écran « État du système » affiche."""

import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi import APIRouter
from sqlalchemy import select

from .security import Current, Database
from .workflow import storage

router = APIRouter(prefix="/api/v1")

# (clé, variable d'adresse, port, route d'état, route qui décrit les modèles)
SERVICES = (
    ("documents", "DOC_SERVICE_URL", 8001, "/health", None),
    ("rapprochement", "RECONCILIATION_URL", 8002, "/health", "/ia"),
    ("contrats", "RAG_SERVICE_URL", 8000, "/openapi.json", "/ia"),
)

# Un seul client : en créer un par appel fausserait le temps de réponse affiché.
CLIENT = httpx.Client(timeout=3, trust_env=False)


def read(url: str) -> dict | None:
    """Réponse JSON d'une route, ou None si elle ne répond pas correctement."""
    try:
        response = CLIENT.get(url)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    return data if isinstance(data, dict) else None


def probe(service: tuple) -> dict:
    key, variable, port, alive, models = service
    base = os.getenv(variable, f"http://127.0.0.1:{port}").rstrip("/")
    start = time.perf_counter()
    answer = read(base + alive)
    up = answer is not None
    delay = round((time.perf_counter() - start) * 1000)
    details = read(base + models) if up and models else None
    return {
        "service": key,
        "disponible": up,
        "delai_ms": delay if up else None,
        # Sans réponse de /ia, on ne sait pas si l'IA est réelle : on le dit.
        # Modèle de lecture entraîné, en plus des règles : seul le service documents en a un.
        "lecture": (answer or {}).get("layout_model"),
        "ia": details or {"mode": "aucune" if models is None else "inconnue"},
    }


def store() -> dict:
    """Le dossier des originaux est-il accessible en écriture, et reste-t-il de la place ?"""
    folder = storage()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(folder).free
    except OSError:
        return {"disponible": False, "libre_go": None}
    writable = os.access(folder, os.W_OK)
    return {"disponible": writable, "libre_go": round(free / 1024**3, 1)}


@router.get("/sante")
def health(user: Current, db: Database) -> dict:
    start = time.perf_counter()
    db.execute(select(1))  # une panne de la base donne 503 avant d'arriver ici
    delay = round((time.perf_counter() - start) * 1000)
    with ThreadPoolExecutor(len(SERVICES)) as pool:
        services = list(pool.map(probe, SERVICES))
    return {
        "services": services,
        "base": {"disponible": True, "delai_ms": delay},
        "stockage": store(),
    }
