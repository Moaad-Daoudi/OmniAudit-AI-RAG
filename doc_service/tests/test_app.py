import importlib

import pytest


def test_health_returns_service_identity(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "doc_service",
        "version": "0.1.0",
        "layout_model": "off",
    }


def test_unknown_route_uses_team_error_convention(client):
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"error_code": "not_found", "message": "Not Found", "detail": None}


def test_openapi_schema_is_published(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Trivium AI doc_service"


@pytest.mark.parametrize(
    "package",
    ["schemas", "extraction", "classification", "fields", "validation", "api"],
)
def test_module_packages_are_importable(package):
    module = importlib.import_module(f"doc_service.app.{package}")

    assert module.__doc__
