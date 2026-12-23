# Usage guide: contract RAG service

The service ingests supplier contracts, indexes their clauses and answers questions about them with verifiable citations. It is hybrid RAG (vector + full-text search). It does not give legal advice: every interpretation requires human validation.

All commands run from the repository root. Sample data is synthetic and anonymized.

## Setup

1. **Python dependencies.** Either they are preinstalled in the environment, or install the core set once:

   ```
   python -m pip install -r rag_service/requirements.txt
   ```

   The core set is enough for the whole unit test suite and for the `local` profile (in-memory stores, fake embedder, fake LLM).

2. **Optional packages** for the real components (FastEmbed, pgvector, MinIO, Redis, Ollama client, Semantic Kernel, PyMuPDF, psutil, NVML):

   ```
   python -m pip install -r rag_service/requirements-optional.txt
   ```

   Each optional package is imported lazily, only by the component that needs it.

3. **Models are downloaded during setup only.** At runtime the service makes no call to external AI services and does not download anything (`EMBEDDING_LOCAL_FILES_ONLY` defaults to true).

   - Choose a cache directory and set `EMBEDDING_CACHE_DIR` to it before downloading and before running the service. Download the embedding model while you are online (for example by creating a FastEmbed `TextEmbedding` for `EMBEDDING_MODEL` with `cache_dir` set to that directory and `local_files_only=False`), then work offline.
   - Pull the LLM with Ollama while online: `ollama pull phi3.5` (the tag is `LLM_OLLAMA_TAG`; the reported label is `phi-3.5-mini-q4`).

4. **PostgreSQL with pgvector** (production profile). Apply the schema once with a role allowed to create the `vector` extension:

   ```
   psql "$PG_DSN" -f rag_service/app/retrieval/sql/schema.sql
   ```

   The schema creates the `contract_chunks` table (`vector(384)` embedding column, generated `tsv` column, GIN and vector indexes). Use the same file on Windows with the `psql` of your installation.

5. **MinIO and Redis** (production profile): a running MinIO server holding the contract objects, and a Redis server used as Celery broker and result backend.

## Configuration

Every setting is read from the environment variable of the same name. When a variable is unset the default applies (`rag_service/app/config.py`).

| Variable | Default | Meaning |
|---|---|---|
| `RAG_PROFILE` | `local` | `local` or `production` (see below) |
| `CHUNK_MAX_TOKENS` / `CHUNK_MIN_TOKENS` | `350` / `50` | Chunk size limits |
| `CHUNK_OVERLAP_RATIO` | `0.12` | Overlap between windows of a long clause |
| `CHUNK_PREPEND_TITLE` | `true` | Prepend the clause heading to the chunk text |
| `TOP_K` | `5` | Default number of chunks |
| `FUSION_METHOD` | `rrf` | `rrf` or `weighted` |
| `RRF_K` | `60` | RRF constant |
| `VECTOR_WEIGHT` / `KEYWORD_WEIGHT` | `0.5` / `0.5` | Weights of the `weighted` fusion |
| `RELEVANCE_THRESHOLD_VECTOR` / `_KEYWORD` / `_HYBRID` | `0.20` / `0.20` / `0.15` | Evidence thresholds per mode (provisional) |
| `EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Provisional embedding model |
| `EMBEDDING_DIM` | `384` | Must match the `vector(384)` column |
| `EMBEDDING_CACHE_DIR` | empty | Local model cache directory |
| `EMBEDDING_LOCAL_FILES_ONLY` | `true` | Never download models at runtime |
| `LLM_OLLAMA_TAG` / `LLM_LABEL` | `phi3.5` / `phi-3.5-mini-q4` | Ollama tag and reported label |
| `LLM_TEMPERATURE` | `0.1` | Low temperature |
| `LLM_MAX_CONTEXT_CHUNKS` | `4` | Chunks put in the prompt |
| `LLM_MAX_RETRIES` / `LLM_TIMEOUT_S` | `2` / `120` | Retries on invalid output and timeout in seconds |
| `OLLAMA_BASE_URL` / `OLLAMA_ALLOWED_HOSTS` | `http://localhost:11434` / `localhost,127.0.0.1,::1,ollama` | Only allow-listed or private hosts are called |
| `PG_DSN` | `postgresql://localhost/trivium` | PostgreSQL connection string |
| `FTS_CONFIG_FR` / `FTS_CONFIG_EN` / `FTS_CONFIG_DEFAULT` | `french` / `english` / `simple` | Full-text configurations |
| `MINIO_ENDPOINT` / `MINIO_BUCKET` / `MINIO_SECURE` | `localhost:9000` / `contracts` / `false` | MinIO location |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | empty | Credentials, environment only, never logged |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` / `redis://localhost:6379/1` | Celery transport |
| `CELERY_TASK_ALWAYS_EAGER` | `false` | Run tasks in-process (the Redis client package is still needed) |
| `SAMPLES_DIR` | `rag_service/data/samples` | Bundled sample contracts |
| `RETRIEVAL_CONFIG_VERSION` | `v1` | Reported in `model_info.retrieval_config` |

