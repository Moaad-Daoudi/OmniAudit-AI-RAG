"""Label dictionaries of the field extractor (French and English), per document type.

Phrases are in the normalised form of ``classification.rules.normalise``: lower case, no
accents, punctuation replaced by spaces (``N°`` is ``n``, ``Réf.`` is ``ref``). They come from
usual business vocabulary; docs/fields.md lists what they cover and what they do not.
"""

from typing import Literal

ValueKind = Literal["id", "date", "currency", "text"]
"""What a value next to a label must look like (checked before accepting it):

- ``id`` and ``date``: contains a digit;
- ``currency``: a short code or symbol (``MAD``, ``EUR``, ``DH``, ``€``);
- ``text``: anything, but only after an explicit ``:`` or on its own segment.
"""

HeaderField = tuple[str, ValueKind, tuple[str, ...]]
"""(field path under ``document.``, value kind, label phrases)."""

_CURRENCY = (
    "devise",
    "devise de facturation",
    "monnaie",
    "montants exprimes en",
    "currency",
    "currency code",
    "amounts in",
)

HEADER_FIELDS: dict[str, tuple[HeaderField, ...]] = {
    "invoice": (
        (
            "invoice_number",
            "id",
            (
                "facture n",
                "n facture",
                "n de facture",
                "numero de facture",
                "facture numero",
                "ref facture",
                "reference facture",
                "facture no",
                "piece n",
                "invoice no",
                "invoice number",
                "invoice n",
                "invoice id",
                "invoice ref",
                "bill no",
            ),
        ),
        (
            "invoice_date",
            "date",
            (
                "date",
                "date de facture",
                "date facture",
                "date d emission",
                "date de la facture",
                "emise le",
                "invoice date",
                "date of issue",
                "issue date",
                "issued",
                "billing date",
            ),
        ),
        (
            "due_date",
            "date",
            (
                "echeance",
                "date d echeance",
                "date limite de paiement",
                "a payer avant le",
                "date d echeance de paiement",
                "payable le",
                "paiement avant le",
                "due date",
                "payment due",
                "payment due date",
                "pay by",
                "due",
            ),
        ),
        (
            "po_reference",
            "id",
            (
                "ref commande",
                "reference commande",
                "votre commande",
                "votre ref",
                "votre reference",
                "bon de commande n",
                "commande n",
                "n de commande",
                "n commande",
                "ref bc",
                "n bc",
                "commande client",
                "po number",
                "po no",
                "po n",
                "po ref",
                "customer po",
                "your po",
                "purchase order",
                "your order",
                "order ref",
                "order reference",
            ),
        ),
        ("currency", "currency", _CURRENCY),
    ),
    "purchase_order": (
        (
            "po_number",
            "id",
            (
                "commande n",
                "bon de commande n",
                "n commande",
                "n de commande",
                "numero de commande",
                "ref commande",
                "reference commande",
                "n bc",
                "numero bc",
                "ordre d achat n",
                "po number",
                "po no",
                "po n",
                "order number",
                "order no",
                "purchase order no",
                "purchase order n",
            ),
        ),
        (
            "po_date",
            "date",
            (
                "date",
                "date de commande",
                "date commande",
                "date bc",
                "date d emission",
                "emis le",
                "order date",
                "po date",
                "issue date",
                "dated",
            ),
        ),
        (
            "expected_delivery_date",
            "date",
            (
                "livraison prevue",
                "date de livraison",
                "date de livraison prevue",
                "date de livraison souhaitee",
                "livraison souhaitee le",
                "delai de livraison",
                "a livrer le",
                "delivery date",
                "expected delivery",
                "requested delivery date",
                "required by",
                "deliver by",
                "delivery due",
            ),
        ),
        ("currency", "currency", _CURRENCY),
    ),
    "goods_received_note": (
        (
            "grn_number",
            "id",
            (
                "bon n",
                "bon de reception n",
                "br n",
                "n bon",
                "numero de reception",
                "n de reception",
                "reception n",
                "n br",
                "n bon de reception",
                "grn no",
                "grn number",
                "grn n",
                "receipt no",
                "receipt number",
                "receipt n",
                "receiving no",
            ),
        ),
        (
            "receipt_date",
            "date",
            (
                "date de reception",
                "recu le",
                "receptionne le",
                "date d entree",
                "date",
                "received on",
                "receipt date",
                "date received",
                "receiving date",
            ),
        ),
        (
            "po_reference",
            "id",
            (
                "ref commande",
                "reference commande",
                "votre commande",
                "votre ref",
                "votre reference",
                "commande n",
                "bon de commande n",
                "n de commande",
                "n commande",
                "ref bc",
                "n bc",
                "commande client",
                "po number",
                "po no",
                "po n",
                "po ref",
                "customer po",
                "your po",
                "purchase order",
                "your order",
                "order ref",
                "order reference",
            ),
        ),
    ),
}

