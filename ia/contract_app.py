"""rag_service, avec ce que l'écran « Questions au contrat » demande en plus.

- /ia dit quels modèles répondent vraiment ;
- les réponses aux questions s'appuient sur des clauses relues par un second modèle, s'il est
  installé (ia/rerank.py). L'audit garde la recherche avec laquelle il a été mesuré ;
- une question posée dans une autre langue que le contrat est traduite avant la recherche (ia/bilingue.py) ;
- une citation est rattachée au passage où elle est imprimée (ia/quote_anchor.py) ;
- /prechauffer charge les modèles de recherche au démarrage ;
- /position retrouve une citation dans le PDF ;
- /contracts/{id}/passages donne à l'assistant les passages relus par ce second modèle.
"""

import threading
from pathlib import Path
from typing import Annotated

from fastapi import File, Form, HTTPException, UploadFile

from ia import passages
from ia.bilingue import BilingualRetriever, Translator
from ia.quote_anchor import Anchored
from ia.quote_position import locate
from ia.rerank import TUNED, Reranker, RerankingRetriever, model_path
from ia.same_context import SameContext
from rag_service.app.api.dependencies import get_service_components
from rag_service.app.components import Components, get_components
from rag_service.app.config import get_settings
from rag_service.app.main import create_app
from rag_service.app.rag.ollama_client import OllamaClient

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
            llm = found.pipeline.llm
            if isinstance(llm, OllamaClient):
                llm = SameContext(found.settings.OLLAMA_BASE_URL, llm.model_name, settings=found.settings)
            found.pipeline.llm = Anchored(llm)
        path = reranker_path()
        if path and not isinstance(found.pipeline.retriever, BilingualRetriever):
            reranked = RerankingRetriever(found.retriever, Reranker(path))
            found.pipeline.retriever = BilingualRetriever(reranked, Translator(found.pipeline.llm.llm))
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
        "affine": (reranker_path() or Path()).name == TUNED,
    }


@app.post("/prechauffer")
def warm_up() -> dict:
    """Charge les modèles de recherche maintenant, pour que la première question n'attende pas."""
    found = components()
    found.embedder.embed_query("prix")
    if isinstance(found.pipeline.retriever, BilingualRetriever):
        found.pipeline.retriever.inner.reranker.scores("prix", ["prix"])
    return {"pret": True}


@app.post("/position")
def position(
    file: Annotated[UploadFile, File()], page: Annotated[int, Form(ge=1)], quote: Annotated[str, Form(max_length=5000)]
) -> dict:
    try:
        return locate(file.file.read(), page, quote)
    except (RuntimeError, ValueError):  # PyMuPDF : fichier illisible
        raise HTTPException(422, "PDF illisible.") from None
