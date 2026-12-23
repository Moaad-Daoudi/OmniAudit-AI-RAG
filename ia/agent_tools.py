"""Les quatre outils de l'agent d'audit : chercher une clause, relire une pièce, recalculer un
écart, comparer aux anciennes factures.

Le modèle choisit l'outil et lit les textes. Il ne calcule rien : il recopie les valeurs lues dans
une clause, le code vérifie qu'elles y figurent, puis fait le calcul en décimal exact.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from typing import Protocol

from reconciliation_service.app.agents.state import AuditState
from reconciliation_service.app.schemas.contract import ContractCitation
from reconciliation_service.app.schemas.inputs import ExtractionResult
from reconciliation_service.app.schemas.report import Finding

MAX_CLAUSES, MAX_CLAUSE, MAX_PAGE = 4, 900, 1800


class ToolError(Exception):
    """Appel refusé. Le message est renvoyé au modèle pour qu'il se corrige."""


@dataclass(frozen=True)
class Clause:
    number: str
    page: int
    text: str
    chunk_id: str
    score: float


class ContractSearch(Protocol):
    def search(self, contract_id: str, question: str) -> list[Clause]: ...


class PageReader(Protocol):
    def text(self, document_id: str) -> str | None: ...


def call_json(url: str, body: dict | None = None, headers: dict | None = None, timeout: float = 60) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="GET" if body is None else "POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class HttpContractSearch:
    """Recherche du service contrats : par le sens et par les mots."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def search(self, contract_id: str, question: str) -> list[Clause]:
        body = {"query": question, "top_k": MAX_CLAUSES, "mode": "hybrid"}
        found = call_json(f"{self.base_url}/contracts/{contract_id}/search", body)
        return [
            Clause(r["clause_number"], r["page"], r["text"], r["chunk_id"], min(1.0, max(0.0, r["final_score"])))
            for r in found["results"]
        ]


class HttpPageReader:
    """Texte des pièces gardé par le service documents, données personnelles masquées."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def text(self, document_id: str) -> str | None:
        key = os.getenv("DOC_SERVICE_API_KEY")
        try:
            found = call_json(
                f"{self.base_url}/documents/{document_id}/pages", headers={"X-API-Key": key} if key else {}
            )
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None
        return "\n".join(page["text"] for page in found["pages"])


def french(value: Decimal | str) -> str:
    text = f"{value:f}" if isinstance(value, Decimal) else value
    return (text.rstrip("0").rstrip(".") if "." in text else text).replace(".", ",")


def _decimal(args: dict, key: str) -> Decimal | None:
    raw = args.get(key)
    if raw in (None, "", "null"):
        return None
    try:
        value = Decimal(str(raw).replace("%", "").replace(",", ".").strip())
    except InvalidOperation:
        raise ToolError(f"« {key} » doit être un nombre.") from None
    if not value.is_finite() or value < 0:
        raise ToolError(f"« {key} » doit être un nombre positif.")
    return value


_NUMBER = r"\d+(?:[.,]\d+)?"


def written(value: Decimal, text: str, percent: bool) -> bool:
    """La valeur figure-t-elle telle quelle dans le texte (suivie de % s'il s'agit d'un taux) ?"""
    pattern = rf"(?<![\d.,])({_NUMBER})\s*%" if percent else rf"(?<![\d.,])({_NUMBER})(?![\d.,]*\s*%)"
    return any(Decimal(n.replace(",", ".")) == value for n in re.findall(pattern, text))


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    parameters = {"type": "object", "properties": properties, "required": required}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


def _number(description: str) -> dict:
    return {"type": "number", "description": description}


PIECES = {"facture": "Facture", "commande": "Bon de commande", "reception": "Bon de réception"}
# Textes imprimés sur toutes les pièces, sans rapport avec un écart.
LABELS = re.compile(
    r"document interne|(conditions|délai|mode) de (paiement|règlement)|commande passée selon|page \d+ ?/ ?\d+"
    r"|(réceptionné|reçu|contrôlé|établi|validé) par|(received|checked|issued) by|payment terms",
    re.IGNORECASE,
)
# Un de ces mots suffit pour qu'une ligne reste une remarque : dans le doute, une personne la lit.
REMARK = re.compile(
    r"accord|accept|report|retard|refus|réserv|manqu|endommag|excéd|hausse|augment|urgen|dérog|avenant"
    r"|agree|delay|postpon|reject|damag|missing|increase|waive",
    re.IGNORECASE,
)


def printed(text: str) -> bool:
    """Vrai pour un pied de page ou un champ de formulaire, qui n'est pas une remarque sur l'écart."""
    return bool(LABELS.search(text)) and not REMARK.search(text)


