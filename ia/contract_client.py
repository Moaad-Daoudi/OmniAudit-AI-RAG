"""Relie l'agent A3 au vrai service contrats, là où la réponse simulée cachait deux écarts.

1. Un contrat importé en PDF est indexé sans code fournisseur, mais A3 filtre sur ce code :
aucune clause ne ressort. La recherche est déjà limitée au contrat du dossier ; on n'envoie
donc pas ce second filtre.

2. Le service contrats nomme la tolérance de quantité « tolerance_percent » ; A3 lit
« qty_tolerance_percent ». Sans cette traduction, A3 ne compare pas l'écart à la clause et un
dépassement de 10 % ressort « justifié » par une tolérance de 5 %. La réponse simulée portait
un verdict déjà écrit, ce qui cachait le problème.
"""

from reconciliation_service.app.clients.rag_client import HttpContractClient
from reconciliation_service.app.schemas.contract import (
    ContractAnalysisItem,
    ContractAnalyzeRequest,
    ContractAnalyzeResponse,
)


def is_heading(citation) -> bool:
    """« 4 Révision des prix » : le titre d'un article, qui ne prouve rien à lui seul."""
    quote = citation.quote.strip()
    return quote.startswith(f"{citation.clause_number} ") and not quote.endswith((".", ";", ":"))


def translate(item: ContractAnalysisItem) -> ContractAnalysisItem:
    params = dict(item.extracted_parameters)
    if item.type == "quantity_over_po" and "tolerance_percent" in params:
        params.setdefault("qty_tolerance_percent", params["tolerance_percent"])
    seen, citations = set(), []
    for citation in item.citations:
        key = (citation.clause_number, citation.page, citation.quote)
        if key not in seen:
            seen.add(key)
            citations.append(citation)
    citations = [c for c in citations if not is_heading(c)] or citations
    return item.model_copy(update={"extracted_parameters": params, "citations": citations})


class UnfilteredRequest(ContractAnalyzeRequest):
    supplier_id: str | None = None


class TranslatedContractClient(HttpContractClient):
    def analyze(self, contract_id, request) -> ContractAnalyzeResponse:
        response = super().analyze(contract_id, UnfilteredRequest(discrepancies=request.discrepancies))
        return response.model_copy(update={"items": [translate(item) for item in response.items]})