### RAG_PROFILE

- `local` (default): in-memory vector and full-text stores, fake embedder and fake LLM. Offline, no external service, nothing persisted. Meant for tests, demos and API exploration. Answers only exercise the pipeline and are not model results.
- `production`: FastEmbed (offline, from `EMBEDDING_CACHE_DIR`), PostgreSQL/pgvector, PostgreSQL full-text search and the local Ollama server.

In the `local` profile the index lives in the API process memory. A separate Celery worker has its own memory and cannot fill that index, so use the worker with `RAG_PROFILE=production` (shared PostgreSQL).

## Running the service

API:

```
uvicorn rag_service.app.main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs are served at `http://127.0.0.1:8000/docs`. A static copy is committed as `rag_service/docs/openapi.json` and regenerated with `python rag_service/docs/export_openapi.py`.

Celery worker (needed by `POST /contracts/{contract_id}/ingest`):

```
python -m celery -A rag_service.app.tasks.ingest:celery_app worker --loglevel=info --concurrency=1
```

On Windows add `--pool=solo` (the default prefork pool is not supported there):

```
python -m celery -A rag_service.app.tasks.ingest:celery_app worker --loglevel=info --concurrency=1 --pool=solo
```

`--concurrency=1` matters on the reference hardware (4 GB VRAM GPU): only one task, and so only one generation, runs at a time. Inside a process the module-level `GENERATION_LOCK` (`rag_service/app/rag/llm.py`) also serializes LLM calls, so concurrent `/ask` requests to one API process queue behind each other. The lock is per process: do not start several API workers or several Celery workers against one GPU.

## Errors

Every error body follows the team-wide convention:

```json
{"error_code": "contract_not_indexed", "message": "Contract 'CTR-EN-001' is not indexed.", "detail": {"contract_id": "CTR-EN-001"}}
```

Status codes: 404 (`contract_not_indexed`, `source_not_found`), 422 (`validation_error`), 502 (`llm_output_invalid`, the LLM never produced valid JSON). The `contract_id` path segment must match `^[A-Za-z0-9_-]{1,64}$`.

## Endpoints

The examples below were produced with the `local` profile (fake embedder and fake LLM) on `contract_en_001.txt`. Identifiers, scores and wording differ with real models. Request and response bodies follow the schemas in `rag_service/app/api/schemas.py` (proposed schemas, pending the joint schema meeting).

### POST /contracts/{contract_id}/ingest

Queues preprocessing, chunking, embedding and indexing. `source_type` is `sample` (bare file name such as `contract_en_001.txt`) or `minio` (object key ending in `.pdf` or `.txt`). Paths are never accepted. Ingestion is idempotent: re-ingesting replaces the contract chunks.

```json
{"source_type": "sample", "source_ref": "contract_en_001.txt", "supplier_id": "SUP-002", "language": "en"}
```

Response `202` while pending (`200` when already completed):

```json
{"contract_id": "CTR-EN-001", "task_id": "5191f70d-e890-43cd-a599-d39a25b99a54", "status": "completed", "chunks_indexed": 24}
```

### GET /contracts/{contract_id}/clauses

Lists the **indexed chunks** of the extracted clauses, one row per chunk ordered by `chunk_index`. The text is the indexed text, including the prepended heading when `CHUNK_PREPEND_TITLE` is on, and a clause split into several windows appears once per window. Returns 404 when the contract is not indexed.

```json
[
  {
    "clause_number": "5.1",
    "title": "Payment deadline",
    "text": "5.1 Payment deadline\nInvoices are payable within sixty (60) days from the invoice date.",
    "page_start": 2,
    "page_end": 2,
    "categories": ["payment_terms"],
    "parent_clause": "5",
    "chunk_id": "CTR-EN-001-c0012",
    "chunk_index": 12
  }
]
```

### POST /contracts/{contract_id}/search

Ranked chunks with vector, keyword and final scores, all in [0, 1]. `mode` is `hybrid` (default), `vector` or `keyword`. `top_k` is 1 to 50 (default 5). `categories` is optional and limited to the known categories. `evidence_found` is false when no chunk reaches the mode threshold.

```json
{"query": "payment deadline", "top_k": 2, "mode": "hybrid"}
```

```json
{
  "contract_id": "CTR-EN-001",
  "mode": "hybrid",
  "results": [
    {
      "chunk_id": "CTR-EN-001-c0012",
      "clause_number": "5.1",
      "page": 2,
      "text": "5.1 Payment deadline\nInvoices are payable within sixty (60) days from the invoice date.",
      "vector_score": 0.4264,
      "keyword_score": 0.7479,
      "final_score": 1.0
    }
  ],
  "evidence_found": true
}
```

