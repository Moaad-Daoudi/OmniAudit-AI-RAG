"""The parts of the service that extraction needs, built once per process.

The API (``main.create_app``) and the Celery worker (``tasks.py``) build them the same way, from
the same settings, so a document extracted through the queue gets exactly the result of the
synchronous endpoint.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

from doc_service.app.assist.fallback import ModelFallback
from doc_service.app.assist.ollama import OllamaClient
from doc_service.app.config import Settings
from doc_service.app.extraction.ocr import OcrEngine
from doc_service.app.layout.reader import LayoutReader
from doc_service.app.privacy.detector import PiiDetector, default_detector
from doc_service.app.privacy.masking import PiiVault
from doc_service.app.store import DocumentStore, MemoryStore

logger = logging.getLogger("doc_service")


@dataclass
class Components:
    settings: Settings
    store: DocumentStore
    ocr_engine: OcrEngine | None
    """``None``: the shared RapidOCR engine, loaded on the first scanned page."""
    pii_detector: PiiDetector | None
    """``None`` when masking is off."""
    pii_vault: PiiVault
    """Correspondence tables of masked values, kept in this process only."""
    assistant: ModelFallback | None
    """Local-model fallback, ``None`` when off."""
    layout: LayoutReader | None = None
    """Trained layout model, ``None`` when no folder is set."""


def build_components(
    settings: Settings,
    ocr_engine: OcrEngine | None = None,
    pii_detector: PiiDetector | None = None,
    store: DocumentStore | None = None,
    assistant: ModelFallback | None = None,
) -> Components:
    """Components from the settings; any part given is used as is (tests). Nothing is
    contacted here: OCR, masking models, MinIO and Ollama are reached on first use."""
    detector = (pii_detector or default_detector()) if settings.pii_masking else None
    return Components(
        settings=settings,
        store=store if store is not None else _default_store(settings),
        ocr_engine=ocr_engine,
        pii_detector=detector,
        pii_vault=PiiVault(settings.store_size),
        assistant=assistant if assistant is not None else _default_assistant(settings, detector),
        layout=LayoutReader(Path(settings.layout_model)) if settings.layout_model else None,
    )


def configure_logging() -> None:
    """Show the service's own log lines (uvicorn and Celery only configure theirs). No file
    content, field value or key is logged: ids, types, counts and durations only."""
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     [doc_service] %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False


def _default_store(settings: Settings) -> DocumentStore:
    if settings.storage == "memory":
        return MemoryStore(settings.store_size)
    from doc_service.app.minio_store import MinioStore

    host = settings.minio_endpoint.rsplit(":", 1)[0].strip("[]")
    if not settings.minio_secure and host not in ("localhost", "127.0.0.1", "::1"):
        logger.warning(
            "MinIO at %s is reached without TLS: set DOC_SERVICE_MINIO_SECURE=true outside a "
            "private network",
            settings.minio_endpoint,
        )
    return MinioStore.from_settings(settings)


def _default_assistant(settings: Settings, detector: PiiDetector | None) -> ModelFallback | None:
    if not settings.llm_fallback or detector is None:
        return None
    client = OllamaClient(settings.ollama_url, settings.ollama_model, settings.llm_timeout_s)
    logger.info("local model fallback on: %s at %s", client.model, client.base_url)
    return ModelFallback(client, detector)
