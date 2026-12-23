"""Passages d'un contrat pour l'assistant : la recherche des questions, sans rédaction.

``/search`` de rag_service garde la première recherche, celle avec laquelle l'agent d'audit a été
mesuré. Ici, les passages viennent du même chercheur que les réponses aux questions, donc du second
modèle quand il est installé.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from rag_service.app.api.dependencies import get_service_components
from rag_service.app.api.routers import ContractId, _require_indexed
from rag_service.app.components import Components

router = APIRouter()


class Recherche(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=4, ge=1, le=12)


@router.post("/contracts/{contract_id}/passages")
def passages(
    body: Recherche,
    found: Annotated[Components, Depends(get_service_components)],
    contract_id: str = ContractId,
) -> dict:
    _require_indexed(found, contract_id)
    chunks, _ = found.pipeline.retriever.search(contract_id, body.query, top_k=body.top_k)
    keys = ("chunk_id", "clause_number", "page", "text", "final_score")
    return {"contract_id": contract_id, "results": [{k: getattr(c, k) for k in keys} for c in chunks]}
