"""Ce que l'assistant peut voir pour une question : ni plus, ni moins que la personne qui la pose.

La plateforme remplit ce périmètre avec les dossiers et les contrats ouverts à cette personne. Le
service qui héberge l'assistant ne lit pas la base : ce qui n'est pas ici n'existe pas pour lui.
Ce module ne dépend que de Pydantic, il sert des deux côtés.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field

PIECES = {"invoice": "facture", "purchase_order": "commande", "goods_received_note": "reception"}
CHAMPS = {
    "invoice_number": "Facture n°",
    "invoice_date": "Date de facture",
    "due_date": "Échéance de paiement",
    "po_number": "Commande n°",
    "po_date": "Date de commande",
    "expected_delivery_date": "Livraison prévue le",
    "grn_number": "Bon de réception n°",
    "receipt_date": "Marchandise reçue le",
    "po_reference": "Commande citée",
    "currency": "Devise",
    "supplier.name": "Fournisseur",
    "buyer.name": "Acheteur",
    "totals.discount": "Remise",
    "totals.total_excl_tax": "Total HT",
    "totals.total_tax": "TVA",
    "totals.total_incl_tax": "Total TTC",
}
COLONNES = {
    "reference": "référence",
    "description": "désignation",
    "quantity": "quantité",
    "quantity_received": "quantité reçue",
    "unit": "unité",
    "unit_price": "prix unitaire HT",
    "discount": "remise",
    "tax_rate_percent": "TVA %",
    "line_total_excl_tax": "total HT",
}


class Piece(BaseModel):
    type: str
    piece_id: str  # identifiant du PDF dans la plateforme
    document_id: str  # identifiant du texte dans le service documents
    champs: dict[str, str] = Field(default_factory=dict)
    lignes: list[dict[str, str]] = Field(default_factory=list)
    a_verifier: list[str] = Field(default_factory=list)


class Preuve(BaseModel):
    article: str
    page: int
    extrait: str


class Ecart(BaseModel):
    type: str
    reference: str | None = None
    regle: str = ""
    chiffres: dict[str, str] = Field(default_factory=dict)
    verdict: str | None = None
    raison: str = ""
    preuves: list[Preuve] = Field(default_factory=list)
    penalite: dict[str, str] = Field(default_factory=dict)


class Decision(BaseModel):
    decision: str
    motif: str
    date: str


class DossierVu(BaseModel):
    id: str
    fournisseur: str
    contrat: str | None = None
    contrat_id: str | None = None  # identifiant du PDF du contrat dans la plateforme
    statut: str
    risque: str | None = None
    date: str
    audite: bool = False
    perime: bool = False
    pieces: list[Piece] = Field(default_factory=list)
    ecarts: list[Ecart] = Field(default_factory=list)
    decisions: list[Decision] = Field(default_factory=list)

    def piece(self, kind: str) -> Piece | None:
        return next((p for p in self.pieces if p.type == kind), None)

    def valeur(self, kind: str, champ: str) -> str | None:
        found = self.piece(kind)
        return found.champs.get(champ) if found else None

    def total(self, kind: str) -> str | None:
        """Le total HT imprimé, sinon la somme des lignes : une commande n'imprime pas toujours son total."""
        if printed := self.valeur(kind, "totals.total_excl_tax"):
            return printed
        rows = found.lignes if (found := self.piece(kind)) else []
        try:
            return f"{sum(Decimal(r['quantity']) * Decimal(r['unit_price']) for r in rows):.2f}" if rows else None
        except (KeyError, InvalidOperation):
            return None

    @property
    def nom(self) -> str:
        """Le nom qu'une personne emploie : le numéro de facture, sinon le début de l'identifiant."""
        return self.valeur("facture", "invoice_number") or self.id[:8]


class ContratVu(BaseModel):
    id: str
    fournisseur: str
    piece_id: str


class Perimetre(BaseModel):
    dossiers: list[DossierVu] = Field(default_factory=list)
    contrats: list[ContratVu] = Field(default_factory=list)
    dossier: str | None = None  # celui que la personne a ouvert
    contrat: str | None = None
    tolerances: dict[str, str] = Field(default_factory=dict)


def _fields(node: dict, prefix: str = ""):
    for key, value in node.items():
        if not isinstance(value, dict):
            continue
        if "value" in value and "status" in value:
            yield prefix + key, value
        else:
            yield from _fields(value, f"{prefix}{key}.")


def voir_piece(kind: str, piece_id: str, extraction: dict | None) -> Piece:
    """Les valeurs lues d'une pièce, sans les coordonnées ni les scores de confiance."""
    extraction = extraction or {}
    document = extraction.get("document") or {}
    found = Piece(type=PIECES.get(kind, kind), piece_id=piece_id, document_id=extraction.get("document_id") or piece_id)
    for name, field in _fields(document):
        if name not in CHAMPS:
            continue
        if field["value"]:
            found.champs[name] = str(field["value"])
        if field["status"] in ("uncertain", "invalid"):
            found.a_verifier.append(CHAMPS[name])
    for line in document.get("lines") or []:
        found.lignes.append({n: str(f["value"]) for n, f in _fields(line) if n in COLONNES and f["value"]})
    return found


def voir_ecarts(rapport: dict | None) -> list[Ecart]:
    """Les écarts d'un rapport d'audit, avec la lecture du contrat."""
    found, penalties = [], (rapport or {}).get("contract_penalties") or {}
    for f in (rapport or {}).get("findings") or []:
        analysis = f.get("contract_analysis") or {}
        found.append(
            Ecart(
                type=f.get("type") or "",
                reference=f.get("line_reference"),
                regle=f.get("rule_applied") or "",
                chiffres={k: str(v) for k, v in (f.get("deltas") or {}).items() if v not in (None, "")},
                verdict=analysis.get("status"),
                raison=analysis.get("reasoning_summary") or "",
                preuves=[
                    Preuve(article=c["clause_number"], page=c["page"], extrait=c["quote"])
                    for c in analysis.get("citations") or []
                ],
                penalite={k: str(v) for k, v in (penalties.get(f.get("discrepancy_id")) or {}).items()},
            )
        )
    return found


def decimal(value: str | None) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return Decimal(0)


def contestables(ecarts: list[Ecart]) -> list[Ecart]:
    return [e for e in ecarts if e.verdict != "supported_by_clause"]


def trop_facture(ecarts: list[Ecart]) -> Decimal:
    """Montant HT facturé en trop sur les écarts que le contrat n'admet pas.

    Prix et quantité trop élevés sur la même ligne : la part commune ne compte qu'une fois.
    """
    found = contestables(ecarts)
    total = sum((decimal(e.chiffres.get("line_amount_impact", "0")) for e in found), Decimal(0))
    for price in (e for e in found if e.type == "price_variance" and e.reference):
        for quantity in (e for e in found if e.type == "quantity_over_po" and e.reference == price.reference):
            total -= decimal(price.chiffres.get("delta_unit_price")) * decimal(quantity.chiffres.get("delta_quantity"))
    return total
