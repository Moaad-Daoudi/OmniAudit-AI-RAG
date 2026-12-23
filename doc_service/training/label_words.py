"""Étiquette les mots lus par l'OCR à partir des valeurs connues d'une facture.

Le modèle apprend sur des mots, mais les jeux publics donnent des valeurs (« 2025-02-23 »,
171.72) sans dire où elles sont imprimées. On les retrouve dans l'ordre de lecture, quel que
soit le format. Quand une valeur apparaît plusieurs fois (un total repris dans le tableau de
TVA), on garde l'endroit le plus proche du libellé du champ. Une valeur introuvable, souvent
mal lue par l'OCR, n'est pas étiquetée : elle est comptée, jamais devinée.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from doc_service.app.layout.labels import FIELDS
from doc_service.app.layout.words import PageWord

_AMOUNTS = {"total_excl_tax", "total_tax", "total_incl_tax"}
_DATES = {"invoice_date", "due_date"}
_NAMES = {"supplier_name", "buyer_name"}
_MONTHS = (
    ("janvier", "janv"),
    ("fevrier", "fevr", "fev"),
    ("mars",),
    ("avril", "avr"),
    ("mai",),
    ("juin",),
    ("juillet", "juil"),
    ("aout",),
    ("septembre", "sept"),
    ("octobre", "oct"),
    ("novembre", "nov"),
    ("decembre", "dec"),
)
_HINTS = {
    "invoice_number": ("facture", "numero", "n°", "no", "ref"),
    "invoice_date": ("date", "emis", "le"),
    "due_date": ("echeance", "limite", "payer", "avant", "du"),
    "po_reference": ("commande", "bc", "cde"),
    "total_excl_tax": ("ht", "horstaxes", "net"),
    "total_tax": ("tva", "taxe"),
    "total_incl_tax": ("ttc", "payer", "net"),
}
_CURRENCY = re.compile(r"(?:eur|€|£|\$)")
_MAX_WORDS = 10


def plain(text: str) -> str:
    """Minuscules, sans accents ni espaces."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c) and not c.isspace())


def _amount_forms(value: str) -> set[str]:
    sign, digits = ("-", value[1:]) if value.startswith("-") else ("", value)
    whole, cents = f"{Decimal(digits):.2f}".split(".")
    grouped = f"{int(whole):,}"
    return {
        sign + w + sep + cents for w in {whole, grouped.replace(",", "."), grouped} for sep in ",."
    }


def _date_forms(value: str) -> set[str]:
    day = date.fromisoformat(value)
    d, m, y = f"{day.day:02d}", f"{day.month:02d}", str(day.year)
    forms = {a + s + b + s + c for s in "/-." for a, b, c in ((d, m, y), (d, m, y[2:]), (y, m, d))}
    for month in _MONTHS[day.month - 1]:
        for first in {d, str(day.day), *({"1er"} if day.day == 1 else set())}:
            forms |= {first + month + y, first + month + "." + y}
    return forms


def _closeness(field: str, value: str, joined: str) -> float:
    """1 si ces mots écrivent la valeur, un peu moins pour un nom mal lu, 0 sinon."""
    if field in _AMOUNTS:
        return float(_CURRENCY.sub("", joined).strip(":") in _amount_forms(value))
    if field in _DATES:
        return float(joined.strip(":,") in _date_forms(value))
    wanted = plain(value)
    joined = joined.strip(":,;") if field not in _NAMES else joined
    if joined == wanted:
        return 1.0
    # L'OCR se trompe parfois d'une lettre dans un nom ; dans un numéro, une lettre change tout.
    if field not in _NAMES or len(wanted) < 8 or abs(len(joined) - len(wanted)) > 2:
        return 0.0
    ratio = SequenceMatcher(None, joined, wanted, autojunk=False).ratio()
    return ratio if ratio >= 0.9 else 0.0


def find_spans(field: str, value: str, tokens: Sequence[PageWord]) -> list[tuple[int, int]]:
    """Tous les groupes de mots d'une même ligne qui écrivent cette valeur."""
    texts = [plain(t.text) for t in tokens]
    limit = len(plain(value)) + 14
    spans: dict[tuple[int, int], float] = {}
    for start in range(len(tokens)):
        joined = ""
        for end in range(start, min(start + _MAX_WORDS, len(tokens))):
            if tokens[end].line != tokens[start].line:
                break
            joined += texts[end]
            if len(joined) > limit:
                break
            if closeness := _closeness(field, value, joined):
                spans[start, end + 1] = closeness

    # « Martin Paul » ressemble à « Martin Paul EI » : le groupe le plus fidèle l'emporte, puis le
    # plus court (« Total: 12,00 » contient « 12,00 »).
    def better(a: tuple[int, int], b: tuple[int, int]) -> bool:
        return (spans[a], a[0] - a[1]) > (spans[b], b[0] - b[1])

    return [
        s for s in spans if not any(o[0] < s[1] and s[0] < o[1] and better(o, s) for o in spans)
    ]


def _distance_to_hint(field: str, span: tuple[int, int], tokens: Sequence[PageWord]) -> float:
    """Écart, en hauteurs de ligne, avec le libellé le plus proche à gauche ou au-dessus."""
    x0, y0, _, y1 = tokens[span[0]].box
    height = max(y1 - y0, 1.0)
    best = float("inf")
    for index, token in enumerate(tokens):
        if span[0] <= index < span[1]:
            continue
        word = plain(token.text).strip(":.()")
        if not any(word == h or (len(h) > 3 and h in word) for h in _HINTS.get(field, ())):
            continue
        left, top, right, bottom = token.box
        same_row = abs((top + bottom) / 2 - (y0 + y1) / 2) < height * 0.8
        if same_row and left < x0:
            best = min(best, max(0.0, x0 - right) / height / 4)
        elif bottom <= y0 + height / 2 and left < x0 + 8 * height and right > x0 - 8 * height:
            best = min(best, 1 + (y0 - bottom) / height)
    return best


def label_words(
    tokens: Sequence[PageWord], values: dict[str, str | None]
) -> tuple[list[str], list[str]]:
    """(étiquette de chaque mot, champs imprimés mais introuvables)."""
    labels = ["O"] * len(tokens)
    lost = []
    # Le TTC d'abord : sans TVA, HT et TTC ont la même valeur et se disputent les mêmes mots.
    for field in reversed(FIELDS):
        value = values.get(field)
        if not value:
            continue
        spans = [
            s for s in find_spans(field, value, tokens) if all(labels[i] == "O" for i in range(*s))
        ]
        if not spans:
            lost.append(field)
            continue
        if field in _NAMES:
            start, end = spans[0]
        else:
            # À égalité, un total est plutôt en bas de page et un en-tête plutôt en haut.
            order = -1 if field in _AMOUNTS else 1
            start, end = min(
                spans, key=lambda s: (_distance_to_hint(field, s, tokens), order * s[0])
            )
        labels[start] = f"B-{field}"
        for index in range(start + 1, end):
            labels[index] = f"I-{field}"
    return labels, lost
