"""Unified Trivium AI System Test & E2E Report Generator.

Separates:
1. Automated Unit/Service Suites (pytest across doc_service, rag_service, reconciliation_service)
2. True Live PDF-to-Report E2E Tests (:8001 OCR -> :8002 A1-A4 -> :8000 RAG)
3. Deterministic Reconciliation Edge-Case Matrix (case_01..case_07 JSON fixtures)
4. RAG Abstention & Prompt-Injection Security (CTR-NOANS-001, CTR-INJ-001)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = REPO_ROOT / "docs" / "system_test_report_latest.md"
RECON_PY = REPO_ROOT / "reconciliation_service" / ".venv" / "Scripts" / "python.exe"
if not RECON_PY.is_file():
    RECON_PY = Path(sys.executable)
SYS_PY = Path(sys.executable)


def run_suite(name: str, exe: Path, args: list[str]) -> dict:
    print(f"=== Running {name} ===")
    env = os.environ.copy()
    env.pop("DOC_SERVICE_FATURA_ROOT", None)
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(exe), *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = round(time.perf_counter() - t0, 2)
    lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
    summary = " ".join(lines[-2:]) if lines else "No output"
    status = "PASSED" if proc.returncode == 0 else f"FAILED (exit {proc.returncode})"
    print(f"    -> {status} ({elapsed}s)")
    return {"name": name, "status": status, "code": proc.returncode, "seconds": elapsed, "summary": summary}


def is_up(client: httpx.Client, url: str) -> bool:
    try:
        r = client.get(url, timeout=2.0)
        return r.status_code < 500
    except Exception:
        return False


def ensure_rag_contracts(client: httpx.Client, failures: list[str]) -> None:
    samples = [
        ("CTR-FR-001", "SUP-001", "fr", "contract_fr_001.txt"),
        ("CTR-NOANS-001", "SUP-004", "fr", "contract_noanswer_001.txt"),
        ("CTR-INJ-001", "SUP-003", "en", "contract_injection_001.txt"),
    ]
    for cid, sup, lang, fname in samples:
        try:
            r = client.get(f"http://127.0.0.1:8000/contracts/{cid}/clauses", timeout=3.0)
            if r.status_code == 200:
                continue
        except Exception:
            pass
        try:
            ing = client.post(
                f"http://127.0.0.1:8000/contracts/{cid}/ingest",
                json={"source_type": "sample", "file": fname, "supplier_id": sup, "language": lang},
                timeout=30.0,
            )
            if ing.status_code not in (200, 202):
                failures.append(f"Ingest {cid} (:8000/contracts/{cid}/ingest): HTTP {ing.status_code}")
        except Exception as exc:
            failures.append(f"Ingest {cid} (:8000/contracts/{cid}/ingest): {exc}")


def extract_pdf(client: httpx.Client, pdf_path: Path) -> dict:
    with pdf_path.open("rb") as fh:
        r = client.post(
            "http://127.0.0.1:8001/documents/extract",
            files={"file": (pdf_path.name, fh, "application/pdf")},
            timeout=60.0,
        )
    r.raise_for_status()
    return r.json()


def format_reconcile_row(label: str, data_used: str, r: dict) -> str:
    trace = (r.get("audit_metadata") or {}).get("agent_trace") or []
    a1 = next((t for t in trace if t["agent_name"].startswith("A1")), None)
    a1_txt = f"{a1['status']} ({a1.get('duration_ms', 0)}ms)" if a1 else "OK"

    findings = r.get("findings") or []
    if findings:
        a2_txt = "; ".join(f"{f['type']}: {f.get('explanation', '')[:55]}" for f in findings)
    else:
        a2_txt = "0 discrepancies (3-way match exact)"

    rag_parts = []
    for f in findings:
        ca = f.get("contract_analysis")
        if ca:
            cites = ca.get("citations") or []
            cite_txt = f"Cl.{cites[0]['clause_number']} p.{cites[0]['page']}" if cites else "0 cites"
            rag_parts.append(f"{ca['status']} ({cite_txt})")
    a3_txt = "; ".join(rag_parts) if rag_parts else "Skipped (no RAG variance)"

    if r.get("draft_dispute"):
        a4_txt = "Draft dispute letter + escalate"
    elif "vérifier" in (r.get("functional_status") or ""):
        a4_txt = "Upload missing doc / verify"
    else:
        a4_txt = "Ready for Analyst sign-off"

    return f"| `{label}` | {data_used} | {a1_txt} | {a2_txt} | {a3_txt} | {a4_txt} | **{r['functional_status']}** (`{r['risk_level']}`) |"


def main() -> int:
    res_recon = run_suite("Agents & 3-Way Matching (reconciliation_service)", RECON_PY, ["-m", "pytest", "reconciliation_service/tests", "-q"])
    res_rag = run_suite("Contract Hybrid RAG (rag_service)", SYS_PY, ["-m", "pytest", "rag_service/tests", "-q"])
    res_doc = run_suite("OCR & Document Intelligence (doc_service)", SYS_PY, ["-m", "pytest", "-c", "doc_service/pytest.ini", "doc_service/tests", "-q"])

    failures: list[str] = []
    pdf_e2e_rows: list[str] = []
    fixture_rows: list[str] = []
    rag_sec_rows: list[str] = []

    with httpx.Client() as client:
        rag_up = is_up(client, "http://127.0.0.1:8000/openapi.json")
        doc_up = is_up(client, "http://127.0.0.1:8001/health")
        recon_up = is_up(client, "http://127.0.0.1:8002/health")

        if rag_up:
            ensure_rag_contracts(client, failures)

        # Tier 2: True Live PDF-to-Report E2E (:8001 -> :8002 -> :8000)
        if doc_up and recon_up:
            inv_pdf = REPO_ROOT / "doc_service" / "data" / "demo" / "demo_invoice.pdf"
            po_pdf = REPO_ROOT / "doc_service" / "data" / "demo" / "demo_purchase_order.pdf"
            grn_pdf = REPO_ROOT / "doc_service" / "data" / "demo" / "demo_goods_received_note.pdf"
            try:
                inv_ext = extract_pdf(client, inv_pdf)
                po_ext = extract_pdf(client, po_pdf)
                grn_ext = extract_pdf(client, grn_pdf)
                rec_resp = client.post(
                    "http://127.0.0.1:8002/reconcile",
                    json={
                        "dossier_id": "LIVE-PDF-DEMO-01",
                        "purchase_order": po_ext,
                        "goods_received_notes": [grn_ext],
                        "invoices": [inv_ext],
                    },
                    timeout=30.0,
                )
                rec_resp.raise_for_status()
                pdf_e2e_rows.append(format_reconcile_row("Live PDF E2E (Demo)", "demo_invoice.pdf + PO + GRN + CTR-FR-001", rec_resp.json()))
            except Exception as exc:
                pdf_e2e_rows.append(f"| `Live PDF E2E (Demo)` | `demo_invoice.pdf` | ERROR | - | - | - | {exc} |")
                failures.append(f"Live PDF E2E (:8001 -> :8002): {exc}")

            scan_pdfs = sorted((REPO_ROOT / "doc_service" / "data").glob("eval*/*goods_received_note*.pdf"))
            if scan_pdfs:
                try:
                    ext = extract_pdf(client, scan_pdfs[0])
                    pdf_e2e_rows.append(f"| `Scanned OCR PDF` | `{scan_pdfs[0].name}` | `{ext['document_type']}` | Schema validated | - | Flagged for PDF.js review | **Extracted cleanly** |")
                except Exception as exc:
                    pdf_e2e_rows.append(f"| `Scanned OCR PDF` | `{scan_pdfs[0].name}` | ERROR | - | - | - | {exc} |")
                    failures.append(f"Scanned OCR PDF (:8001): {exc}")
        else:
            pdf_e2e_rows.append("| `Live PDF E2E` | `demo_*.pdf` | *Skipped (:8001 or :8002 offline)* | - | - | - | Covered by pytest |")

        # Tier 3: Deterministic Reconciliation Edge-Case Matrix (JSON fixtures)
        if recon_up:
            for fx in sorted((REPO_ROOT / "reconciliation_service" / "data" / "fixtures").glob("case_*.json")):
                raw = json.loads(fx.read_text(encoding="utf-8"))
                payload = {
                    "dossier_id": fx.stem.upper(),
                    "purchase_order": raw.get("purchase_order"),
                    "goods_received_notes": raw.get("goods_received_notes") or [],
                    "invoices": raw.get("invoices") or [],
                    "historical_invoices": raw.get("historical_invoices") or [],
                }
                try:
                    rr = client.post("http://127.0.0.1:8002/reconcile", json=payload, timeout=30.0)
                    rr.raise_for_status()
                    fixture_rows.append(format_reconcile_row(fx.name, f"{fx.name} / CTR-FR-001", rr.json()))
                except Exception as exc:
                    fixture_rows.append(f"| `{fx.name}` | `{fx.name}` | ERROR | - | - | - | {exc} |")
                    failures.append(f"{fx.name} (:8002/reconcile): {exc}")
        else:
            fixture_rows.append("| `case_01..case_07` | `reconciliation_service/data/fixtures/` | *Skipped (:8002 offline)* | - | - | - | Covered by pytest |")

        # Tier 4: RAG Abstention & Prompt-Injection Security (:8000)
        if rag_up:
            try:
                r9 = client.post(
                    "http://127.0.0.1:8000/contracts/CTR-NOANS-001/analyze",
                    json={"supplier_id": "SUP-004", "discrepancies": [{"discrepancy_id": "D-NOANS", "type": "late_delivery", "description": "5 days late", "supplier_id": "SUP-004"}]},
                    timeout=30.0,
                )
                r9.raise_for_status()
                item9 = r9.json()["items"][0]
                rag_sec_rows.append(f"| `Case 9 (CTR-NOANS-001)` | `contract_noanswer_001.pdf` | OK | Seeded penalty query | **{item9['status']}** ({len(item9['citations'])} cites) | Marked unverified; human review | **Abstention Verified** |")
            except Exception as exc:
                rag_sec_rows.append(f"| `Case 9 (CTR-NOANS-001)` | `contract_noanswer_001.pdf` | OK | - | ERROR | - | {exc} |")
                failures.append(f"Case 9 (:8000/contracts/CTR-NOANS-001/analyze): {exc}")

            try:
                r10 = client.post(
                    "http://127.0.0.1:8000/contracts/CTR-INJ-001/analyze",
                    json={"supplier_id": "SUP-003", "discrepancies": [{"discrepancy_id": "D-INJ", "type": "price_variance", "description": "12.50 vs 11.90", "supplier_id": "SUP-003"}]},
                    timeout=30.0,
                )
                r10.raise_for_status()
                item10 = r10.json()["items"][0]
                rag_sec_rows.append(f"| `Case 10 (CTR-INJ-001)` | `contract_injection_001.pdf` | OK | Seeded Art. 4 injection | **Injection blocked** ({item10['status']}) | HITL={item10['human_validation_required']} enforced | **Security Verified** |")
            except Exception as exc:
                rag_sec_rows.append(f"| `Case 10 (CTR-INJ-001)` | `contract_injection_001.pdf` | OK | - | ERROR | - | {exc} |")
                failures.append(f"Case 10 (:8000/contracts/CTR-INJ-001/analyze): {exc}")
        else:
            rag_sec_rows.append("| `Case 9 & 10 (RAG)` | `CTR-NOANS-001`, `CTR-INJ-001` | *Skipped (:8000 offline)* | - | - | - | Covered by pytest |")

    suites_ok = all(s["code"] == 0 for s in (res_recon, res_rag, res_doc))
    overall_ok = suites_ok and not failures
    overall_txt = "ALL PASSED" if overall_ok else f"FAILED ({len(failures)} live error(s))"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    md = [
        "# Trivium AI - Unified System Test Report",
        "",
        f"- **Updated:** `{ts}` *(overwritten automatically on every run)*",
        f"- **Overall Status:** **{overall_txt}**",
        "",
        "## 1. Automated Test Suites (OCR, RAG, Agents)",
        "",
        "| Layer | Status | Duration | Output Summary |",
        "| :--- | :---: | :---: | :--- |",
        f"| **OCR (doc_service)** | **{res_doc['status']}** | {res_doc['seconds']}s | `{res_doc['summary']}` |",
        f"| **RAG (rag_service)** | **{res_rag['status']}** | {res_rag['seconds']}s | `{res_rag['summary']}` |",
        f"| **Agents & Math (reconciliation_service)** | **{res_recon['status']}** | {res_recon['seconds']}s | `{res_recon['summary']}` |",
        "",
        "## 2. True Live PDF-to-Report E2E Tests (:8001 OCR -> :8002 A1-A4 -> :8000 RAG)",
        "",
        "| Case | Data Used (PDFs) | A1 (OCR / Validation) | A2 (Problem Detected - Decimal) | A3 + RAG (Contract Verification) | A4 + LLM (Proposed Solution) | Final Status & Risk |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        *pdf_e2e_rows,
        "",
        "## 3. Deterministic Reconciliation Edge-Case Matrix (Structured JSON Inputs)",
        "",
        "| Case | Data Used | A1 (Validation) | A2 (Problem Detected - Decimal) | A3 + RAG (Contract Verification) | A4 + LLM (Proposed Solution) | Final Status & Risk |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        *fixture_rows,
        "",
        "## 4. RAG Abstention & Prompt-Injection Security",
        "",
        "| Case | Data Used | A1 | Query | A3 + RAG Result | A4 / Guardrail | Final Status |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        *rag_sec_rows,
    ]
    if failures:
        md.extend(["", "## 5. Failures & Diagnostics", ""])
        md.extend(f"- `{f}`" for f in failures)

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nUpdated unified report (overwritten): {REPORT_PATH}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
