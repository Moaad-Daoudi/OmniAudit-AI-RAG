"""Retrouve dans le PDF les mots cités, pour les surligner sur l'image de la page."""

from __future__ import annotations

import re
import unicodedata

import pymupdf


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()
    return re.findall(r"[a-z0-9]+", plain)


def on_page(page, wanted: list[str]) -> list[dict]:
    """Une zone par ligne imprimée, en pourcentage de la page ; vide si la suite de mots n'y est pas."""
    printed = [(token, word) for word in page.get_text("words") for token in words(word[4])]
    tokens = [token for token, _ in printed]
    size = len(wanted)
    start = next((i for i in range(len(tokens) - size + 1) if tokens[i : i + size] == wanted), None)
    if start is None:
        return []
    lines: dict[tuple, pymupdf.Rect] = {}
    for _, word in printed[start : start + size]:
        box = pymupdf.Rect(word[:4]) * page.rotation_matrix
        line = (word[5], word[6])
        lines[line] = lines[line] | box if line in lines else box
    width, height = page.rect.width, page.rect.height
    return [
        {
            "left": round(100 * r.x0 / width, 2),
            "top": round(100 * r.y0 / height, 2),
            "width": round(100 * r.width / width, 2),
            "height": round(100 * r.height / height, 2),
        }
        for r in lines.values()
    ]


def locate(pdf: bytes, page: int, quote: str) -> dict:
    """Cherche d'abord à la page annoncée, puis ailleurs : le modèle peut se tromper d'une page.

    Un contrat scanné n'a pas de texte : la page annoncée est gardée, sans zone.
    """
    wanted = words(quote)
    if wanted:
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            others = [n for n in range(1, len(document) + 1) if n != page]
            for number in ([page] if 1 <= page <= len(document) else []) + others:
                if zones := on_page(document[number - 1], wanted):
                    return {"page": number, "zones": zones}
    return {"page": page, "zones": []}
