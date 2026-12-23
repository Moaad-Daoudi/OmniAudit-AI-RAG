"""From printed text to the contract: typed values, statuses, consistency checks and issues.

``build_result`` turns the output of the earlier steps (pages read, document type, printed text
of each field) into the ``ExtractionResult`` returned to the other services:

- a field that was not found is ``missing`` (never zero), with a ``missing_field`` issue;
- a printed text that cannot be read as its type is ``invalid``, keeping the text and where it
  was printed, with an ``error`` issue;
- a value that needed an interpretation (OCR letters read as digits, ambiguous separator or
  date, ``$``), or whose confidence is below ``CONFIDENCE_OK_THRESHOLD``, is ``uncertain``,
  with a ``warning`` issue;
- a value proposed by the local model (``app/assist/``) is always ``uncertain``, with a
  ``model_proposed_value`` warning;
- a value on which the rules and the trained layout model disagree (``app/layout/fusion.py``) is
  always ``uncertain``, with a ``readings_disagree`` warning;
- a table cell under a title the rules do not know, whose column was named by an assumed
  position (``app/fields/columns.py``), is always ``uncertain``, with a ``column_guessed``
  warning;
- a header value under a label the rules do not know, named from the words of that label
  (``app/fields/extract.py``, ``guessed_header``), is always ``uncertain``, with a
  ``label_guessed`` warning;
- the consistency checks (``checks.py``) may lower ``ok`` fields to ``uncertain``;
- everything else is ``ok``.
"""

from collections.abc import Callable

from pydantic import BaseModel

from doc_service.app.classification.classifier import Classification
from doc_service.app.extraction.models import DocumentContent
from doc_service.app.fields.models import MODELS, FieldCandidate, FieldExtraction, field_types
from doc_service.app.schemas.evidence import Evidence
from doc_service.app.schemas.field import (
    CONFIDENCE_OK_THRESHOLD,
    AmountField,
    CurrencyField,
    DateField,
    ExtractedField,
    TextField,
)
from doc_service.app.schemas.result import FINANCIAL_TYPES, ExtractionResult, Issue, PageInfo
from doc_service.app.validation.checks import run_checks
from doc_service.app.validation.draft import Draft
from doc_service.app.validation.parse import (
    Parsed,
    clean_text,
    parse_amount,
    parse_company,
    parse_currency,
    parse_date,
)
from doc_service.app.validation.rules import describe, is_required

CONFIDENCE_DECIMALS = 2
"""Confidences are reported with 2 decimals; the status is decided on the reported value."""

_UNREADABLE = {
    AmountField: ("unparsable_amount", "could not be read as an amount"),
    DateField: ("unparsable_date", "could not be read as a date"),
    CurrencyField: ("unknown_currency", "is not a known currency"),
    TextField: ("empty_text", "contains no text"),
}
_FLAG_CODES = {"ocr_corrected": "ocr_correction", "ambiguous": "ambiguous_value"}


def build_result(
    document_id: str,
    content: DocumentContent,
    classification: Classification,
    extraction: FieldExtraction,
) -> ExtractionResult:
    document_type = classification.document_type
    issues = _type_issues(classification)
    pages = [
        PageInfo(number=p.number, width=p.width, height=p.height, text_source=p.text_source)
        for p in content.pages
    ]
    document = None
    if document_type in FINANCIAL_TYPES:
        typed: dict[str, Draft] = {}
        for path, kind in field_types(document_type, extraction.line_count).items():
            candidate = extraction.fields.get(path)
            typed[path], field_issues = _draft(path, kind, candidate, document_id, document_type)
            issues.extend(field_issues)
        if extraction.line_count == 0:
            issues.append(
                Issue(
                    code="no_lines",
                    severity="warning",
                    message="No line items found.",
                    field_path="document.lines",
                )
            )
        issues.extend(run_checks(document_type, typed, extraction.line_count))
        document = _assemble(document_type, typed)
    issues.extend(
        Issue(
            code="extraction_note",
            severity="info",
            message=note.message,
            field_path=note.field_path,
        )
        for note in extraction.notes
    )
    return ExtractionResult(
        document_id=document_id,
        document_type=document_type,
        type_confidence=classification.confidence,
        pages=pages,
        document=document,
        issues=issues,
    )


def _type_issues(classification: Classification) -> list[Issue]:
    kind, confidence = classification.document_type, classification.confidence
    if kind == "unknown":
        return [
            Issue(
                code="unknown_document_type",
                severity="warning",
                message=f"Document type not recognised. {classification.reason}",
            )
        ]
    if kind in FINANCIAL_TYPES and confidence < CONFIDENCE_OK_THRESHOLD:
        return [
            Issue(
                code="low_type_confidence",
                severity="warning",
                message=f"Document type {kind} detected with confidence {confidence:.2f}; "
                f"please check. {classification.reason}",
            )
        ]
    return []


