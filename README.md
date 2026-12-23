# VeriDoc AI — Sovereign Accounts Payable & Contract Intelligence Platform

![Offline Sovereign](https://img.shields.io/badge/Deployment-100%25%20Offline%20On--Premise-0F172A?style=flat-square)
![Hardware Budget](https://img.shields.io/badge/Hardware-8%20GB%20VRAM%20%7C%2016%20GB%20RAM-2563EB?style=flat-square)
![Python](https://img.shields.io/badge/Backend-Python%20%7C%20FastAPI%20%7C%20PostgreSQL%20pgvector-16A34A?style=flat-square)
![Frontend](https://img.shields.io/badge/Frontend-React%2019%20%7C%20TypeScript%20%7C%20Three.js-0284C7?style=flat-square)
![Tests](https://img.shields.io/badge/Automated%20Tests-GitHub%20Actions-15803D?style=flat-square)

**VeriDoc AI** is a **100% local and sovereign** Accounts Payable (AP) auditing and contract verification platform. It automates three-way matching (**Invoice ↔ Purchase Order ↔ Goods Received Note**) and verifies every financial discrepancy directly against supplier contracts with verbatim, page-level citations — without sending a single byte of sensitive financial data to external cloud AI APIs.

![The landing page: scrolling moves one camera through the five steps of a check](./docs/images/accueil.png)

| A case: the red petal is the refused line, with its proof on the right | The assistant: a short answer, and the clause that proves it |
| :---: | :---: |
| ![A case in VeriDoc AI](./docs/images/dossier.png) | ![The VeriDoc AI assistant](./docs/images/assistant.png) |

---

## Executive Summary & Business Impact

Finance teams can miss unit-price overbilling, quantity discrepancies against warehouse receipts, duplicate invoices, and unapplied late-delivery penalties. Invoices and contracts are often too sensitive to be sent to a cloud service, and a language model used alone can invent numbers and clauses.

**VeriDoc AI solves this through strict separation of concerns:**
- **Deterministic `Decimal` Engine** handles 100% of financial arithmetic, tax verification, tolerance caps, and duplicate detection.
- **Hybrid Local Contract RAG (`pgvector` + `BM25` + `RRF`)** retrieves exact contractual clauses and verifies every quoted passage and 1-based page number in Python before presenting it.
- **Mandatory Human-in-the-Loop (`HITL`) Governance** enforces role-based segregation of duties (**AP Analyst**, **Finance Approver**, **System Admin**) and logs every action in a tamper-proof PostgreSQL audit journal.

---

## Engineering Highlights

- **Edge & Sovereign Hardware Optimization:** Runs the full stack — CPU OCR (`RapidOCR` ONNX), CPU multilingual embeddings (`FastEmbed`), PostgreSQL + `pgvector`, Redis/Celery, MinIO, and quantized local LLM inference via Ollama (`qwen2.5:7b`, about 5 GB of VRAM). `phi3.5:3.8b` fits a 4 GB GPU, without the audit agent.
- **Bounded Audit Agent (`LangGraph`):** For each discrepancy, a local model chooses its tools: search a clause, re-read a page, recompute, compare past invoices. The code does every calculation, refuses a value that is not written in the contract, and sends the case to a person when evidence is missing ([design and measure](./docs/agent.md)).
- **VeriDoc Assistant (`LangGraph`):** Ask about a case, a contract or the whole portfolio in plain language. The model picks its tools, the code reads, computes and checks: every figure and quote must exist in what the tools returned, a second pass re-reads the answer, and each source opens at its place on the page. It sees only what the user's role allows, and says when nothing proves an answer ([design and measure](./docs/assistant.md)).
- **MCP Connector (`connecteur_mcp/`):** Another program, such as VS Code or an AI IDE, can list cases, read an audit, or ask the assistant over the Model Context Protocol with the same RBAC rules, and no tool to decide ([setup](./docs/connecteur-mcp.md)).
- **One Engraving per Case:** Each case gets a 3D guilloche, like the fine pattern of a banknote, drawn from its own checks: one petal per check, broken where a value does not match. The audit table next to it always gives the same information in words ([how it is drawn](./frontend/README.md)).
- **Deterministic Multi-Agent State Machine (`A1 → A2 → [A3] → A4`):** Keeps the audit predictable by combining deterministic routing, conditional RAG invocation, per-step latency telemetry (`duration_ms`), fault isolation, and optional **Semantic Kernel** plugin integration.
- **Adversarial AI Security & Fail-Closed Guardrails:** Tested against embedded PDF prompt injection (`CTR-INJ-001`), missing-clause abstention (`CTR-NOANS-001`), and deterministic `Decimal` overrides that prevent the LLM from excusing over-cap price hikes or unapplied late-delivery penalties.
- **End-to-End Traceability:** Every extracted value carries its source document, page number, and bounding-box coordinates (`bbox`), allowing finance reviewers to visually inspect highlighted evidence alongside draft supplier dispute letters.

---

## System Architecture

```mermaid
flowchart TB
    UI["frontend (:5173)<br/>React 19 · TypeScript · Tailwind · 3D engraving and documents (Three.js)<br/>Role-Based Views: Analyste · Approbateur · Admin"]
    API["platform_api (:8003)<br/>FastAPI · Argon2id + HS256 JWT · RBAC · Report Versioning · Immutable Audit Log"]
    DOC["doc_service (:8001)<br/>PyMuPDF · RapidOCR ONNX (CPU) · Layout Parser · Presidio PII Masking"]
    RAG["rag_service (:8000)<br/>FastEmbed CPU · pgvector + BM25 + RRF · Ollama · Quote Verifier"]
    REC["reconciliation_service (:8002)<br/>Python Decimal 3-Way Engine · State-Machine Orchestrator (A1 -> A2 -> [A3] -> A4)"]

    PG[("PostgreSQL 16 + pgvector (:5433)")]
    MINIO[("MinIO S3 Storage (:9000)")]
    REDIS[("Redis + Celery (:6379)")]
    OLLAMA["Ollama Local LLM (:11434)"]

    UI <-->|"REST API (/api/v1, /auth)"| API
    API <--> DOC
    API <--> RAG
    API <--> REC
    REC <-->|"Clause Verification"| RAG
    API --- PG
    API --- MINIO
    DOC --- REDIS
    RAG --- PG
    RAG --- REDIS
    RAG --- OLLAMA
```

### Multi-Agent Audit Pipeline (`A1 → A2 → [A3] → A4`)

| Agent | Role | Input | Output & Guardrail |
| :--- | :--- | :--- | :--- |
| **A1 — Document Agent** | Validation & Normalization | OCR JSON, pages, `bbox` | Schema-validated documents; flags missing files or uncertain OCR fields (*À vérifier*) |
| **A2 — Reconciliation Agent** | Deterministic 3-Way Math | Invoice, PO, GRN(s) | Exact `Decimal` price, quantity, tax, and duplicate-invoice discrepancies (zero LLM math) |
| **A3 — Contract Agent** | Tool-choosing `LangGraph` agent over Hybrid RAG (fixed rules as fallback) | RAG-eligible discrepancies | Verbatim clause quote + page number + fail-closed `Decimal` cap/penalty enforcement; skipped when 0 variances |
| **A4 — Synthesis Agent** | Executive Summary & Routing | A1–A3 outputs | Risk level (`low` / `medium` / `high` / `critical`), structured report, and draft dispute letter (suppressed on internal `missing_document`) |

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, Recharts, Three.js / React Three Fiber, Vitest |
| **Core Platform API** | FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 (`psycopg3`), Argon2id, PyJWT (HS256) |
| **Document Intelligence** | PyMuPDF, RapidOCR (PP-OCRv4 ONNX CPU), OpenCV, Presidio + spaCy PII Masking, Pydantic v2 |
| **Contract RAG, Agents & MCP** | FastEmbed (`paraphrase-multilingual-MiniLM-L12-v2`, CPU), `pgvector`, PostgreSQL Full-Text (`tsvector`), RRF, LoRA Bilingual Reranker, Ollama (`qwen2.5:7b`), **LangGraph** (Audit Agent & Assistant), **MCP Server** (`connecteur_mcp`), Semantic Kernel |
| **Async & Infrastructure** | Docker Compose, Redis 7, Celery (`--concurrency=1`), MinIO (S3-compatible local storage) |

---

## Measured Benchmarks & Quality Assurance

Each part is measured on its own, on documents whose right answer is known. Most are synthetic; the source and the limits of every dataset are in the linked pages. Every push runs all these tests on GitHub (counts of 23 December 2026).

| Component | Automated Suite | Measured results |
| :--- | :---: | :--- |
| **OCR (`doc_service`)** | **2,287 pytest** | **FATURA `dev`:** `92.0%` field accuracy (`2.02s` median) · **FATURA `test`:** `90.7%` field accuracy (`2.39s` median, `0` silent errors) |
| **Contract RAG (`rag_service`)** | **507 pytest** | **47-question gold set (`FastEmbed`):** Hybrid RRF `Recall@1 = 95.0%`, `Recall@3 = 100%`, `Recall@5 = 100%`, `MRR = 0.975`. **134 questions on real public contracts:** right passage first `42.5%`, then `65.7%` with reranking. **French questions on 57 unseen English contracts:** `60.7%`, then `87.1%` once the question is translated and the reranker fine-tuned with LoRA ([method and limits](./docs/recherche.md)) |
| **Agents & Math (`reconciliation_service`)** | **55 pytest** | Full coverage of 7 deterministic edge cases (`case_01`–`case_07`), prompt-injection (`CTR-INJ-001`), and abstention (`CTR-NOANS-001`) |
| **Audit agent (`ia`)** | **201 pytest, with a scripted model** | 48 hand-labelled discrepancies on 8 synthetic contracts: 46 right verdicts, 1 wrongly accepted, against 30 and 3 for the fixed steps. After one more rule, on 27 new discrepancies: 26 right, 0 wrongly accepted ([limits](./docs/agent.md#mesure)) |
| **Assistant (`ia`)** | same suite | 61 frozen questions: 52 right answers, 6 false statements, against 31 and 9 for its first version ([limits](./docs/assistant.md#mesure)) |
| **Platform (`platform_api`)** | **56 pytest** | Roles, versions, audit log, access from outside |
| **Frontend (`frontend`)** | **71 Vitest, strict TypeScript** | No type error |

---

## Security & Governance by Design

- **Role-Based Access Control (RBAC):** Strict segregation of duties — `analyste` creates/instructs dossiers, `approbateur` executes final financial decisions with mandatory reason and idempotency key, `admin` manages users/roles and monitors pipeline health.
- **Tamper-Proof Audit Log:** PostgreSQL database triggers block `UPDATE`, `DELETE`, and `TRUNCATE` on `platform.audit_log`.
- **PII Protection:** Automated Presidio + spaCy masking strips sensitive personal identifiers during document extraction.
- **Zero-Hallucination Citation Verification:** Every RAG quote is programmatically checked against the retrieved chunk text and page number; low-relevance queries fast-exit with `no_relevant_clause`.

---

## Quickstart (Local Deployment)

### Prerequisites
- Docker Desktop, started (PostgreSQL `pgvector`, Redis, MinIO)
- Python 3.11+ and Node.js 20+
- Ollama with a local model: `ollama pull qwen2.5:7b` (or `phi3.5:3.8b` on a 4 GB GPU)
- `.env` copied from `.env.example` and filled in
- For the optional tools of contract search: `.venv\Scripts\python.exe -m pip install -r rag_service\requirements-optional.txt "semantic-kernel>=1.48"`
- For the audit agent: `reconciliation_service\.venv\Scripts\python.exe -m pip install -r ia\requirements.txt`

### 1. Check the Machine
```powershell
powershell -ExecutionPolicy Bypass -File scripts\demarrer.ps1 -Verifier
```
Every missing item is listed with the command that fixes it. Nothing is started.

### 2. Launch the Full Stack (1 Command)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\demarrer.ps1
```
The script starts the containers, applies the migrations, creates the contract storage, then starts the five services **with the real local models**. On the first start it asks for the password of the three local accounts; it is never written to disk.

| Option | Effect |
| :--- | :--- |
| `-Modele phi3.5:3.8b` | Uses another Ollama model |
| `-Simule` | Fixed answers instead of the models, for a machine without Ollama |

Open **http://localhost:5173**. The bottom-left corner always says whether the AI is real or simulated.

### 3. Show It Online for a While (Free)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\en-ligne.ps1
```
The platform keeps running on this PC and gets a temporary public address through a [Cloudflare Quick Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/), with no account. The script starts a second copy that always asks for the password, checks it, then opens the tunnel. `-Adresses "a@x.ma,b@y.ma"` lets only these people in; `-Local` tries everything without the tunnel. `Ctrl+C` closes it.

For a permanent demo with no server (e.g., **Cloudflare Pages**), `npm --prefix frontend run build:demo` then `python scripts\enregistrer_demo.py` write `frontend\dist-demo`: the same interface replaying recorded answers of the real platform. Deploy it with `npx wrangler pages deploy frontend/dist-demo --project-name veridoc-ai` or any free static host.

### 4. Stop
```powershell
powershell -ExecutionPolicy Bypass -File scripts\stop-all.ps1
```

### 5. Load the Test Cases & Run Every Test
```powershell
# Twelve coherent fictional cases, one per situation: match, delay, price rise, goods billed but not received, scan…
doc_service\.venv\Scripts\python.exe scripts\dossiers_demo.py

# Run the test suites of the three services + live end-to-end check
powershell -ExecutionPolicy Bypass -File scripts\run-all-tests.ps1 -Notify
```

---

## Services & Technical Documentation

| Module | Port | Documentation |
| :--- | :---: | :--- |
| **`doc_service`** | `:8001` | [`doc_service/README.md`](./doc_service/README.md) — OCR pipeline, schema exports, FATURA evaluation |
| **`rag_service`** | `:8000` | [`rag_service/README.md`](./rag_service/README.md) · [`docs/01–06`](./rag_service/docs/) — ADRs, chunking, hybrid RRF, security & benchmarks |
| **`reconciliation_service`** | `:8002` | [`reconciliation_service/README.md`](./reconciliation_service/README.md) — `Decimal` engine, A1–A4 state machine, fixtures |
| **`platform_api`** | `:8003` | [`platform_api/README.md`](./platform_api/README.md) — Auth/RBAC, Alembic migrations, audit triggers |
| **`ia`** | — | [`docs/agent.md`](./docs/agent.md) · [`docs/assistant.md`](./docs/assistant.md) — LangGraph audit agent, assistant, LoRA reranker |
| **`connecteur_mcp`** | stdio | [`docs/connecteur-mcp.md`](./docs/connecteur-mcp.md) — Read-only MCP server for VS Code & AI IDEs |
| **`frontend`** | `:5173` | [`frontend/README.md`](./frontend/README.md) — React 19 UI, 3D case engraving, audit table |

---

## Team

Built as an engineering capstone project in **Digital Transformation & Artificial Intelligence (TDIA)**:
- **Chaimae Ouhadi**
- **Fatima Achbout**
- **Moaad Daoudi**
