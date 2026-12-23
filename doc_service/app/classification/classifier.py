"""Document type from the text read on its pages: title first, then typical labels.

1. Title: a short line in the top part of page 1 that names a type. If several do, the most
   prominent wins (tallest line, then highest). A title naming a document outside the
   three-way matching (credit note, quotation, pro forma) gives ``unknown``. A line of text
   size that reads like a label (``Réf. bon de commande``, ``Monnaie de la facture : DH``) is
   not a title. When no known title phrase is found, a prominent line naming a type by one of
   its words (``PV DE RÉCEPTION``) is the title, with a lower confidence.
2. Labels typical of each type, anywhere in the document, confirm or contradict the title.
3. Without a title, the labels decide only with a clear margin; otherwise ``unknown``.

Confidence values are provisional rule constants (docs/classification.md), to be calibrated
on real documents. ``unknown`` always has confidence 0: no type was detected.
"""

import statistics
from typing import Literal

from doc_service.app.classification.rules import (
    EXCLUDED_TITLES,
    LABEL_STARTS,
    LABELS,
    TITLE_MAX_WORDS,
    TITLE_WORD_PROMINENCE,
    TITLE_WORDS,
    TITLE_ZONE,
    TITLES,
    contains,
    normalise,
    rejoin,
)
from doc_service.app.extraction.models import DocumentContent, PageContent, TextLine
from doc_service.app.schemas.common import Confidence, SchemaModel
from doc_service.app.schemas.evidence import BBox
from doc_service.app.schemas.result import DocumentType

CONFIDENCE_CONFIRMED = 0.95
"""Title found and confirmed by at least one label of the same type."""
CONFIDENCE_TITLE_ONLY = 0.85
"""Title found, no label of any type contradicts or confirms it."""
CONFIDENCE_CONFLICT = 0.60
"""Title found but contradicted: a rival title, or clearly more labels of another type."""
CONFIDENCE_LABELS_ONLY = 0.65
"""No title; labels of one type clearly dominate."""
CONFIDENCE_WORD_CONFIRMED = 0.85
"""Title found by one of its words, confirmed by at least one label of the same type."""
CONFIDENCE_WORD_ONLY = 0.75
"""Title found by one of its words, without a label of its type: below the threshold of
``ok``, so the type is flagged for review (``low_type_confidence``)."""

CONTRADICTION_MARGIN = 3
"""Labels of another type must exceed those of the title type by this much to contradict it."""
LABELS_MIN = 2
LABELS_MARGIN = 2
"""Without a title: at least 2 labels of the best type and 2 more than any other type."""
RIVAL_PROMINENCE = 0.9
"""A title of another type at least 90 % as tall as the chosen one makes the type ambiguous."""


class Cue(SchemaModel):
    """A piece of text that points to a type, kept as evidence for the reviewer."""

    kind: Literal["title", "title_word", "excluded_title", "label"]
    document_type: DocumentType
    phrase: str
    text: str
    page: int
    bbox: BBox


class Classification(SchemaModel):
    document_type: DocumentType
    confidence: Confidence
    reason: str
    title: Cue | None
    labels: list[Cue]


def classify(content: DocumentContent) -> Classification:
    """Detect the type of a document from its text lines (native text or OCR)."""
    if not any(page.lines for page in content.pages):
        return _unknown("No readable text in the document.", None, [])

    labels = _labels(content)
    counts = {kind: sum(cue.document_type == kind for cue in labels) for kind in TITLES}
    titles = _titles(content.pages[0])

    if not titles:
        return _from_labels(counts, labels)

    chosen, height = titles[0]
    if chosen.kind == "excluded_title":
        return _unknown(f"Title '{chosen.text}' names a {chosen.phrase}.", chosen, labels)

    kind = chosen.document_type
    rivals = [
        cue
        for cue, other in titles[1:]
        if cue.document_type != kind and other >= RIVAL_PROMINENCE * height
    ]
    strongest = max((k for k in counts if k != kind), key=lambda k: counts[k])
    if rivals:
        rival = rivals[0]
        reason = (
            f"Title '{chosen.text}' names {kind} but '{rival.text}' names "
            f"{rival.document_type} as prominently."
        )
        return _result(kind, CONFIDENCE_CONFLICT, reason, chosen, labels)
    if counts[strongest] >= counts[kind] + CONTRADICTION_MARGIN:
        reason = (
            f"Title '{chosen.text}' but {counts[strongest]} labels of {strongest} "
            f"against {counts[kind]} of {kind}."
        )
        return _result(kind, CONFIDENCE_CONFLICT, reason, chosen, labels)
    by_word = chosen.kind == "title_word"
    named = f"Title '{chosen.text}'" + (f" (word '{chosen.phrase}')" if by_word else "")
    if counts[kind]:
        reason = f"{named}, confirmed by {counts[kind]} label(s)."
        confidence = CONFIDENCE_WORD_CONFIRMED if by_word else CONFIDENCE_CONFIRMED
        return _result(kind, confidence, reason, chosen, labels)
    confidence = CONFIDENCE_WORD_ONLY if by_word else CONFIDENCE_TITLE_ONLY
    return _result(kind, confidence, f"{named}.", chosen, labels)


