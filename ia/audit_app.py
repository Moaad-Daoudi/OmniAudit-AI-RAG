"""reconciliation_service avec la synthèse contrôlée et l'état réel des modèles et des seuils."""

import os

from reconciliation_service.app.api.routes import ServiceState
from reconciliation_service.app.config import Settings
from reconciliation_service.app.main import create_app

from ia.checked_llm import CheckedOllamaClient
from ia.contract_client import TranslatedContractClient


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


state = build_state()
app = create_app(state)


@app.get("/ia")
def ia() -> dict:
    real = state.profile == "production"
    return {
        "mode": "reelle" if real else "simulee",
        "modele": state.settings.ollama_model if real else None,
        "tolerances": state.settings.tolerances.model_dump(mode="json"),
    }
