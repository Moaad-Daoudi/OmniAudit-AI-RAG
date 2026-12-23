"""Generate real native PDF triplets (Invoice, PO, GRN + Contract) for live demo scenarios:
  1. Conforme — à approuver        (exact 3-way match, on-time delivery)
  2. Écart contractuellement justifié  (+1.68% price variance <= 3.0% cap in CTR-FR-001 Clause 4.2 p. 2)

Usage:
    python scripts/generate_scenario_pdfs.py           # generate PDFs in data/demo_scenarios/ + upload & reconcile live
    python scripts/generate_scenario_pdfs.py --no-seed # only generate PDFs
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from doc_service.tools.make_samples import (  # noqa: E402
    ClassicDoc,
    Line,
    Party,
    _date_ref,
    _text_ref,
    render_classic,
)

OUT_ROOT = REPO_ROOT / "data" / "demo_scenarios"
CONTRACT_PDF = REPO_ROOT / "rag_service" / "data" / "samples" / "pdf" / "contract_fr_001.pdf"
PLATFORM_URL = "http://127.0.0.1:8003"

SUPPLIER = Party("Atlas Composants SA", "001122334000056", "14 rue Ibn Batouta, 20250 Casablanca")
BUYER = Party("Nordia Industrie SARL", "009988776000043", "3 avenue Hassan II, 90000 Tanger")

BASE_ITEMS = [
    ("ROUL-6204", "Roulement à billes 6204", "unité", "200", "11.90"),
    ("JOINT-T40", "Joint torique 40 mm", "unité", "100", "2.35"),
    ("VIS-M8-30", "Vis tête hexagonale M8x30", "unité", "500", "0.42"),
]


def _make_lines(overrides: dict[str, tuple[str, str]] | None = None) -> list[Line]:
    result = []
    for ref, desc, unit, qty, price in BASE_ITEMS:
        q, p = (overrides or {}).get(ref, (qty, price))
        result.append(Line(ref, desc, Decimal(q), unit, Decimal(p), Decimal("20")))
    return result


def build_triplet(
    folder_name: str,
    po_num: str,
    grn_num: str,
    inv_num: str,
    po_date: date,
    expected_delivery: date,
    receipt_date: date,
    invoice_date: date,
    inv_overrides: dict[str, tuple[str, str]] | None = None,
) -> Path:
    dest = OUT_ROOT / folder_name
    dest.mkdir(parents=True, exist_ok=True)

    po_doc = ClassicDoc(
        kind="purchase_order",
        title="BON DE COMMANDE",
        references=[
            _text_ref("Commande N°", po_num, "document.po_number"),
            _date_ref("Date", po_date, "document.po_date"),
            _date_ref("Livraison prévue", expected_delivery, "document.expected_delivery_date"),
        ],
        supplier=SUPPLIER,
        buyer=BUYER,
        currency="EUR",
        lines=_make_lines(),
        footer="Commande passée selon le contrat-cadre CTR-FR-001.",
    )
    grn_doc = ClassicDoc(
        kind="goods_received_note",
        title="BON DE RÉCEPTION",
        references=[
            _text_ref("Bon N°", grn_num, "document.grn_number"),
            _date_ref("Date de réception", receipt_date, "document.receipt_date"),
            _text_ref("Réf. commande", po_num, "document.po_reference"),
        ],
        supplier=SUPPLIER,
        buyer=None,
        currency=None,
        lines=_make_lines(),
        footer="Document interne de réception - Nordia Industrie SARL.",
    )
    inv_doc = ClassicDoc(
        kind="invoice",
        title="FACTURE",
        references=[
            _text_ref("Facture N°", inv_num, "document.invoice_number"),
            _date_ref("Date", invoice_date, "document.invoice_date"),
            _date_ref("Échéance", invoice_date + timedelta(days=45), "document.due_date"),
            _text_ref("Réf. commande", po_num, "document.po_reference"),
        ],
        supplier=SUPPLIER,
        buyer=BUYER,
        currency="EUR",
        lines=_make_lines(inv_overrides),
        footer="Conditions de paiement : 45 jours à compter de la date de facture.",
    )

    (dest / "purchase_order.pdf").write_bytes(render_classic(po_doc)[0])
    (dest / "goods_received_note.pdf").write_bytes(render_classic(grn_doc)[0])
    (dest / "invoice.pdf").write_bytes(render_classic(inv_doc)[0])
    shutil.copy2(CONTRACT_PDF, dest / "contract.pdf")
    print(f"[OK] Generated 4 PDFs in {dest.relative_to(REPO_ROOT)}")
    return dest


def seed_dossier(folder: Path, fournisseur: str, contrat: str) -> None:
    with httpx.Client(base_url=PLATFORM_URL, headers={"X-Demo-Role": "analyste"}, timeout=180.0) as c:
        r = c.post("/api/v1/dossiers", json={"fournisseur": fournisseur, "contrat": contrat})
        r.raise_for_status()
        did = r.json()["id"]
        print(f"--> Created {fournisseur} ({contrat}) id={did}")
        for kind in ("invoice", "purchase_order", "goods_received_note", "contract"):
            with (folder / f"{kind}.pdf").open("rb") as fh:
                up = c.post(
                    f"/api/v1/dossiers/{did}/documents",
                    data={"type_document": kind},
                    files={"file": (f"{kind}.pdf", fh, "application/pdf")},
                )
            print(f"    Upload {kind}: {up.status_code} {up.json().get('message') or 'OK'}")
        rec = c.post(f"/api/v1/dossiers/{did}/rapprochements")
        print(f"    Reconcile: {rec.status_code} {rec.text}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-seed", action="store_true")
    args = parser.parse_args()

    # 1. Conforme — à approuver (exact prices, exact quantities, on-time delivery)
    f_conforme = build_triplet(
        folder_name="01_Conforme_Atlas_CTR-FR-001",
        po_num="PO-2026-0101",
        grn_num="BR-2026-0301",
        inv_num="FA-2026-0401",
        po_date=date(2026, 11, 5),
        expected_delivery=date(2026, 11, 26),
        receipt_date=date(2026, 11, 25),
        invoice_date=date(2026, 11, 27),
        inv_overrides=None,
    )

    # 2. Écart contractuellement justifié (+1.68% price variance <= 3.0% cap in Clause 4.2 p. 2)
    f_justifie = build_triplet(
        folder_name="02_Justifie_Atlas_CTR-FR-001",
        po_num="PO-2026-0102",
        grn_num="BR-2026-0302",
        inv_num="FA-2026-0402",
        po_date=date(2026, 11, 6),
        expected_delivery=date(2026, 11, 27),
        receipt_date=date(2026, 11, 26),
        invoice_date=date(2026, 11, 28),
        inv_overrides={"ROUL-6204": ("200", "12.10")},
    )

    if not args.no_seed:
        seed_dossier(f_conforme, "Atlas Composants SA (Conforme)", "CTR-FR-001")
        seed_dossier(f_justifie, "Atlas Composants SA (Écart Justifié +1,68%)", "CTR-FR-001")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
