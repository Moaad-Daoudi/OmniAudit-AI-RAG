"""Découpe des mots en morceaux pour le modèle, et retour des morceaux vers les champs.

Le même code sert à l'entraînement et au service : un écart entre les deux ferait baisser la
qualité sans qu'aucune erreur n'apparaisse.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from doc_service.app.layout.labels import FIELDS, LABEL_IDS

START, PAD, END = 0, 1, 2
"""Jetons spéciaux de XLM-RoBERTa."""
MAX_PIECES = 512
OVERLAP = 128
"""Morceaux communs à deux fenêtres voisines, pour qu'un mot ait toujours du contexte."""


@dataclass(frozen=True)
class Window:
    pieces: list[int]
    boxes: list[list[int]]
    first_piece: dict[int, int]
    """Indice du mot dans la page -> position de son premier morceau dans la fenêtre."""


@dataclass(frozen=True)
class Span:
    field: str
    start: int
    end: int
    """Mots ``start`` à ``end`` exclu."""
    score: float


def windows(tokenizer, words: Sequence[str], boxes: Sequence[list[int]]) -> list[Window]:
    """Fenêtres d'au plus ``MAX_PIECES`` morceaux, coupées entre deux mots."""
    encoded = [e.ids for e in tokenizer.encode_batch(list(words), add_special_tokens=False)]
    room = MAX_PIECES - 2
    encoded = [ids[:room] for ids in encoded]
    out: list[Window] = []
    start = 0
    while start < len(encoded):
        pieces, piece_boxes, first = [START], [[0, 0, 0, 0]], {}
        index = start
        while index < len(encoded) and len(pieces) - 1 + len(encoded[index]) <= room:
            if encoded[index]:
                first[index] = len(pieces)
                pieces += encoded[index]
                piece_boxes += [boxes[index]] * len(encoded[index])
            index += 1
        out.append(Window([*pieces, END], [*piece_boxes, [0, 0, 0, 0]], first))
        if index >= len(encoded):
            break
        back, shared = index, 0
        while back > start + 1 and shared + len(encoded[back - 1]) <= OVERLAP:
            back -= 1
            shared += len(encoded[back])
        start = back
    return out


def merge(parts: Sequence[Window], probabilities: Sequence[np.ndarray], count: int) -> np.ndarray:
    """Probabilités par mot ; un mot vu deux fois est lu là où il est le plus loin du bord."""
    merged = np.zeros((count, len(LABEL_IDS)), dtype=np.float32)
    merged[:, 0] = 1.0
    depth = np.full(count, -1)
    for part, scores in zip(parts, probabilities, strict=True):
        for word, piece in part.first_piece.items():
            margin = min(piece, len(part.pieces) - piece)
            if margin > depth[word]:
                depth[word] = margin
                merged[word] = scores[piece]
    return merged


def best_spans(scores: np.ndarray, lines: Sequence[int]) -> dict[str, Span]:
    """Le groupe de mots le plus sûr pour chaque champ, sur une seule ligne."""
    chosen = scores.argmax(axis=1)
    best: dict[str, Span] = {}
    for field in FIELDS:
        begin, inside = LABEL_IDS[f"B-{field}"], LABEL_IDS[f"I-{field}"]
        index = 0
        while index < len(chosen):
            if chosen[index] not in (begin, inside):
                index += 1
                continue
            end = index + 1
            while end < len(chosen) and chosen[end] == inside and lines[end] == lines[index]:
                end += 1
            score = float((scores[index:end, begin] + scores[index:end, inside]).mean())
            if field not in best or score > best[field].score:
                best[field] = Span(field, index, end, score)
            index = end
    return best