# La pièce qui peut porter une mention sur cet écart : elle doit être relue avant de conclure.
SUBJECTS = {
    "price_variance": ("prix", re.compile(r"prix|tarif|révis|hausse|index|price|increase", re.IGNORECASE)),
    "quantity_over_po": (
        "quantité",
        re.compile(r"quantit|tolér|excéd|surplus|unité|en plus|toleran|excess|over-?deliver", re.IGNORECASE),
    ),
}
KEY_PIECE = {"late_delivery": "reception", "price_variance": "facture", "quantity_over_po": "facture"}
VERDICTS = {
    "justifie": "supported_by_clause",
    "sans_penalite": "supported_by_clause",
    "non_justifie": "contradicted_by_clause",
    "penalite_due": "contradicted_by_clause",
    "a_verifier": "ambiguous",
    "aucune_clause": "no_relevant_clause",
}


def verdicts(kind: str) -> list[str]:
    """Les mots proposés au modèle. Pour un retard, « justifié » prêtait à confusion."""
    first = ["sans_penalite", "penalite_due"] if kind == "late_delivery" else ["justifie", "non_justifie"]
    return [*first, "a_verifier", "aucune_clause"]


CALCULATIONS = {
    "late_delivery": (
        "Calcule la pénalité de retard de livraison à partir des valeurs écrites dans la clause.",
        {
            "taux_pourcent": _number("Taux de la pénalité, en %"),
            "periode": {
                "type": "string",
                "enum": ["jour", "semaine"],
                "description": "Le taux est dû par jour ou par semaine",
            },
            "plafond_pourcent": _number("Plafond des pénalités en %, si le contrat en fixe un"),
            "jours_de_franchise": _number("Jours de retard sans pénalité, si le contrat en accorde"),
        },
        ["taux_pourcent", "periode"],
    ),
    "price_variance": (
        "Compare la hausse de prix constatée à la hausse maximale écrite dans la clause.",
        {"hausse_maximale_pourcent": _number("Hausse maximale autorisée, en %")},
        ["hausse_maximale_pourcent"],
    ),
    "quantity_over_po": (
        "Compare la quantité en trop à la tolérance écrite dans la clause.",
        {
            "tolerance": _number("Tolérance écrite dans la clause"),
            "unite": {
                "type": "string",
                "enum": ["pourcent", "unites"],
                "description": "Tolérance en % ou en nombre d'unités",
            },
        },
        ["tolerance", "unite"],
    ),
}


