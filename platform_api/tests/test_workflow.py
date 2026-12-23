import asyncio
import hashlib
import json
import os
import subprocess
import tempfile
from copy import deepcopy
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_api import services
from platform_api.main import create_app
from platform_api.models import Dossier, Role, Statut, User
from platform_api.security import token


@pytest.fixture(scope="module")
def real():
    # Les vraies pièces sont lues par doc_service, dans son propre environnement.
    places = ("doc_service/.venv/Scripts/python.exe", "doc_service/.venv/bin/python")
    reader = next((p for p in map(Path, places) if p.exists()), None)
    if reader is None:
        pytest.skip("environnement de doc_service absent")
    return json.loads(
        subprocess.check_output(
            [
                str(reader),
                "-B",
                "-m",
                "platform_api.tests.real_cases",
            ]
        )
    )


@pytest.fixture
def api(seeded, monkeypatch):
    for name in ("MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    app = create_app(seeded)
    with Session(seeded) as db:
        tokens = {
            u.role.value: token(u, app.state.secret) for u in db.scalars(select(User))
        }

    def send(path, body=None, role="analyste", expected=200, **kwargs):
        async def run():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
            ) as client:
                r = await client.request(
                    "POST" if body is not None or kwargs else "GET",
                    path,
                    headers={"Authorization": "Bearer " + tokens[role]},
                    json=body,
                    **kwargs,
                )
                assert r.status_code == expected, (path, r.status_code, r.text[:200])
                return r.json() if "json" in r.headers["content-type"] else r.content

        return asyncio.run(run())

    root = Path("platform_api/storage")
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as directory:
        monkeypatch.setenv("PLATFORM_STORAGE_DIR", directory)
        yield send


@pytest.fixture
def dossier(api):
    return (
        "dossiers/"
        + api(
            "dossiers",
            {"fournisseur": "SUP-001", "contrat": "CTR-FR-001"},
            expected=201,
        )["id"]
    )


@pytest.fixture
def upstream(monkeypatch):
    state = {"calls": []}
    monkeypatch.setattr(services, "RETRY_S", 0)

    def request(method, url, **kw):
        if state.get("down") or url.endswith(state.get("broken", "/none")):
            raise httpx.ConnectError("erreur interne")
        if url.endswith("/extract"):
            data = state["case"]
            data = {**data, "document_id": kw["data"]["document_id"]}
        elif url.endswith("/ingest"):
            assert kw["json"]["source_type"] == "sample"
            data = {"status": "completed", "contract_id": "CTR-FR-001"}
        elif url.endswith("/clauses"):
            data = [{"page_start": 1}]
        else:
            payload = kw["json"]
            state["calls"].append(payload)
            data = {
                "dossier_id": payload["dossier_id"],
                "contract_id": "CTR-FR-001",
                "functional_status": Statut.NON_JUSTIFIE,
                "metadata": {
                    "rules_version": "v1",
                    "tolerance_config": {"model_info": "local"},
                },
                "risk_level": "high",
                "findings": [{"type": "price_variance", "explanation": "=formule"}],
            }
        return httpx.Response(200, request=httpx.Request(method, url), json=data)

    monkeypatch.setattr(httpx, "request", request)
    return state


def upload(api, dossier, state, kind, result=None, pdf=b"%PDF-test", expected=201):
    state["case"] = result or {
        "document_type": kind,
        "document": {"ref": {"value": "A"}},
        "issues": [],
    }
    return api(
        dossier + "/documents",
        files={"file": ("x.pdf", pdf)},
        data={"type_document": kind},
        expected=expected,
    )


