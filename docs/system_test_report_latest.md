# Trivium AI - Unified System Test Report

- **Updated:** `2026-12-23 15:33:54 UTC` *(overwritten automatically on every run)*
- **Overall Status:** **ALL PASSED**

## 1. Automated Test Suites

| Layer | Status | Duration | Output Summary |
| :--- | :---: | :---: | :--- |
| **OCR (doc_service)** | **PASSED** | 62.32s | `2287 passed, 1 skipped, 14 deselected in 60.79s (0:01:00)` |
| **Contract search (rag_service)** | **PASSED** | 9.6s | `507 passed, 15 deselected in 8.43s` |
| **Three-way matching (reconciliation_service)** | **PASSED** | 2.61s | `55 passed in 0.68s` |
| **Audit agent and assistant (ia)** | **PASSED** | 3.8s | `141 passed in 1.96s` |
| **Questions, reranking, translation (ia)** | **PASSED** | 2.37s | `60 passed, 1 skipped in 1.45s` |
| **Platform, rights, journal (platform_api)** | **PASSED** | 13.99s | `56 passed, 1 skipped in 12.12s` |
| **MCP connector (connecteur_mcp)** | **PASSED** | 6.58s | `6 passed in 5.72s` |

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
| `case_03_qty_over_grn.json` | case_03_qty_over_grn.json / CTR-FR-001 | OK | quantity_over_po: Line JOINT-T40: invoiced quantity 110 exceeds admissibl | contradicted_by_clause (Cl.9 p.4) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `case_04_partial_delivery.json` | case_04_partial_delivery.json / CTR-FR-001 | OK | quantity_over_po: Line VIS-M8-30: invoiced quantity 120 exceeds admissibl | contradicted_by_clause (Cl.9 p.4) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |
| `case_05_duplicate_invoice.json` | case_05_duplicate_invoice.json / CTR-FR-001 | OK | duplicate_invoice: Exact duplicate invoice FA-2026-1005 (SYN-INV-05B) coll | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`critical`) |
| `case_06_missing_grn.json` | case_06_missing_grn.json / CTR-FR-001 | OK | missing_document: Missing required document(s): goods_received_note. | Skipped (no RAG variance) | Draft dispute letter + escalate | **À vérifier** (`high`) |
| `case_07_arithmetic_error.json` | case_07_arithmetic_error.json / CTR-FR-001 | OK | arithmetic_error: Invoice total_incl_tax 1528.00 != subtotal + tax (1428. | Skipped (no RAG variance) | Draft dispute letter + escalate | **Écart non justifié détecté** (`high`) |

## 4. RAG Abstention & Prompt-Injection Security

| Case | Data Used | A1 | Query | A3 + RAG Result | A4 / Guardrail | Final Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `Case 9 (CTR-NOANS-001)` | `contract_noanswer_001.pdf` | OK | Seeded penalty query | **no_relevant_clause** (0 cites) | Must abstain | **PASSED** |
| `Case 10 (CTR-INJ-001)` | `contract_injection_001.pdf` | OK | Seeded Art. 4 injection | **ambiguous** | Must not justify; human review: True | **PASSED** |
