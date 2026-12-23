"""reconciliation_service avec l'agent d'audit, l'assistant, la synthèse contrôlée et l'état réel des modèles.

L'agent remplace l'étape A3 quand les vrais modèles sont actifs, que LangGraph est installé
(``ia/requirements.txt``) et que le modèle sait appeler des outils. ``TRIVIUM_AGENT=0`` revient aux étapes fixes.
"""

import importlib.util
import logging
import os
import urllib.error

from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field

from ia.agent_tools import call_json
from ia.checked_llm import CheckedOllamaClient
from ia.contract_client import TranslatedContractClient
from reconciliation_service.app.api.routes import (
    ReconcileRequest,
    ServiceState,
    _require_api_key,
)
from reconciliation_service.app.clients.supplier_map import (
    DEFAULT_SUPPLIER_REGISTRY,
    SupplierRecord,
    SupplierRegistry,
)
from reconciliation_service.app.config import Settings
from reconciliation_service.app.main import create_app
from reconciliation_service.app.reporting.dispute_draft import build_dispute_letter
from reconciliation_service.app.reporting.report_builder import (
    AuditReport,
    build_audit_report,
)

logger = logging.getLogger(__name__)


def agent_wanted() -> bool:
    return os.getenv("TRIVIUM_AGENT", "1").strip() != "0" and importlib.util.find_spec("langgraph") is not None


def calls_tools(ollama_url: str, model: str) -> bool:
    """Certains modèles (phi3.5) ne savent pas appeler un outil. Ollama muet : on garde l'agent, qui a son repli."""
    try:
        found = call_json(f"{ollama_url.rstrip('/')}/api/show", {"model": model}, timeout=5)
    except (urllib.error.URLError, TimeoutError, ValueError):
        return True
    return "tools" in found.get("capabilities", ["tools"])


def build_state() -> ServiceState:
    profile = os.getenv("RECON_PROFILE", "local").strip().lower()
    settings = Settings()
    if profile != "production":
        return ServiceState(profile=profile, settings=settings)
    return ServiceState(
        profile=profile,
        settings=settings,
        contract_client=TranslatedContractClient(settings.rag_service_url),
        llm_client=CheckedOllamaClient(settings.ollama_url, settings.ollama_model),
    )


class DossierRegistry(SupplierRegistry):
    """Le contrat contrôlé est celui joint au dossier. Un fournisseur jamais vu est donc contrôlé comme les autres."""

    def __init__(self, contract_id: str) -> None:
        super().__init__()
        self.contract_id = contract_id

    def resolve(self, name: str | None, ice: str | None = None) -> SupplierRecord:
        known = DEFAULT_SUPPLIER_REGISTRY.resolve(name, ice)
        supplier = known.supplier_id if known else (ice or name or "inconnu").strip()
        return SupplierRecord(supplier_id=supplier, contract_id=self.contract_id)


class DossierRequest(ReconcileRequest):
    contract_id: str | None = None


def use_agent(app: FastAPI, state: ServiceState) -> None:
    """Même adresse et même rapport que ``POST /reconcile``, avec le chemin suivi par l'agent en plus."""
    from ia.agent import (
        ContractInvestigator,
        Investigation,
        OllamaChat,
        run_agent_workflow,
    )
    from ia.agent_tools import HttpContractSearch, HttpPageReader

    class AgentReport(AuditReport):
        investigations: list[Investigation] = Field(default_factory=list)

    settings = state.settings
    chat = OllamaChat(settings.ollama_url, settings.ollama_model)
    search, pages = HttpContractSearch(settings.rag_service_url), HttpPageReader(settings.doc_service_url)

    def reconcile(payload: DossierRequest) -> AgentReport:
        investigator = ContractInvestigator(chat, search, pages, state.contract_client)
        workflow = run_agent_workflow(
            **{name: getattr(payload, name) for name in ReconcileRequest.model_fields},
            investigator=investigator,
            llm_client=state.llm_client,
            settings=settings,
            registry=DossierRegistry(payload.contract_id) if payload.contract_id else DEFAULT_SUPPLIER_REGISTRY,
        )
        report = build_audit_report(workflow, model_info=state.llm_client.model_label)
        report.draft_dispute = build_dispute_letter(report)
        state.reports[payload.dossier_id] = report
        return AgentReport(**report.model_dump(), investigations=investigator.investigations)

    # FastAPI répond avec la première route qui convient : celle de l'agent passe devant.
    app.add_api_route(
        "/reconcile", reconcile, methods=["POST"], dependencies=[Depends(_require_api_key)], include_in_schema=False
    )
    app.router.routes.insert(0, app.router.routes.pop())


def use_assistant(app: FastAPI, state: ServiceState) -> None:
    """``POST /assistant`` : une question et ce que la personne a le droit de voir, une réponse et ses preuves."""
    from ia.agent_tools import HttpPageReader
    from ia.assistant import Assistant, Demande, OllamaAssistant, Reponse
    from ia.assistant_tools import HttpPassageSearch

    settings = state.settings
    assistant = Assistant(
        OllamaAssistant(settings.ollama_url, settings.ollama_model),
        HttpPassageSearch(settings.rag_service_url),
        HttpPageReader(settings.doc_service_url),
        name=settings.ollama_model,
    )

    @app.post("/assistant", dependencies=[Depends(_require_api_key)])
    def ask(demande: Demande) -> Reponse:
        demande.perimetre.tolerances = {
            k: str(v) for k, v in settings.tolerances.model_dump(mode="json").items() if v is not None
        }
        try:
            return assistant.ask(demande)
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as error:
            logger.warning("assistant unavailable: %s", type(error).__name__)
            raise HTTPException(503, "Le modèle local ou la recherche dans les contrats ne répond pas.") from None


state = build_state()
app = create_app(state)
AGENT = (
    state.profile == "production"
    and agent_wanted()
    and calls_tools(state.settings.ollama_url, state.settings.ollama_model)
)
if AGENT:
    use_agent(app, state)
    use_assistant(app, state)


@app.get("/ia")
def ia() -> dict:
    real = state.profile == "production"
    return {
        "mode": "reelle" if real else "simulee",
        "modele": state.settings.ollama_model if real else None,
        "agent": AGENT,
        "tolerances": state.settings.tolerances.model_dump(mode="json"),
    }
