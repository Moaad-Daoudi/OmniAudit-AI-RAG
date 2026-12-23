"""One PDF in, one ``ExtractionResult`` out: read, classify, find fields, type and check them."""

from dataclasses import dataclass

from doc_service.app.assist.fallback import FallbackReport, ModelFallback
from doc_service.app.classification.classifier import classify
from doc_service.app.extraction.document import read_document
from doc_service.app.extraction.models import DocumentContent
from doc_service.app.extraction.ocr import OcrEngine
from doc_service.app.fields.extract import extract_fields
from doc_service.app.layout.fusion import LayoutReport, second_reading
from doc_service.app.layout.reader import LayoutReader
from doc_service.app.schemas.result import ExtractionResult
from doc_service.app.validation.build import build_result


@dataclass(frozen=True)
class Processed:
    content: DocumentContent
    """Pages as read (native text or OCR), for the page text endpoint."""
    result: ExtractionResult
    assist: FallbackReport | None = None
    """What the local model was asked and what was kept; ``None`` when it is off."""
    layout: LayoutReport | None = None
    """What the trained layout model changed; ``None`` when it is off."""


def run_pipeline(
    data: bytes,
    document_id: str,
    *,
    engine: OcrEngine | None = None,
    assistant: ModelFallback | None = None,
    layout: LayoutReader | None = None,
) -> Processed:
    """Full extraction of a PDF. Scanned pages go through OCR (``engine``, default RapidOCR);
    the header fields of an invoice are read a second time by the ``layout`` model if given;
    those still missing go to the local model if an ``assistant`` is given.

    Raises ``ExtractionError`` (``app/extraction/errors.py``) if the PDF cannot be read.
    """
    content = read_document(data, engine=engine)
    classification = classify(content)
    extraction = extract_fields(content, classification)
    second = None
    if layout is not None:
        extraction, second = second_reading(
            layout, content, classification.document_type, extraction
        )
    report = None
    if assistant is not None:
        extraction, report = assistant.fill(content, classification.document_type, extraction)
    result = build_result(document_id, content, classification, extraction)
    return Processed(content, result, report, second)


def process_pdf(
    data: bytes,
    document_id: str,
    *,
    engine: OcrEngine | None = None,
    assistant: ModelFallback | None = None,
) -> ExtractionResult:
    """``ExtractionResult`` of a PDF (see ``run_pipeline``)."""
    return run_pipeline(data, document_id, engine=engine, assistant=assistant).result
