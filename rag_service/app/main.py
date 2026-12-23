"""FastAPI application factory of the contract RAG service."""

from typing import Optional

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from rag_service.app import components as components_module
from rag_service.app.api.errors import ServiceError, error
from rag_service.app.api.routers import router
from rag_service.app.components import Components
from rag_service.app.config import get_settings
from rag_service.app.rag.pipeline import RagError


def _json(status_code: int, code: str, message: str, detail: Optional[dict] = None):
    body = error(code, message, detail).model_dump()
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


async def _service_error(request: Request, exc: ServiceError):
    return _json(exc.status_code, exc.error_code, exc.message, exc.detail)


async def _validation_error(request: Request, exc: RequestValidationError):
    errors = [
        {"loc": list(e.get("loc", ())), "msg": str(e.get("msg", "")), "type": str(e.get("type", ""))}
        for e in exc.errors()
    ]
    return _json(422, "validation_error", "Request validation failed.", {"errors": errors})


async def _rag_error(request: Request, exc: RagError):
    return _json(502, "llm_output_invalid", str(exc))


async def _file_not_found(request: Request, exc: FileNotFoundError):
    return _json(404, "source_not_found", "The requested contract source was not found.")


async def _http_error(request: Request, exc: StarletteHTTPException):
    code = "not_found" if exc.status_code == 404 else f"http_{exc.status_code}"
    return _json(exc.status_code, code, str(exc.detail))


def create_app(components: Optional[Components] = None) -> FastAPI:
    """Build the app; given components are shared with the Celery ingestion task."""
    if components is not None:
        components_module.set_components(components)
    application = FastAPI(
        title="Trivium AI rag_service",
        version=get_settings().RETRIEVAL_CONFIG_VERSION,
        description="Contract RAG and knowledge intelligence service (hybrid retrieval).",
    )
    application.add_exception_handler(ServiceError, _service_error)
    application.add_exception_handler(RequestValidationError, _validation_error)
    application.add_exception_handler(RagError, _rag_error)
    application.add_exception_handler(FileNotFoundError, _file_not_found)
    application.add_exception_handler(StarletteHTTPException, _http_error)
    application.include_router(router)
    return application


app = create_app()