def test_parcours(api, dossier, upstream, real, seeded):
    issue, unknown, demo = deepcopy(real)
    issue["document"]["buyer"]["name"]["status"] = "uncertain"
    issue["issues"].append(
        {
            "code": "no_lines",
            "severity": "warning",
            "field_path": None,
            "message": "No lines.",
        }
    )
    assert (
        issue["issues"]
        and unknown["document_type"] == "unknown"
        and unknown["document"] is None
    )
    assert services.adapt(unknown) is None and services.adapt(demo)["issues"] == []
    for kind in services.TYPES[1:3]:
        upload(api, dossier, upstream, kind)
    sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
    assert upload(api, dossier, upstream, "contract")["statut"] == Statut.VERIFIER
    upload(api, dossier, upstream, "contract", pdf=sample)
    assert api("contrats/CTR-FR-001")["clauses"]
    upload(api, dossier, upstream, "invoice", unknown)
    # Une pièce non reconnue bloque : elle reste un avertissement, en clair.
    assert len(api(dossier + "/statut")["avertissements"]) == 1
    run = dossier + "/rapprochements"
    assert api(run, {})["statut"] == Statut.VERIFIER and not upstream["calls"]
    doc = upload(api, dossier, upstream, "invoice", issue)["id"]
    assert api(run, {})["version"] == 1
    assert upstream["calls"][0]["invoices"][0]["issues"] == [
        f"{i['code']}: {i['message']}" for i in issue["issues"]
    ]
    assert api(f"documents/{doc}/extraction")["issues"] == issue["issues"]
    status = api(dossier + "/statut")
    # Les doutes de lecture sont comptés par pièce, pas recopiés un par un.
    assert [a.split(" : ")[1][:12] for a in status["avertissements"]] == [
        "aucune ligne"
    ]
    read = {r["id"]: r for r in status["lecture"]}
    assert len(read) == 4 and read[doc]["lues"] and read[doc]["a_verifier"] == 1
    assert all(r["duree_ms"] >= 0 for r in read.values())
    assert api(f"documents/{doc}/pdf") == b"%PDF-test"
    assert api("dossiers?risque=high&fournisseur=SUP")["total"] == 1
    assert api("fournisseurs")[0]["contrat"] == "CTR-FR-001"
    assert api(dossier + "/export") == api(dossier + "/rapport")
    assert b"'=formule" in api(dossier + "/export?format=csv")
    decide = dossier + "/decisions"
    review = {
        "decision": "demander_verification",
        "motif": "preuve",
        "version": 1,
        "idempotency_key": "abc",
        "corrections": [
            {
                "document_id": doc,
                "field_path": "invoice_number",
                "ancienne": issue["document"]["invoice_number"]["value"],
                "nouvelle": "B",
            }
        ],
    }
    api(decide, review, expected=403)
    api(decide, {**review, "motif": " "}, "approbateur", 422)
    saved = api(decide, review, "approbateur")
    assert saved == api(decide, review, "approbateur")
    api(decide, {**review, "motif": "autre"}, "approbateur", 409)
    assert api(run, {})["version"] == 2
    api(decide, {**review, "idempotency_key": "autre"}, "approbateur", 409)
    assert len(api(dossier + "/historique")["decisions"]) == 1
    assert api("journal?categorie=decision")["total"] == 1
    with Session(seeded) as db, db.begin():
        db.get(Dossier, dossier.split("/")[1]).affectation_id = None
    api(f"documents/{doc}/pdf", role="approbateur", expected=404)
    assert not api("journal", role="approbateur")["total"]


def test_anciennes_factures(api, dossier, upstream):
    """Le service d'audit reçoit les factures déjà vues du même fournisseur, pas les rejetées."""

    def fill(path, value):
        for kind in services.TYPES[1:3]:
            upload(api, path, upstream, kind)
        sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
        upload(api, path, upstream, "contract", pdf=sample)
        for v in ("ancienne version", value):
            invoice = {
                "document_type": "invoice",
                "document": {"ref": {"value": v}},
                "issues": [],
            }
            upload(api, path, upstream, "invoice", invoice)
        api(path + "/rapprochements", {})
        sent = upstream["calls"][-1]["historical_invoices"]
        return [h["document"]["ref"]["value"] for h in sent]

    def new(supplier="SUP-001"):
        body = {"fournisseur": supplier, "contrat": "CTR-FR-001"}
        return "dossiers/" + api("dossiers", body, expected=201)["id"]

    assert fill(dossier, "A") == []
    second = new()
    assert fill(second, "B") == ["A"]
    assert fill(new("SUP-AUTRE"), "C") == []
    refusal = {
        "decision": "rejeter",
        "motif": "à refaire",
        "version": 1,
        "idempotency_key": "r",
    }
    api(second + "/decisions", refusal, "approbateur")
    assert fill(new(), "D") == ["A"]


def test_panne(api, dossier, upstream):
    upstream["down"] = True
    upload(api, dossier, upstream, "invoice", expected=502)
    status = api(dossier + "/statut")
    assert status["statut"] == Statut.ERREUR and "DOC_SERVICE" in status["erreur"]
    assert api("journal?categorie=erreur")["total"] == 1


