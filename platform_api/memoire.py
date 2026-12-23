"""Mémoire des décisions : ce que des personnes ont décidé sur des dossiers semblables.

La ressemblance est un score fixe, écrit ici et expliqué à l'écran : ni apprentissage, ni modèle.
Un précédent informe la personne qui décide. Il ne change jamais un verdict et ne décide rien.
"""

from fastapi import APIRouter
from sqlalchemy import and_, select

from .models import Decision, Dossier, Report, Statut
from .security import Current, Database, dossiers_visibles
from .workflow import access, latest

router = APIRouter(prefix="/api/v1")
MAX_CASES, SHOWN, ENOUGH = 500, 3, 4
NAMES = {
    "price_variance": "hausse de prix",
    "quantity_over_po": "quantité en trop",
    "late_delivery": "retard de livraison",
    "duplicate_invoice": "facture en double",
    "arithmetic_error": "erreur de calcul",
    "tax": "écart de taxe",
}
VERDICTS = {
    "supported_by_clause": "admis par le contrat",
    "contradicted_by_clause": "non admis par le contrat",
    "no_relevant_clause": "sans clause applicable",
    "ambiguous": "à vérifier",
}
# Ce que l'audit suggère, face à ce que la personne a décidé. « À vérifier » ne suggère rien.
FOLLOWS = {
    Statut.CONFORME: {"approuver"},
    Statut.JUSTIFIE: {"approuver"},
    Statut.NON_JUSTIFIE: {"rejeter", "demander_verification"},
}


def traits(report: dict) -> dict[str, set]:
    """Ce qui caractérise un dossier audité : ses écarts, leur lecture au contrat, leurs références."""
    found = report.get("findings") or []
    return {
        "types": {f["type"] for f in found if f.get("type")},
        "lectures": {
            (f["type"], status)
            for f in found
            if f.get("type")
            and (status := (f.get("contract_analysis") or {}).get("status"))
        },
        "references": {f["line_reference"] for f in found if f.get("line_reference")},
    }


def likeness(d: Dossier, mine: dict, other: Dossier, theirs: dict) -> tuple[int, list]:
    """(score, raisons). Un écart de même nature est exigé : le fournisseur seul ne suffit pas."""
    shared = mine["types"] & theirs["types"]
    if not shared:
        return 0, []
    score, why = 0, []
    if d.contrat and d.contrat == other.contrat:
        score, why = score + 3, [*why, f"même contrat {d.contrat}"]
    elif d.fournisseur == other.fournisseur:
        score, why = score + 2, [*why, "même fournisseur"]
    for kind in sorted(shared):
        name = NAMES.get(kind, kind)
        same = [v for t, v in mine["lectures"] & theirs["lectures"] if t == kind]
        score += 3 if same else 1
        why.append(f"{name}, {VERDICTS.get(same[0], same[0])}" if same else name)
    if both := mine["references"] & theirs["references"]:
        score, why = score + 2, [*why, f"même référence {min(both)}"]
    return score, why


def decided(db, user) -> dict[str, tuple[Dossier, Decision, dict]]:
    """La dernière décision de chaque dossier visible, avec le rapport que la personne avait sous les yeux."""
    rows = db.execute(
        select(Dossier, Decision, Report.rapport)
        .join(Decision, Decision.dossier_id == Dossier.id)
        .join(
            Report,
            and_(
                Report.dossier_id == Decision.dossier_id,
                Report.version == Decision.report_version,
            ),
        )
        .where(dossiers_visibles(user))
        .order_by(Decision.created_at.desc())
    )
    found: dict[str, tuple[Dossier, Decision, dict]] = {}
    for d, decision, report in rows:
        found.setdefault(d.id, (d, decision, report))
        if len(found) == MAX_CASES:
            break
    return found


@router.get("/dossiers/{uid}/precedents")
def precedents(uid: str, user: Current, db: Database) -> dict:
    d = access(db, user, uid)
    report, past = latest(db, d), decided(db, user)
    past.pop(uid, None)
    if not report:
        return {"examines": len(past), "precedents": []}
    mine, found = traits(report.rapport), []
    for other, decision, seen in past.values():
        score, why = likeness(d, mine, other, traits(seen))
        if score >= ENOUGH:
            found.append(
                {
                    "dossier_id": other.id,
                    "fournisseur": other.fournisseur,
                    "decision": decision.decision,
                    "motif": decision.motif,
                    "date": decision.created_at.date(),
                    "points_communs": why,
                    "score": score,
                }
            )
    found.sort(key=lambda x: (x["score"], x["date"]), reverse=True)
    return {"examines": len(past), "precedents": found[:SHOWN]}


def agreement(db, user) -> dict:
    """Combien de décisions vont dans le sens de l'audit : la mesure faite par les personnes elles-mêmes."""
    past = decided(db, user).values()
    known = [
        (d, x, v) for d, x, r in past if (v := r.get("functional_status")) in FOLLOWS
    ]
    against = [(d, x, v) for d, x, v in known if x.decision not in FOLLOWS[v]]
    return {
        "decisions": len(past),
        "comparables": len(known),
        "suivies": len(known) - len(against),
        "contraires": [
            {
                "dossier_id": d.id,
                "fournisseur": d.fournisseur,
                "statut": verdict,
                "decision": x.decision,
                "motif": x.motif,
            }
            for d, x, verdict in against[:10]
        ],
    }


@router.get("/qualite/accord")
def human_agreement(user: Current, db: Database) -> dict:
    return agreement(db, user)
