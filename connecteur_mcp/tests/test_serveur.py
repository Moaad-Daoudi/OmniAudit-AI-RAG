"""Le connecteur vu par un vrai client MCP, face à une fausse plateforme HTTP."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from mcp import Client

from connecteur_mcp.serveur import serveur

FICHE = {
    "id": "d1", "supplier": "Atlas", "contrat": "CTR-1", "status": "Écart non justifié détecté", "risk": "high",
    "amount": 296850, "devise": "EUR", "date": "2026-12-23", "obsolete": False, "version": 2,
}  # fmt: skip
RAPPORT = {
    "risk_level": "high",
    "limitations": ["Une réserve."],
    "contract_penalties": {"D-1": {"formule": "Hausse de 5,04 % pour 3 % autorisés"}},
    "findings": [
        {
            "discrepancy_id": "D-1",
            "type": "price_variance",
            "line_reference": "ROUL-6204",
            "deltas": {"delta_percent": "5.04"},
            "contract_analysis": {
                "status": "contradicted_by_clause",
                "reasoning_summary": "Le plafond est dépassé.",
                "citations": [{"clause_number": "4.2", "page": 2, "quote": "Plafond de 3 %.", "final_score": 0.5}],
            },
        }
    ],
}
REPONSE = {
    "trouve": True,
    "reponse": "3 %.",
    "sources": [{"titre": "Contrat CTR-1, article 4.2", "extraits": ["Plafond de 3 %."]}],
    "etapes": [{"outil": "chercher_clause", "refus": False}, {"outil": "controler", "refus": True}],
}


@pytest.fixture
def plateforme(monkeypatch):
    """Répond comme la plateforme et garde ce qu'elle a reçu."""
    recu, etat = [], {"fiche": FICHE}

    class Fausse(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def repondre(self):
            taille = int(self.headers.get("Content-Length") or 0)
            corps = json.loads(self.rfile.read(taille)) if taille else None
            recu.append((self.command, self.path, dict(self.headers), corps))
            chemin = self.path.removeprefix("/api/v1")
            trouve = {
                "/dossiers?page=1&page_size=100&fournisseur=Atlas": {"total": 1, "items": [FICHE]},
                "/dossiers/d1": etat["fiche"],
                "/dossiers/d1/rapport?version=2": RAPPORT,
                "/dossiers/d1/precedents": {"examines": 0, "precedents": []},
                "/contrats": [{"id": "CTR-1", "fournisseur": "Atlas", "document_id": "x", "nom": "c.pdf"}],
                "/assistant": REPONSE,
                "/qualite": {"agent": None},
            }.get(chemin)
            self.send_response(200 if trouve is not None else 404)
            self.end_headers()
            self.wfile.write(json.dumps(trouve if trouve is not None else {"message": "Dossier introuvable."}).encode())

        do_GET = do_POST = repondre

    http = ThreadingHTTPServer(("127.0.0.1", 0), Fausse)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    monkeypatch.setenv("TRIVIUM_URL", f"http://127.0.0.1:{http.server_port}")
    monkeypatch.delenv("TRIVIUM_JETON", raising=False)
    yield recu, etat
    http.shutdown()


def client(action):
    async def run():
        async with Client(serveur) as c:
            return await action(c)

    return asyncio.run(run())


def outil(nom, **arguments):
    r = client(lambda c: c.call_tool(nom, arguments))
    return r.is_error, r.content[0].text if r.is_error else json.loads(r.content[0].text)


def test_aucun_outil_n_ecrit_ni_ne_decide():
    outils = client(lambda c: c.list_tools()).tools
    assert {o.name for o in outils} == {
        "lister_dossiers", "lire_audit", "decisions_semblables", "lister_contrats", "interroger",
    }  # fmt: skip
    assert all(o.description and not o.annotations.destructive_hint for o in outils)
    # Poser une question laisse une ligne au journal : c'est la seule écriture.
    assert [o.name for o in outils if not o.annotations.read_only_hint] == ["interroger"]


def test_les_dossiers_et_l_audit_avec_l_article_exact(plateforme):
    erreur, liste = outil("lister_dossiers", fournisseur="Atlas")
    assert not erreur and liste["dossiers"][0]["montant_ht"] == "2968.50 EUR"
    erreur, audit = outil("lire_audit", dossier="d1")
    ecart = audit["ecarts"][0]
    assert not erreur and ecart["contrat"] == "non admis par le contrat"
    assert ecart["articles"] == [{"article": "4.2", "page": 2, "texte": "Plafond de 3 %."}]
    assert ecart["calcul"] == "Hausse de 5,04 % pour 3 % autorisés"
    assert plateforme[0][0][2]["X-Demo-Role"] == "analyste"


def test_un_audit_depasse_n_est_pas_montre(plateforme):
    plateforme[1]["fiche"] = {**FICHE, "obsolete": True}
    _, audit = outil("lire_audit", dossier="d1")
    assert "ecarts" not in audit and "aucun audit à jour" in audit["audit"]


def test_la_question_part_avec_sa_portee_et_revient_avec_ses_preuves(plateforme):
    erreur, reponse = outil("interroger", question="Quel plafond ?", contrat="CTR-1")
    assert not erreur and reponse["preuves"][0]["phrases"] == ["Plafond de 3 %."]
    assert reponse["outils_utilises"] == ["chercher_clause"]
    assert plateforme[0][-1][3] == {"question": "Quel plafond ?", "dossier": None, "contrat": "CTR-1"}


def test_les_refus_sont_lisibles(plateforme, monkeypatch):
    assert outil("lire_audit", dossier="../utilisateurs") == (
        True,
        "Error executing tool lire_audit: Dossier introuvable.",
    )
    assert plateforme[0][-1][1] == "/api/v1/dossiers/..%2Futilisateurs"
    monkeypatch.setenv("TRIVIUM_URL", "http://exemple.test")
    erreur, message = outil("lister_contrats")
    assert erreur and "https" in message
    monkeypatch.setenv("TRIVIUM_URL", "http://127.0.0.1:9")
    erreur, message = outil("lister_contrats")
    assert erreur and "ne répond pas" in message


def test_la_ressource_et_la_consigne(plateforme):
    assert json.loads(client(lambda c: c.read_resource("trivium://qualite")).contents[0].text) == {"agent": None}
    texte = client(lambda c: c.get_prompt("preparer_revue", {"dossier": "d1"})).messages[0].content.text
    assert "lire_audit" in texte and "décision revient à l'approbateur" in texte