@pytest.mark.parametrize("endpoint", ["/ingest", "/clauses", "/reconcile"])
def test_service_indisponible(api, dossier, upstream, endpoint):
    upstream["broken"] = endpoint
    sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
    upload(
        api,
        dossier,
        upstream,
        "contract",
        pdf=sample,
        expected=502 if endpoint == "/ingest" else 201,
    )
    if endpoint == "/clauses":
        api("contrats/CTR-FR-001", expected=502)
    elif endpoint == "/reconcile":
        for kind in services.TYPES[:3]:
            upload(api, dossier, upstream, kind)
        api(dossier + "/rapprochements", {}, expected=502)
    status = api(dossier + "/statut")
    if endpoint == "/clauses":  # consulter un contrat ne change pas le dossier
        assert status["statut"] != Statut.ERREUR and not status["erreur"]
        return
    assert status["statut"] == Statut.ERREUR
    assert status["erreur"] and "erreur interne" not in status["erreur"]


def test_remplacement_et_droits(api, dossier, upstream, monkeypatch):
    from platform_api import workflow

    now = workflow.utcnow()
    monkeypatch.setattr(workflow, "utcnow", lambda: now)
    api("dossiers", {"fournisseur": "test"}, "approbateur", 403)
    api(dossier + "/rapprochements", {}, "approbateur", 403)
    sample = (services.SAMPLES / "pdf/contract_fr_001.pdf").read_bytes()
    upload(api, dossier, upstream, "contract", pdf=sample)
    upload(api, dossier, upstream, "contract", pdf=sample + b" ", expected=409)
    for kind in services.TYPES[:3]:
        upload(api, dossier, upstream, kind)
    api(dossier + "/rapprochements", {})
    upload(api, dossier, upstream, "invoice")
    assert api(dossier)["obsolete"] is True
    api(
        dossier + "/decisions",
        {
            "version": 1,
            "motif": "test",
            "decision": "rejeter",
            "idempotency_key": "stale",
        },
        "approbateur",
        409,
    )
    line = api("journal?page_size=1&categorie=import")
    assert line["total"] == 5
    name, person = line["items"][0]["fournisseur"], line["items"][0]["personne"]
    assert name and "@" in person
    for wanted in (f"dossier_id={name[:4].upper()}", f"acteur={person[:5]}"):
        assert api(f"journal?categorie=import&{wanted}")["total"] == 5
    assert not api("journal?dossier_id=%25")["total"]
    assert not api("journal?acteur=personne")["total"]


def test_image_de_page(api, dossier, upstream, monkeypatch):
    doc = upload(api, dossier, upstream, "invoice")["id"]
    asked = []

    def draw(method, url, **kw):
        asked.append(
            (url.rsplit("/", 1)[1], kw["data"]["page"], kw["files"]["file"][1])
        )
        status = 200 if kw["data"]["page"] == "1" else 404
        return httpx.Response(status, content=b"\x89PNG-test")

    monkeypatch.setattr(httpx, "request", draw)
    assert api(f"documents/{doc}/pages/1") == b"\x89PNG-test"
    assert asked == [("page-image", "1", b"%PDF-test")]
    api(f"documents/{doc}/pages/2", expected=404)
    api(f"documents/{doc}/pages/0", expected=404)
    assert len(asked) == 2
    monkeypatch.setattr(
        httpx, "request", lambda *_a, **_k: httpx.Response(200, content=b"<html>")
    )
    api(f"documents/{doc}/pages/1", expected=503)


def test_minio(monkeypatch):
    data = b"%PDF-test"
    digest = hashlib.sha256(data).hexdigest()
    for name in ("MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"):
        monkeypatch.setenv(name, os.urandom(16).hex())

    def put(url, **kw):
        assert kw["content"] == data and url.endswith(digest + ".pdf")
        assert kw["headers"]["Authorization"].startswith("AWS4-HMAC-SHA256")
        return httpx.Response(200, request=httpx.Request("PUT", url))

    def ingest(*args, **kwargs):
        assert kwargs["json"] == {
            "source_type": "minio",
            "source_ref": f"platform/{digest}.pdf",
        }
        return {"contract_id": "test", "status": "completed"}

    monkeypatch.setattr(httpx, "put", put)
    monkeypatch.setattr(services, "call", ingest)
    assert services.ingest("test", data, digest) == "minio"


def test_l_approbateur_se_designe_par_son_adresse(api, seeded):
    with Session(seeded) as db:
        people = {u.role: u.email for u in db.scalars(select(User))}
    body = {"fournisseur": "Atlas", "contrat": "CTR-FR-001"}
    wanted = people[Role.APPROBATEUR].upper()
    assert api("dossiers", {**body, "affectation_id": wanted}, expected=201)["id"]
    api("dossiers", {**body, "affectation_id": people[Role.ANALYSTE]}, expected=422)
