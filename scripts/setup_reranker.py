"""Télécharge une fois le second modèle de recherche (0,57 Go, Apache-2.0) dans .model-cache.

    .venv\\Scripts\\python.exe scripts\\setup_reranker.py

Il est facultatif : sans lui, l'écran « Questions au contrat » garde la première recherche.
La version est fixée, pour que chaque poste utilise le modèle qui a été mesuré.
"""

from pathlib import Path

from huggingface_hub import snapshot_download

REPO = "onnx-community/bge-reranker-v2-m3-ONNX"
REVISION = "6f5ff65298512715a1e669753bc754d2bc8f367b"

cache = Path(__file__).resolve().parent.parent / ".model-cache"
print(snapshot_download(REPO, revision=REVISION, cache_dir=cache, allow_patterns=["onnx/model_int8.onnx", "*.json"]))
