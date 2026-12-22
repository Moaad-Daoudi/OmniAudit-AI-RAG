"""rag_service, plus une route qui dit quels modèles répondent vraiment."""

from rag_service.app.config import get_settings
from rag_service.app.main import create_app

app = create_app()


@app.get("/ia")
def ia() -> dict:
    settings = get_settings()
    real = settings.RAG_PROFILE == "production"
    return {
        "mode": "reelle" if real else "simulee",
        "modele": settings.LLM_OLLAMA_TAG if real else None,
        "embeddings": settings.EMBEDDING_MODEL if real else None,
    }
