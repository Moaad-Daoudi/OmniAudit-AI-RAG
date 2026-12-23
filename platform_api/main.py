"""Fabrique de l'API locale, lancée par Uvicorn avec --factory."""

import math
import secrets
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import Engine, func, select

from . import (
    assistant,
    guard,
    health,
    memoire,
    quality,
    questions,
    site,
    views,
    workflow,
)
from .db import database, required
from .models import AuditLog, Role, User
from .security import (
    HASHER,
    PERMISSIONS,
    TTL,
    Admin,
    Current,
    Database,
    refuse,
    token,
    verify_password,
)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=1024)


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role


def identity(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "active": user.active,
        "permissions": PERMISSIONS[user.role],
    }


router = APIRouter()


@router.post("/auth/login")
@router.post("/api/v1/auth/login")
def login(body: Login, request: Request, db: Database) -> dict:
    email, attempts = body.email.strip().lower(), request.app.state.attempts
    if seconds := attempts.wait(email):
        minutes = -(-seconds // 60)
        error = refuse(
            429, "trop_d_essais", f"Trop d'essais. Réessayer dans {minutes} min."
        )
        error.headers = {"Retry-After": str(math.ceil(seconds))}
        raise error
    user = db.scalar(select(User).where(User.email == email))
    # Même coût Argon2 pour un compte absent.
    encoded = user.password_hash if user else request.app.state.dummy
    if (
        not verify_password(encoded, body.password.get_secret_value())
        or not user
        or not user.active
    ):
        attempts.failed(email)
        raise refuse(401, "identifiants_invalides", "Identifiants invalides.")
    attempts.succeeded(email)
    return {
        "access_token": token(user, request.app.state.secret),
        "token_type": "bearer",
        "expires_in": int(TTL.total_seconds()),
    }


@router.get("/api/v1/utilisateurs/me")
def me(user: Current) -> dict:
    return identity(user)


@router.get("/api/v1/utilisateurs")
def users(
    admin: Admin,
    db: Database,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    query = (
        select(User)
        .order_by(User.email)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "items": [identity(u) for u in db.scalars(query)],
        "page": page,
        "page_size": page_size,
        "total": db.scalar(select(func.count()).select_from(User)),
    }


@router.patch("/api/v1/utilisateurs/{user_id}/roles")
def change_role(user_id: str, body: RoleChange, admin: Admin, db: Database) -> dict:
    if admin.id == user_id:
        raise refuse(
            403, "auto_modification", "Modification de son propre rôle interdite."
        )
    # Deux administrateurs ne doivent pas pouvoir se retirer mutuellement
    # leurs droits dans deux transactions simultanées.
    locked = db.scalars(
        select(User)
        .where(User.id.in_([admin.id, user_id]))
        .order_by(User.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    accounts = {account.id: account for account in locked}
    if admin.id not in accounts or not admin.active or admin.role != Role.ADMIN:
        raise refuse(403, "acces_refuse", "Droits administrateur requis.")
    user = accounts.get(user_id)
    if user is None:
        raise refuse(404, "introuvable", "Utilisateur introuvable.")
    if user.role != body.role:
        db.add(
            AuditLog(
                user_id=admin.id,
                action="utilisateur.role",
                cible=user.id,
                details={"ancien": user.role.value, "nouveau": body.role.value},
            )
        )
        user.role = body.role
        db.commit()
    return identity(user)


def create_app(engine: Engine | None = None) -> FastAPI:
    secret = required("PLATFORM_JWT_SECRET")
    if len(secret.encode()) < 32:
        raise RuntimeError("PLATFORM_JWT_SECRET doit contenir au moins 32 octets")
    app = FastAPI(
        title="VeriDoc AI",
        description="Import des pièces, audit, preuves, assistant et revue humaine.",
        version="1.0.0",
        # Le contrat de l'API est lisible ; la page Swagger, chargée depuis Internet, reste coupée.
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    app.state.attempts = guard.Attempts()
    app.state.secret = secret
    app.state.engine = engine if engine is not None else database()
    app.state.dummy = HASHER.hash(secrets.token_urlsafe())
    app.include_router(router)
    app.include_router(workflow.router)
    app.include_router(views.router)
    app.include_router(health.router)
    app.include_router(quality.router)
    app.include_router(memoire.router)
    app.include_router(questions.router)
    app.include_router(assistant.router)

    guard.install(app)
    site.install(app)  # en dernier : tout ce qui n'est pas l'API est une page
    return app
