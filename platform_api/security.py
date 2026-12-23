"""Authentification et périmètre des données visibles."""

import os
from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import ColumnElement, or_, select, true
from sqlalchemy.orm import Session

from .models import Dossier, Role, User, utcnow

HASHER = PasswordHasher()
# Une présentation tient dans une heure ; le jeton n'est gardé que dans l'onglet ouvert.
TTL = timedelta(hours=1)
LOCAL = {"127.0.0.1", "::1"}
LOCAL_NAMES = {"127.0.0.1", "::1", "localhost"}
# Un tunnel ou un relais appelle depuis ce poste, mais ajoute toujours l'un de ces en-têtes.
RELAYED = (
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-real-ip",
    "cf-connecting-ip",
    "cf-ray",
)
PERMISSIONS = {
    Role.ANALYSTE: ["dossiers:lecture", "dossiers:creation", "dossiers:traitement"],
    Role.APPROBATEUR: ["dossiers:lecture", "dossiers:decision"],
    Role.ADMIN: [
        "dossiers:lecture",
        "dossiers:creation",
        "dossiers:traitement",
        "utilisateurs:gestion",
    ],
}


def dossiers_visibles(user: User) -> ColumnElement[bool]:
    """Filtre commun aux listes et aux accès par identifiant."""
    if user.role == Role.ADMIN:
        return true()
    return or_(Dossier.auteur_id == user.id, Dossier.affectation_id == user.id)


def session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


Database = Annotated[Session, Depends(session)]


def refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status,
        {"code": code, "message": message},
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


def verify_password(encoded: str, password: str) -> bool:
    try:
        return HASHER.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def token(user: User, secret: str) -> str:
    now = utcnow()
    return jwt.encode(
        {"sub": user.id, "iat": now, "exp": now + TTL}, secret, algorithm="HS256"
    )


def direct(request: Request) -> bool:
    """La requête vient-elle vraiment d'un navigateur ouvert sur ce poste ?

    L'adresse 127.0.0.1 ne suffit pas : un tunnel qui expose la plateforme sur Internet appelle lui
    aussi depuis ce poste. L'adresse demandée doit être locale, sans aucune trace de relais.
    """
    return (
        request.client is not None
        and request.client.host in LOCAL
        and request.url.hostname in LOCAL_NAMES
        and not any(name in request.headers for name in RELAYED)
    )


def authenticated(
    request: Request,
    db: Database,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> User:
    error = refuse(401, "authentification_requise", "Jeton absent, invalide ou expiré.")
    if credentials is None:
        if os.getenv("PLATFORM_NO_AUTH") == "1" and direct(request):
            wanted = (request.headers.get("X-Demo-Role") or "analyste").strip().lower()
            if wanted not in {r.value for r in Role}:
                wanted = "analyste"
            user = db.scalar(
                select(User).where(User.email == f"{wanted}@trivium.local")
            )
            if user and user.active:
                return user
        raise error
    try:
        payload = jwt.decode(
            credentials.credentials,
            request.app.state.secret,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.InvalidTokenError:
        raise error from None
    user = db.get(User, payload["sub"])
    if not user or not user.active:
        raise error
    return user


Current = Annotated[User, Depends(authenticated)]


def administrator(user: Current) -> User:
    if user.role != Role.ADMIN:
        raise refuse(403, "acces_refuse", "Droits administrateur requis.")
    return user


Admin = Annotated[User, Depends(administrator)]
