"""L'assistant côté plateforme : droits, preuves placées dans le PDF, journal et pannes."""

import copy

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_api import services
from platform_api.assistant import perimeter
from platform_api.models import Dossier, Role, User
from platform_api.tests.test_questions import contract  # noqa: F401
from platform_api.tests.test_workflow import (  # noqa: F401
    api,
    dossier,
    upload,
    upstream,
)

ANSWER = {
    "question": "Quel délai ?",
    "trouve": True,
    "reponse": "45 jours.",
    "motif": None,
    "sources": [
        {
            "id": "S1",
            "genre": "contrat",
            "titre": "Contrat CTR-FR-001, article 5.1, page 1",
            "texte": "5.1 Délai",
            "extraits": ["Les factures sont payables à 45 jours."],
            "piece_id": None,
            "page": 1,
        }
    ],
    "consultees": [],
    "courrier": None,
    "etapes": [],
    "modele": "qwen2.5:7b",
    "duree_ms": 1200,
}
ZONE = {"left": 10.0, "top": 20.0, "width": 30.0, "height": 2.0}


@pytest.fixture
def service(monkeypatch):
    """Remplace le service de l'assistant et garde ce que la plateforme lui envoie."""
    sent = []

    def call(name, port, path, **kw):
        if path == "/position":
            return {"page": 2, "zones": [ZONE]}
        assert (name, path, kw["key"]) == (
            "RECONCILIATION",
            "/assistant",
            "RECON_API_KEY",
        )
        sent.append(kw["json"])
        answer = copy.deepcopy(ANSWER)
        known = kw["json"]["perimetre"]["contrats"]
        answer["sources"][0]["piece_id"] = known[0]["piece_id"] if known else "autre"
        return answer

    monkeypatch.setattr(services, "call", call)
    return sent


def test_reponse_avec_preuve_et_journal(api, dossier, contract, service):  # noqa: F811
    uid = dossier.split("/")[1]
    found = api("assistant", {"question": " Quel délai ? ", "dossier": uid})
    assert found["sources"][0]["page"] == 2 and found["sources"][0]["zones"] == [ZONE]
    scope = service[0]["perimetre"]
    assert service[0]["question"] == "Quel délai ?" and scope["dossier"] == uid
    assert [d["id"] for d in scope["dossiers"]] == [uid]
    assert [c["id"] for c in scope["contrats"]] == ["CTR-FR-001"]
    line = api("journal?categorie=assistant")["items"][0]
    assert line["details"]["question"] == "Quel délai ?"
    assert line["details"]["sources"] == [ANSWER["sources"][0]["titre"]]
    # Poser une question n'est pas une étape du dossier.
    assert api(dossier + "/statut")["avancement"]["etape"] == "import"


def test_chacun_ses_dossiers(api, dossier, contract, service, seeded):  # noqa: F811
    """L'approbateur affecté voit le dossier ; une fois réaffecté, il n'en reste aucune trace."""
    uid = dossier.split("/")[1]
    ask = {"question": "Quel délai ?"}
    api("assistant", ask, role="approbateur")
    assert len(service[-1]["perimetre"]["dossiers"]) == 1
    with Session(seeded) as db:
        case = db.get(Dossier, uid)
        case.affectation_id = db.scalar(select(User.id).where(User.role == Role.ADMIN))
        db.commit()
    api("assistant", ask, role="approbateur")
    scope = service[-1]["perimetre"]
    assert scope["dossiers"] == [] and scope["contrats"] == []
    api("assistant", ask | {"dossier": uid}, role="approbateur", expected=404)
    api("assistant", ask | {"contrat": "CTR-FR-001"}, role="approbateur", expected=404)
    api("assistant", ask, role="admin")
    assert len(service[-1]["perimetre"]["dossiers"]) == 1


def test_rapport_perime(api, dossier, upstream, seeded):  # noqa: F811
    """Un rapport dépassé ne vaut plus preuve : ses écarts ne sont pas transmis."""

    def seen():
        with Session(seeded) as db:
            user = db.scalar(select(User).where(User.role == Role.ANALYSTE))
            return perimeter(db, user, {}).dossiers[0]

    invoice = {
        "document_type": "invoice",
        "document": {"invoice_number": {"value": "FA-1", "status": "uncertain"}},
        "issues": [],
    }
    for kind in services.TYPES[1:3]:
        upload(api, dossier, upstream, kind)
    sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
    upload(api, dossier, upstream, "contract", pdf=sample)
    upload(api, dossier, upstream, "invoice", invoice)
    assert not seen().audite and seen().nom == "FA-1"
    assert seen().piece("facture").a_verifier == ["Facture n°"]
    api(dossier + "/rapprochements", {})
    review = {
        "decision": "rejeter",
        "motif": "Prix",
        "version": 1,
        "idempotency_key": "a",
    }
    api(dossier + "/decisions", review, "approbateur")
    fresh = seen()
    assert fresh.audite and [e.type for e in fresh.ecarts] == ["price_variance"]
    assert fresh.risque == "high" and fresh.decisions[0].motif == "Prix"
    upload(api, dossier, upstream, "invoice", invoice)
    assert seen().perime and not seen().audite and seen().ecarts == []


def test_demande_invalide_et_panne(api, dossier, contract, upstream):  # noqa: F811
    api("assistant", {"question": "a"}, expected=422)
    api("assistant", {"question": "Quel délai ?", "role": "admin"}, expected=422)
    before = api(dossier)["status"]
    upstream["down"] = True
    api("assistant", {"question": "Quel délai ?"}, expected=502)
    assert api(dossier)["status"] == before


def test_reponse_hors_format(api, dossier, contract, monkeypatch):  # noqa: F811
    monkeypatch.setattr(services, "call", lambda *_, **__: {"trouve": True})
    api("assistant", {"question": "Quel délai ?"}, expected=502)
