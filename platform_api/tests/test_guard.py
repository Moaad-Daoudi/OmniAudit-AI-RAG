"""Ce que l'API garantit à chaque requête, quelle que soit la route."""

import asyncio
import os

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from platform_api import services, views
from platform_api.guard import Attempts, busy
from platform_api.main import create_app
from platform_api.models import Dossier, Report, Role, User


@pytest.fixture
def app(seeded, monkeypatch):
    monkeypatch.setenv("PLATFORM_NO_AUTH", "1")
    return create_app(seeded)


def send(app, method, path, client=("127.0.0.1", 1), **kwargs):
    async def run():
        transport = httpx.ASGITransport(
            app=app, client=client, raise_app_exceptions=False
        )
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as http:
            return await http.request(method, path, **kwargs)

    return asyncio.run(run())


def test_chaque_reponse_est_tracable(app):
    first = send(app, "GET", "/api/v1/dossiers")
    second = send(
        app, "GET", "/api/v1/dossiers", headers={"X-Request-ID": "suivi-0001"}
    )
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
    assert second.headers["X-Request-ID"] == "suivi-0001"
    assert first.headers["X-Content-Type-Options"] == "nosniff"
    forged = send(app, "GET", "/api/v1/dossiers", headers={"X-Request-ID": "a\tb"})
    assert forged.headers["X-Request-ID"] != "a\tb"


def test_une_erreur_imprevue_reste_lisible_et_discrete(app, monkeypatch):
    def broken(*_):
        raise RuntimeError("montant secret 12 500")

    monkeypatch.setattr(views, "summaries", broken)
    response = send(app, "GET", "/api/v1/dossiers")
    assert response.status_code == 500 and response.json()["code"] == "erreur_interne"
    assert response.headers["X-Request-ID"] in response.json()["message"]
    assert "secret" not in response.text


def test_les_champs_fautifs_sont_nommes_sans_leur_contenu(app):
    response = send(
        app, "POST", "/api/v1/dossiers", json={"fournisseur": "", "contrat": "a b"}
    )
    assert response.status_code == 422
    assert response.json()["champs"] == ["fournisseur", "contrat"]
    assert "a b" not in response.text


def test_les_essais_de_connexion_sont_limites(app):
    def login(password):
        body = {"email": "analyste@omniaudit.local", "password": password}
        return send(app, "POST", "/auth/login", json=body).status_code

    right = os.environ["PLATFORM_SEED_PASSWORD"]
    assert [login("faux") for _ in range(4)] == [401] * 4
    assert login(right) == 200  # une réussite remet le compte à zéro
    assert [login("faux") for _ in range(5)] == [401] * 5
    assert login(right) == 429
    body = {"email": "analyste@omniaudit.local", "password": right}
    refused = send(app, "POST", "/auth/login", json=body)
    assert 0 < int(refused.headers["Retry-After"]) <= 300
    other = {"email": "admin@omniaudit.local", "password": right}
    assert send(app, "POST", "/auth/login", json=other).status_code == 200


def test_un_compte_bloque_est_libere_apres_le_delai():
    now = [0.0]
    attempts = Attempts(limit=2, period=60, clock=lambda: now[0])
    attempts.failed("a")
    now[0] = 30
    attempts.failed("a")
    assert attempts.wait("a") == 31 and attempts.wait("b") == 0
    now[0] = 60
    assert attempts.wait("a") == 0


def test_sans_mot_de_passe_seulement_depuis_ce_poste(app):
    assert send(app, "GET", "/api/v1/dossiers").status_code == 200
    away = send(app, "GET", "/api/v1/dossiers", client=("192.168.1.20", 1))
    assert away.status_code == 401


def test_dossier_occupe():
    class Held(Exception):
        sqlstate = "55P03"

    assert busy(sa.exc.OperationalError("SELECT", {}, Held()))
    assert not busy(sa.exc.OperationalError("SELECT", {}, Exception()))


def test_la_liste_ne_fait_pas_une_requete_par_dossier(app, seeded):
    with Session(seeded) as db, db.begin():
        users = {u.role: u.id for u in db.scalars(sa.select(User))}
        for n in range(12):
            d = Dossier(
                fournisseur=f"F{n}",
                auteur_id=users[Role.ANALYSTE],
                affectation_id=users[Role.APPROBATEUR],
            )
            db.add(d)
            db.flush()
            for version, risk in ((1, "low"), (2, "high")):
                report = {"risk_level": risk, "findings": []}
                db.add(
                    Report(
                        dossier_id=d.id,
                        version=version,
                        rapport=report,
                        rules_version="1",
                        model="m",
                    )
                )
    count = []
    sa.event.listen(seeded, "before_cursor_execute", lambda *a: count.append(a[2]))
    result = send(app, "GET", "/api/v1/dossiers?page_size=100").json()
    assert result["total"] == 12
    assert {(r["version"], r["risk"]) for r in result["items"]} == {(2, "high")}
    assert len(count) <= 4, count


def test_un_seul_nouvel_essai_et_seulement_sans_connexion(monkeypatch):
    calls = []

    def request(error):
        def run(method, url, **_):
            calls.append(url)
            if len(calls) == 1:
                raise error
            return httpx.Response(200, request=httpx.Request(method, url), json={})

        return run

    monkeypatch.setattr(services, "RETRY_S", 0)
    monkeypatch.setattr(httpx, "request", request(httpx.ConnectError("x")))
    assert services.call("RAG_SERVICE", 8000, "/a") == {} and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(httpx, "request", request(httpx.ReadTimeout("x")))
    with pytest.raises(services.Failure, match="temps prévu"):
        services.call("RAG_SERVICE", 8000, "/a")
    assert len(calls) == 1


def test_le_contrat_de_l_api_est_publie(app):
    schema = send(app, "GET", "/api/v1/openapi.json").json()
    assert schema["info"]["title"] == "Trivium AI"
    assert "/api/v1/dossiers/{uid}/rapprochements" in schema["paths"]
    assert send(app, "GET", "/docs").status_code == 404


def test_la_sante_couvre_la_base_et_le_stockage(app, monkeypatch, tmp_path):
    monkeypatch.setenv("PLATFORM_STORAGE_DIR", str(tmp_path / "pieces"))
    state = send(app, "GET", "/api/v1/sante").json()
    assert state["base"]["disponible"] and state["stockage"]["disponible"]
    assert state["stockage"]["libre_go"] > 0
