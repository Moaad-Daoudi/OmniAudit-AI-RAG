# E3-S0-03 — Technical Decision Note (Audit Engine & Multi-Agent Stack)

> **Ticket:** `E3-S0-03` (Sprint 0)  
> **Owner:** Engineer 3

---

## 1. Architecture Decision: Separate Service (`reconciliation_service`, port `8002`)

- **Decision:** Build Engineer 3 as a standalone FastAPI service (`reconciliation_service/`, port `8002`) that communicates with `doc_service` (`:8001`) and `rag_service` (`:8000`) over HTTP/JSON.
- **Why:** Matches the parallel 3-lane architecture in the team plan, avoids duplicating Engineer 1's OCR/PII pipeline or Engineer 2's RAG pipeline, and allows mock-first testing with local JSON fixtures.

---

## 2. Deterministic Engine First (`Decimal`, Zero LLM Math)

- **Decision:** Implement all 3-way matching, arithmetic recalculation, duplicate detection, and tolerance/penalty math in pure Python using `decimal.Decimal` and Pydantic v2 before adding any LLM agents.
- **Why:** Meets the 100% deterministic accuracy requirement in the project specification (Section 1.4 & 3.2) and prevents LLM hallucination on financial amounts.

---

## 3. Multi-Agent Orchestration: Semantic Kernel + Local Ollama (`Phi-3.5-mini` q4)

- **Decision:** Use **Semantic Kernel** (Python) backed by local **Ollama (`phi3.5:3.8b` 4-bit quantized)** for agent orchestration (A1 validation summary, A3 contract integration, A4 synthesis & dispute drafting), with a sequential generation lock and bounded context.
- **Why:**
  - Directly aligns with the target stack (project specification, Section 4) and Engineer 2's Semantic Kernel plugin (`rag_service/app/agent/sk_plugin.py`).
  - Respects the hardware ceiling (**4 GB VRAM, 16 GB RAM**) and **100% offline** production requirement (zero external AI API calls).
  - Supports a `local`/mock mode without Ollama so all unit & integration tests run fast on CPU in CI.

---

## 4. Async & Persistence

- **Decision:** FastAPI + Pydantic v2 for REST API; in-memory/JSON store for Sprint 1–4 prototypes, with PostgreSQL (audit logs & review decisions) and optional Celery + Redis worker in Sprint 5 for long-running multi-agent synthesis.
