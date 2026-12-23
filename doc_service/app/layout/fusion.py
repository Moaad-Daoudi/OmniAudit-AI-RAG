"""Double lecture : les règles d'un côté, le modèle de l'autre, puis une décision explicable.

- les deux lisent la même valeur : elle est gardée, avec la meilleure des deux confiances ;
- un seul la lit : elle est gardée avec sa propre confiance, et signalée si le modèle, seul, n'est
  pas assez sûr ;
- ils lisent deux valeurs différentes : celle du modèle est gardée et le champ est toujours
  signalé, avec l'autre lecture.

Le modèle ne calcule rien et n'invente rien : il désigne des mots imprimés, avec leur position.
"""

import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from doc_service.app.extraction.models import DocumentContent
from doc_service.app.fields.models import FieldCandidate, FieldExtraction, Note, field_types
from doc_service.app.layout.reader import LayoutModelError, LayoutReader
from doc_service.app.schemas.field import AmountField, DateField
from doc_service.app.validation.parse import clean_text, parse_amount, parse_date

LEARNED_TYPE = "invoice"
"""Le modèle n'a appris que des factures : les autres pièces restent aux règles."""

SURE_ALONE = 0.95
"""Confiance demandée au modèle quand les règles n'ont rien lu. Sur les factures de développement,
152 valeurs sur 153 étaient justes au-dessus, 9 sur 17 entre 0,80 et 0,95."""


@dataclass
class LayoutReport:
    """Ce que la double lecture a changé : des chemins de champs, jamais des valeurs."""

    agreed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    disagreed: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    """Lectures du modèle qui n'ont pas la forme du champ (date, montant) : écartées."""
    seconds: float = 0.0
    error: str | None = None


def printed_value(kind: type, candidate: FieldCandidate) -> object | None:
    """Valeur typée, pour comparer « 1 200,00 » et « 1200.00 »."""
    ocr = candidate.source == "ocr"
    if kind is AmountField:
        return parse_amount(candidate.raw_text, ocr=ocr).value
    if kind is DateField:
        return parse_date(candidate.raw_text, ocr=ocr).value
    return "".join(clean_text(candidate.raw_text).split()).casefold() or None


def second_reading(
    reader: LayoutReader,
    content: DocumentContent,
    document_type: str,
    extraction: FieldExtraction,
) -> tuple[FieldExtraction, LayoutReport]:
    """La double lecture d'une facture. Si le modèle ne démarre pas, les règles suffisent
    et une note le dit."""
    if document_type != LEARNED_TYPE:
        return extraction, LayoutReport()
    started = time.perf_counter()
    try:
        readings = reader.read(content)
    except LayoutModelError as exc:
        note = Note(field_path=None, message=f"Layout model not used: {exc}.")
        kept = extraction.model_copy(update={"notes": [*extraction.notes, note]})
        return kept, LayoutReport(error=str(exc))
    merged, report = combine(document_type, extraction, readings)
    report.seconds = time.perf_counter() - started
    return merged, report


def combine(
    document_type: str,
    extraction: FieldExtraction,
    readings: Mapping[str, FieldCandidate],
) -> tuple[FieldExtraction, LayoutReport]:
    """``extraction`` complétée par les lectures du modèle.

    En cas de désaccord, la lecture du modèle est affichée et celle des règles citée : sur les
    factures de développement, il avait raison 23 fois sur 25 (docs/layout_model.md).
    """
    report = LayoutReport()
    if document_type != LEARNED_TYPE:
        return extraction, report
    fields = dict(extraction.fields)
    kinds = field_types(document_type, 0)
    for path, read in readings.items():
        if path not in kinds:
            continue
        value = printed_value(kinds[path], read)
        if value is None:
            report.unreadable.append(path)
            continue
        rule = fields.get(path)
        if rule is None:
            unsure = read.confidence < SURE_ALONE
            fields[path] = read.model_copy(update={"method": "layout_unsure"}) if unsure else read
            report.added.append(path)
        elif printed_value(kinds[path], rule) == value:
            # Un libellé trop vague pour les règles seules est confirmé par la seconde lecture.
            method = read.method if rule.method == "label_guessed" else rule.method
            fields[path] = rule.model_copy(
                update={"confidence": max(rule.confidence, read.confidence), "method": method}
            )
            report.agreed.append(path)
        else:
            fields[path] = read.model_copy(
                update={"method": "layout_conflict", "other_reading": rule.raw_text}
            )
            report.disagreed.append(path)
    return extraction.model_copy(update={"fields": fields}), report
