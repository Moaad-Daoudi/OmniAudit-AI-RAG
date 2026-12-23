# Extraction API (step 8)

The service listens on port 8001 (`rag_service` uses 8000). Interactive documentation:
http://127.0.0.1:8001/docs (OpenAPI at `/openapi.json`).

```powershell
doc_service\.venv\Scripts\python.exe -m uvicorn doc_service.app.main:app --port 8001
```

| Method and path | Purpose | Success |
|---|---|---|
| `POST /documents/extract` | Read a PDF (multipart form: `file`, optional `document_id`) | 200, [`ExtractionResult`](document_contract.md) |
| `POST /documents/extract/async` | Same, through the queue, when `DOC_SERVICE_QUEUE=celery` ([queue.md](queue.md)) | 202 (or 200), `{document_id, task_id, status, error_code, message}` |
| `GET /documents/{document_id}/status` | `queued`, `running`, `completed` or `failed` ([queue.md](queue.md)) | 200, same body |
| `GET /documents/{document_id}` | The stored result of an extracted document | 200, `ExtractionResult` |
| `GET /documents/{document_id}/pages` | Text of every page as read (native or OCR), 1-based, personal data masked ([privacy.md](privacy.md)) | 200, `{document_id, masked, masked_values, pages: [{number, width, height, kind, text_source, text}]}` |
| `POST /documents/page-image` | Draw one page of the PDF sent (form: `file`, `page`, default 1), to show each value where it is printed; nothing is stored | 200, PNG |
| `GET /health` | Liveness, and `layout_model`: `off`, `loading`, `ready` or `failed` (rules only) | 200 |

## Extract a document

```powershell
curl.exe -F "file=@doc_service\data\samples\invoice_001.pdf" -F "document_id=DOC-INV-0001" http://127.0.0.1:8001/documents/extract
```

```python
import httpx

with open("invoice_001.pdf", "rb") as pdf:
    response = httpx.post(
        "http://127.0.0.1:8001/documents/extract",
        files={"file": ("invoice_001.pdf", pdf, "application/pdf")},
        data={"document_id": "DOC-INV-0001"},
        timeout=120,  # a scanned page takes a few seconds of OCR
    )
result = response.json()  # same JSON as docs/examples/invoice.json
```

- `document_id`: 1 to 64 letters, digits, `_` or `-` (same format as `contract_id` in
  `rag_service`). If absent or empty, it is `doc-` followed by the first 16 hex characters of
  the file's SHA-256: the same file always gets the same id.
- The file is recognised by its bytes, not by its name or content type.
- Sending the **same file** again under the same id returns the stored result without
  reading it again. Another file under an id already used is refused (`409`): a result is never
  silently replaced.
- Amounts are JSON strings (`"6190.00"`): read them as decimals, never as floats.

## Service key

When `DOC_SERVICE_API_KEY` is set (at least 16 characters), every `/documents` endpoint asks for
it in the `X-API-Key` header; `/health` and the documentation stay open. Empty (default): no
key is asked, for a demo on one machine, as in `rag_service`. Set it as soon as the service is
reachable from another machine; why a key and not users: [decisions/integration_points.md](decisions/integration_points.md).

```powershell
$env:DOC_SERVICE_API_KEY = doc_service\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(24))"
```

```python
httpx.get(
    f"{base}/documents/DOC-INV-0001", headers={"X-API-Key": os.environ["DOC_SERVICE_API_KEY"]}
)
```

The key is read from the environment only, compared in constant time and never logged; a
refused request is logged with its method and path only. The smoke script sends it when
`DOC_SERVICE_API_KEY` is set in its shell.

## Errors

Every error has the team body `{"error_code", "message", "detail"}` (same as `rag_service`).

| HTTP | `error_code` | When |
|---|---|---|
| 401 | `unauthorized` | Service key missing or wrong, when one is set |
| 404 | `document_not_found` | No result stored under this id (never extracted, dropped or deleted, see below) |
| 409 | `document_id_conflict` | The id is already used for another file |
| 413 | `file_too_large` | File above the limit (`detail.max_bytes`) |
| 422 | `invalid_pdf` | Not a PDF, or damaged |
| 422 | `encrypted_pdf` | Password protected |
| 422 | `empty_pdf` | No page |
| 422 | `too_many_pages` | More than 100 pages |
| 422 | `validation_error` | Missing file, malformed id (`detail.errors` lists the problems) |
| 500 | `ocr_failed` | The OCR engine failed on a scanned page |
| 500 | `internal_error` | Unexpected error; details only in the service log |
| 503 | `storage_unavailable` | The result storage (MinIO) cannot be reached or read; nothing was stored, try again ([storage.md](storage.md)) |
| 503 | `queue_disabled` | `POST /documents/extract/async` while the queue is off |
| 503 | `queue_unavailable` | Redis cannot be reached ([queue.md](queue.md)) |
| 503 | `pii_masking_unavailable` | `GET .../pages` only: masking could not run when the document was extracted (a spaCy model missing); the text is withheld rather than sent unmasked. The extraction result itself is available |

