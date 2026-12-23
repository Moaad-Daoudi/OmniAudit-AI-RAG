import json

import pytest
from fastapi.testclient import TestClient

from rag_service.app.api.dependencies import get_service_components
from rag_service.app.api.errors import ErrorResponse
from rag_service.app.components import build_local_components, reset_components
from rag_service.app.main import app as default_app
from rag_service.app.main import create_app
from rag_service.app.rag.llm import LLMClient
from rag_service.app.tasks.celery_app import eager_mode

CONTRACT_ID = "CTR-FR-001"
PAYMENT_Q = "Quel est le délai de paiement des factures ?"
OFF_TOPIC_Q = "zebra quantum helicopter volcano"


@pytest.fixture(autouse=True)
def _isolated_components():
    reset_components()
    yield
    reset_components()


@pytest.fixture
def components(settings_factory):
    return build_local_components(settings_factory())


@pytest.fixture
def client(components):
    return TestClient(create_app(components))


def _ingest(client, contract_id=CONTRACT_ID, name="contract_fr_001.txt", **extra):
    body = {"source_type": "sample", "source_ref": name, **extra}
    with eager_mode():
        return client.post(f"/contracts/{contract_id}/ingest", json=body)


@pytest.fixture
def indexed(client):
    response = _ingest(client, supplier_id="SUP-001", language="fr")
    assert response.status_code == 200, response.text
    return client


def _assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = ErrorResponse.model_validate(response.json())
    assert body.error_code == code
    return body


def test_ingest_completed_eagerly(client, components):
    response = _ingest(client, supplier_id="SUP-001", language="fr")
    assert response.status_code == 200
    data = response.json()
    assert data["contract_id"] == CONTRACT_ID
    assert data["status"] == "completed"
    assert data["task_id"]
    assert data["chunks_indexed"] > 0
    assert components.vector_store.has_contract(CONTRACT_ID)


def test_ingest_pending_returns_202(client, monkeypatch):
    from rag_service.app.api import routers

    monkeypatch.setattr(routers, "submit_ingestion", lambda cid, req: ("tid-1", "PENDING", None))
    response = client.post(
        f"/contracts/{CONTRACT_ID}/ingest",
        json={"source_type": "sample", "source_ref": "contract_fr_001.txt"},
    )
    assert response.status_code == 202
    assert response.json() == {
        "contract_id": CONTRACT_ID,
        "task_id": "tid-1",
        "status": "pending",
        "chunks_indexed": None,
    }


def test_ingest_missing_sample_is_404(client):
    response = _ingest(client, name="does_not_exist.txt")
    _assert_error(response, 404, "source_not_found")


@pytest.mark.parametrize("ref", ["../../etc/passwd", "/etc/passwd", "..\\x.txt", "a/b.txt"])
def test_ingest_rejects_paths(client, ref):
    response = _ingest(client, name=ref)
    body = _assert_error(response, 422, "validation_error")
    assert body.detail and body.detail["errors"]


def test_ingest_rejects_bad_contract_id(client):
    response = _ingest(client, contract_id="bad.id")
    _assert_error(response, 422, "validation_error")
    response = _ingest(client, contract_id="x" * 65)
    _assert_error(response, 422, "validation_error")


def test_clauses_after_ingest(indexed):
    response = indexed.get(f"/contracts/{CONTRACT_ID}/clauses")
    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert all(r["clause_number"] and r["page_start"] >= 1 for r in rows)
    assert all(r["chunk_id"] and r["chunk_index"] is not None for r in rows)
    indexes = [r["chunk_index"] for r in rows]
    assert indexes == sorted(indexes)
    assert any("paiement" in r["text"].lower() for r in rows)


