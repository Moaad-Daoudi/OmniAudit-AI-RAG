"""Keyword rules of the document classifier (French and English).

Phrases are written in the normalised form used for matching (see ``normalise``): lower case,
no accents, punctuation replaced by spaces. They were written from usual French and English
business vocabulary, before measuring anything; see docs/classification.md.
"""

import re
import unicodedata

from doc_service.app.schemas.result import DocumentType

TITLES: dict[DocumentType, tuple[str, ...]] = {
    "invoice": ("facture", "invoice", "tax invoice"),
    "purchase_order": (
        "bon de commande",
        "commande fournisseur",
        "ordre d achat",
        "purchase order",
    ),
    "goods_received_note": (
        "bon de reception",
        "bon de livraison",
        "proces verbal de reception",
        "reception de marchandises",
        "goods received note",
        "goods receipt note",
        "goods receipt",
        "delivery note",
        "receiving report",
        "receiving slip",
    ),
    "contract": (
        "contrat",
        "convention",
        "accord cadre",
        "contract",
        "agreement",
    ),
}
"""Phrases that name the document type when they appear in its title."""

TITLE_WORDS: dict[DocumentType, tuple[str, ...]] = {
    "invoice": ("facture", "facturation", "invoice", "bill", "billing"),
    "purchase_order": (
        "commande",
        "achat",
        "approvisionnement",
        "order",
        "purchase",
        "procurement",
    ),
    "goods_received_note": (
        "reception",
        "arrivage",
        "livraison",
        "receipt",
        "receiving",
        "received",
    ),
}
"""Words that name a type inside a title worded otherwise (``PV DE RÉCEPTION``, ``Supply
Order``). Used only when no phrase of ``TITLES`` names a type, and only on a prominent line
(``TITLE_WORD_PROMINENCE``): a label such as ``Commande client N°`` in the header never counts.
Every word comes from the titles of the development samples and sets 1 to 5 (a test checks
it): none was taken from a frozen set."""

TITLE_WORD_PROMINENCE = 1.3
"""A title found by its words is at least 1.3 times as tall as the median line of the page
(titles are printed larger than the text)."""

LABEL_STARTS = (
    "ref",
    "reference",
    "votre",
    "vos",
    "notre",
    "nos",
    "n",
    "no",
    "numero",
    "date",
    "monnaie",
    "devise",
    "your",
    "our",
    "number",
    "currency",
)
"""First words of a header label that cites a document (``Réf. bon de commande``, ``Monnaie de
la facture``): a line of text size that starts so, or that reads ``label : value``, is a label,
not a title."""

EXCLUDED_TITLES: dict[str, tuple[str, ...]] = {
    "credit note": ("avoir", "facture d avoir", "note de credit", "credit note"),
    "quotation": ("devis", "quotation", "quote"),
    "pro forma invoice": ("pro forma", "proforma"),
}
"""Titles of documents outside the three-way matching: classified ``unknown``."""

LABELS: dict[DocumentType, tuple[str, ...]] = {
    "invoice": (
        "total ttc",
        "net a payer",
        "montant ttc",
        "echeance",
        "facture n",
        "invoice number",
        "invoice date",
        "amount due",
        "total due",
    ),
    "purchase_order": (
        "commande n",
        "livraison prevue",
        "date de livraison souhaitee",
        "order number",
        "po number",
        "requested delivery date",
        "expected delivery",
    ),
    "goods_received_note": (
        "date de reception",
        "quantite recue",
        "qte recue",
        "receptionne par",
        "recu par",
        "date received",
        "quantity received",
        "received by",
    ),
    "contract": (
        "article 1",
        "article 2",
        "le present contrat",
        "les parties",
        "entre les soussignes",
        "resiliation",
        "this agreement",
        "the parties",
        "termination",
        "hereinafter",
    ),
}
"""Labels typical of each type, anywhere in the document; each counts once.

No phrase contains another one of the same list, so that one printed label counts once.
"""

TITLE_MAX_WORDS = 8
"""A title is a short line; longer lines are sentences or running headers."""

TITLE_ZONE = 0.40
"""Titles are looked for in the top 40 % of the first page."""


def normalise(text: str) -> str:
    """Lower case, accents removed, anything but letters and digits replaced by one space."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^\w]+|_", " ", letters).split())


def rejoin(normalised_text: str) -> str:
    """Large letters set wide apart are read as two words (``FA CTURE``): one-word titles cut in
    two are put back together."""
    words, out = normalised_text.split(), []
    for word in words:
        if out and any(out[-1] + word in phrases for phrases in TITLES.values()):
            out[-1] += word
        else:
            out.append(word)
    return " ".join(out)


def contains(normalised_text: str, phrase: str) -> bool:
    """Whole-word match of a normalised phrase."""
    return f" {phrase} " in f" {normalised_text} "