A document that is readable but not what was expected is **not** an error: the response is
200 with `document_type` `unknown` or `contract` (`document` is `null`) and the reason in
`issues`. Problems with fields are issues too, never HTTP errors.

## Settings

| Environment variable | Default | Meaning |
|---|---|---|
| `DOC_SERVICE_MAX_UPLOAD_MB` | 20 | Largest accepted file |
| `DOC_SERVICE_STORE_SIZE` | 200 | Results kept in memory; beyond it, the oldest is dropped (with MinIO, bounds the correspondence tables of masked values only) |
| `DOC_SERVICE_PII_MASKING` | true | Mask personal data in the page text (`true`/`false`, also `1`/`0`, `yes`/`no`, `on`/`off`); turn off only for local debugging |
| `DOC_SERVICE_STORAGE` | `memory` | `memory`, or `minio` to keep the original PDF, the result and the masked page text in MinIO; its `DOC_SERVICE_MINIO_*` settings are in [storage.md](storage.md) |
| `DOC_SERVICE_API_KEY` | empty | Service key asked in `X-API-Key` (see above); empty: none |
| `DOC_SERVICE_QUEUE` | `off` | `celery` for the queued extraction; its `DOC_SERVICE_CELERY_*` settings are in [queue.md](queue.md) |
| `DOC_SERVICE_LLM_FALLBACK` | false | Ask the local Ollama model for the header fields the rules miss (values always `uncertain`, issue `model_proposed_value`); its `DOC_SERVICE_OLLAMA_*` settings are in [assist.md](assist.md) |
| `DOC_SERVICE_LAYOUT_MODEL` | empty | Folder of the trained layout model, which reads the header of every invoice next to the rules ([layout_model.md](layout_model.md)); empty: rules only |

An invalid value stops the service at start with a message naming the variable.

**By default, results are kept in memory**: they are lost when the service stops and the oldest
are dropped beyond `DOC_SERVICE_STORE_SIZE`. A caller that needs a result later should then
keep the response, or extract again (same file, same id: no conflict once the stored result is
gone). With `DOC_SERVICE_STORAGE=minio`, results survive restarts and are kept until deleted
([storage.md](storage.md)).

## Measured times

Local run (Windows laptop, CPU only), real HTTP calls to uvicorn, sample PDFs:

| Document | First request | Same file again |
|---|---|---|
| Native, 1 page (invoice, PO, GRN) | 6 to 16 ms | 2 to 4 ms |
| Native, 2 pages, 26 lines (`invoice_002`) | 30 to 36 ms | 4 ms |
| Scanned, 1 page (OCR at 200 dpi) | 2.1 to 2.2 s; 3.6 s for the first scan, which also loads the OCR models | 4 ms |

Since step 9c, the page text is also masked: the first extraction after start loads the spaCy
models (3.4 to 4.0 s), then masking adds 30 to 80 ms per page (in-process measure,
[privacy.md](privacy.md)). The figures above were measured before.

Requests are processed in parallel threads; the OCR engine is shared and reads one page at a
time (RapidOCR does not document its pipeline as thread-safe), so concurrent scans queue for
OCR.

## Logging

One line per extracted document: id, type, pages, number of issues, number of personal values
masked, duration (reading, extraction and masking); with the queue, one line when a document
is queued, and the extraction line comes from the worker. A refused service key gives one
warning (method, path, missing or wrong). No file content, no field value, no masked value and
no key is logged.

## Limits

- `POST /documents/extract` answers when the extraction is done (a few seconds per scanned
  page); the queued endpoint is optional ([queue.md](queue.md)).
- One service key for all callers, no users or roles: those belong to the backend. No HTTPS in
  the service itself: outside one machine, put it behind the platform's TLS.
- Results in memory unless MinIO storage is set (see Settings); the correspondence table of
  the masked values is in memory in both cases (in the worker's with the queue), and not
  readable over HTTP. No delete endpoint: deletion is a command ([storage.md](storage.md)).
