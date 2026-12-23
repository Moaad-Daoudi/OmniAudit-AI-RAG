"""Assistant Trivium côté plateforme : ce que la personne a le droit de voir, sa question, la réponse prouvée.

Le modèle ne reçoit jamais un accès à la base. Pour chaque question, la plateforme prépare un
périmètre avec les seuls dossiers et contrats ouverts à cette personne ; l'assistant ne cherche que
là. Il ne peut ni changer un dossier, ni décider, ni envoyer : la seule écriture est la ligne du journal.
"""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ia.perimeter import (
    ContratVu,
    Decision,
    DossierVu,
    Perimetre,
    voir_ecarts,
    voir_piece,
)

from . import models
from . import services as svc
from .models import AuditLog, Dossier
from .questions import readable
from .security import Current, Database, dossiers_visibles, refuse
from .workflow import access, grouped, last_reports, original

router = APIRouter(prefix="/api/v1")
MAX_CASES = (
    500  # les plus récents : au-delà, le texte envoyé au service deviendrait trop long
)


class Echange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=500)
    reponse: str = Field(max_length=2000)


class Demande(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=3, max_length=500)
    dossier: str | None = None
    contrat: str | None = None
    echanges: list[Echange] = Field(default_factory=list, max_length=4)


def perimeter(db, user, contracts, dossier=None, contrat=None) -> Perimetre:
    """Les dossiers et contrats visibles de cette personne, réduits aux valeurs utiles."""
    cases = db.scalars(
        select(Dossier)
        .where(dossiers_visibles(user))
        .order_by(Dossier.created_at.desc())
        .limit(MAX_CASES)
    ).all()
    ids = [d.id for d in cases]
    docs, reports = grouped(db, ids), last_reports(db, ids)
    decisions: dict[str, list[Decision]] = {}
    for x in db.scalars(
        select(models.Decision)
        .where(models.Decision.dossier_id.in_(ids))
        .order_by(models.Decision.created_at)
    ):
        decisions.setdefault(x.dossier_id, []).append(
            Decision(decision=x.decision, motif=x.motif, date=str(x.created_at.date()))
        )
    seen = []
    for d in cases:
        pieces, report = docs.get(d.id, {}), reports.get(d.id)
        stale = bool(
            report and any(x.created_at > report.created_at for x in pieces.values())
        )
        # Un rapport dépassé ne vaut plus preuve : l'assistant dira de relancer l'audit.
        raw = report.rapport if report and not stale else {}
        seen.append(
            DossierVu(
                id=d.id,
                fournisseur=d.fournisseur,
                contrat=d.contrat,
                statut=d.statut,
                risque=raw.get("risk_level"),
                date=str(d.created_at.date()),
                audite=bool(raw),
                perime=stale,
                pieces=[
                    voir_piece(kind, x.id, x.extraction)
                    for kind, x in pieces.items()
                    if kind != "contract"
                ],
                ecarts=voir_ecarts(raw),
                decisions=decisions.get(d.id, []),
            )
        )
    return Perimetre(
        dossiers=seen,
        contrats=[
            ContratVu(id=reference, fournisseur=case.fournisseur, piece_id=doc.id)
            for reference, (doc, case) in contracts.items()
        ],
        dossier=dossier,
        contrat=contrat,
    )


@router.post("/assistant")
def ask(body: Demande, user: Current, db: Database):
    if body.dossier:
        access(db, user, body.dossier)  # 404 si ce dossier n'est pas à cette personne
    contracts = readable(db, user)
    if body.contrat and body.contrat not in contracts:
        raise refuse(404, "contrat_absent", "Contrat indexé introuvable.")
    scope = perimeter(db, user, contracts, body.dossier, body.contrat)
    try:
        answer = svc.assistant(
            {
                "question": body.question,
                "echanges": [e.model_dump() for e in body.echanges],
                "perimetre": scope.model_dump(mode="json"),
            }
        )
    except svc.Failure:
        # Une question sans réponse ne change jamais l'état d'un dossier.
        raise refuse(
            502,
            "assistant",
            "L'assistant ne répond pas. Vérifier dans « État du système » que le modèle est démarré, puis réessayer.",
        ) from None
    files = {doc.id: doc for doc, _ in contracts.values()}
    for source in [*answer["sources"], *answer["consultees"]]:
        source["zones"] = []
        # Le document cité doit faire partie du périmètre, quoi que réponde le service.
        doc = files.get(source["piece_id"]) if source["genre"] == "contrat" else None
        if doc and source["extraits"]:
            pdf = original(db, user, doc).read_bytes()
            source |= svc.position(pdf, source["page"], source["extraits"][0])
    db.add(
        AuditLog(
            user_id=user.id,
            dossier_id=body.dossier,
            action="assistant",
            cible=body.dossier or body.contrat or "portefeuille",
            model=answer["modele"],
            details={
                "question": body.question,
                "trouve": answer["trouve"],
                "motif": answer["motif"],
                "sources": [s["titre"] for s in answer["sources"]],
                "duree_ms": answer["duree_ms"],
            },
        )
    )
    db.commit()
    return answer
