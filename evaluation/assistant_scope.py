"""Le portefeuille d'essai de l'assistant : dossiers, rapports d'audit et contrats, tous synthétiques.

Les pièces et les contrats sont ceux de l'agent d'audit (``agent_cases``). Le rapport de chaque
dossier porte la bonne réponse écrite à la main, pas celle de l'agent : on mesure ici l'assistant,
pas les erreurs de l'audit.
"""

from __future__ import annotations

import json
import re

from evaluation.compare_agent import HERE, Pages, build
from ia.perimeter import (
    ContratVu,
    Decision,
    DossierVu,
    Perimetre,
    voir_ecarts,
    voir_piece,
)
from reconciliation_service.app.clients.supplier_map import (
    SupplierRecord,
    SupplierRegistry,
)
from reconciliation_service.app.reconciliation.engine import (
    resolve_functional_status,
    run_deterministic_reconciliation,
)
from reconciliation_service.app.schemas.contract import (
    ContractAnalysisItem,
    ContractCitation,
)

STATUS = {
    "justifie": "supported_by_clause",
    "non_justifie": "contradicted_by_clause",
    "a_verifier": "ambiguous",
    "aucune_clause": "no_relevant_clause",
}


def clause(text: str, number: str) -> tuple[int, str]:
    """(page, phrase utile) d'un article du contrat d'essai."""
    page, lines, found = 1, [], False
    for line in text.splitlines():
        if mark := re.match(r"<<<PAGE (\d+)>>>", line):
            page = page if found else int(mark[1])
            continue
        if head := re.match(r"(?:Article )?(\d+(?:\.\d+)?)\b(?=\s*[-A-ZÀ-Ý])", line):
            if found:
                break
            found = head[1] == number
        elif found and not re.match(r"Page \d", line):
            lines.append(line)
    phrases = re.split(r"(?<=[.])\s+(?=[A-ZÀ-Ý])", " ".join(lines))
    return page, next((p for p in phrases if re.search(r"\d", p)), phrases[0])


def report(case: dict, data: dict, contract: dict, text: str) -> dict:
    """Le rapport d'audit : écarts calculés par le vrai moteur, lecture du contrat écrite à la main."""
    who = SupplierRecord(supplier_id=contract["supplier_id"], contract_id=contract["contract_id"])
    result = run_deterministic_reconciliation(
        **data, registry=SupplierRegistry(by_name={contract["supplier_name"]: who})
    )
    penalties = {}
    for f in result.findings:
        expected = case["attendu"][f.type]
        verdict = expected["verdict"][0]
        cited = []
        if number := expected.get("article"):
            page, quote = clause(text, number)
            cited = [ContractCitation(clause_number=number, page=page, quote=quote)]
        f.contract_analysis = ContractAnalysisItem(
            discrepancy_id=f.discrepancy_id,
            type=f.type,
            status=STATUS[verdict],
            citations=cited,
            reasoning_summary="Une remarque ou une clause incomplète demande une confirmation."
            if verdict == "a_verifier"
            else "",
        )
        if "penalite" in expected:
            penalties[f.discrepancy_id] = {"computed_penalty_percent": expected["penalite"]}
    status = resolve_functional_status(result.findings, needs_verification=False)
    return result.model_dump(mode="json") | {"functional_status": status, "contract_penalties": penalties}


def load(part: str) -> tuple[Perimetre, Pages, list[dict]]:
    """Le périmètre complet d'une partie, le texte de ses pièces et ses questions."""
    extra = json.loads((HERE / "assistant_cases" / f"{part}.json").read_text(encoding="utf-8"))
    # Un second jeu de questions reprend les dossiers et les décisions du premier.
    if base := extra.get("portefeuille"):
        first = json.loads((HERE / "assistant_cases" / f"{base}.json").read_text(encoding="utf-8"))
        extra |= {"dossiers": first["dossiers"] + extra["dossiers"], "decisions": first["decisions"]}
    folder = HERE / "agent_cases" / (base or part)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["contracts"]
    contracts = {c["contract_id"]: c for c in manifest}
    cases = json.loads((folder / "dossiers.json").read_text(encoding="utf-8")) + extra["dossiers"]
    pages, seen = Pages(), []
    for case in cases:
        contract = contracts[case["contrat"]]
        data = build(case, contract["supplier_name"])
        pages.texts |= data.pop("texts")
        raw = report(case, data, contract, (folder / contract["file"]).read_text(encoding="utf-8"))
        kinds = {"purchase_order": data["purchase_order"], "goods_received_note": data["goods_received_notes"][0]}
        kinds["invoice"] = data["invoices"][0]
        pieces = [voir_piece(kind, p.document_id, p.model_dump(mode="json")) for kind, p in kinds.items()]
        amount = f"{case['qte_facturee'] * float(case['prix_facture']):.2f}"
        pieces[2].champs |= {"totals.total_excl_tax": amount, "invoice_date": case.get("facture_le", "2026-12-10")}
        seen.append(
            DossierVu(
                id=case["id"],
                fournisseur=contract["supplier_name"],
                contrat=case["contrat"],
                statut=raw["functional_status"],
                risque=raw["risk_level"],
                date="2026-12-12",
                audite=True,
                pieces=pieces,
                ecarts=voir_ecarts(raw),
                decisions=[
                    Decision(decision=d["decision"], motif=d["motif"], date="2026-12-14")
                    for d in extra["decisions"]
                    if d["dossier"] == case["id"]
                ],
            )
        )
    known = [ContratVu(id=uid, fournisseur=c["supplier_name"], piece_id=uid) for uid, c in contracts.items()]
    tolerances = {
        "rounding_epsilon": "0.02",
        "price_tolerance_percent": "0.00",
        "qty_tolerance_percent": "0.00",
        "delivery_grace_days": "0",
    }
    return Perimetre(dossiers=seen, contrats=known, tolerances=tolerances), pages, extra["questions"]
