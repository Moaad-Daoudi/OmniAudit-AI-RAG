"""Questions posées à un contrat : la réponse, l'article cité et sa place dans le PDF."""

import time

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from . import services as svc
from .models import Document, Dossier
from .security import Current, Database, dossiers_visibles, refuse
from .workflow import original, reason

router = APIRouter(prefix="/api/v1")


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=3, max_length=500)


def readable(db, user):
    """Contrats importés et indexés, un par référence, le plus récent d'abord."""
    rows = db.execute(
        select(Document, Dossier)
        .join(Dossier, Dossier.id == Document.dossier_id)
        .where(
            dossiers_visibles(user),
            Document.type_document == "contract",
            Dossier.contrat.is_not(None),
        )
        .order_by(Document.created_at.desc())
    )
    found = {}
    for doc, dossier in rows:
        if dossier.contrat not in found and not reason(db, doc):
            found[dossier.contrat] = (doc, dossier)
    return found


@router.get("/contrats")
def contracts(user: Current, db: Database):
    return [
        {
            "id": reference,
            "fournisseur": dossier.fournisseur,
            "document_id": doc.id,
            "nom": doc.nom,
        }
        for reference, (doc, dossier) in readable(db, user).items()
    ]


@router.post("/contrats/{contract}/questions")
def ask(contract: str, body: Question, user: Current, db: Database):
    doc, _ = readable(db, user).get(contract, (None, None))
    if not doc:
        raise refuse(404, "contrat_absent", "Contrat indexé introuvable.")
    pdf = original(db, user, doc).read_bytes()
    start = time.perf_counter()
    try:
        answer = svc.ask(contract, body.question)
    except svc.Failure:
        # Une question sans réponse ne change jamais l'état d'un dossier.
        raise refuse(
            502,
            "question",
            "Le contrat n'a pas pu être interrogé. Vérifier que le modèle est démarré, puis reposer la question.",
        ) from None
    duration = round(1000 * (time.perf_counter() - start))
    found = bool(answer["evidence_found"] and answer["citations"])
    citations = {}
    for c in answer["citations"] if found else []:
        citations.setdefault((c["clause_number"], c["quote"]), c)
    return {
        "question": body.question,
        "contrat": contract,
        "document_id": doc.id,
        "trouve": found,
        "reponse": answer["answer"] if found else None,
        "citations": [
            {
                "article": c["clause_number"],
                "extrait": c["quote"],
                **svc.position(pdf, c["page"], c["quote"]),
            }
            for c in citations.values()
        ],
        "modele": answer["model_info"]["llm"],
        "duree_ms": duration,
    }
