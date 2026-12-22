"""Unified multi-agent audit workflow entrypoint (A1 -> A2 -> A3 -> A4 + evidence + routing)."""

from __future__ import annotations

from pydantic import BaseModel

from reconciliation_service.app.agents.a1_document import DocumentAnalystAgent
from reconciliation_service.app.agents.a2_reconcile import ReconciliationAgent
from reconciliation_service.app.agents.a3_contract import ContractAuditorAgent
from reconciliation_service.app.agents.a4_synthesis import SynthesisAgent
from reconciliation_service.app.agents.llm_client import FakeLLMClient, LLMClient
from reconciliation_service.app.agents.orchestrator import (
    AuditOrchestrator,
    create_semantic_kernel_if_available,
)
from reconciliation_service.app.agents.state import AuditState
from reconciliation_service.app.clients.rag_client import ContractClient, MockContractClient
from reconciliation_service.app.clients.supplier_map import DEFAULT_SUPPLIER_REGISTRY, SupplierRegistry
from reconciliation_service.app.config import Settings
from reconciliation_service.app.reconciliation.tolerances import ToleranceConfig
from reconciliation_service.app.reporting.evidence import AggregatedEvidence, aggregate_evidence
from reconciliation_service.app.reporting.risk_routing import HumanReviewRouting, assess_risk_and_routing
from reconciliation_service.app.schemas.inputs import ExtractionResult


class WorkflowOutput(BaseModel):
    """Complete output of the Sprint 4 multi-agent audit workflow."""

    state: AuditState
    evidence: AggregatedEvidence
    review_routing: HumanReviewRouting


def run_audit_workflow(
    dossier_id: str,
    purchase_order: ExtractionResult | None,
    goods_received_notes: list[ExtractionResult],
    invoices: list[ExtractionResult],
    *,
    historical_invoices: list[ExtractionResult] | None = None,
    contract_client: ContractClient | None = None,
    llm_client: LLMClient | None = None,
    tolerances: ToleranceConfig | None = None,
    registry: SupplierRegistry = DEFAULT_SUPPLIER_REGISTRY,
    settings: Settings | None = None,
) -> WorkflowOutput:
    """Execute A1 -> A2 -> A3 -> A4, aggregate all evidence, and compute human-review routing."""
    initial = AuditState(
        dossier_id=dossier_id,
        purchase_order=purchase_order,
        goods_received_notes=goods_received_notes,
        invoices=invoices,
        historical_invoices=historical_invoices or [],
    )
    kernel = create_semantic_kernel_if_available()
    sk_plugins = None
    if kernel is not None:
        from semantic_kernel.functions import kernel_function  # type: ignore[import-not-found]

        class AuditKernelPlugin:
            @kernel_function(name="audit_status", description="Return active dossier and pipeline metadata.")
            def audit_status(self, target_dossier: str = dossier_id) -> str:
                return f"OmniAudit deterministic pipeline active for {target_dossier}"

        sk_plugins = {"omniaudit": AuditKernelPlugin()}

    orchestrator = AuditOrchestrator(
        [
            DocumentAnalystAgent(),
            ReconciliationAgent(tolerances=tolerances, registry=registry, settings=settings),
            ContractAuditorAgent(contract_client or MockContractClient()),
            SynthesisAgent(llm_client or FakeLLMClient()),
        ],
        kernel=kernel,
        sk_plugins=sk_plugins,
    )
    final_state = orchestrator.run(initial)
    findings = final_state.reconciliation_result.findings if final_state.reconciliation_result else []
    evidence = aggregate_evidence(findings)
    routing = assess_risk_and_routing(final_state)
    return WorkflowOutput(state=final_state, evidence=evidence, review_routing=routing)
