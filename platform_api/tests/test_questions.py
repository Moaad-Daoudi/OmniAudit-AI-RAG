"""Question posée à un contrat : réponse citée, refus clair, droits et pannes."""

import pytest

from platform_api import services
from platform_api.tests.test_workflow import (  # noqa: F401
    api,
    dossier,
    upload,
    upstream,
)

CITATION = {
    "clause_number": "5.1",
    "page": 1,
    "quote": "Les factures sont payables à 45 jours.",
}


@pytest.fixture
def contract(api, dossier, upstream):  # noqa: F811
    sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
    upload(api, dossier, upstream, "contract", pdf=sample)
    return "contrats/CTR-FR-001/questions"


def answers(monkeypatch, position=None, **changes):
    """Remplace le service contrats ; la réponse simulée respecte son vrai format."""

    def call(service, port, path, **kw):
        if path == "/position":
            if position is None:
                raise services.Failure("panne")
            return position
        assert path == "/contracts/CTR-FR-001/ask"
        assert kw["json"] == {"question": "Quel délai ?"}
        return {
            "answer": "45 jours.",
            "evidence_found": True,
            "citations": [CITATION, CITATION],
            "model_info": {"llm": "qwen2.5:7b"},
            **changes,
        }

    monkeypatch.setattr(services, "call", call)


def test_reponse_citee(api, contract, monkeypatch):  # noqa: F811
    zone = {"left": 10.0, "top": 20.0, "width": 30.0, "height": 2.0}
    answers(monkeypatch, {"page": 2, "zones": [zone]})
    found = api(contract, {"question": "  Quel délai ? "})
    assert found["trouve"] and found["reponse"] == "45 jours."
    # Une citation répétée n'est montrée qu'une fois, à la page où elle est vraiment imprimée.
    assert found["citations"] == [
        {"article": "5.1", "extrait": CITATION["quote"], "page": 2, "zones": [zone]}
    ]
    listed = api("contrats")
    assert [c["id"] for c in listed] == ["CTR-FR-001"]
    assert listed[0]["document_id"] == found["document_id"]


def test_sans_position_la_page_reste(api, contract, monkeypatch):  # noqa: F811
    answers(monkeypatch)
    citation = api(contract, {"question": "Quel délai ?"})["citations"][0]
    assert citation["page"] == 1 and citation["zones"] == []


def test_contrat_muet(api, contract, monkeypatch):  # noqa: F811
    answers(monkeypatch, evidence_found=False, citations=[])
    found = api(contract, {"question": "Quel délai ?"})
    assert not found["trouve"] and found["reponse"] is None and not found["citations"]


def test_refus_et_panne(api, dossier, contract, upstream):  # noqa: F811
    api("contrats/INCONNU/questions", {"question": "Quel délai ?"}, expected=404)
    api(contract, {"question": " a "}, expected=422)
    before = api(dossier)["status"]
    upstream["down"] = True
    api(contract, {"question": "Quel délai ?"}, expected=502)
    assert api(dossier)["status"] == before
