"""Création des comptes locaux de démonstration."""

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from .db import database, required
from .models import Role, User
from .security import HASHER


def seed(engine: Engine) -> None:
    """Ne change ni les rôles ni les mots de passe des comptes existants."""
    password = required("PLATFORM_SEED_PASSWORD")
    if len(password) > 1024:
        raise RuntimeError("PLATFORM_SEED_PASSWORD dépasse 1024 caractères")
    with Session(engine) as db, db.begin():
        for role in Role:
            email = f"{role.value}@trivium.local"
            if db.scalar(select(User.id).where(User.email == email)) is None:
                db.add(
                    User(email=email, role=role, password_hash=HASHER.hash(password))
                )


if __name__ == "__main__":
    seed(database())
