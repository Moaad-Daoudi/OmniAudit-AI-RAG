"""Les mots d'une page tels que le modèle les voit, à l'entraînement comme dans le service."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from doc_service.app.extraction.models import PageContent

Box = tuple[float, float, float, float]

_GLUED = re.compile(r"(.*\D:|[Nn]°)(.+)")


@dataclass(frozen=True)
class PageWord:
    text: str
    box: Box
    line: int
    confidence: float = 1.0
    origin: Box | None = None
    """Boîte sur la page telle qu'affichée (preuve), si elle diffère de la page redressée."""

    @property
    def evidence(self) -> Box:
        return self.box if self.origin is None else self.origin


def _cut(box: Box, share: float) -> tuple[Box, Box]:
    x0, y0, x1, y1 = box
    middle = x0 + (x1 - x0) * share
    return (x0, y0, middle, y1), (middle, y0, x1, y1)


def split_labels(words: Sequence[PageWord]) -> list[PageWord]:
    """Sépare « Date:10/09/2025 » et « N°F12 » en deux mots ; la boîte est partagée au prorata."""
    out = []
    for word in words:
        match = _GLUED.fullmatch(word.text)
        if match is None:
            out.append(word)
            continue
        share = len(match[1]) / len(word.text)
        boxes = _cut(word.box, share)
        origins = (None, None) if word.origin is None else _cut(word.origin, share)
        for text, box, origin in zip(match.groups(), boxes, origins, strict=True):
            out.append(PageWord(text, box, word.line, word.confidence, origin))
    return out


def scale_box(box: Box, width: float, height: float) -> list[int]:
    """Boîte ramenée à une page de 1000 par 1000, l'échelle de LayoutLM et de LiLT."""
    x0, y0, x1, y1 = box
    sized = ((x0, width), (y0, height), (x1, width), (y1, height))
    return [max(0, min(1000, round(1000 * value / size))) for value, size in sized]


def page_words(page: PageContent) -> list[PageWord]:
    """Mots d'une page lue par le service, dans l'ordre de lecture."""
    return split_labels(
        [
            PageWord(word.text, word.layout_box, index, word.confidence, word.bbox)
            for index, line in enumerate(page.lines)
            for word in line.words
            if word.text.strip()
        ]
    )
