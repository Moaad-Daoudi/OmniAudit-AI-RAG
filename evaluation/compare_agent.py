"""Compare l'agent aux étapes fixes sur les mêmes dossiers, écart par écart.

    1. .venv\\Scripts\\python.exe -m uvicorn evaluation.agent_contracts:app --port 8123
    2. reconciliation_service\\.venv\\Scripts\\python.exe -m evaluation.compare_agent --cas mesure

Deux jeux séparés, écrits à la main avant la première exécution : « reglage » a servi à mettre au
point les consignes, « mesure » à donner les chiffres. Contrats, dossiers et réponses attendues sont
synthétiques. Seule l'étape du contrat change ; la synthèse est coupée pour ne pas compter dans la durée.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from statistics import median

from ia.agent import ContractInvestigator, OllamaChat, run_agent_workflow
from ia.agent_tools import HttpContractSearch
from ia.contract_client import TranslatedContractClient
from reconciliation_service.app.agents.llm_client import FakeLLMClient
from reconciliation_service.app.clients.supplier_map import (
    SupplierRecord,
    SupplierRegistry,
)
from reconciliation_service.app.config import Settings
from reconciliation_service.app.pipeline import run_audit_workflow
from reconciliation_service.app.schemas.inputs import ExtractionResult

HERE = Path(__file__).resolve().parent
EXPECTED = date(2026, 11, 15)
VERDICT = {
    "supported_by_clause": "justifie",
    "contradicted_by_clause": "non_justifie",
    "ambiguous": "a_verifier",
    "no_relevant_clause": "aucune_clause",
}


def _field(value, uid: str) -> dict:
    where = {"document_id": uid, "page": 1, "bbox": [40, 100, 140, 112], "source": "native_text"}
    return {"value": str(value), "raw_text": str(value), "confidence": 1.0, "status": "ok", "evidence": where}


def build(case: dict, supplier: str) -> dict:
    """Commande, réception et facture d'un dossier d'essai, avec leur texte."""
    number, order = case["id"], f"BC-{case['id']}"
    received = EXPECTED + timedelta(days=case["retard"])
    notes = case.get("mentions", {})
    price, billed = float(case["prix"]), float(case["prix_facture"])

    def piece(kind: str, uid: str, title: str, head: dict, line: dict, note: str | None) -> tuple[dict, str]:
        base = {
            "line_number": 1,
            "reference": _field(case["reference"], uid),
            "description": _field(case["designation"], uid),
        }
        document = {
            "document_type": kind,
            "supplier": {"name": _field(supplier, uid)},
            **{k: _field(v, uid) for k, (_, v) in head.items()},
            "lines": [base | {k: _field(v, uid) for k, (_, v) in line.items()}],
        }
        text = [title, supplier, "Acheteur : Nordia Industrie SARL", *(f"{label} : {v}" for label, v in head.values())]
        text.append(
            f"{case['reference']}  {case['designation']}  " + "  ".join(f"{label} {v}" for label, v in line.values())
        )
        if note:
            text.append(note)
        return {"document_id": uid, "document_type": kind, "type_confidence": 1.0, "document": document}, "\n".join(
            text
        )

    amount = round(case["qte_facturee"] * billed, 2)
    invoice = piece(
        "invoice",
        f"{number}-facture",
        "FACTURE",
        {
            "invoice_number": ("Facture n°", f"FA-{number}"),
            "invoice_date": ("Date", "2026-12-10"),
            "po_reference": ("Commande", order),
            "currency": ("Devise", "EUR"),
        },
        {
            "quantity": ("Quantité", case["qte_facturee"]),
            "unit_price": ("Prix unitaire HT", f"{billed:.2f}"),
            "line_total_excl_tax": ("Total HT", f"{amount:.2f}"),
        },
        notes.get("facture"),
    )
    purchase = piece(
        "purchase_order",
        f"{number}-commande",
        "BON DE COMMANDE",
        {
            "po_number": ("Commande n°", order),
            "expected_delivery_date": ("Livraison prévue le", EXPECTED),
            "currency": ("Devise", "EUR"),
        },
        {"quantity": ("Quantité", case["commande"]), "unit_price": ("Prix unitaire HT", f"{price:.2f}")},
        notes.get("commande"),
    )
    receipt = piece(
        "goods_received_note",
        f"{number}-reception",
        "BON DE RÉCEPTION",
        {
            "grn_number": ("Réception n°", f"BR-{number}"),
            "receipt_date": ("Reçu le", received),
            "po_reference": ("Commande", order),
        },
        {"quantity_received": ("Quantité reçue", case["recu"])},
        notes.get("reception"),
    )
    texts = {doc["document_id"]: text for doc, text in (invoice, purchase, receipt)}
    read = [ExtractionResult.model_validate(doc) for doc, _ in (purchase, receipt, invoice)]
    return {
        "dossier_id": number,
        "purchase_order": read[0],
        "goods_received_notes": [read[1]],
        "invoices": [read[2]],
        "texts": texts,
    }


class Pages:
    def __init__(self) -> None:
        self.texts: dict[str, str] = {}

    def text(self, document_id: str) -> str | None:
        return self.texts.get(document_id)


def judge(finding, penalties: dict, expected: dict) -> dict:
    """Une réponse face à l'attendu : verdict, article cité et pénalité calculée."""
    analysis = finding.contract_analysis
    verdict = VERDICT[analysis.status] if analysis else "aucune_clause"
    wanted = expected["verdict"]
    # « à vérifier » et « aucune clause » envoient tous deux l'écart à une personne.
    human = {"a_verifier", "aucune_clause"}
    right = verdict in wanted or (verdict in human and bool(human & set(wanted)))
    cited = [c.clause_number for c in analysis.citations] if analysis else []
    return {
        "type": finding.type,
        "famille": expected["famille"],
        "attendu": wanted,
        "verdict": verdict,
        "juste": right,
        "justifie_a_tort": verdict == "justifie" and "justifie" not in wanted,
        "article": expected["article"] in cited if "article" in expected else None,
        "articles_cites": cited,
        "penalite": penalties.get("computed_penalty_percent") == expected["penalite"]
        if "penalite" in expected
        else None,
        "explication": analysis.reasoning_summary if analysis else "",
    }