def _titles(page: PageContent) -> list[tuple[Cue, float]]:
    """Title candidates of the first page with their line height, most prominent first:
    lines with a known title phrase, or else prominent lines with a word of a type."""
    heights = [line.bbox[3] - line.bbox[1] for line in page.lines]
    median = statistics.median(heights)
    found, by_word = [], []
    for line, height in zip(page.lines, heights, strict=True):
        if line.bbox[1] > TITLE_ZONE * page.height:
            continue
        text = normalise(line.text)
        if not text or len(text.split()) > TITLE_MAX_WORDS:
            continue
        prominence = height / median
        if prominence >= TITLE_WORD_PROMINENCE:
            text = rejoin(text)
        if prominence < TITLE_WORD_PROMINENCE and _reads_as_label(line.text, text):
            continue
        for cue in _title_cues(line, text, page.number):
            found.append((cue, prominence))
        if prominence >= TITLE_WORD_PROMINENCE:
            by_word.extend((cue, prominence) for cue in _word_cues(line, text, page.number))
    found = found or by_word
    # Tallest first; among lines of about the same height (5 %), the highest.
    found.sort(key=lambda item: (-round(item[1] / 0.05), item[0].bbox[1]))
    return found


def _reads_as_label(raw: str, text: str) -> bool:
    """``Réf. bon de commande``, ``Monnaie de la facture : DH``: a label citing a document."""
    if text.split()[0] in LABEL_STARTS:
        return True
    _, colon, after = raw.partition(":")
    return bool(colon and after.strip())


def _word_cues(line: TextLine, text: str, page: int) -> list[Cue]:
    """One cue per type that a word of the line names (``PV DE RÉCEPTION``)."""
    cues = []
    for kind, words in TITLE_WORDS.items():
        word = next((w for w in words if contains(text, w)), None)
        if word is not None:
            cues.append(_cue("title_word", kind, word, line, page))
    return cues


def _title_cues(line: TextLine, text: str, page: int) -> list[Cue]:
    """The excluded title named by a line, else one cue per type it names (a combined
    "Facture / Bon de livraison" names two)."""
    for name, phrases in EXCLUDED_TITLES.items():
        for phrase in phrases:
            if contains(text, phrase):
                return [_cue("excluded_title", "unknown", name, line, page)]
    cues = []
    for kind, phrases in TITLES.items():
        phrase = next((p for p in phrases if contains(text, p)), None)
        if phrase is not None:
            cues.append(_cue("title", kind, phrase, line, page))
    return cues


def _labels(content: DocumentContent) -> list[Cue]:
    """First occurrence of every label phrase in the document."""
    cues, seen = [], set()
    for page in content.pages:
        for line in page.lines:
            text = normalise(line.text)
            for kind, phrases in LABELS.items():
                for phrase in phrases:
                    if phrase not in seen and contains(text, phrase):
                        seen.add(phrase)
                        cues.append(_cue("label", kind, phrase, line, page.number))
    return cues


def _from_labels(counts: dict[DocumentType, int], labels: list[Cue]) -> Classification:
    ranked = sorted(counts, key=lambda k: counts[k], reverse=True)
    best, second = ranked[0], ranked[1]
    if counts[best] >= LABELS_MIN and counts[best] - counts[second] >= LABELS_MARGIN:
        reason = (
            f"No title; {counts[best]} labels of {best} against at most {counts[second]} "
            "of another type."
        )
        return _result(best, CONFIDENCE_LABELS_ONLY, reason, None, labels)
    return _unknown("No title and no clear majority of typical labels.", None, labels)


def _cue(kind, document_type, phrase, line: TextLine, page: int) -> Cue:
    return Cue(
        kind=kind,
        document_type=document_type,
        phrase=phrase,
        text=line.text,
        page=page,
        bbox=line.bbox,
    )


def _result(kind, confidence, reason, title, labels) -> Classification:
    return Classification(
        document_type=kind, confidence=confidence, reason=reason, title=title, labels=labels
    )


def _unknown(reason: str, title: Cue | None, labels: list[Cue]) -> Classification:
    return _result("unknown", 0.0, reason, title, labels)