@dataclass
class Toolbox:
    """Outils d'un écart, avec tout ce qu'ils ont trouvé : l'agent ne peut conclure que là-dessus."""

    finding: Finding
    state: AuditState
    search: ContractSearch
    pages: PageReader
    clauses: dict[str, Clause] = field(default_factory=dict)
    texts: list[str] = field(default_factory=list)
    searches: set[str] = field(default_factory=set)
    read: set[str] = field(default_factory=set)
    unread: list[str] = field(default_factory=list)
    pieces_text: str = ""
    parameters: dict[str, str] = field(default_factory=dict)
    calculation: dict[str, str] | None = None
    due: bool | None = None  # le calcul donne-t-il un écart que le contrat n'admet pas ?
    used: list[tuple[Decimal, bool]] = field(default_factory=list)
    control: bool = True  # False : l'étude de l'agent mesure ce que valent les contrôles

    # ---------------------------------------------------------------- description pour le modèle
    def documents(self) -> dict[str, ExtractionResult]:
        found = {
            "facture": self.state.invoices[:1],
            "commande": [self.state.purchase_order] if self.state.purchase_order else [],
            "reception": self.state.goods_received_notes[:1],
        }
        return {name: docs[0] for name, docs in found.items() if docs}

    def schemas(self) -> list[dict]:
        description, properties, required = CALCULATIONS[self.finding.type]
        tools = [
            _tool(
                "chercher_clause",
                "Cherche dans le contrat les articles qui répondent à une question.",
                {"question": {"type": "string", "description": "Ce que tu cherches, en quelques mots"}},
                ["question"],
            ),
            _tool(
                "relire_piece",
                "Relit le texte complet d'une pièce, pour y trouver une mention que les champs ne montrent pas.",
                {"piece": {"type": "string", "enum": list(self.documents())}},
                ["piece"],
            ),
            _tool("recalculer_ecart", description, properties, required),
            _tool(
                "conclure",
                "Donne la conclusion, une fois les preuves réunies.",
                {
                    "verdict": {"type": "string", "enum": verdicts(self.finding.type)},
                    "article": {
                        "type": "string",
                        "description": "Numéro de l'article qui fonde la conclusion, vide s'il n'y en a pas",
                    },
                    "mention": {
                        "type": "string",
                        "description": "Remarque, note ou accord écrit sur la pièce relue et qui porte sur cet écart, recopié mot pour mot. Vide s'il n'y en a pas.",
                    },
                    "explication": {"type": "string", "description": "Une ou deux phrases simples, en français"},
                },
                ["mention", "verdict", "article", "explication"],
            ),
        ]
        if self.state.historical_invoices and self.finding.type == "price_variance":
            tools.insert(
                3,
                _tool(
                    "comparer_anciennes_factures",
                    "Donne les prix déjà facturés par ce fournisseur pour cette référence.",
                    {},
                    [],
                ),
            )
        return tools

    # ---------------------------------------------------------------- outils
    def run(self, name: str, args: dict) -> tuple[str, str]:
        """(texte pour le modèle, résultat court pour la personne qui relit)."""
        tools = {
            "chercher_clause": self._search,
            "relire_piece": self._read,
            "recalculer_ecart": self._calculate,
            "comparer_anciennes_factures": self._history,
        }
        if name not in tools:
            raise ToolError(f"Outil inconnu : {name}.")
        text, short = tools[name](args)
        self.texts.append(text)
        return text, short

    def _search(self, args: dict) -> tuple[str, str]:
        question = str(args.get("question") or "").strip()[:300]
        if not question:
            raise ToolError("Il faut une question.")
        if question.casefold() in self.searches:
            raise ToolError(
                "Cette recherche est déjà faite. Si aucun article trouvé ne traite ce sujet, relis la pièce puis conclus « aucune_clause »."
            )
        self.searches.add(question.casefold())
        found = self.search.search(self.state.contract_id or "", question)[:MAX_CLAUSES]
        if not found:
            return "Aucun article trouvé.", "Aucun article trouvé"
        self.clauses.update({c.chunk_id: c for c in found})
        text = "\n\n".join(f"[Article {c.number}, page {c.page}]\n{c.text[:MAX_CLAUSE]}" for c in found)
        numbers = list(dict.fromkeys(c.number for c in found))
        return f"<contrat>\n{text}\n</contrat>", f"Articles {', '.join(numbers)}" if len(
            numbers
        ) > 1 else f"Article {numbers[0]}"

    def _read(self, args: dict) -> tuple[str, str]:
        name = str(args.get("piece"))
        document = self.documents().get(name)
        if document is None:
            raise ToolError(f"Pièce absente. Pièces disponibles : {', '.join(self.documents())}.")
        if name in self.read:
            raise ToolError("Cette pièce est déjà relue. Utilise ce que tu as lu, puis conclus.")
        self.read.add(name)
        text = self.pages.text(document.document_id)
        if not text:
            self.unread.append(PIECES[name])
            return "Le texte de cette pièce n'est pas disponible.", f"{PIECES[name]} : texte indisponible"
        self.pieces_text += "\n" + text
        question = "Si une remarque, une note ou un accord sur cette pièce porte sur l'écart, recopie-le dans « mention » au moment de conclure."
        return (
            f"<piece>\n{text[:MAX_PAGE]}\n</piece>\n{question}",
            f"{PIECES[name]} relu{'e' if name == 'facture' else ''}",
        )

    def _history(self, _args: dict) -> tuple[str, str]:
        rows = []
        for invoice in self.state.historical_invoices:
            doc = invoice.document
            for line in doc.lines if doc else []:
                if line.reference.value == self.finding.line_reference and line.unit_price.value:
                    rows.append(f"{doc.invoice_date.value or 'date inconnue'} : prix unitaire {line.unit_price.value}")
        if not rows:
            return "Aucune ancienne facture pour cette référence.", "Aucune ancienne facture pour cette référence"
        rows = sorted(rows)[-8:]
        return "Anciennes factures de ce fournisseur :\n" + "\n".join(rows), f"{len(rows)} ancien(s) prix trouvé(s)"

    # ---------------------------------------------------------------- calculs
    def _from_clause(self, label: str, value: Decimal, percent: bool) -> Decimal:
        if self.control and not any(written(value, c.text, percent) for c in self.clauses.values()):
            unit = " %" if percent else ""
            raise ToolError(
                f"{label} : {french(value)}{unit} n'est écrit dans aucun article trouvé. Cherche la bonne clause."
            )
        if self.control and (subject := SUBJECTS.get(self.finding.type)):
            # La valeur existe, mais parle-t-elle de cet écart ? Un plafond d'intérêts n'est pas une hausse de prix.
            places = [
                f"{c.text.splitlines()[0]} {s}"
                for c in self.clauses.values()
                for s in _sentences(c.text)
                if written(value, s, percent)
            ]
            if places and not any(subject[1].search(place) for place in places):
                raise ToolError(
                    f"{label} : la phrase qui contient {french(value)} ne parle pas de {subject[0]}. "
                    "Cherche un autre article, ou conclus « aucune_clause »."
                )
        self.used.append((value, percent))
        return value

    def _calculate(self, args: dict) -> tuple[str, str]:
        if not self.clauses:
            raise ToolError("Cherche d'abord la clause : les valeurs doivent venir du contrat.")
        self.used = []
        calculate = {
            "late_delivery": self._penalty,
            "price_variance": self._price,
            "quantity_over_po": self._quantity,
        }[self.finding.type]
        formula, self.calculation, self.due = calculate(args)
        self.calculation["formule"] = formula
        advice = verdicts(self.finding.type)[1 if self.due else 0]
        piece = KEY_PIECE[self.finding.type]
        after = f"\nRelis maintenant la pièce « {piece} », puis conclus." if piece not in self.read else ""
        return f"{formula}\nSi cette clause s'applique bien à ce cas, le verdict est « {advice} ».{after}", formula

    def _penalty(self, args: dict) -> tuple[str, dict[str, str], bool]:
        rate = _decimal(args, "taux_pourcent")
        if not rate:
            raise ToolError("Il faut le taux de la pénalité.")
        period = args.get("periode")
        if period not in ("jour", "semaine"):
            raise ToolError("« periode » vaut « jour » ou « semaine ».")
        self._from_clause("Taux", rate, True)
        cap, grace = _decimal(args, "plafond_pourcent"), _decimal(args, "jours_de_franchise") or Decimal(0)
        if cap:
            self._from_clause("Plafond", cap, True)
        if grace:
            self._from_clause("Franchise", grace, False)
        found = [(s, c.text) for c in self.clauses.values() for s in _sentences(c.text) if written(rate, s, True)]
        if (
            self.control
            and found
            and all(
                re.search(r"pa[iy]e|règlement|factur|invoice", s, re.IGNORECASE)
                and not re.search(r"livr|deliver", s, re.IGNORECASE)
                for s, _ in found
            )
        ):
            raise ToolError("Ce taux punit un retard de paiement, pas un retard de livraison.")
        clause = " ".join(text for _, text in found).casefold()
        if self.control and not re.search(r"jour|day" if period == "jour" else r"semaine|week", clause):
            raise ToolError(f"La clause du taux ne parle pas de « {period} ». Relis la période.")
        days = Decimal(self.finding.deltas["delay_days"])
        counted = max(days - grace, Decimal(0))
        units, unit = counted, "jour(s)"
        if period == "semaine":
            started = re.search(r"entam|commenc|started|part of a week", clause)
            units = (counted / 7).to_integral_value(ROUND_CEILING if started else ROUND_FLOOR)
            unit = "semaine(s) entamée(s)" if started else "semaine(s) complète(s)"
        raw = (units * rate).quantize(Decimal("0.01"))
        applied = min(raw, cap) if cap else raw
        formula = f"{french(units)} {unit} × {french(rate)} % = {french(raw)} %"
        if grace:
            formula = f"{french(days)} jour(s) − {french(grace)} de franchise ; " + formula
        if cap:
            formula += f", ramenés au plafond de {french(cap)} %" if raw > cap else f" (plafond : {french(cap)} %)"
        self.parameters = {"penalty_rate_percent": str(rate), "penalty_rate_period": period}
        if cap:
            self.parameters["penalty_cap_percent"] = str(cap)
        values = {
            "delay_days": str(days),
            "cap_percent": str(cap) if cap else "",
            "computed_penalty_percent": f"{applied:.2f}",
            "penalty_applicable": "true" if applied else "false",
        }
        return formula, values, applied > 0

    def _price(self, args: dict) -> tuple[str, dict[str, str], bool]:
        cap = _decimal(args, "hausse_maximale_pourcent")
        if cap is None:
            raise ToolError("Il faut la hausse maximale.")
        self._from_clause("Hausse maximale", cap, True)
        seen = Decimal(self.finding.deltas["delta_percent"])
        self.parameters = {"price_revision_cap_percent": str(cap)}
        values = {
            "observed_delta_percent": f"{seen:.2f}",
            "contract_cap_percent": f"{cap:.2f}",
            "cap_exceeded": "true" if seen > cap else "false",
        }
        return f"Hausse de {french(seen)} % pour {french(cap)} % autorisés", values, seen > cap

    def _quantity(self, args: dict) -> tuple[str, dict[str, str], bool]:
        tolerance, unit = _decimal(args, "tolerance"), args.get("unite")
        if tolerance is None or unit not in ("pourcent", "unites"):
            raise ToolError("Il faut la tolérance et son unité (« pourcent » ou « unites »).")
        percent = unit == "pourcent"
        self._from_clause("Tolérance", tolerance, percent)
        deltas = self.finding.deltas
        extra, ordered = Decimal(deltas["delta_quantity"]), Decimal(deltas["ordered_quantity"] or 0)
        if percent and not ordered:
            raise ToolError("Quantité commandée inconnue : la tolérance en % ne se calcule pas.")
        seen = (extra / ordered * 100).quantize(Decimal("0.01")) if percent else extra
        over = seen > tolerance
        self.parameters = {"tolerance_percent" if percent else "tolerance_units": str(tolerance)}
        values = {"tolerance_exceeded": "true" if over else "false"}
        if percent:
            values |= {
                "observed_qty_delta_percent": f"{seen:.2f}",
                "contract_qty_tolerance_percent": f"{tolerance:.2f}",
            }
        if missing := self.not_received():
            # Une tolérance de livraison couvre un excédent livré, jamais une marchandise absente.
            formula = (
                f"{french(missing)} unité(s) facturée(s) mais non reçue(s), qu'aucune tolérance de livraison ne couvre"
            )
            return formula, {"tolerance_exceeded": "true", "not_received_quantity": str(missing)}, True
        shown = " %" if percent else " unité(s)"
        return f"{french(seen)}{shown} en trop pour {french(tolerance)}{shown} tolérés", values, over

    def not_received(self) -> Decimal:
        """Quantité facturée au-delà de ce qui est entré en magasin."""
        deltas = self.finding.deltas
        if self.finding.type != "quantity_over_po" or not deltas.get("received_quantity"):
            return Decimal(0)
        return max(Decimal(deltas["invoiced_quantity"]) - Decimal(deltas["received_quantity"]), Decimal(0))

    def mention(self, conclusion: dict) -> str | None:
        """La remarque recopiée par le modèle, si elle est vraiment écrite sur une pièce relue."""
        text = " ".join(str(conclusion.get("mention") or "").split()).strip(" «»\"'")
        if printed(text) or self.is_row(text):
            return None
        known = " ".join(self.pieces_text.split()).casefold()
        return text if len(text.split()) >= 4 and text.casefold() in known else None

    def is_row(self, text: str) -> bool:
        """Vrai pour une ligne du tableau des articles : une fois l'article et les nombres ôtés, il ne reste rien."""
        lines = [line for d in self.documents().values() for line in (d.document.lines if d.document else [])]
        if any(line.reference.value and text.startswith(line.reference.value) for line in lines):
            return True
        rest, found = text.casefold(), False
        for line in lines:
            for value in (line.reference.value, line.description.value):
                if value and (value := " ".join(value.split()).casefold()) in rest:
                    rest, found = rest.replace(value, " "), True
        rest = re.sub(
            r"\b(?:unité|unités|pièces?|pcs|units?|kg|lots?|boîtes?|cartons?|heures?|jours?|m|l)\b", " ", rest
        )
        return found and bool(re.search(r"\d", rest)) and not re.search(r"[^\W\d_]{2,}", rest)

    # ---------------------------------------------------------------- citations
    def citations(self, article: str | None) -> list[ContractCitation]:
        """Phrases exactes du contrat : celles des valeurs utilisées, sinon l'article cité."""
        chosen: dict[tuple[str, str], ContractCitation] = {}
        for value, percent in self.used if self.calculation else []:
            for clause in self.clauses.values():
                quote = next((s for s in _sentences(clause.text) if written(value, s, percent)), None)
                if quote:
                    chosen.setdefault((clause.number, quote), _cite(clause, quote))
        if article:
            wanted = re.sub(r"^\D+", "", article).rstrip(".")
            cited = {number for number, _ in chosen}
            for clause in self.clauses.values():
                if clause.number == wanted and wanted not in cited:
                    body = _sentences(clause.text)
                    if body:
                        chosen.setdefault((clause.number, body[0]), _cite(clause, body[0]))
        return list(chosen.values())


def _sentences(text: str) -> list[str]:
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    return [s for s in parts if s.endswith((".", "!", "?", ";", ":"))] or parts


def _cite(clause: Clause, quote: str) -> ContractCitation:
    return ContractCitation(
        clause_number=clause.number, page=clause.page, quote=quote, chunk_id=clause.chunk_id, final_score=clause.score
    )
