"""rag_service, avec ce que l'écran « Questions au contrat » demande en plus.

- /ia dit quels modèles répondent vraiment ;
- les réponses aux questions s'appuient sur des clauses relues par un second modèle, s'il est
  installé (ia/rerank.py). L'audit garde la recherche avec laquelle il a été mesuré ;
- une citation est rattachée au passage où elle est imprimée (ia/quote_anchor.py) ;
- /position retrouve une citation dans le PDF ;
- /contracts/{id}/passages donne à l'assistant les passages relus par ce second modèle.
"""

import threading
from typing import Annotated

from fastapi import File, Form, HTTPException, UploadFile

from ia import passages
from ia.quote_anchor import Anchored
from ia.quote_position import locate
from ia.rerank import Reranker, RerankingRetriever, model_path
from rag_service.app.api.dependencies import get_service_components
from rag_service.app.components import Components, get_components
from rag_service.app.config import get_settings
from rag_service.app.main import create_app

app = create_app()
_lock = threading.Lock()


def reranker_path():
    settings = get_settings()
    return model_path(settings.EMBEDDING_CACHE_DIR or ".model-cache") if settings.RAG_PROFILE == "production" else None


def components() -> Components:
    """Les composants du service ; seules les questions passent par le second modèle et le rattachement."""
    found = get_components()
    with _lock:
        if not isinstance(found.pipeline.llm, Anchored):
            found.pipeline.llm = Anchored(found.pipeline.llm)
        path = reranker_path()
        if path and not isinstance(found.pipeline.retriever, RerankingRetriever):
            found.pipeline.retriever = RerankingRetriever(found.retriever, Reranker(path))
    return found


app.dependency_overrides[get_service_components] = components
app.include_router(passages.router)


@app.get("/ia")
def ia() -> dict:
    settings = get_settings()
    real = settings.RAG_PROFILE == "production"
    return {
        "mode": "reelle" if real else "simulee",
        "modele": settings.LLM_OLLAMA_TAG if real else None,
        "embeddings": settings.EMBEDDING_MODEL if real else None,
        "reclassement": reranker_path() is not None,
    }


@app.post("/position")
def position(
    file: Annotated[UploadFile, File()], page: Annotated[int, Form(ge=1)], quote: Annotated[str, Form(max_length=5000)]
) -> dict:
    try:
        return locate(file.file.read(), page, quote)
    except (RuntimeError, ValueError):  # PyMuPDF : fichier illisible
        raise HTTPException(422, "PDF illisible.") from None