def test_search_returns_three_scores_per_mode(indexed):
    for mode in ("hybrid", "vector", "keyword"):
        response = indexed.post(
            f"/contracts/{CONTRACT_ID}/search",
            json={"query": PAYMENT_Q, "top_k": 3, "mode": mode},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["mode"] == mode
        assert data["evidence_found"] is True
        assert 0 < len(data["results"]) <= 3
        for row in data["results"]:
            for key in ("vector_score", "keyword_score", "final_score"):
                assert 0.0 <= row[key] <= 1.0
            assert row["page"] >= 1 and row["chunk_id"]


def test_search_validation_error(indexed):
    response = indexed.post(
        f"/contracts/{CONTRACT_ID}/search", json={"query": "x", "categories": ["nope"]}
    )
    _assert_error(response, 422, "validation_error")
    response = indexed.post(f"/contracts/{CONTRACT_ID}/search", json={"top_k": 3})
    _assert_error(response, 422, "validation_error")


def test_ask_payment_question_is_grounded(indexed):
    response = indexed.post(f"/contracts/{CONTRACT_ID}/ask", json={"question": PAYMENT_Q})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["evidence_found"] is True
    assert data["citations"]
    clauses = {r["chunk_id"]: r for r in indexed.get(f"/contracts/{CONTRACT_ID}/clauses").json()}
    for citation in data["citations"]:
        chunk = clauses[citation["chunk_id"]]
        assert citation["quote"] in chunk["text"]
        assert citation["clause_number"] == chunk["clause_number"]
    assert "human validation" in data["limitations"].lower()


def test_ask_off_topic_has_no_evidence(indexed):
    response = indexed.post(f"/contracts/{CONTRACT_ID}/ask", json={"question": OFF_TOPIC_Q})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["evidence_found"] is False
    assert data["citations"] == []


def test_ask_invalid_llm_output_is_502(components):
    class BadLLM(LLMClient):
        model_name = "bad@v1"

        def _generate(self, prompt, temperature, max_tokens=None):
            return "not json at all"

    components.pipeline.llm = BadLLM()
    client = TestClient(create_app(components))
    assert _ingest(client).status_code == 200
    response = client.post(f"/contracts/{CONTRACT_ID}/ask", json={"question": PAYMENT_Q})
    _assert_error(response, 502, "llm_output_invalid")


def test_analyze_with_mock_discrepancies(indexed, samples_dir):
    discrepancies = json.loads((samples_dir / "mock_discrepancies.json").read_text("utf-8"))
    response = indexed.post(
        f"/contracts/{CONTRACT_ID}/analyze", json={"discrepancies": discrepancies}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["contract_id"] == CONTRACT_ID
    assert [i["discrepancy_id"] for i in data["items"]] == ["D-001", "D-002", "D-003"]
    allowed = {"supported_by_clause", "contradicted_by_clause", "no_relevant_clause", "ambiguous"}
    for item in data["items"]:
        assert item["status"] in allowed
        assert item["human_validation_required"] is True


def test_analyze_requires_discrepancies(indexed):
    response = indexed.post(f"/contracts/{CONTRACT_ID}/analyze", json={"discrepancies": []})
    _assert_error(response, 422, "validation_error")


def test_delete_removes_both_indexes(indexed, components):
    clauses = indexed.get(f"/contracts/{CONTRACT_ID}/clauses").json()
    assert components.fulltext_index.search(CONTRACT_ID, "paiement", 5)

    response = indexed.delete(f"/contracts/{CONTRACT_ID}/index")
    assert response.status_code == 200
    data = response.json()
    assert data == {"contract_id": CONTRACT_ID, "deleted_chunks": len(clauses)}
    assert data["deleted_chunks"] > 0

    _assert_error(
        indexed.post(f"/contracts/{CONTRACT_ID}/search", json={"query": "paiement"}),
        404,
        "contract_not_indexed",
    )
    _assert_error(indexed.get(f"/contracts/{CONTRACT_ID}/clauses"), 404, "contract_not_indexed")
    assert components.fulltext_index.search(CONTRACT_ID, "paiement", 5) == []
    assert not components.vector_store.has_contract(CONTRACT_ID)
    _assert_error(indexed.delete(f"/contracts/{CONTRACT_ID}/index"), 404, "contract_not_indexed")


def test_unknown_contract_is_404_everywhere(client):
    cid = "UNKNOWN-1"
    calls = [
        client.get(f"/contracts/{cid}/clauses"),
        client.post(f"/contracts/{cid}/search", json={"query": "paiement"}),
        client.post(f"/contracts/{cid}/ask", json={"question": PAYMENT_Q}),
        client.post(
            f"/contracts/{cid}/analyze",
            json={"discrepancies": [{"discrepancy_id": "D", "type": "tax", "description": "d"}]},
        ),
        client.delete(f"/contracts/{cid}/index"),
    ]
    for response in calls:
        body = _assert_error(response, 404, "contract_not_indexed")
        assert body.detail == {"contract_id": cid}


def test_unknown_route_uses_error_body(client):
    _assert_error(client.get("/nothing"), 404, "not_found")


def test_dependency_override(settings_factory):
    other = build_local_components(settings_factory())
    application = create_app()
    application.dependency_overrides[get_service_components] = lambda: other
    client = TestClient(application)
    _assert_error(client.get(f"/contracts/{CONTRACT_ID}/clauses"), 404, "contract_not_indexed")
    assert get_service_components() is not other


def test_create_app_shares_components_with_task(client, components):
    from rag_service.app.components import get_components

    assert get_components() is components
    assert get_service_components() is components


def test_openapi_lists_all_paths(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assert "post" in paths["/contracts/{contract_id}/ingest"]
    assert "get" in paths["/contracts/{contract_id}/clauses"]
    assert "post" in paths["/contracts/{contract_id}/search"]
    assert "post" in paths["/contracts/{contract_id}/ask"]
    assert "post" in paths["/contracts/{contract_id}/analyze"]
    assert "delete" in paths["/contracts/{contract_id}/index"]
    assert schema["info"]["title"] == "Trivium AI rag_service"
    description = paths["/contracts/{contract_id}/clauses"]["get"]["description"]
    assert "indexed chunks of extracted clauses" in description


def test_module_level_app_metadata(settings_factory):
    assert default_app.title == "Trivium AI rag_service"
    assert default_app.version == settings_factory().RETRIEVAL_CONFIG_VERSION
