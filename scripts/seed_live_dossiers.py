"""Organize ALL real company PDF bundles (doc_service + rag_service) and seed live dossiers into platform_api (:8003).

Usage:
    python scripts/seed_live_dossiers.py --copy-only   # organize all ~50 company folders in data/dossiers/ (<1s)
    python scripts/seed_live_dossiers.py --limit 10    # organize + seed 10 live dossiers into :8003
    python scripts/seed_live_dossiers.py --all         # organize + seed ALL discovered dossiers into :8003
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = REPO_ROOT / "data" / "dossiers"
PRESENTATION_ROOT = REPO_ROOT / "data" / "presentation_10_cases"
PLATFORM_URL = "http://127.0.0.1:8003"

CONTRACTS = [
    ("CTR-FR-001", "rag_service/data/samples/pdf/contract_fr_001.pdf"),
    ("CTR-MA-001", "rag_service/data/samples/pdf/contract_ma_001.pdf"),
    ("CTR-MA-002", "rag_service/data/samples/pdf/contract_ma_002.pdf"),
    ("CTR-MA-003", "rag_service/data/samples/pdf/contract_ma_003.pdf"),
    ("CTR-MA-004", "rag_service/data/samples/pdf/contract_ma_004.pdf"),
    ("CTR-MA-005", "rag_service/data/samples/pdf/contract_ma_005.pdf"),
    ("CTR-EN-001", "rag_service/data/samples/pdf/contract_en_001.pdf"),
    ("CTR-OCR-001", "rag_service/data/samples/pdf/contract_ocr_noisy_001.pdf"),
    ("CTR-NOANS-001", "rag_service/data/samples/pdf/contract_noanswer_001.pdf"),
    ("CTR-INJ-001", "rag_service/data/samples/pdf/contract_injection_001.pdf"),
]


def discover_companies() -> list[dict]:
    companies: list[dict] = [
        {
            "folder": "01_Atlas_Composants_SA_CTR-FR-001",
            "fournisseur": "Atlas Composants SA",
            "contrat": "CTR-FR-001",
            "files": {
                "invoice": "doc_service/data/demo/demo_invoice.pdf",
                "purchase_order": "doc_service/data/demo/demo_purchase_order.pdf",
                "goods_received_note": "doc_service/data/demo/demo_goods_received_note.pdf",
                "contract": "rag_service/data/samples/pdf/contract_fr_001.pdf",
            },
        },
        {
            "folder": "02_Atlas_Fournitures_SARL_CTR-MA-001",
            "fournisseur": "Atlas Fournitures SARL",
            "contrat": "CTR-MA-001",
            "files": {
                "invoice": "doc_service/data/samples/invoice_001.pdf",
                "purchase_order": "doc_service/data/samples/purchase_order_001.pdf",
                "goods_received_note": "doc_service/data/samples/goods_received_note_001.pdf",
                "contract": "rag_service/data/samples/pdf/contract_ma_001.pdf",
            },
        },
        {
            "folder": "03_Atlas_Fournitures_Scan_CTR-OCR-001",
            "fournisseur": "Atlas Fournitures SARL (Scan OCR)",
            "contrat": "CTR-OCR-001",
            "files": {
                "invoice": "doc_service/data/samples/invoice_001_scan.pdf",
                "purchase_order": "doc_service/data/samples/purchase_order_001.pdf",
                "goods_received_note": "doc_service/data/samples/goods_received_note_001_scan.pdf",
                "contract": "rag_service/data/samples/pdf/contract_ocr_noisy_001.pdf",
            },
        },
    ]

    idx = len(companies) + 1
    eval_dirs = sorted((REPO_ROOT / "doc_service" / "data").glob("eval*"))
    contract_i = 0
    for eval_dir in eval_dirs:
        if not eval_dir.is_dir():
            continue
        prefix = eval_dir.name
        inv_files = sorted(
            p for p in eval_dir.glob(f"{prefix}_invoice_*.pdf")
            if "_scan" not in p.stem
        )
        for inv_path in inv_files:
            m = re.search(r"_invoice_(\d+)$", inv_path.stem)
            if not m:
                continue
            num = m.group(1)
            po_path = eval_dir / f"{prefix}_purchase_order_{num}.pdf"
            grn_path = eval_dir / f"{prefix}_goods_received_note_{num}.pdf"
            ctr_id, ctr_rel = CONTRACTS[contract_i % len(CONTRACTS)]
            contract_i += 1

            files: dict[str, str] = {
                "invoice": str(inv_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "contract": ctr_rel,
            }
            if po_path.exists():
                files["purchase_order"] = str(po_path.relative_to(REPO_ROOT)).replace("\\", "/")
            if grn_path.exists():
                files["goods_received_note"] = str(grn_path.relative_to(REPO_ROOT)).replace("\\", "/")

            companies.append(
                {
                    "folder": f"{idx:02d}_{prefix}_case_{num}_{ctr_id}",
                    "fournisseur": f"Fournisseur {prefix.upper()}-{num}",
                    "contrat": ctr_id,
                    "files": files,
                }
            )
            idx += 1

    return companies


def organize_folders(companies: list[dict]) -> list[dict]:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    bundles = []
    for comp in companies:
        dest_dir = OUT_ROOT / comp["folder"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied: dict[str, Path] = {}
        for kind, rel_src in comp["files"].items():
            src = REPO_ROOT / rel_src
            if not src.exists():
                continue
            dst = dest_dir / f"{kind}.pdf"
            shutil.copy2(src, dst)
            copied[kind] = dst
        bundles.append({**comp, "dir": dest_dir, "copied": copied})
    print(f"[OK] Organized {len(bundles)} company PDF folders in {OUT_ROOT.relative_to(REPO_ROOT)}")

    # Copy the 10 reserved presentation cases (eval cases 01..10 covering all 10 contracts)
    PRESENTATION_ROOT.mkdir(parents=True, exist_ok=True)
    reserved = [b for b in bundles if b["folder"].startswith(tuple(f"{n:02d}_eval_case_" for n in range(4, 14)))]
    for idx, b in enumerate(reserved, start=1):
        pdir = PRESENTATION_ROOT / f"Case_{idx:02d}_{b['contrat']}"
        pdir.mkdir(parents=True, exist_ok=True)
        for kind, src_pdf in b["copied"].items():
            shutil.copy2(src_pdf, pdir / f"{kind}.pdf")
    print(f"[OK] Prepared {len(reserved)} reserved presentation folders in {PRESENTATION_ROOT.relative_to(REPO_ROOT)}")
    return bundles


def seed_platform(bundles: list[dict], base_url: str) -> None:
    headers = {"X-Demo-Role": "analyste"}
    with httpx.Client(base_url=base_url, headers=headers, timeout=180.0) as client:
        existing_resp = client.get("/api/v1/dossiers?page=1&page_size=100")
        if existing_resp.status_code != 200:
            print(
                f"[ERROR] platform_api ({base_url}) returned {existing_resp.status_code}: {existing_resp.text}"
            )
            print("Make sure platform_api is running with $env:PLATFORM_NO_AUTH='1'")
            sys.exit(1)
        existing_keys = {
            (d.get("supplier"), d.get("contrat"))
            for d in existing_resp.json().get("items", [])
        }

        for i, bundle in enumerate(bundles, start=1):
            key = (bundle["fournisseur"], bundle["contrat"])
            if key in existing_keys:
                print(f"[{i}/{len(bundles)}] [SKIP] Already exists: {key[0]} ({key[1]})")
                continue

            print(f"\n[{i}/{len(bundles)}] Creating dossier: {bundle['fournisseur']} ({bundle['contrat']})")
            r = client.post(
                "/api/v1/dossiers",
                json={"fournisseur": bundle["fournisseur"], "contrat": bundle["contrat"]},
            )
            if r.status_code not in (200, 201):
                print(f"    [ERROR] Create failed ({r.status_code}): {r.text}")
                continue
            dossier_id = r.json()["id"]

            for kind in ("invoice", "purchase_order", "goods_received_note", "contract"):
                pdf_path = bundle["copied"].get(kind)
                if not pdf_path:
                    continue
                with pdf_path.open("rb") as fh:
                    up = client.post(
                        f"/api/v1/dossiers/{dossier_id}/documents",
                        data={"type_document": kind},
                        files={"file": (pdf_path.name, fh, "application/pdf")},
                    )
                if up.status_code in (200, 201):
                    print(f"    Uploaded {kind}: {up.json().get('message') or 'OK'}")
                else:
                    print(f"    [WARN] Upload {kind} failed ({up.status_code}): {up.text}")

            rec = client.post(f"/api/v1/dossiers/{dossier_id}/rapprochements")
            if rec.status_code in (200, 201):
                data = rec.json()
                print(f"    [DONE] Reconciliation complete (report={data.get('id')}, warnings={len(data.get('avertissements', []))})")
            else:
                print(f"    [WARN] Reconciliation returned {rec.status_code}: {rec.text}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Organize ALL company PDFs and seed live VeriDoc AI dossiers")
    parser.add_argument("--copy-only", action="store_true", help="Only organize data/dossiers/ without calling platform_api")
    parser.add_argument("--all", action="store_true", help="Seed ALL discovered dossiers into platform_api")
    parser.add_argument("--skip-presentation", action="store_true", help="Skip the 10 reserved presentation cases so you can upload them live")
    parser.add_argument("--limit", type=int, default=10, help="Number of dossiers to seed (default: 10; ignored with --all)")
    parser.add_argument("--url", default=PLATFORM_URL, help="platform_api base URL")
    args = parser.parse_args()

    companies = discover_companies()
    bundles = organize_folders(companies)
    if args.skip_presentation:
        reserved_prefixes = tuple(f"{n:02d}_eval_case_" for n in range(4, 14))
        bundles = [b for b in bundles if not b["folder"].startswith(reserved_prefixes)]
        print(f"[INFO] Skipped 10 presentation cases -> {len(bundles)} dossiers ready to seed")
    if not args.copy_only:
        target = bundles if args.all else bundles[: args.limit]
        seed_platform(target, args.url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
