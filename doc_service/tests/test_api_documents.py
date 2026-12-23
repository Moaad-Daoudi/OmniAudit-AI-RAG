"""HTTP API: POST /documents/extract, GET /documents/{id}, GET /documents/{id}/pages."""

import hashlib

import pymupdf
import pytest
from fastapi.testclient import TestClient

from doc_service.app import service as extraction
from doc_service.app.config import Settings
from doc_service.app.extraction.document import read_document
from doc_service.app.main import create_app
from doc_service.app.store import MemoryStore, StoredDocument
from doc_service.tests.helpers import load_example


class FailingEngine:
    name = "failing"

    def recognize(self, image):
        raise RuntimeError("engine crashed")


@pytest.fixture
def invoice(samples_dir) -> bytes:
    return (samples_dir / "invoice_001.pdf").read_bytes()


@pytest.fixture
def order(samples_dir) -> bytes:
    return (samples_dir / "purchase_order_001.pdf").read_bytes()


def make_client(**settings) -> TestClient:
    return TestClient(create_app(Settings(**settings)))


def extract(client, data, document_id=None, filename="document.pdf"):
    form = {"document_id": document_id} if document_id is not None else {}
    return client.post(
        "/documents/extract", files={"file": (filename, data, "application/pdf")}, data=form
    )


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error_code", "message", "detail"}
    assert body["error_code"] == code
    return body


# ------------------------------------------------------------------ extraction


def test_extract_returns_the_contract_example(client, invoice):
    response = extract(client, invoice, "DOC-INV-0001")

    assert response.status_code == 200
    assert response.json() == load_example("invoice.json")


def test_default_id_is_derived_from_the_file(client, invoice):
    expected = f"doc-{hashlib.sha256(invoice).hexdigest()[:16]}"

    response = extract(client, invoice)

    assert response.json()["document_id"] == expected
    assert extract(client, invoice).json()["document_id"] == expected


def test_same_file_again_returns_the_stored_result_without_reprocessing(
    client, invoice, monkeypatch
):
    first = extract(client, invoice, "DOC-1")
    calls = []
    monkeypatch.setattr(extraction, "run_pipeline", lambda *a, **k: calls.append(a))

    second = extract(client, invoice, "DOC-1")

    assert second.status_code == 200
    assert second.json() == first.json()
    assert calls == []


def test_another_file_under_a_used_id_is_refused(client, invoice, order):
    extract(client, invoice, "DOC-1")

    body = assert_error(extract(client, order, "DOC-1"), 409, "document_id_conflict")
    assert body["detail"] == {"document_id": "DOC-1"}
    assert client.get("/documents/DOC-1").json()["document_type"] == "invoice"


def test_any_file_name_and_content_type_are_accepted_the_bytes_decide(client, invoice):
    response = client.post(
        "/documents/extract", files={"file": ("scan", invoice, "application/octet-stream")}
    )
    assert response.status_code == 200


# ------------------------------------------------------------------ stored results


def test_get_document_returns_the_stored_result(client, invoice):
    posted = extract(client, invoice, "DOC-1").json()

    response = client.get("/documents/DOC-1")

    assert response.status_code == 200
    assert response.json() == posted


def test_pages_give_the_text_as_read(client, invoice):
    extract(client, invoice, "DOC-1")
    content = read_document(invoice)

    response = client.get("/documents/DOC-1/pages")

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == "DOC-1"
    assert [page["number"] for page in body["pages"]] == [1]
    page = body["pages"][0]
    assert (page["kind"], page["text_source"]) == ("native", "native_text")
    assert page["text"] == content.pages[0].text
    assert "6 190,00" in page["text"]


@pytest.mark.parametrize("path", ["/documents/DOC-404", "/documents/DOC-404/pages"])
def test_unknown_document(client, path):
    body = assert_error(client.get(path), 404, "document_not_found")
    assert body["detail"] == {"document_id": "DOC-404"}


@pytest.mark.parametrize("path", ["/documents/bad%20id", "/documents/bad.id/pages"])
def test_malformed_id_in_path(client, path):
    assert_error(client.get(path), 422, "validation_error")


def test_store_drops_the_oldest_beyond_its_size(invoice, order):
    client = make_client(store_size=1)
    extract(client, invoice, "DOC-1")
    extract(client, order, "DOC-2")

    assert_error(client.get("/documents/DOC-1"), 404, "document_not_found")
    assert client.get("/documents/DOC-2").status_code == 200


# ------------------------------------------------------------------ refused requests


def test_missing_file(client):
    response = client.post("/documents/extract", data={"document_id": "DOC-1"})
    assert_error(response, 422, "validation_error")


@pytest.mark.parametrize("document_id", ["bad id", "a/b", "é", "x" * 65])
def test_malformed_document_id(client, invoice, document_id):
    assert_error(extract(client, invoice, document_id), 422, "validation_error")


def test_empty_document_id_field_means_not_given(client, invoice):
    """An empty form field (an HTML form left blank) is treated as absent."""
    expected = f"doc-{hashlib.sha256(invoice).hexdigest()[:16]}"
    assert extract(client, invoice, "").json()["document_id"] == expected


