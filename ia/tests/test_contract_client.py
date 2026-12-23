from decimal import Decimal

import pytest

from ia.contract_client import TranslatedContractClient, translate
from reconciliation_service.app.agents.a3_contract import ContractAuditorAgent
from reconciliation_service.app.agents.state import AuditState
from reconciliation_service.app.clients.rag_client import HttpContractClient
from reconciliation_service.app.schemas.contract import (
    ContractAnalysisItem,
    ContractAnalyzeRequest,
    ContractAnalyzeResponse,
    ContractCitation,
    ContractDiscrepancyItem,
)
from reconciliation_service.app.schemas.report import Finding

CLAUSE = ContractCitation(clause_number="9", page=4, quote="dans une tolérance de plus ou moins 5 %.", chunk_id="c9")


def verdict(invoiced: int, *, translated: bool = True) -> str:
    """The A3 verdict for 100 ordered units under a 5 % tolerance clause."""
    item = ContractAnalysisItem(
        discrepancy_id="D-001",
        type="quantity_over_po",
        status="supported_by_clause",
        extracted_parameters={"tolerance_percent": "5"},
        citations=[CLAUSE],
    )
    finding = Finding.model_construct(
        discrepancy_id="D-001",
        type="quantity_over_po",
        deltas={"ordered_quantity": "100", "delta_quantity": str(Decimal(invoiced) - 100)},
    )
    item = translate(item) if translated else item
    ContractAuditorAgent(None)._evaluate_contract_math(finding, item, AuditState.model_construct(contract_penalties={}))
    return item.status


@pytest.mark.parametrize(
    "invoiced, expected",
    [
        (103, "supported_by_clause"),
        (105, "supported_by_clause"),
        (106, "contradicted_by_clause"),
        (110, "contradicted_by_clause"),
    ],
)
def test_the_clause_tolerance_is_applied(invoiced, expected):
    assert verdict(invoiced) == expected


def test_without_translation_an_overrun_passes_as_justified():
    assert verdict(110, translated=False) == "supported_by_clause"


def test_repeated_citations_are_shown_once():
    item = ContractAnalysisItem(discrepancy_id="D", type="tax", status="ambiguous", citations=[CLAUSE, CLAUSE])
    assert translate(item).citations == [CLAUSE]


def test_a_bare_title_is_not_shown_as_evidence():
    title = ContractCitation(clause_number="7", page=3, quote="7 Livraison et réception")
    item = ContractAnalysisItem(discrepancy_id="D", type="tax", status="ambiguous", citations=[title, CLAUSE])
    assert translate(item).citations == [CLAUSE]
    assert translate(item.model_copy(update={"citations": [title]})).citations == [title]


def test_the_search_is_limited_by_contract_not_by_supplier_code(monkeypatch):
    sent = {}

    def analyze(self, contract_id, request):
        sent.update(contract=contract_id, body=request.model_dump())
        return ContractAnalyzeResponse(contract_id=contract_id)

    monkeypatch.setattr(HttpContractClient, "analyze", analyze)
    asked = ContractDiscrepancyItem(discrepancy_id="D-001", type="tax", description="x", supplier_id="SUP-001")
    TranslatedContractClient().analyze("CTR-1", ContractAnalyzeRequest(supplier_id="SUP-001", discrepancies=[asked]))
    assert sent["contract"] == "CTR-1"
    assert sent["body"]["supplier_id"] is None
    assert len(sent["body"]["discrepancies"]) == 1
