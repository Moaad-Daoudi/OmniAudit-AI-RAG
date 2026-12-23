"""Champs lus par le modèle et étiquettes qu'il donne aux mots (début, suite, ou rien)."""

FIELD_PATHS = {
    "invoice_number": "document.invoice_number",
    "invoice_date": "document.invoice_date",
    "due_date": "document.due_date",
    "po_reference": "document.po_reference",
    "supplier_name": "document.supplier.name",
    "buyer_name": "document.buyer.name",
    "total_excl_tax": "document.totals.total_excl_tax",
    "total_tax": "document.totals.total_tax",
    "total_incl_tax": "document.totals.total_incl_tax",
}
FIELDS = tuple(FIELD_PATHS)
LABELS = ("O", *(f"{prefix}-{field}" for field in FIELDS for prefix in ("B", "I")))
LABEL_IDS = {label: index for index, label in enumerate(LABELS)}
