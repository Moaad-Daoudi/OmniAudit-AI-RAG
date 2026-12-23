import urllib.error
from decimal import Decimal

import pytest

from ia.checked_llm import (
    CheckedOllamaClient,
    misplaced_amounts,
    misplaced_articles,
    name_duplicates,
    numbers,
    tidy,
    unsupported_numbers,
)

PROMPT = (
    "Dossier: DOS-7\n<UNTRUSTED_DATA>\n"
    "- D-001 [price_variance | high] Prix facturé 1234.50 au lieu de 1200.00. | deltas={'delta_percent': '2.88'} | contract=none\n"
    "- D-002 [late_delivery | low] Livré le 2026-03-15. | deltas={'delay_days': '6'} | contract=none\n"
    "</UNTRUSTED_DATA>"
)
GOOD = "Deux écarts : le prix facturé est 1 234,50 au lieu de 1 200,00 (2,88 %) et 6 jours de retard. Validation humaine requise."
BAD = "Le surcoût total est de 34,50."


def client(monkeypatch, *replies):
    pending = list(replies)
    llm = CheckedOllamaClient(model="qwen3:8b")

    def chat(*_):
        reply = pending.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(llm, "_chat", chat)
    return llm, pending


@pytest.mark.parametrize("text", ["1 234,50", "1\u202f234,50", "1,234.50", "1234.5"])
def test_formats_name_the_same_number(text):
    assert numbers(text) == {Decimal("1234.5")}


def test_numbers_from_the_data_are_accepted():
    assert unsupported_numbers(GOOD, PROMPT) == set()
    assert unsupported_numbers("Livré le 15/03/2026, 2 écarts.", PROMPT) == set()


def test_a_computed_amount_is_reported():
    assert unsupported_numbers(BAD, PROMPT) == {Decimal("34.5")}


def test_a_correct_summary_is_returned_as_is(monkeypatch):
    llm, _ = client(monkeypatch, GOOD)
    assert llm.generate("s", PROMPT) == GOOD


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Hausse de 5.04% pour 3% admis.", "Hausse de 5,04 % pour 3 % admis."),
        ("Selon la clause 4,2 (page 2), ce écart est admis.", "Selon la clause 4.2 (page 2), cet écart est admis."),
        ("L'article 4.2 fixe 12,50 et 5,04 %.", "L'article 4.2 fixe 12,50 et 5,04 %."),
        ("Les articles 4, 5 et 6.", "Les articles 4, 5 et 6."),
        ("Impact de 120.00 le 2026-11-28.", "Impact de 120,00 le 28/11/2026."),
        ("La facture FA-2026-0342, article 4.10.", "La facture FA-2026-0342, article 4.10."),
        (
            "Le dossier contient quatre écart majeurs. Ce écart compte.",
            "Le dossier contient quatre écarts majeurs. Cet écart compte.",
        ),
        ("Tous ces écart dépassent l'quantité admise.", "Tous ces écarts dépassent la quantité admise."),
    ],
)
def test_numbers_and_clauses_are_written_in_french(raw, clean):
    assert tidy(raw) == clean


def test_an_invented_amount_is_asked_again_then_dropped(monkeypatch):
    llm, _ = client(monkeypatch, BAD, GOOD)
    assert llm.generate("s", PROMPT) == GOOD
    llm, pending = client(monkeypatch, BAD, BAD)
    text = llm.generate("s", PROMPT)
    assert not pending and "34,50" not in text
    assert text.startswith("Résumé établi sans modèle") and "Prix facturé 1234.50" in text


def test_an_article_stays_with_its_own_finding():
    prompt = (
        "- D-002 [quantity_over_po | high] Line JOINT-T40: invoiced 110.\n"
        "- D-003 [late_delivery | medium] Delivery 5 day(s) late."
    )
    assert misplaced_articles("D-002 concerne JOINT-T40. D-003 est un retard de 5 jours.", prompt) == set()
    assert misplaced_articles("D-002 et D-003 touchent JOINT-T40.", prompt) == set()
    assert misplaced_articles("D-003 est un retard de 5 jours pour JOINT-T40.", prompt) == {"JOINT-T40"}


def test_a_duplicate_invoice_carries_no_other_amount():
    raw = (
        "- D-001 [duplicate_invoice | critical] Exact duplicate invoice FA-7 (uuid-1) collides with uuid-2. | "
        "deltas={'invoice_number': 'FA-7', 'document_id': 'uuid-1', 'colliding_document_id': 'uuid-2'} | contract=none\n"
        "- D-002 [price_variance | high] Line ROUL-62: impact 120.00."
    )
    prompt = name_duplicates(raw)
    assert "uuid" not in prompt and "La facture n° FA-7 a déjà été reçue" in prompt and "D-002" in prompt
    assert misplaced_amounts("La facture FA-7 est en double, avec un écart de 120,00.", prompt) == {Decimal("1.2E+2")}
    assert misplaced_amounts("La facture FA-7 est en double. ROUL-62 a un impact de 120,00.", prompt) == set()
    assert misplaced_amounts("La facture FA-7 est en double et ROUL-62 pèse 120,00.", prompt) == set()


def test_the_audit_survives_a_stopped_model(monkeypatch):
    llm, _ = client(monkeypatch, urllib.error.URLError("refused"))
    assert "modèle local indisponible" in llm.generate("s", PROMPT)


def test_the_apps_say_when_the_ai_is_simulated(monkeypatch):
    monkeypatch.delenv("RECON_PROFILE", raising=False)
    from ia import audit_app, contract_app

    assert audit_app.ia()["mode"] == "simulee"
    assert contract_app.ia()["mode"] == "simulee"


def test_every_call_uses_the_same_context(monkeypatch):
    """Une taille de contexte différente fait recharger le modèle, une dizaine de secondes à chaque fois."""
    pytest.importorskip("langgraph")
    import io
    import json

    from ia import agent, assistant, checked_llm

    sent = []
    reply = {"message": {"content": "{}"}}
    record = lambda _url, body, **_: sent.append(body) or reply
    monkeypatch.setattr(agent, "call_json", record)
    monkeypatch.setattr(assistant, "call_json", record)

    def urlopen(request, **_):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(checked_llm.urllib.request, "urlopen", urlopen)
    CheckedOllamaClient(model="m")._chat("s", "u")
    agent.OllamaChat("http://o", "m").reply([], [])
    assert len(sent) == 2 and {b["options"]["num_ctx"] for b in sent} == {8192}