def test_file_too_large(invoice):
    client = make_client(max_upload_bytes=len(invoice) - 1)

    body = assert_error(extract(client, invoice), 413, "file_too_large")
    assert body["detail"] == {"max_bytes": len(invoice) - 1}
    assert extract(make_client(max_upload_bytes=len(invoice)), invoice).status_code == 200


def _encrypted_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Facture")
    data = document.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user"
    )
    document.close()
    return data


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "invalid_pdf"),
        (b"Bonjour, ceci n'est pas un PDF.", "invalid_pdf"),
        (b"%PDF-1.7\n garbage", "invalid_pdf"),
        (_encrypted_pdf(), "encrypted_pdf"),
    ],
)
def test_unreadable_files(client, data, code):
    body = assert_error(extract(client, data, "DOC-1"), 422, code)
    assert body["detail"] == {"document_id": "DOC-1"}
    assert_error(client.get("/documents/DOC-1"), 404, "document_not_found")


def test_ocr_failure_is_a_server_error(samples_dir):
    client = TestClient(create_app(Settings(), ocr_engine=FailingEngine()))
    scan = (samples_dir / "invoice_001_scan.pdf").read_bytes()

    body = assert_error(extract(client, scan, "DOC-1"), 500, "ocr_failed")
    assert "failing" in body["message"]


def test_unexpected_error_is_reported_without_internals(invoice, monkeypatch):
    def crash(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(extraction, "run_pipeline", crash)
    client = TestClient(create_app(Settings()), raise_server_exceptions=False)

    body = assert_error(extract(client, invoice), 500, "internal_error")
    assert "secret" not in body["message"]


# ------------------------------------------------------------------ settings and docs


def test_settings_from_environment(monkeypatch):
    monkeypatch.setenv("DOC_SERVICE_MAX_UPLOAD_MB", "5")
    monkeypatch.setenv("DOC_SERVICE_STORE_SIZE", "3")
    assert Settings.from_env() == Settings(max_upload_bytes=5 * 1024 * 1024, store_size=3)

    monkeypatch.delenv("DOC_SERVICE_MAX_UPLOAD_MB")
    monkeypatch.delenv("DOC_SERVICE_STORE_SIZE")
    assert Settings.from_env() == Settings()


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5"])
def test_invalid_settings_are_refused_at_start(monkeypatch, value):
    monkeypatch.setenv("DOC_SERVICE_STORE_SIZE", value)
    with pytest.raises(ValueError, match="DOC_SERVICE_STORE_SIZE"):
        Settings.from_env()


def test_endpoints_are_documented(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {
        "/documents/extract",
        "/documents/{document_id}",
        "/documents/{document_id}/pages",
    } <= set(paths)


@pytest.mark.integration
def test_scanned_pdf_through_the_api(samples_dir):
    """Real OCR: same values and issues as the pipeline (see test_pipeline.py)."""
    client = make_client()
    scan = (samples_dir / "goods_received_note_001_scan.pdf").read_bytes()

    response = extract(client, scan, "DOC-GRN-0001-SCAN")

    assert response.status_code == 200
    body = response.json()
    assert body["document_type"] == "goods_received_note"
    assert {page["text_source"] for page in body["pages"]} == {"ocr"}
    pages = client.get("/documents/DOC-GRN-0001-SCAN/pages").json()["pages"]
    assert "BR-2026-0107" in pages[0]["text"]


def test_concurrent_requests_for_one_id_keep_the_first_result(client, invoice, order, monkeypatch):
    """Another request stores a different file under the same id while this one is processed."""
    real = extraction.run_pipeline

    def slow_pipeline(data, document_id, **kwargs):
        processed = real(data, document_id, **kwargs)
        other = real(order, document_id)
        client.app.state.store.put(
            document_id,
            StoredDocument(
                sha256=hashlib.sha256(order).hexdigest(), result=other.result, pages=None
            ),
            order,
        )
        return processed

    monkeypatch.setattr(extraction, "run_pipeline", slow_pipeline)

    assert_error(extract(client, invoice, "DOC-1"), 409, "document_id_conflict")
    assert client.get("/documents/DOC-1").json()["document_type"] == "purchase_order"


def test_store_capacity_must_be_positive():
    with pytest.raises(ValueError):
        MemoryStore(0)


def test_page_image_is_drawn_and_nothing_is_stored(client, invoice):
    files = {"file": ("a.pdf", invoice, "application/pdf")}
    answer = client.post("/documents/page-image", files=files)
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "image/png"
    image = pymupdf.Pixmap(answer.content)
    with pymupdf.open(stream=invoice, filetype="pdf") as pdf:
        page = pdf[0].rect
    assert image.width / image.height == pytest.approx(page.width / page.height, abs=0.01)
    late = client.post("/documents/page-image", files=files, data={"page": "9"})
    assert (late.status_code, late.json()["error_code"]) == (404, "page_not_found")
    assert client.post("/documents/page-image", files=files, data={"page": "0"}).status_code == 422
    broken = {"file": ("a.pdf", b"not a pdf", "application/pdf")}
    assert client.post("/documents/page-image", files=broken).json()["error_code"] == "invalid_pdf"
