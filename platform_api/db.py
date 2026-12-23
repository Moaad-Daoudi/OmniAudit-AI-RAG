"""Connexion PostgreSQL réservée à la plateforme."""

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def required(name: str) -> str:
    value = os.getenv(name, "")
    if not value.strip():
        raise RuntimeError(f"{name} est obligatoire")
    return value


def database() -> Engine:
    raw = required("PLATFORM_DATABASE_URL")
    try:
        url = make_url(raw)
        if (
            url.drivername not in ("postgresql", "postgresql+psycopg")
            or not url.database
        ):
            raise ValueError
        return create_engine(
            url.set(drivername="postgresql+psycopg"),
            hide_parameters=True,
            pool_pre_ping=True,
            # Un audit garde sa connexion pendant tout le calcul : la réserve évite de bloquer la lecture.
            pool_size=10,
            max_overflow=20,
            pool_timeout=10,
        )
    except (ArgumentError, ValueError):
        raise RuntimeError(
            "PLATFORM_DATABASE_URL doit désigner une base PostgreSQL"
        ) from None
