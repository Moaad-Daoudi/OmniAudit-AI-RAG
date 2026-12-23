"""Extraction of one PDF, shared by the synchronous endpoint and the Celery task.

Both paths run exactly this function, so a document gets the same result, the same stored
record and the same log line whichever way it was sent.
"""

import hashlib
import logging
import time
from collections.abc import Sequence

from doc_service.app.assist.fallback import FallbackReport
from doc_service.app.components import Components
from doc_service.app.extraction.models import PageContent
from doc_service.app.layout.fusion import LayoutReport
from doc_service.app.pipeline import run_pipeline
from doc_service.app.privacy.detector import PiiDetectionError, PiiDetector
from doc_service.app.privacy.masking import PiiMapping, mask_texts
from doc_service.app.schemas.pages import DocumentPages, PageText
from doc_service.app.store import StoredDocument

logger = logging.getLogger("doc_service")


class DocumentIdConflict(Exception):
    """The id is already used for another file."""

    def __init__(self, document_id: str) -> None:
        super().__init__(f"Document id '{document_id}' is already used for another file.")
        self.document_id = document_id


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def default_document_id(sha256: str) -> str:
    """``doc-`` + 16 hex characters of the file's SHA-256: the same file gets the same id."""
    return f"doc-{sha256[:16]}"


def extract_and_store(components: Components, data: bytes, document_id: str) -> StoredDocument:
    """Extract ``data`` under ``document_id`` and store the result, or return the result
    already stored for the same file.

    Raises ``DocumentIdConflict`` when the id holds another file, ``ExtractionError`` when the
    file is not a readable PDF or OCR fails, and ``StorageError`` when the storage is
    unreachable. Running it twice for the same file and id is harmless: the first stored
    result is kept and returned.
    """
    sha256 = file_hash(data)
    existing = components.store.get(document_id)
    if existing is not None:
        return _same_file(existing, document_id, sha256)

    started = time.perf_counter()
    processed = run_pipeline(
        data,
        document_id,
        engine=components.ocr_engine,
        assistant=components.assistant,
        layout=components.layout,
    )
    result = processed.result
    pages, mapping = _page_text(components.pii_detector, document_id, processed.content.pages)
    elapsed_ms = round((time.perf_counter() - started) * 1000)

    new = StoredDocument(sha256=sha256, result=result, pages=pages)
    stored = components.store.put(document_id, new, data)
    if stored is new and mapping is not None:
        components.pii_vault.put(document_id, mapping)
    logger.info(
        "extracted %s: %s, %d page(s), %d issue(s), %s, %s, %s, %d ms",
        document_id,
        result.document_type,
        len(result.pages),
        len(result.issues),
        _masking_note(pages),
        _model_note(processed.assist),
        _layout_note(processed.layout),
        elapsed_ms,
    )
    return _same_file(stored, document_id, sha256)


def _same_file(stored: StoredDocument, document_id: str, sha256: str) -> StoredDocument:
    if stored.sha256 != sha256:
        raise DocumentIdConflict(document_id)
    return stored


def _page_text(
    detector: PiiDetector | None, document_id: str, read: Sequence[PageContent]
) -> tuple[DocumentPages | None, PiiMapping | None]:
    """Page text masked with the service's detector (``None`` if it cannot load), or as read
    when masking is off."""
    texts = [page.text for page in read]
    mapping = None
    if detector is not None:
        try:
            masked = mask_texts(texts, detector)
        except PiiDetectionError as exc:
            logger.warning("page text of %s withheld: %s", document_id, exc)
            return None, None
        texts, mapping = list(masked.texts), masked.mapping
    pages = DocumentPages(
        document_id=document_id,
        masked=mapping is not None,
        masked_values=mapping.counts() if mapping is not None else {},
        pages=[
            PageText(
                number=page.number,
                width=page.width,
                height=page.height,
                kind=page.kind,
                text_source=page.text_source,
                text=text,
            )
            for page, text in zip(read, texts, strict=True)
        ],
    )
    return pages, mapping


def _layout_note(report: LayoutReport | None) -> str:
    """Second reading for the log: counts and time, never a value."""
    if report is None:
        return "layout model off"
    if report.error is not None:
        return f"layout model failed ({report.error})"
    return (
        f"layout model agreed {len(report.agreed)}, added {len(report.added)}, "
        f"disagreed {len(report.disagreed)}, {report.seconds * 1000:.0f} ms"
    )


def _model_note(report: FallbackReport | None) -> str:
    """Model use for the log: counts, cause and time, never a value."""
    if report is None:
        return "model off"
    if not report.asked:
        return "model not needed"
    if report.error is not None:
        return f"model failed ({report.error})"
    return (
        f"model asked {len(report.asked)} field(s), kept {len(report.kept)}, "
        f"{report.seconds * 1000:.0f} ms"
    )


def _masking_note(pages: DocumentPages | None) -> str:
    """Counts only: no masked value is ever logged."""
    if pages is None:
        return "page text withheld"
    if not pages.masked:
        return "masking off"
    return f"{sum(pages.masked_values.values())} personal value(s) masked"
