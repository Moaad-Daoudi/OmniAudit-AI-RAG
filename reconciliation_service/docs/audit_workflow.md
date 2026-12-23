# E3-S0-01 — End-to-End Audit Workflow & Functional Statuses

> **Ticket:** `E3-S0-01` (Sprint 0 — Research, Scope, and Shared Contracts)  
> **Owner:** Engineer 3 (Financial Reconciliation & Multi-Agent System)  
> **Aligned with:** the project specification (Sections 3.1, 3.2, 3.3), `doc_service` (`:8001`), and `rag_service` (`:8000`).

---

## 1. End-to-End 8-Step Nominal Flow

```mermaid
flowchart TD
    S1["1. Creation<br/>Open dossier + map supplier_id / contract_id"] --> S2["2. Import<br/>Upload Invoice PDF, PO, GRN, Contract PDF"]
    S2 --> S3["3. Extraction (doc_service :8001)<br/>PyMuPDF / RapidOCR + PII masking"]
    S3 -->|Technical failure| ERR["Erreur de traitement"]
    S3 --> S4["4. Validation (Agent A1)<br/>Check schema, mandatory fields, ok/uncertain/missing"]
    S4 -->|Missing PO/GRN, unknown currency, unit mismatch, or uncertain critical field| VER["À vérifier"]
    S4 -->|Required fields present| S5["5. Reconciliation (Agent A2 - Deterministic Decimal)<br/>Arithmetic + 3-way match (Invoice <-> PO <-> GRN)"]
    S5 -->|No blocking discrepancy| CONF["Conforme — à approuver"]
    S5 -->|Discrepancies found| S6["6. Contract Search (Agent A3 -> rag_service :8000)<br/>POST /contracts/{contract_id}/analyze"]
    S6 --> S7["7. Synthesis (Agent A4)<br/>Aggregate doc + contract evidence, compute Decimal penalties, draft dispute"]
    S7 -->|All discrepancies supported_by_clause| JUST["Écart contractuellement justifié"]
    S7 -->|Contradicted / no_relevant_clause / unresolved| UNJUST["Écart non justifié détecté"]
    S7 -->|Ambiguous clause| VER
    CONF --> S8["8. Human Review (HITL)<br/>Approve / Reject / Correct / Request Verification -> Audit Journal"]
    JUST --> S8
    UNJUST --> S8
    VER --> S8
```

### Step-by-Step Responsibilities

| Step | Actor / Service | Input | Output / Control |
|---|---|---|---|
| **1. Creation** | User / Engineer 3 API | Supplier name/ICE, `contract_id` | Dossier created with unique `dossier_id`, initial status `À traiter`, mapped `supplier_id` (`SUP-xxx`). |
| **2. Import** | User / Engineer 3 API | Invoice PDF, PO (PDF or JSON/CSV), GRN (PDF or JSON/CSV), Contract PDF | Files validated and linked to `dossier_id`. Contract ingested into `rag_service` if not already indexed. |
| **3. Extraction** | `doc_service` (`:8001`) | Raw PDFs | `ExtractionResult` JSON with typed values, `status` (`ok`, `uncertain`, `missing`, `invalid`), `confidence`, `page`, and `bbox`. |
| **4. Validation (A1)** | Engineer 3 (`A1`) | `ExtractionResult` JSONs | Checks mandatory fields, `po_reference` links, currency consistency, and unit comparability. Flags missing/uncertain data. |
| **5. Reconciliation (A2)** | Engineer 3 (`A2`, deterministic `Decimal`) | Validated Invoice + PO + GRN | Arithmetic checks (`line_total`, subtotal, tax, total), duplicate check, and 3-way match (`Δ price`, `Δ qty`) against tolerances. |
| **6. Contract Search (A3)** | Engineer 3 (`A3`) → `rag_service` (`:8000`) | Discrepancy list (`discrepancy_id`, `type`, `description`, `supplier_id`) | Clause citations (`clause_number`, `page`, `quote`, `chunk_id`), extracted parameter strings, and `status` per discrepancy. |
| **7. Synthesis (A4)** | Engineer 3 (`A4`) | Outputs of A1 + A2 + A3 | `Decimal` penalty/cap calculations in Python, unified evidence list, risk level, draft dispute letter (if needed), `human_validation_required: true`. |
| **8. Human Review** | AP Analyst / Finance Manager | Complete audit report + PDF/clause evidence | Human approves, rejects, edits fields, or requests verification. Decision + timestamp + rule/model versions logged in audit journal. |

---

## 2. Functional Statuses & Transition Rules

Every dossier always holds **one** of the 6 functional statuses defined in the project specification (Section 3.3):

| Status | Meaning | Trigger Condition | Human Action Required |
|---|---|---|---|
| **`À traiter`** | Dossier created/imported; pipeline not finished yet. | Initial state after Step 1/2, or queued in Celery. | Wait for processing. |
| **`À vérifier`** | Missing data, uncertain extraction, or unresolved ambiguity. | Missing PO/GRN, unknown currency, non-comparable units, critical `doc_service` field is `uncertain`/`missing`/`invalid`, or `rag_service` returns `ambiguous`. **Never auto-approve.** | Verify/correct extracted fields or supply missing document. |
| **`Conforme — à approuver`** | No blocking discrepancy detected under configured rules. | All required documents present & valid, arithmetic matches, and all 3-way match deltas are within configured tolerances. | Final human approval before payment. |
| **`Écart contractuellement justifié`** | Discrepancy detected, but a cited contract clause covers it. | A2 found a discrepancy (e.g. price revision or tolerance), and A3 received `supported_by_clause` from `rag_service` with valid `Decimal` parameter check. | Human confirms clause applicability and approves. |
| **`Écart non justifié détecté`** | Discrepancy detected with no supporting contract clause (or contradicted). | A2 found a discrepancy (or duplicate invoice), and `rag_service` returned `contradicted_by_clause` or `no_relevant_clause` (or `evidence_found: false`). | Human rejects invoice, requests verification, or approves sending draft dispute letter. |
| **`Erreur de traitement`** | Technical failure during pipeline execution. | `doc_service` HTTP `422`/`500`/`503`, `rag_service` HTTP `502`/`503`, or unhandled worker exception. | Retry job or admin intervention. |

---

## 3. Priority Rule When Multiple Conditions Occur

If a single dossier has multiple findings, the **highest-severity status wins** in this order:

1. **`Erreur de traitement`** *(pipeline did not complete)*
2. **`À vérifier`** *(missing PO/GRN, unknown currency, unit mismatch, or uncertain critical field — cannot reliably conclude conformity)*
3. **`Écart non justifié détecté`** *(at least one unjustified/contradicted discrepancy or duplicate invoice)*
4. **`Écart contractuellement justifié`** *(all detected discrepancies are supported by cited contract clauses)*
5. **`Conforme — à approuver`** *(only when all required data is present and zero blocking discrepancies exist)*

> **Invariant:** `human_validation_required` is **always `true`** on every completed audit report. No payment, rejection, or dispute email is ever sent automatically.