SUPPLIER_HEADINGS = (
    "fournisseur",
    "vendeur",
    "emetteur",
    "prestataire",
    "expediteur",
    "supplier",
    "vendor",
    "seller",
    "from",
)
BUYER_HEADINGS = (
    "client",
    "client facture",
    "acheteur",
    "facture a",
    "facturer a",
    "adresse a",
    "commande par",
    "adresse de facturation",
    "destinataire",
    "donneur d ordre",
    "societe acheteuse",
    "buyer",
    "customer",
    "bill to",
    "billed to",
    "sold to",
    "invoice to",
    "purchaser",
    "issued by",
)
TAX_ID_LABELS = (
    "ice",
    "ice n",
    "n ice",
    "identifiant ice",
    "identifiant commun de l entreprise",
    "identifiant fiscal",
    "tax id",
    "tax no",
    "vat number",
    "vat no",
    "tva intracommunautaire",
    "siret",
)
CONTACT_LABELS = (
    "tel", "telephone", "phone", "fax", "gsm", "mobile",
    "email", "e mail", "web", "site", "website",
)
"""Contact lines of a party block: skipped, they neither end the block nor join the address."""

GuessedField = tuple[str, ValueKind, frozenset[str], bool]
"""(field path under ``document.``, value kind, topics its label may show, taken when the label
shows no topic)."""

GUESS_TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("receipt", ("reception", "receptionne", "receipt", "receiving", "received", "recu", "entree",
                 "arrivage", "arrival", "intake")),
    ("delivery", ("livraison", "livrer", "livre", "livrable", "disposition", "delivery",
                  "delivered", "expected", "required")),
    ("due", ("echeance", "exigible", "butoir", "limite", "paiement", "payer", "payable",
             "reglement", "solder", "due", "pay", "payment", "settle", "settlement")),
    ("order", ("commande", "bc", "ordre", "achat", "passation", "order", "po", "purchase")),
    ("theirs", ("votre", "vos", "your")),
)  # fmt: skip
"""Words of an unknown header label that say what its value is about, by topic. When a label
shows several topics, the first one in this order decides (``Date de livraison de la commande``
is a delivery date). Every word comes from the labels of the development sets or from the
dictionaries above (checked by a test)."""

GUESSED_FIELDS: dict[str, tuple[GuessedField, ...]] = {
    "invoice": (
        ("invoice_number", "id", frozenset(), True),
        ("invoice_date", "date", frozenset(), True),
        ("due_date", "date", frozenset({"due"}), False),
        ("po_reference", "id", frozenset({"order", "theirs"}), False),
        ("currency", "currency", frozenset(), False),
    ),
    "purchase_order": (
        ("po_number", "id", frozenset({"order"}), True),
        ("po_date", "date", frozenset({"order"}), True),
        ("expected_delivery_date", "date", frozenset({"delivery"}), False),
        ("currency", "currency", frozenset(), False),
    ),
    "goods_received_note": (
        ("grn_number", "id", frozenset({"receipt"}), True),
        ("receipt_date", "date", frozenset({"receipt", "delivery"}), True),
        ("po_reference", "id", frozenset({"order", "theirs"}), False),
    ),
}
"""Header fields that may be named from an unknown label (``extract.py``, method
``label_guessed``). A label without any topic word names the field marked True for the kind of
its value; a label whose first topic no field of the type takes (a delivery date on an invoice)
names nothing."""
GUESS_CURRENCY_WORDS = ("devise", "monnaie", "currency")
"""A currency code is taken under an unknown label only if the label has one of these words."""
GUESS_IGNORED_WORDS = (
    "ice", "siret", "tax", "tva", "vat", "rc", "reg", "tel", "telephone", "phone", "fax", "gsm",
    "mobile", "email", "mail", "web", "page", "total", "ht", "ttc",
)  # fmt: skip
"""A label with one of these words is about something else (tax id, registry, contact, page,
totals): its value is never taken as a header field."""
MAX_GUESS_LABEL_WORDS = 7

OWN_NUMBER_LABELS = ("n", "numero", "ref", "reference")
"""Bare labels: on an invoice they announce its own number only near its title (``FACTURE`` above
``Réf. FAC002558``), so they are read apart from ``HEADER_FIELDS``."""

