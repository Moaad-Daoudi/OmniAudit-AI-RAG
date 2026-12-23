"""Service contrats en mémoire pour la mesure de l'agent : même recherche, contrats d'essai.

    set AGENT_CASES=mesure     (ou reglage, confirmation)
    .venv\\Scripts\\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123

La base de la plateforme n'est ni lue ni modifiée. ``/passages`` sert à la mesure de l'assistant.
"""

import os
from pathlib import Path

from ia import passages
from ia.rerank import Reranker, RerankingRetriever, model_path
from rag_service.app.agent.analysis import ContractAnalyzer
from rag_service.app.components import Components, set_components
from rag_service.app.config import Settings
from rag_service.app.embeddings.fastembed_adapter import FastEmbedEmbedder
from rag_service.app.indexing import index_samples
from rag_service.app.main import create_app
from rag_service.app.rag.llm import FakeLLMClient
from rag_service.app.rag.pipeline import RagPipeline
from rag_service.app.retrieval.fulltext import InMemoryFullTextIndex
from rag_service.app.retrieval.hybrid import HybridRetriever
from rag_service.app.retrieval.vector_store import InMemoryVectorStore

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "evaluation" / "agent_cases" / os.getenv("AGENT_CASES", "mesure")


def build() -> Components:
    settings = Settings(
        SAMPLES_DIR=str(CASES), EMBEDDING_CACHE_DIR=str(ROOT / ".model-cache"), EMBEDDING_LOCAL_FILES_ONLY=True
    )
    embedder = FastEmbedEmbedder(
        settings.EMBEDDING_MODEL, settings.EMBEDDING_DIM, cache_dir=settings.EMBEDDING_CACHE_DIR, local_files_only=True
    )
    vectors, words, llm = InMemoryVectorStore(), InMemoryFullTextIndex(settings), FakeLLMClient()
    index_samples(settings.SAMPLES_DIR, embedder, vectors, words, settings)
    retriever = HybridRetriever(embedder, vectors, words, settings)
    path = model_path(settings.EMBEDDING_CACHE_DIR)
    questions = RerankingRetriever(retriever, Reranker(path)) if path else retriever
    # Sans modèle ici : dans les étapes fixes, il ne fait que reformuler une phrase, jamais le verdict.
    return Components(
        settings,
        embedder,
        vectors,
        words,
        retriever,
        llm,
        RagPipeline(questions, llm, settings),
        ContractAnalyzer(retriever, None, settings),
    )


set_components(build())
app = create_app()
app.include_router(passages.router)