### POST /contracts/{contract_id}/ask

Grounded answer with verified citations. A citation is kept only when its quote is found in the cited chunk and the clause number and page match. When nothing relevant is found the response has `evidence_found` false, no citations, confidence 0.0 and the LLM is not called. `top_k` is optional.

```json
{"question": "What is the payment deadline?"}
```

```json
{
  "contract_id": "CTR-EN-001",
  "question": "What is the payment deadline?",
  "answer": "5.1 Payment deadline\nInvoices are payable within sixty (60) days from the invoice date.",
  "evidence_found": true,
  "confidence": 0.8,
  "citations": [
    {
      "clause_number": "5.1",
      "page": 2,
      "quote": "5.1 Payment deadline\nInvoices are payable within sixty (60) days from the invoice date.",
      "chunk_id": "CTR-EN-001-c0012",
      "final_score": 1.0
    }
  ],
  "limitations": "Interpretation requires human validation.",
  "model_info": {"embedding": "fake-embedder@v1", "llm": "fake-llm@v1", "retrieval_config": "v1"}
}
```

With the production profile `model_info` names the real embedding model and `phi-3.5-mini-q4`. The LLM never computes amounts: the service only returns parsed parameters.

### POST /contracts/{contract_id}/analyze

Analyzes discrepancies against the contract. `supplier_id` is optional. Each item has a `status` among `supported_by_clause`, `contradicted_by_clause`, `no_relevant_clause` and `ambiguous`, citations, extracted parameters (rates, caps, periods, never computed amounts), `missing_evidence` and `human_validation_required` (always true).

```json
{
  "supplier_id": "SUP-002",
  "discrepancies": [
    {"discrepancy_id": "D-001", "type": "late_delivery", "description": "Delivery 5 days late", "supplier_id": "SUP-002"}
  ]
}
```

```json
{
  "contract_id": "CTR-EN-001",
  "items": [
    {
      "discrepancy_id": "D-001",
      "type": "late_delivery",
      "status": "supported_by_clause",
      "extracted_parameters": {"penalty_rate_percent": "0.25", "penalty_rate_period": "day", "penalty_cap_percent": "8"},
      "citations": [
        {
          "clause_number": "8.1",
          "page": 4,
          "quote": "If goods are delivered after the agreed date, the Supplier owes a late delivery penalty of 0.25 % per day of delay, calculated on the value excluding tax of the goods delivered late.",
          "chunk_id": "CTR-EN-001-c0019",
          "final_score": 0.976
        }
      ],
      "reasoning_summary": "Clause 8.1 retrieved for late_delivery; the clause plausibly covers this discrepancy. The audit engine must compute any amount; human validation is required.",
      "missing_evidence": [],
      "human_validation_required": true
    }
  ]
}
```

The real response also lists the neighbouring clauses 8 and 8.2 as citations. They are trimmed here.

### DELETE /contracts/{contract_id}/index

Removes the contract chunks from both the vector store and the full-text index.

```json
{"contract_id": "CTR-EN-001", "deleted_chunks": 24}
```

A second call returns the 404 `contract_not_indexed` error shown above.

## Tests

Unit tests (offline, no external service):

```
python -m pytest rag_service/tests -q -p no:cacheprovider -m "not integration"
```

Integration tests (real MinIO, Redis, PostgreSQL/pgvector, Ollama). Each test is skipped with a reason when its service is not configured. Set the variables you have, then run:

```
python -m pytest rag_service/tests/integration -m integration -q -p no:cacheprovider
```

| Variable | Service |
|---|---|
| `RAG_IT_MINIO_ENDPOINT`, `RAG_IT_MINIO_ACCESS_KEY`, `RAG_IT_MINIO_SECRET_KEY`, `RAG_IT_MINIO_BUCKET` | MinIO (`RAG_IT_MINIO_SECURE=1` for TLS) |
| `RAG_IT_REDIS_URL` | Redis, for example `redis://localhost:6379/5` |
| `RAG_IT_PG_DSN` | PostgreSQL with the pgvector extension |
| `RAG_IT_OLLAMA_URL` | Ollama, for example `http://localhost:11434` |

## Evaluation scripts

See `rag_service/docs/evaluation_report.md`. Offline commands:

```
python -m rag_service.eval.run_eval
python -m rag_service.eval.compare_chunking
python -m rag_service.eval.measure_latency
python -m rag_service.eval.measure_resources
python -m rag_service.eval.benchmark_embeddings
```

Results are written to `rag_service/eval/results/`. See also `rag_service/docs/known_limitations.md`.