def _draft(
    path: str,
    kind: type[ExtractedField],
    candidate: FieldCandidate | None,
    document_id: str,
    document_type: str,
) -> tuple[Draft, list[Issue]]:
    label = describe(path)
    if candidate is None:
        severity = "warning" if is_required(document_type, path) else "info"
        return Draft.missing(kind), [
            Issue(
                code="missing_field",
                severity=severity,
                message=f"{label} not found on the document.",
                field_path=path,
            )
        ]

    raw = candidate.raw_text
    confidence = round(candidate.confidence, CONFIDENCE_DECIMALS)
    evidence = Evidence(
        document_id=document_id, page=candidate.page, bbox=candidate.bbox, source=candidate.source
    )
    parsed = _parser(path, kind)(raw, candidate.source == "ocr")
    if parsed.value is None:
        code, reason = _UNREADABLE[kind]
        return Draft(kind, None, raw, confidence, "invalid", evidence), [
            Issue(
                code=code,
                severity="error",
                message=f"{label} '{raw}' {reason}.",
                field_path=path,
            )
        ]

    issues: list[Issue] = []
    if parsed.flag is not None:
        issues.append(
            Issue(
                code=_FLAG_CODES[parsed.flag],
                severity="warning",
                message=f"{label} {parsed.note}; please check.",
                field_path=path,
            )
        )
    if candidate.method == "model":
        issues.append(
            Issue(
                code="model_proposed_value",
                severity="warning",
                message=f"{label} '{raw}' was proposed by the local model, under a label the "
                "rules do not know; please check.",
                field_path=path,
            )
        )
    elif candidate.method == "layout_conflict":
        issues.append(
            Issue(
                code="readings_disagree",
                severity="warning",
                message=f"{label} read as '{raw}' by the layout model and as "
                f"'{candidate.other_reading}' by the rules; please check.",
                field_path=path,
            )
        )
    elif candidate.method == "table_guessed":
        issues.append(
            Issue(
                code="column_guessed",
                severity="warning",
                message=f"{label} '{raw}' is in a table column whose title is not known; the "
                "column was named by its position; please check.",
                field_path=path,
            )
        )
    elif candidate.method == "label_guessed":
        issues.append(
            Issue(
                code="label_guessed",
                severity="warning",
                message=f"{label} '{raw}' is printed under a label the rules do not know; the "
                "field was named from the words of that label; please check.",
                field_path=path,
            )
        )
    elif candidate.method == "layout_unsure" or confidence < CONFIDENCE_OK_THRESHOLD:
        issues.append(
            Issue(
                code="low_confidence",
                severity="warning",
                message=f"{label} '{raw}' read with confidence {confidence:.2f}; please check.",
                field_path=path,
            )
        )
    status = "uncertain" if issues else "ok"
    return Draft(kind, parsed.value, raw, confidence, status, evidence), issues


def _parser(path: str, kind: type[ExtractedField]) -> Callable[[str, bool], Parsed]:
    if kind is AmountField:
        percent = path.endswith("_percent")
        return lambda raw, ocr: parse_amount(raw, ocr=ocr, percent=percent)
    if kind is DateField:
        return lambda raw, ocr: parse_date(raw, ocr=ocr)
    if kind is CurrencyField:
        return lambda raw, ocr: parse_currency(raw)
    if path in ("document.supplier.name", "document.buyer.name"):
        return lambda raw, ocr: parse_company(raw, ocr=ocr)
    if kind is TextField:
        return lambda raw, ocr: Parsed(clean_text(raw) or None)
    raise TypeError(f"no parser for {kind.__name__}")


def _assemble(document_type: str, drafts: dict[str, Draft]) -> BaseModel:
    """Nested contract model from flat paths (``document.lines[1].quantity``)."""
    root: dict = {"document_type": document_type, "lines": []}
    for path, draft in drafts.items():
        node = root
        *parents, name = path.removeprefix("document.").split(".")
        for part in parents:
            key, _, index = part.partition("[")
            if index:
                items = node[key]
                position = int(index.rstrip("]"))
                while len(items) <= position:
                    items.append({"line_number": len(items) + 1})
                node = items[position]
            else:
                node = node.setdefault(key, {})
        node[name] = draft.build()
    return MODELS[document_type].model_validate(root)
