"""REST endpoints: extract a PDF (now, or through the queue), read a stored result, its status
and the (masked) text of its pages."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Request, Response, UploadFile

from doc_service.app import jobs
from doc_service.app.api.errors import ErrorResponse, ServiceError
from doc_service.app.api.security import require_api_key
from doc_service.app.extraction.errors import ExtractionError
from doc_service.app.extraction.render import PageNotFound, page_png
from doc_service.app.jobs import ExtractionStatus
from doc_service.app.schemas.pages import DocumentPages
from doc_service.app.schemas.result import ExtractionResult
from doc_service.app.service import (
    DocumentIdConflict,
    default_document_id,
    extract_and_store,
    file_hash,
)
from doc_service.app.store import StoredDocument

DOCUMENT_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
"""Same format as ``contract_id`` in rag_service."""

router = APIRouter(
    tags=["documents"],
    dependencies=[Depends(require_api_key)],
    responses={
        401: {
            "model": ErrorResponse,
            "description": "Service key missing or wrong (unauthorized), when one is set.",
        }
    },
)

DocumentIdPath = Annotated[
    str,
    Path(
        pattern=DOCUMENT_ID_PATTERN,
        description="Document identifier, 1 to 64 characters among letters, digits, '_' and '-'.",
    ),
]

_DOCUMENT_ID_FORM = Form(
    pattern=DOCUMENT_ID_PATTERN,
    description="Identifier chosen by the caller; default `doc-` + 16 hex characters "
    "of the file's SHA-256, so the same file always gets the same id.",
)

_UNREADABLE_STATUS = {
    "invalid_pdf": 422,
    "encrypted_pdf": 422,
    "empty_pdf": 422,
    "too_many_pages": 422,
    "ocr_failed": 500,
}
_NOT_FOUND = {404: {"model": ErrorResponse, "description": "No result stored for this id."}}
_VALIDATION = {422: {"model": ErrorResponse, "description": "Request validation error."}}
_STORAGE = {
    503: {
        "model": ErrorResponse,
        "description": "The result storage is unavailable (storage_unavailable); try again.",
    }
}


@router.post(
    "/documents/extract",
    response_model=ExtractionResult,
    summary="Extract a PDF",
    description=(
        "Reads an invoice, purchase order or goods received note (native or scanned PDF) and "
        "returns its type, typed fields with status, confidence and page evidence, and the "
        "issues to review. The result is stored under `document_id` (given, or derived from "
        "the file content). Sending the same file again with the same id returns the stored "
        "result; another file under an id already used is refused (409)."
    ),
    responses={
        409: {"model": ErrorResponse, "description": "Id already used for another file."},
        413: {"model": ErrorResponse, "description": "File larger than the limit."},
        422: {
            "model": ErrorResponse,
            "description": "Request validation error, or a file that is not a readable PDF "
            "(invalid_pdf, encrypted_pdf, empty_pdf, too_many_pages).",
        },
        500: {"model": ErrorResponse, "description": "OCR failed (ocr_failed)."},
        **_STORAGE,
    },
)
def extract_document(
    request: Request,
    file: Annotated[UploadFile, File(description="The PDF to read.")],
    document_id: Annotated[str | None, _DOCUMENT_ID_FORM] = None,
) -> ExtractionResult:
    data = _read_upload(request, file)
    document_id = document_id or default_document_id(file_hash(data))
    try:
        stored = extract_and_store(request.app.state.components, data, document_id)
    except ExtractionError as exc:
        raise ServiceError(
            _UNREADABLE_STATUS[exc.code], exc.code, exc.message, {"document_id": document_id}
        ) from exc
    except DocumentIdConflict as exc:
        raise _conflict(exc.document_id) from exc
    return stored.result


@router.post(
    "/documents/extract/async",
    response_model=ExtractionStatus,
    status_code=202,
    summary="Extract a PDF through the queue",
    description=(
        "Same input and same result as `POST /documents/extract`, but the extraction runs in a "
        "Celery worker: the answer comes at once with the status (`queued`), and "
        "`GET /documents/{document_id}/status` tells when the result is ready at "
        "`GET /documents/{document_id}`. A file already extracted under this id answers 200 "
        "with `completed`; the same file already queued answers its current status; a failed "
        "extraction is queued again. Available when the service runs with "
        "`DOC_SERVICE_QUEUE=celery`."
    ),
    responses={
        200: {
            "model": ExtractionStatus,
            "description": "Already extracted, or finished at once (eager mode).",
        },
        409: {
            "model": ErrorResponse,
            "description": "Id already used, or already queued, for another file.",
        },
        413: {"model": ErrorResponse, "description": "File larger than the limit."},
        **_VALIDATION,
        503: {
            "model": ErrorResponse,
            "description": "Queue off (queue_disabled), Redis unreachable (queue_unavailable) "
            "or storage unavailable (storage_unavailable).",
        },
    },
)
def extract_document_async(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="The PDF to read.")],
    document_id: Annotated[str | None, _DOCUMENT_ID_FORM] = None,
) -> ExtractionStatus:
    celery = request.app.state.celery
    if celery is None:
        raise ServiceError(
            503,
            "queue_disabled",
            "Asynchronous extraction is off; use POST /documents/extract.",
        )
    data = _read_upload(request, file)
    document_id = document_id or default_document_id(file_hash(data))
    try:
        state = jobs.submit(celery, request.app.state.store, data, document_id)
    except (DocumentIdConflict, jobs.AlreadyQueued) as exc:
        raise _conflict(exc.document_id, str(exc)) from exc
    if state.status in ("completed", "failed"):
        response.status_code = 200
    return state


@router.get(
    "/documents/{document_id}",
    response_model=ExtractionResult,
    summary="Stored extraction result",
    responses={**_NOT_FOUND, **_VALIDATION, **_STORAGE},
)
def get_document(request: Request, document_id: DocumentIdPath) -> ExtractionResult:
    return _stored(request, document_id).result


@router.get(
    "/documents/{document_id}/pages",
    response_model=DocumentPages,
    summary="Text of each page",
    description=(
        "Text of every page as read (native text or OCR), 1-based, for services that reuse "
        "the reading layer (e.g. rag_service for a scanned contract). Personal data (names, "
        "phones, e-mail addresses, bank accounts) is replaced by placeholders such as "
        "`<PERSON_1>` before the text leaves the service; `masked` says whether it was. The "
        "correspondence is kept apart and is not returned."
    ),
    responses={
        **_NOT_FOUND,
        **_VALIDATION,
        503: {
            "model": ErrorResponse,
            "description": "Masking could not run when the document was extracted "
            "(pii_masking_unavailable): the text is withheld rather than sent unmasked; or the "
            "result storage is unavailable (storage_unavailable).",
        },
    },
)
def get_pages(request: Request, document_id: DocumentIdPath) -> DocumentPages:
    stored = _stored(request, document_id)
    if stored.pages is None:
        raise ServiceError(
            503,
            "pii_masking_unavailable",
            "The page text is withheld: personal data masking could not run for this document.",
            {"document_id": document_id},
        )
    return stored.pages


@router.get(
    "/documents/{document_id}/status",
    response_model=ExtractionStatus,
    summary="Status of an extraction",
    description=(
        "`completed` once the result is stored (whichever endpoint extracted it); `queued`, "
        "`running` or `failed` (with the error code) for an extraction sent through "
        "`POST /documents/extract/async`. Task states are kept one day."
    ),
    responses={
        **_NOT_FOUND,
        **_VALIDATION,
        503: {
            "model": ErrorResponse,
            "description": "Redis unreachable (queue_unavailable) or storage unavailable "
            "(storage_unavailable).",
        },
    },
)
def get_status(request: Request, document_id: DocumentIdPath) -> ExtractionStatus:
    state = jobs.status(request.app.state.celery, request.app.state.store, document_id)
    if state is None:
        raise _not_found(document_id)
    return state


@router.post(
    "/documents/page-image",
    response_class=Response,
    summary="Image of one page",
    description=(
        "Draws one page of the PDF sent (PNG), for a reviewer who checks the zones of the "
        "extracted values. Nothing is stored."
    ),
    responses={
        200: {"content": {"image/png": {}}, "description": "The page."},
        404: {"model": ErrorResponse, "description": "No such page (page_not_found)."},
        413: {"model": ErrorResponse, "description": "File larger than the limit."},
        **_VALIDATION,
    },
)
def draw_page(
    request: Request,
    file: Annotated[UploadFile, File(description="The PDF.")],
    page: Annotated[int, Form(ge=1, description="1-based page number.")] = 1,
) -> Response:
    try:
        image = page_png(_read_upload(request, file), page)
    except ExtractionError as exc:
        raise ServiceError(_UNREADABLE_STATUS[exc.code], exc.code, exc.message) from exc
    except PageNotFound:
        raise ServiceError(404, "page_not_found", f"The document has no page {page}.") from None
    return Response(image, media_type="image/png")


def _read_upload(request: Request, file: UploadFile) -> bytes:
    limit = request.app.state.settings.max_upload_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ServiceError(
            413, "file_too_large", f"The file is larger than {limit} bytes.", {"max_bytes": limit}
        )
    return data


def _stored(request: Request, document_id: str) -> StoredDocument:
    stored = request.app.state.store.get(document_id)
    if stored is None:
        raise _not_found(document_id)
    return stored


def _not_found(document_id: str) -> ServiceError:
    return ServiceError(
        404,
        "document_not_found",
        f"No result stored for document '{document_id}'.",
        {"document_id": document_id},
    )


def _conflict(document_id: str, message: str | None = None) -> ServiceError:
    return ServiceError(
        409,
        "document_id_conflict",
        message or f"Document id '{document_id}' is already used for another file.",
        {"document_id": document_id},
    )
