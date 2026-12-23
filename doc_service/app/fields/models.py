"""Output of field extraction: the printed text found for each field, before normalisation.

Step 7 turns these into the typed ``ExtractedField`` values of the contract (amounts,
dates, statuses, consistency checks). A path absent from ``fields`` was not found: it becomes
``missing``, never zero.
"""

from typing import Literal, get_args

from pydantic import BaseModel

from doc_service.app.schemas.common import Confidence, SchemaModel
from doc_service.app.schemas.documents import GoodsReceivedNote, Invoice, PurchaseOrder
from doc_service.app.schemas.evidence import BBox, TextSource
from doc_service.app.schemas.field import ExtractedField
from doc_service.app.schemas.result import DocumentType

Method = Literal[
    "label_inline",  # "Facture n° : FAC/2026/00731"
    "label_right",  # "Facture N°" ... "F-2026-0118" further right on the same row
    "label_below",  # label, value on the next line
    "label_guessed",  # header value under a label the rules do not know: always uncertain
    "party_block",  # line of a block under a heading such as "Client" or "Facturé à"
    "letterhead",  # supplier block at the top of page 1, without heading
    "table",  # cell of the line-item table, under a title the rules know
    "table_content",  # cell under an unknown title, column named by its content (columns.py)
    "table_guessed",  # same, column named by an assumed position: always uncertain
    "totals",  # amount on the row of a totals label
    "model",  # proposed by the local model, printed and labelled (app/assist/fallback.py)
    "layout_model",  # read by the trained layout model only (app/layout/)
    "layout_unsure",  # read by the trained layout model only, and not surely enough
    "layout_conflict",  # the rules and the layout model read two different values
]


class FieldCandidate(SchemaModel):
    raw_text: str
    page: int
    bbox: BBox
    source: TextSource
    confidence: Confidence
    """Reading confidence (OCR score, 1.0 for native text) times the method factor."""
    method: Method
    other_reading: str | None = None
    """``layout_conflict`` only: the value that was read by the other reader and not kept."""


class Note(SchemaModel):
    """Why something was not filled, for the reviewer."""

    field_path: str | None
    """Field or group concerned (``document.totals.total_tax``, ``document.lines``)."""
    message: str


class FieldExtraction(SchemaModel):
    document_type: DocumentType
    fields: dict[str, FieldCandidate]
    """Found fields by path from the result root, e.g. ``document.lines[0].quantity``."""
    line_count: int
    notes: list[Note]
    """Why something was not filled (e.g. several VAT amounts without a VAT total)."""


MODELS: dict[str, type[BaseModel]] = {
    "invoice": Invoice,
    "purchase_order": PurchaseOrder,
    "goods_received_note": GoodsReceivedNote,
}


def field_paths(document_type: str, line_count: int) -> list[str]:
    """Every field path of the contract model for this type, lines included."""
    return list(field_types(document_type, line_count))


def field_types(document_type: str, line_count: int) -> dict[str, type[ExtractedField]]:
    """Field class (``TextField``, ``AmountField``, ...) of every path, in contract order."""
    types: dict[str, type[ExtractedField]] = {}
    _collect(MODELS[document_type], "document", line_count, types)
    return types


def _collect(
    model: type[BaseModel], prefix: str, line_count: int, types: dict[str, type[ExtractedField]]
) -> None:
    for name, info in model.model_fields.items():
        annotation = info.annotation
        if name in ("document_type", "line_number"):
            continue
        if isinstance(annotation, type) and issubclass(annotation, ExtractedField):
            types[f"{prefix}.{name}"] = annotation
        elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
            _collect(annotation, f"{prefix}.{name}", line_count, types)
        else:  # list[LineItem] or list[ReceivedLineItem]
            (item,) = get_args(annotation)
            for index in range(line_count):
                _collect(item, f"{prefix}.{name}[{index}]", line_count, types)
