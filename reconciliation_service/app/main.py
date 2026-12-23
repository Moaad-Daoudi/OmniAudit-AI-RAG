"""FastAPI application factory for reconciliation_service (port 8002)."""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from reconciliation_service.app.api.routes import ServiceState, build_router


def create_app(state: ServiceState | None = None) -> FastAPI:
    profile = os.getenv("RECON_PROFILE", "local").strip().lower()
    service_state = state or ServiceState(profile=profile)

    app = FastAPI(
        title="Trivium AI — Reconciliation & Multi-Agent Service",
        version="0.2.0",
        description="Deterministic Decimal 3-way matching, contract audit, and human-in-the-loop review API.",
    )

    @app.exception_handler(HTTPException)
    async def team_error_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": "HTTP_ERROR", "message": str(exc.detail), "detail": None},
        )

    app.include_router(build_router(service_state))
    return app


app = create_app()
