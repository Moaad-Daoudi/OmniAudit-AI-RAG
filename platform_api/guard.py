"""Protections communes à toutes les routes : trace de chaque requête, erreurs lisibles, essais de connexion limités."""

import logging
import re
import threading
import time
from collections import deque
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

logger = logging.getLogger("platform_api")
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "SAMEORIGIN",
}


class Attempts:
    """Au plus ``limit`` échecs de connexion par compte et par période, gardés en mémoire."""

    def __init__(self, limit=5, period=300, clock=time.monotonic):
        self.limit, self.period, self.clock = limit, period, clock
        self.failures: dict[str, deque[float]] = {}
        self.lock = threading.Lock()

    def wait(self, account: str) -> int:
        """Secondes à attendre avant un nouvel essai, 0 si la voie est libre."""
        with self.lock:
            now = self.clock()
            for name, times in list(self.failures.items()):
                while times and now - times[0] >= self.period:
                    times.popleft()
                if not times:
                    del self.failures[name]
            times = self.failures.get(account, ())
            full = len(times) >= self.limit
            return int(self.period - (now - times[0])) + 1 if full else 0

    def failed(self, account: str) -> None:
        with self.lock:
            self.failures.setdefault(account, deque()).append(self.clock())

    def succeeded(self, account: str) -> None:
        with self.lock:
            self.failures.pop(account, None)


def busy(error: SQLAlchemyError) -> bool:
    """PostgreSQL a renoncé à attendre un verrou tenu par un autre traitement."""
    return getattr(getattr(error, "orig", None), "sqlstate", None) == "55P03"


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def trace(request: Request, call_next):
        asked = request.headers.get("X-Request-ID", "")
        number = asked if re.fullmatch(r"[A-Za-z0-9-]{8,64}", asked) else str(uuid4())
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Le détail reste dans le journal du serveur : il peut contenir des données d'une pièce.
            logger.exception(
                "%s %s %s", number, request.method, request.scope.get("path")
            )
            response = JSONResponse(
                {
                    "code": "erreur_interne",
                    "message": f"Erreur inattendue. Référence à communiquer : {number}.",
                },
                status_code=500,
            )
        took = round(1000 * (time.perf_counter() - start))
        response.headers.update({**HEADERS, "X-Request-ID": number})
        response.headers["Server-Timing"] = f"app;dur={took}"
        level = logging.WARNING if response.status_code >= 500 else logging.INFO
        path = request.scope.get("path")
        logger.log(
            level,
            "%s %s %s %s %s ms",
            number,
            request.method,
            path,
            response.status_code,
            took,
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "erreur_http", "message": "Route ou méthode indisponible."}
        )
        return JSONResponse(detail, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        # Les champs fautifs sont nommés, jamais leur contenu.
        fields = [
            ".".join(str(part) for part in e["loc"][1:]) or str(e["loc"][0])
            for e in exc.errors()
        ]
        return JSONResponse(
            {
                "code": "validation",
                "message": "Requête invalide.",
                "champs": list(dict.fromkeys(fields)),
            },
            status_code=422,
        )

    @app.exception_handler(SQLAlchemyError)
    async def database(request: Request, exc: SQLAlchemyError):
        if busy(exc):
            message = "Un traitement est déjà en cours sur ce dossier. Réessayer dans un instant."
            return JSONResponse(
                {"code": "dossier_occupe", "message": message}, status_code=409
            )
        logger.error("base de données : %s", type(exc).__name__)
        return JSONResponse(
            {"code": "erreur_base", "message": "Opération en base impossible."},
            status_code=503,
        )