PARTIES: dict[str, tuple[str, ...]] = {
    "invoice": ("supplier", "buyer"),
    "purchase_order": ("supplier", "buyer"),
    "goods_received_note": ("supplier",),
}

_REFERENCE = (
    "ref",
    "reference",
    "code",
    "code article",
    "ref article",
    "n article",
    "sku",
    "item code",
    "part no",
)
_DESCRIPTION = (
    "designation",
    "designation des articles",
    "description",
    "libelle",
    "libelle article",
    "produit",
    "article",
    "item",
    "item description",
    "product",
)
_QUANTITY = (
    "qte",
    "quantite",
    "qte fact",
    "qte facturee",
    "nombre",
    "qty",
    "quantity",
    "no of units",
    "qte commandee",
)
_ORDERED = (
    "qte commandee",
    "quantite commandee",
    "qte cdee",
    "qte bc",
    "commande",
    "qty ordered",
    "ordered",
    "ordered qty",
    "po qty",
)
"""On a goods received note: the quantity on the order, never the quantity received."""
_RECEIVED = (
    "recu",
    "qte recue",
    "quantite recue",
    "qte livree",
    "quantite livree",
    "livre",
    "qte receptionnee",
    "qty received",
    "qty rec d",
    "delivered",
    "received",
    "received qty",
    "quantity received",
)
_UNIT = ("unite", "unit", "u", "um", "uv", "uom", "pack")
_LINE_NUMBER = ("n", "no", "ligne", "line")
"""A first column numbering the lines (``N°``, ``#``, ``Ligne``): recognised, not extracted."""

COLUMNS: dict[str, dict[str, tuple[str, ...]]] = {
    "invoice": {
        "line_number": _LINE_NUMBER,
        "reference": _REFERENCE,
        "description": _DESCRIPTION,
        "quantity": _QUANTITY,
        "unit": _UNIT,
        "unit_price": (
            "p u ht",
            "pu ht",
            "p u",
            "pu",
            "prix unit",
            "prix u",
            "prix unitaire",
            "prix unitaire ht",
            "prix unit ht",
            "unit price",
            "unit cost",
            "rate",
        ),
        "tax_rate_percent": (
            "tva",
            "taux tva",
            "tva %",
            "taux",
            "vat",
            "vat rate",
            "tax",
            "tax rate",
        ),
        "line_total_excl_tax": (
            "total ht",
            "montant ht",
            "montant",
            "montant total ht",
            "total",
            "total ligne",
            "amount",
            "line total",
            "net",
            "net amount",
        ),
    },
    "goods_received_note": {
        "line_number": _LINE_NUMBER,
        "reference": _REFERENCE,
        "description": _DESCRIPTION,
        "quantity_ordered": _ORDERED,
        "quantity_received": _RECEIVED + tuple(q for q in _QUANTITY if q not in _ORDERED),
        "unit": _UNIT,
    },
}
IGNORED_COLUMNS = frozenset({"quantity_ordered", "line_number"})
"""Columns recognised so that their cells are not read as another field, but not extracted."""
COLUMNS["purchase_order"] = COLUMNS["invoice"]

MIN_HEADER_COLUMNS = 3
"""A table header row names at least this many columns."""
QUANTITY_COLUMNS = frozenset({"quantity", "quantity_received"})
PRICE_COLUMNS = frozenset({"unit_price", "tax_rate_percent", "line_total_excl_tax"})

TOTALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "total_excl_tax",
        (
            "total ht",
            "montant ht",
            "total hors taxes",
            "sous total",
            "sous total ht",
            "net ht",
            "base ht",
            "subtotal",
            "total excl tax",
            "total excl vat",
            "total excluding tax",
            "total before tax",
            "net total",
            "net amount",
        ),
    ),
    (
        "total_tax",
        (
            "tva",
            "total tva",
            "montant tva",
            "montant de la tva",
            "vat",
            "total vat",
            "vat amount",
            "tax",
            "total tax",
        ),
    ),
    (
        "total_incl_tax",
        (
            "total ttc",
            "montant ttc",
            "net a payer",
            "total a payer",
            "montant a payer",
            "total incl tax",
            "total including tax",
            "amount due",
            "total due",
            "grand total",
            "total amount",
            "balance due",
            "total",
        ),
    ),
)
TOTALS_TYPES = ("invoice", "purchase_order")
TABLE_END_WORDS = ("total", "sous total", "montant total", "net a payer", "subtotal")
"""A row starting with one of these (without digits in that cell) ends the line table."""
