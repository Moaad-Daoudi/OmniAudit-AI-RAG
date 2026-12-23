import asyncio
import os
import secrets
from datetime import timedelta

import httpx
import jwt
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from platform_api.main import create_app
from platform_api.models import AuditLog, Role, User, utcnow

USERS = "/api/v1/utilisateurs"


@pytest.fixture
def request_api(seeded):
    app = create_app(seeded)

    def send(path, token=None, body=None, method="GET"):
        async def run():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                headers = {"Authorization": f"Bearer {token}"} if token else {}
                return await client.request(method, path, json=body, headers=headers)

        return asyncio.run(run())

    return send


def login(send, role, path="/auth/login"):
    response = send(
        path,
        body={
            "email": f"{role}@trivium.local",
            "password": os.environ["PLATFORM_SEED_PASSWORD"],
        },
        method="POST",
    )
    assert response.status_code == 200
    assert response.json()["expires_in"] == 3600
    return response.json()["access_token"]


def test_secret_obligatoire(engine, monkeypatch):
    monkeypatch.delenv("PLATFORM_JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="PLATFORM_JWT_SECRET"):
        create_app(engine)
    monkeypatch.setenv("PLATFORM_JWT_SECRET", secrets.token_hex(4))
    with pytest.raises(RuntimeError, match="32 octets"):
        create_app(engine)


def test_identifiants(request_api):
    bad = secrets.token_urlsafe()
    for email in ("admin@trivium.local", "inconnu@local"):
        response = request_api(
            "/auth/login", body={"email": email, "password": bad}, method="POST"
        )
        assert response.status_code == 401
        assert response.json()["code"] == "identifiants_invalides"
        assert bad not in response.text
    response = request_api(
        "/auth/login", body={"password": bad, "role": "admin"}, method="POST"
    )
    assert response.status_code == 422 and bad not in response.text


def test_jwt(request_api, seeded):
    send = request_api
    token = login(send, "analyste", "/api/v1/auth/login")
    secret = os.environ["PLATFORM_JWT_SECRET"]
    claims = jwt.decode(token, secret, algorithms=["HS256"])
    assert set(claims) == {"sub", "exp", "iat"}
    assert claims["exp"] - claims["iat"] == 3600
    for invalid in (
        None,
        "invalide",
        jwt.encode(claims, secrets.token_urlsafe(48)),
        jwt.encode(claims, secret, algorithm="HS384"),
        jwt.encode({**claims, "exp": utcnow() - timedelta(minutes=1)}, secret),
        jwt.encode({"sub": claims["sub"]}, secret),
    ):
        assert send(USERS + "/me", invalid).status_code == 401
    assert send(USERS + "/me", token).json()["role"] == "analyste"
    with Session(seeded) as db, db.begin():
        db.get(User, claims["sub"]).active = False
    assert send(USERS + "/me", token).status_code == 401
    assert (
        send(
            "/auth/login",
            body={
                "email": "analyste@trivium.local",
                "password": os.environ["PLATFORM_SEED_PASSWORD"],
            },
            method="POST",
        ).status_code
        == 401
    )


def test_roles_et_journal(request_api, seeded):
    send = request_api
    admin = login(send, "admin")
    profile = send(USERS + "/me", admin).json()
    result = send(USERS + "?page=2&page_size=1", admin).json()
    assert result["total"] == 3 and len(result["items"]) == 1
    assert set(result["items"][0]) == {"id", "email", "active", "role", "permissions"}
    assert send(USERS + "?page_size=101", admin).status_code == 422

    def change(token, uid, role):
        return send(f"{USERS}/{uid}/roles", token, {"role": role}, "PATCH")

    assert change(admin, profile["id"], "analyste").status_code == 403
    assert change(admin, "absent", "analyste").status_code == 404
    for role in (Role.APPROBATEUR, Role.ANALYSTE):
        bearer = login(send, role)
        assert send(USERS, bearer).status_code == 403
        assert change(bearer, profile["id"], "admin").status_code == 403
    uid = send(USERS + "/me", bearer).json()["id"]
    assert change(admin, uid, "autre").status_code == 422
    assert change(admin, uid, "approbateur").status_code == 200
    assert send(USERS + "/me", bearer).json()["role"] == "approbateur"
    with Session(seeded) as db:
        row = db.scalars(sa.select(AuditLog)).one()
        assert row.user_id == profile["id"] and row.cible == uid
        assert row.details == {"ancien": "analyste", "nouveau": "approbateur"}
        for statement in (
            sa.update(AuditLog).values(action="modification"),
            sa.delete(AuditLog),
        ):
            with pytest.raises(sa.exc.IntegrityError, match="Journal en ajout seul"):
                db.execute(statement)
            db.rollback()
        assert db.scalar(sa.select(AuditLog.action)) == "utilisateur.role"
