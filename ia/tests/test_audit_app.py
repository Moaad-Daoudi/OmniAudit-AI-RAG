"""La route de l'agent remplace bien celle des étapes fixes, sans changer d'adresse."""

import pytest

pytest.importorskip("langgraph", reason="agent : reconciliation_service\\.venv, ia/requirements.txt")

from fastapi.testclient import TestClient

from ia import agent, audit_app
from ia.tests.test_agent import PENALTY, RECEIPT, SEARCH, Fixed, Script, Search, end
from reconciliation_service.app.agents.llm_client import FakeLLMClient
from reconciliation_service.app.api.routes import ReconcileRequest, ServiceState
from reconciliation_service.app.main import create_app


@pytest.fixture
def client(monkeypatch):
    script = Script([SEARCH], [PENALTY, RECEIPT], [end("penalite_due", "Pénalité de 4 %.")])
    monkeypatch.setattr(agent, "OllamaChat", lambda *_: script)
    monkeypatch.setattr("ia.agent_tools.HttpContractSearch", lambda *_: Search())
    monkeypatch.setattr("ia.agent_tools.HttpPageReader", lambda *_: type("P", (), {"text": lambda *_: "Bon"})())
    monkeypatch.setattr(Search, "search", lambda self, _id, _q: self.clauses)
    state = ServiceState(contract_client=Fixed(), llm_client=FakeLLMClient())
    app = create_app(state)
    audit_app.use_agent(app, state)
    return TestClient(app)


def payload():
    from evaluation.compare_agent import build

    case = {"id": "T", "reference": "R", "designation": "P", "commande": 10, "recu": 10, "qte_facturee": 10,
            "prix": "1.00", "prix_facture": "1.00", "retard": 8}  # fmt: skip
    data = build(case, "Atlas Composants SA")
    data.pop("texts")
    return ReconcileRequest(**data).model_dump(mode="json")


def test_rapport_avec_le_chemin_de_l_agent(client):
    report = client.post("/reconcile", json=payload()).json()
    assert [s["outil"] for s in report["investigations"][0]["steps"]] == [
        "chercher_clause",
        "recalculer_ecart",
        "relire_piece",
    ]
    assert report["contract_penalties"]["D-001"]["computed_penalty_percent"] == "4.00"
    assert client.get("/reconcile/T").json()["functional_status"] == report["functional_status"]


def test_fournisseur_jamais_vu(client):
    """Le contrat joint au dossier est consulté, même si le fournisseur n'est dans aucune liste."""
    data = payload()
    for piece in (data["purchase_order"], *data["goods_received_notes"], *data["invoices"]):
        supplier = piece["document"]["supplier"]
        supplier["name"]["value"], supplier["tax_id"]["value"] = "Entreprise Nouvelle", "000999888777666"
    assert client.post("/reconcile", json=data).json()["investigations"] == []
    report = client.post("/reconcile", json=data | {"contract_id": "CTR-NEUF"}).json()
    assert report["contract_id"] == "CTR-NEUF" and report["investigations"]
    assert report["contract_penalties"]["D-001"]["computed_penalty_percent"] == "4.00"


def test_la_cle_reste_exigee(client, monkeypatch):
    monkeypatch.setenv("RECON_API_KEY", "essai")
    assert client.post("/reconcile", json=payload()).status_code == 401


def test_retour_aux_etapes_fixes_sur_demande(monkeypatch):
    monkeypatch.setenv("TRIVIUM_AGENT", "0")
    assert not audit_app.agent_wanted()


@pytest.mark.parametrize(
    ("answer", "expected"),
    [({"capabilities": ["completion"]}, False), ({"capabilities": ["completion", "tools"]}, True), ({}, True)],
)
def test_modele_sans_outils(monkeypatch, answer, expected):
    monkeypatch.setattr(audit_app, "call_json", lambda *_, **__: answer)
    assert audit_app.calls_tools("http://ollama", "m") is expected
