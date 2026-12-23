import asyncio

import httpx
import pytest

from platform_api import health
from platform_api.main import create_app


def get(app, headers=None):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:8003"
        ) as client:
            return await client.get("/api/v1/sante", headers=headers)

    return asyncio.run(run())


@pytest.fixture
def app(seeded, monkeypatch):
    monkeypatch.setenv("PLATFORM_NO_AUTH", "1")
    return create_app(seeded)


def test_health_reports_what_each_service_answers(app, monkeypatch):
    answers = {
        "http://127.0.0.1:8001/health": {"status": "ok", "layout_model": "ready"},
        "http://127.0.0.1:8002/health": {"status": "ok"},
        "http://127.0.0.1:8002/ia": {"mode": "reelle", "modele": "qwen3:8b"},
    }
    monkeypatch.setattr(health, "read", answers.get)
    documents, audit, contracts = get(app).json()["services"]
    assert documents["disponible"] and documents["ia"] == {"mode": "aucune"}
    assert documents["lecture"] == "ready" and audit["lecture"] is None
    assert audit["ia"]["modele"] == "qwen3:8b"
    assert not contracts["disponible"] and contracts["delai_ms"] is None


def test_an_unknown_ai_mode_is_never_shown_as_real(app, monkeypatch):
    monkeypatch.setattr(health, "read", lambda url: None if url.endswith("/ia") else {})
    assert [s["ia"]["mode"] for s in get(app).json()["services"]] == [
        "aucune",
        "inconnue",
        "inconnue",
    ]


def test_health_needs_an_account(app, monkeypatch):
    monkeypatch.delenv("PLATFORM_NO_AUTH")
    assert get(app).status_code == 401