def score(rows: list[dict]) -> dict:
    def share(key: str, chosen: list[dict]) -> dict:
        known = [r for r in chosen if r[key] is not None]
        return {"justes": sum(r[key] for r in known), "total": len(known)}

    families = dict.fromkeys(r["famille"] for r in rows)
    return {
        "verdict": share("juste", rows),
        "justifie_a_tort": sum(r["justifie_a_tort"] for r in rows),
        "article": share("article", rows),
        "penalite": share("penalite", rows),
        "duree_mediane_s": round(median(r["duree_s"] for r in rows), 2),
        "familles": {f: share("juste", [r for r in rows if r["famille"] == f]) for f in families},
    }


def run_once(cases: list[dict], contracts: dict, chat, args, **options) -> dict[str, list[dict]]:
    """Tous les dossiers, une fois par méthode. ``options`` : réglages de l'agent, pour l'étude."""
    registry = SupplierRegistry(
        by_name={
            c["supplier_name"]: SupplierRecord(supplier_id=c["supplier_id"], contract_id=uid)
            for uid, c in contracts.items()
        }
    )
    fixed, pages, settings = TranslatedContractClient(args.contrats), Pages(), Settings()
    search = HttpContractSearch(args.contrats)
    rows: dict[str, list[dict]] = {"etapes_fixes": [], "agent": []}
    for case in cases:
        data = build(case, contracts[case["contrat"]]["supplier_name"])
        pages.texts = data.pop("texts")
        investigator = ContractInvestigator(chat, search, pages, fixed, **options)
        common = data | {"llm_client": FakeLLMClient(), "registry": registry, "settings": settings}
        runs = {
            "etapes_fixes": partial(run_audit_workflow, **common, contract_client=fixed),
            "agent": partial(run_agent_workflow, **common, investigator=investigator),
        }
        for name, run in runs.items():
            start = time.perf_counter()
            state = run().state
            took = time.perf_counter() - start
            findings = state.reconciliation_result.findings
            if {f.type for f in findings} != set(case["attendu"]):
                raise SystemExit(
                    f"{case['id']} : écarts {[f.type for f in findings]}, attendus {list(case['attendu'])}"
                )
            paths = {p.discrepancy_id: p for p in investigator.investigations} if name == "agent" else {}
            if name == "agent" and not paths:
                raise SystemExit("L'agent n'a pas répondu : vérifie Ollama et le service contrats.")
            for finding in findings:
                row = judge(
                    finding, state.contract_penalties.get(finding.discrepancy_id, {}), case["attendu"][finding.type]
                )
                path = paths.get(finding.discrepancy_id)
                row |= {
                    "dossier": case["id"],
                    "duree_s": round(path.duree_ms / 1000 if path else took / len(findings), 2),
                }
                if path:
                    row["etapes"] = [
                        f"{s.outil}({s.demande}) → {'refus : ' if s.refus else ''}{s.resultat}" for s in path.steps
                    ]
                rows[name].append(row)
                print(
                    f"{'ok ' if row['juste'] else 'NON'} {name:12} {case['id']:5} {finding.type:17} {row['verdict']:14} attendu {'/'.join(row['attendu'])}  {row['duree_s']} s",
                    flush=True,
                )
                if args.detail and path:
                    print("      " + "\n      ".join([*row["etapes"], row["explication"]]), flush=True)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cas", default="mesure", choices=["reglage", "mesure", "confirmation"])
    parser.add_argument("--contrats", default="http://127.0.0.1:8123")
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    parser.add_argument("--modele", default="qwen2.5:7b")
    parser.add_argument("--passages", type=int, default=1, help="les scores sont ceux du premier")
    parser.add_argument("--dossiers", nargs="*", help="seulement ces dossiers (mise au point)")
    parser.add_argument("--detail", action="store_true", help="affiche le chemin de l'agent")
    parser.add_argument("--sortie", type=Path, help="fichier JSON à écrire")
    args = parser.parse_args()

    folder = HERE / "agent_cases" / args.cas
    contracts = {
        c["contract_id"]: c for c in json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["contracts"]
    }
    cases = json.loads((folder / "dossiers.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if not args.dossiers or c["id"] in args.dossiers]
    chat = OllamaChat(args.ollama, args.modele)
    # Un modèle sur carte graphique ne répond pas toujours au mot près : plusieurs passages le vérifient.
    runs = [run_once(cases, contracts, chat, args) for _ in range(args.passages)]
    rows = runs[0]

    result = {
        "date": date.today().isoformat(),
        "cas": args.cas,
        "modele": args.modele,
        "contrats": len(contracts),
        "dossiers": len(cases),
        "ecarts": len(rows["agent"]),
        "scores": {name: score(found) for name, found in rows.items()},
        "passages_agent": [{k: score(r["agent"])[k] for k in ("verdict", "justifie_a_tort")} for r in runs],
        "details": rows,
    }
    print(json.dumps(result["scores"], indent=1, ensure_ascii=False))
    if args.sortie:
        args.sortie.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
