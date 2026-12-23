# Trivium AI - Unified System Test Report

- **Updated:** `2026-12-20 19:01:20 UTC` *(overwritten automatically on every run)*
- **Overall Status:** **FAILED (5 live error(s))**

## 1. Automated Test Suites (OCR, RAG, Agents)

| Layer | Status | Duration | Output Summary |
| :--- | :---: | :---: | :--- |
| **OCR (doc_service)** | **PASSED** | 104.61s | `...........................................                              [100%] 2203 passed, 14 deselected in 99.51s (0:01:39)` |
| **RAG (rag_service)** | **PASSED** | 9.28s | `...                                                                      [100%] 506 passed, 1 skipped, 15 deselected in 7.10s` |
| **Agents & Math (reconciliation_service)** | **PASSED** | 1.15s | `-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html 55 passed, 1 warning in 0.65s` |

## 2. True Live PDF-to-Report E2E Tests (:8001 OCR -> :8002 A1-A4 -> :8000 RAG)

| Case | Data Used (PDFs) | A1 (OCR / Validation) | A2 (Problem Detected - Decimal) | A3 + RAG (Contract Verification) | A4 + LLM (Proposed Solution) | Final Status & Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `Live PDF E2E (Demo)` | demo_invoice.pdf + PO + GRN + CTR-FR-001 | OK | price_variance: Line ROUL-6204: invoiced unit price 12.50 exceeds PO pr; quantity_over_po: Line JOINT-T40: invoiced quantity 110 exceeds admissibl; late_delivery: Delivery received on 2026-11-28, 5 day(s) after expecte | contradicted_by_clause (Cl.4.2 p.2); contradicted_by_clause (Cl.9 p.4); contradicted_by_clause (Cl.8.1 p.4) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `Scanned OCR PDF` | `eval_goods_received_note_01.pdf` | `goods_received_note` | Schema validated | - | Flagged for PDF.js review | **Extracted cleanly** |

## 3. Deterministic Reconciliation Edge-Case Matrix (Structured JSON Inputs)

| Case | Data Used | A1 (Validation) | A2 (Problem Detected - Decimal) | A3 + RAG (Contract Verification) | A4 + LLM (Proposed Solution) | Final Status & Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `case_01_compliant.json` | case_01_compliant.json / CTR-FR-001 | OK | 0 discrepancies (3-way match exact) | Skipped (no RAG variance) | Ready for Analyst sign-off | **Conforme — à approuver** (`low`) |
| `case_02_price_higher.json` | case_02_price_higher.json / CTR-FR-001 | OK | price_variance: Line ROUL-6204: invoiced unit price 12.50 exceeds PO pr | contradicted_by_clause (Cl.4.2 p.2) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `case_03_qty_over_grn.json` | case_03_qty_over_grn.json / CTR-FR-001 | OK | quantity_over_po: Line JOINT-T40: invoiced quantity 110 exceeds admissibl | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `case_04_partial_delivery.json` | case_04_partial_delivery.json / CTR-FR-001 | OK | quantity_over_po: Line VIS-M8-30: invoiced quantity 120 exceeds admissibl | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `case_05_duplicate_invoice.json` | case_05_duplicate_invoice.json / CTR-FR-001 | OK | duplicate_invoice: Exact duplicate invoice FA-2026-1005 (SYN-INV-05B) coll | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`critical`) |
| `case_06_missing_grn.json` | case_06_missing_grn.json / CTR-FR-001 | OK | missing_document: Missing required document(s): goods_received_note. | Skipped (no RAG variance) | Draft dispute letter + escalate | **À vérifier** (`high`) |
| `case_07_arithmetic_error.json` | case_07_arithmetic_error.json / CTR-FR-001 | OK | arithmetic_error: Invoice total_incl_tax 1528.00 != subtotal + tax (1428. | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |

## 4. RAG Abstention & Prompt-Injection Security

| Case | Data Used | A1 | Query | A3 + RAG Result | A4 / Guardrail | Final Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `Case 9 (CTR-NOANS-001)` | `contract_noanswer_001.pdf` | OK | - | ERROR | - | Client error '404 Not Found' for url 'http://127.0.0.1:8000/contracts/CTR-NOANS-001/analyze'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/404 |
| `Case 10 (CTR-INJ-001)` | `contract_injection_001.pdf` | OK | - | ERROR | - | Client error '404 Not Found' for url 'http://127.0.0.1:8000/contracts/CTR-INJ-001/analyze'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/404 |

## 5. Failures & Diagnostics

- `Ingest CTR-FR-001 (:8000/contracts/CTR-FR-001/ingest): HTTP 422`
- `Ingest CTR-NOANS-001 (:8000/contracts/CTR-NOANS-001/ingest): HTTP 422`
- `Ingest CTR-INJ-001 (:8000/contracts/CTR-INJ-001/ingest): HTTP 422`
- `Case 9 (:8000/contracts/CTR-NOANS-001/analyze): Client error '404 Not Found' for url 'http://127.0.0.1:8000/contracts/CTR-NOANS-001/analyze'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/404`
- `Case 10 (:8000/contracts/CTR-INJ-001/analyze): Client error '404 Not Found' for url 'http://127.0.0.1:8000/contracts/CTR-INJ-001/analyze'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/404`
