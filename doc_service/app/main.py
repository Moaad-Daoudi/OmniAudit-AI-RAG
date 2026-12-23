"""FastAPI application factory of the document intelligence service."""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from doc_service.app.api.errors import ErrorResponse, ServiceError
from doc_service.app.api.routes import router
from doc_service.app.assist.fallback import ModelFallback
from doc_service.app.components import build_components, configure_logging
from doc_service.app.config import Settings
from doc_service.app.extraction.ocr import OcrEngine
from doc_service.app.jobs import QueueUnavailable, make_celery
from doc_service.app.privacy.detector import PiiDetector
from doc_service.app.store import DocumentStore, StorageError

logger = logging.getLogger("doc_service")

SERVICE_NAME = "doc_service"
SERVICE_VERSION = "0.1.0"


def _json(status_code: int, code: str, message: str, detail: dict | None = None) -> JSONResponse:
    body = ErrorResponse(error_code=code, message=message, detail=detail).model_dump()
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


async def _service_error(request: Request, exc: ServiceError) -> JSONResponse:
    return _json(exc.status_code, exc.error_code, exc.message, exc.detail)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {
            "loc": list(e.get("loc", ())),
            "msg": str(e.get("msg", "")),
            "type": str(e.get("type", "")),
        }
        for e in exc.errors()
    ]
    return _json(422, "validation_error", "Request validation failed.", {"errors": errors})


async def _storage_error(request: Request, exc: StorageError) -> JSONResponse:
    """Storage unreachable or unreadable: logged (operation and cause, no content), reported
    as temporarily unavailable."""
    logger.warning("%s on %s %s", exc, request.method, request.url.path)
    return _json(
        503,
        "storage_unavailable",
        "The result storage is unavailable; try again later.",
        {"document_id": exc.document_id},
    )


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = "not_found" if exc.status_code == 404 else f"http_{exc.status_code}"
    return _json(exc.status_code, code, str(exc.detail))


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Anything else: logged with its trace, reported without internals."""
    logger.exception("unexpected error on %s %s", request.method, request.url.path)
    return _json(500, "internal_error", "Unexpected error; see the service log.")


async def _queue_error(request: Request, exc: QueueUnavailable) -> JSONResponse:
    return _json(503, "queue_unavailable", "The extraction queue is unavailable; try again later.")


def create_app(
    settings: Settings | None = None,
    ocr_engine: OcrEngine | None = None,
    pii_detector: PiiDetector | None = None,
    store: DocumentStore | None = None,
    assistant: ModelFallback | None = None,
) -> FastAPI:
    """Build the FastAPI application.

    ``settings`` default to the environment (``Settings.from_env``); ``ocr_engine`` defaults to
    the shared RapidOCR engine, loaded on the first scanned page; ``pii_detector`` defaults to
    the shared personal-data detector, loaded on the first extraction (unused when
    ``settings.pii_masking`` is off); ``store`` defaults to the one ``settings.storage`` names;
    ``assistant`` (the local-model fallback) defaults to Ollama when ``settings.llm_fallback`` is
    on, and to none otherwise. The service does not contact Ollama, MinIO or Redis at start.
    With ``settings.queue == "celery"``, ``app.state.celery`` sends extractions to the worker
    (or runs them at once in eager mode); it is ``None`` otherwise.
    """
    settings = settings or Settings.from_env()
    configure_logging()
    components = build_components(settings, ocr_engine, pii_detector, store, assistant)
    if components.layout is not None:
        components.layout.prepare()
    application = FastAPI(
        title="VeriDoc AI doc_service",
        version=SERVICE_VERSION,
        description=(
            "Document intelligence service: PDF in, document type, validated fields, "
            "confidence and page-level evidence out."
        ),
    )
    application.add_exception_handler(ServiceError, _service_error)
    application.add_exception_handler(RequestValidationError, _validation_error)
    application.add_exception_handler(StorageError, _storage_error)
    application.add_exception_handler(QueueUnavailable, _queue_error)
    application.add_exception_handler(StarletteHTTPException, _http_error)
    application.add_exception_handler(Exception, _unexpected_error)
    application.state.settings = settings
    application.state.components = components
    application.state.store = components.store
    application.state.ocr_engine = components.ocr_engine
    application.state.pii_detector = components.pii_detector
    application.state.pii_vault = components.pii_vault
    application.state.assistant = components.assistant
    application.state.celery = (
        make_celery(settings, lambda: components) if settings.queue == "celery" else None
    )
    application.include_router(router)

    @application.get("/health", tags=["system"])
    def health() -> dict:
        """Liveness check, and the state of the trained layout model (docs/layout_model.md)."""
        layout = components.layout
        return {
            "status": "ok",
            "service": SERVICE_NAME,
            "version": SERVICE_VERSION,
            "layout_model": layout.state if layout is not None else "off",
        }

    return application


app = create_app()
