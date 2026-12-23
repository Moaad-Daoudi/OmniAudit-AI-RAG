"""Contrôle externe sur des factures que le projet n'a pas dessinées : français et portugais.

Deux échantillons tirés une fois pour toutes, avant tout entraînement :

- ``fr`` : 20 factures par mise en page, prises dans la partie *test* de
  french-invoices-synthetic (synthétique ; propre, scan, photo, fax) ;
- ``pt`` : 100 images d'InvoicesReceiptsPT (photos et scans, portugais). Les règles et le
  français n'y sont pas préparés : ce score mesure le transfert, pas la qualité attendue.

Le manifeste versionné contient les noms de fichiers et leurs empreintes SHA-256, jamais les
valeurs : les factures portugaises peuvent citer de vraies personnes.

    python -m doc_service.tools.public_benchmark freeze            # une seule fois
    python -m doc_service.tools.public_benchmark run fr --workers 4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pymupdf

from doc_service.tools.fetch_public_datasets import DATASETS

MANIFEST = Path(__file__).resolve().parents[1] / "data" / "public_benchmark" / "manifest.json"
SEED = 20261222
FR_PER_LAYOUT = 20
PT_DOCUMENTS = 100
PAGE_WIDTH = 595.0
"""Largeur A4 en points : la page est ensuite lue à 200 points par pouce, comme un scan."""

TOTALS = "document.totals."
CORRECT = ("correct", "correct_flagged")
OUTCOMES = (*CORRECT, "wrong_silent", "wrong_flagged", "invalid", "missed")


# ------------------------------------------------------------------ vérité
def truth_fr(target: dict) -> dict[str, str | None]:
    """Valeurs attendues ; ``None`` = le champ n'est pas imprimé.

    Avec plusieurs taux, la facture imprime la TVA de chaque taux mais rarement leur somme :
    ``total_tax`` n'est alors pas noté, car il faudrait le calculer et non le lire.
    """

    def amount(value: float | None) -> str | None:
        return None if value is None else f"{Decimal(str(value)):.2f}"

    values = {
        "document.invoice_number": target["invoice_number"],
        "document.invoice_date": target["issue_date"],
        "document.due_date": target["due_date"],
        "document.po_reference": target["purchase_order"],
        "document.currency": target["currency"],
        "document.supplier.name": target["seller"]["name"],
        "document.buyer.name": (target["buyer"] or {}).get("name"),
        TOTALS + "total_excl_tax": amount(target["total_net"]),
        TOTALS + "total_tax": amount(target["total_vat"]),
        TOTALS + "total_incl_tax": amount(target["total_gross"]),
    }
    if len(target["vat_breakdown"]) > 1:
        del values[TOTALS + "total_tax"]
    return values


def pt_date(text: str) -> str | None:
    """Une date annotée, ou ``None`` si elle est ambiguë (année sur deux chiffres)."""
    if m := re.fullmatch(r"(\d{4})[-/.](\d{2})[-/.](\d{2})", text):
        parts = m.groups()
    elif m := re.fullmatch(r"(\d{2})[-/.](\d{2})[-/.](\d{4})", text):
        parts = m.groups()[::-1]
    else:
        return None
    try:
        return date(*map(int, parts)).isoformat()
    except ValueError:
        return None


def pt_amount(text: str) -> str | None:
    """Un montant annoté avec une ou deux décimales ; ``9.999`` est ambigu, donc écarté."""
    return (
        f"{Decimal(text.replace(',', '.')):.2f}" if re.fullmatch(r"\d+[.,]\d{1,2}", text) else None
    )


def truth_pt(annotation: dict) -> dict[str, str]:
    """Seulement les champs lus sans ambiguïté : une annotation vide ne prouve pas l'absence."""
    values = {
        "document.invoice_number": annotation["invoice_number"].strip() or None,
        "document.invoice_date": pt_date(annotation["date"].strip()),
        "document.supplier.name": annotation["company"].strip() or None,
        TOTALS + "total_tax": pt_amount(annotation["iva_amount"].strip()),
        TOTALS + "total_incl_tax": pt_amount(annotation["total"].strip()),
    }
    return {path: value for path, value in values.items() if value is not None}


def same(path: str, expected: str, found: str | None) -> bool:
    """Montants comparés comme nombres ; textes sans tenir compte des espaces ni de la casse."""
    if found is None:
        return False
    if path.startswith(TOTALS):
        try:
            return Decimal(expected) == Decimal(found)
        except InvalidOperation:
            return False
    return "".join(expected.split()).casefold() == "".join(found.split()).casefold()


def outcome(path: str, expected: str | None, value: str | None, status: str | None) -> str:
    absent = status is None or status == "missing"
    if expected is None:
        return "absent" if absent else "invented"
    if absent:
        return "missed"
    if status == "invalid":
        return "invalid"
    if same(path, expected, value):
        return "correct" if status == "ok" else "correct_flagged"
    return "wrong_silent" if status == "ok" else "wrong_flagged"


# ------------------------------------------------------------------ échantillon
def datasets_root() -> Path:
    folder = os.environ.get("TRIVIUM_DATASETS")
    if not folder:
        raise SystemExit("définis TRIVIUM_DATASETS (voir fetch_public_datasets)")
    return Path(folder)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fr_rows(root: Path) -> dict[str, dict]:
    with (root / "fr" / "test.jsonl").open(encoding="utf-8") as lines:
        return {row["id"]: row for row in map(json.loads, lines)}


def pick_fr(rows: dict[str, dict]) -> list[str]:
    layouts: dict[str, list[str]] = defaultdict(list)
    for ident, row in sorted(rows.items()):
        if row["kind"] == "invoice":
            layouts[row["layout"]].append(ident)
    rng = random.Random(SEED)
    return sorted(
        i for layout in sorted(layouts) for i in rng.sample(layouts[layout], FR_PER_LAYOUT)
    )


def freeze(root: Path) -> dict:
    rows = fr_rows(root)
    fr = [
        {"id": i, "image": rows[i]["image"], "sha256": sha256(root / "fr" / rows[i]["image"])}
        | {k: rows[i][k] for k in ("layout", "augment")}
        for i in pick_fr(rows)
    ]
    stems = sorted(p.stem for p in (root / "pt" / "2_Annotations_Json").glob("*.txt"))
    images = {p.stem: p for p in (root / "pt" / "1_Images").iterdir()}
    stems = [s for s in stems if s in images]
    pt = []
    for stem in sorted(random.Random(SEED).sample(stems, PT_DOCUMENTS)):
        note = root / "pt" / "2_Annotations_Json" / f"{stem}.txt"
        pt.append(
            {"id": stem, "image": f"1_Images/{images[stem].name}", "sha256": sha256(images[stem])}
            | {"annotation_sha256": sha256(note)}
        )
    sources = {
        n: dict(zip(("repo", "revision", "licence"), DATASETS[n], strict=True))
        for n in ("fr", "pt")
    }
    truth = {"fr_test_jsonl_sha256": sha256(root / "fr" / "test.jsonl")}
    return {"seed": SEED, "sources": sources, **truth, "fr": fr, "pt": pt}


def load(root: Path, name: str) -> list[tuple[str, Path, dict, str]]:
    """(id, image, vérité, groupe) après contrôle des empreintes du manifeste."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = fr_rows(root) if name == "fr" else {}
    if name == "fr" and sha256(root / "fr" / "test.jsonl") != manifest["fr_test_jsonl_sha256"]:
        raise SystemExit("fr/test.jsonl diffère du manifeste gelé")
    documents = []
    for doc in manifest[name]:
        image = root / name / doc["image"]
        if sha256(image) != doc["sha256"]:
            raise SystemExit(f"{doc['id']} : image différente du manifeste gelé")
        if name == "fr":
            documents.append(
                (doc["id"], image, truth_fr(rows[doc["id"]]["target"]), doc["augment"])
            )
        else:
            note = root / "pt" / "2_Annotations_Json" / f"{doc['id']}.txt"
            if sha256(note) != doc["annotation_sha256"]:
                raise SystemExit(f"{doc['id']} : annotation différente du manifeste gelé")
            truth = truth_pt(json.loads(note.read_text(encoding="utf-8")))
            documents.append((doc["id"], image, truth, "photo/scan"))
    return documents


# ------------------------------------------------------------------ mesure
def image_to_pdf(image: bytes) -> bytes:
    """Une page de largeur A4 contenant l'image entière."""
    pixels = pymupdf.Pixmap(image)
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=PAGE_WIDTH, height=PAGE_WIDTH * pixels.height / pixels.width)
        page.insert_image(page.rect, stream=image)
        return pdf.tobytes()


def measure(job: tuple[str, Path, dict, str]) -> dict:
    from doc_service.app.evaluation.value_accuracy import flatten
    from doc_service.app.pipeline import run_pipeline
    from doc_service.tools.batch_ocr import engine

    ident, image, truth, group = job
    started = time.perf_counter()
    result = run_pipeline(image_to_pdf(image.read_bytes()), ident, engine=engine()).result
    seconds = time.perf_counter() - started
    found = dict(flatten(result.document)) if result.document is not None else {}
    outcomes = {}
    for path, expected in truth.items():
        field = found.get(path)
        value = field.model_dump(mode="json")["value"] if field is not None else None
        outcomes[path] = outcome(path, expected, value, field.status if field is not None else None)
    return {
        "id": ident,
        "group": group,
        "type": result.document_type,
        "seconds": seconds,
        "outcomes": outcomes,
    }


def share(counts: Counter) -> float | None:
    scored = sum(counts[o] for o in OUTCOMES)
    return round(100 * sum(counts[o] for o in CORRECT) / scored, 1) if scored else None


def summary(rows: list[dict]) -> dict:
    fields: dict[str, Counter] = defaultdict(Counter)
    groups: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        for path, name in row["outcomes"].items():
            fields[path][name] += 1
            groups[row["group"]][name] += 1
    total = sum(fields.values(), Counter())
    return {
        "documents": len(rows),
        "read_as_invoice": sum(r["type"] == "invoice" for r in rows),
        "values_scored": sum(total[o] for o in OUTCOMES),
        "accuracy_pct": share(total),
        "outcomes": dict(total),
        "by_field_pct": {path: share(c) for path, c in sorted(fields.items())},
        "by_group_pct": {group: share(c) for group, c in sorted(groups.items())},
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("freeze")
    run = sub.add_parser("run")
    run.add_argument("name", choices=("fr", "pt"))
    run.add_argument("--workers", type=int, default=5)
    run.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = datasets_root()
    if args.command == "freeze":
        if MANIFEST.exists():
            raise SystemExit("le manifeste est déjà gelé : le refaire changerait le jeu de test")
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(freeze(root), indent=1, ensure_ascii=False) + "\n"
        MANIFEST.write_text(text, encoding="utf-8", newline="\n")
        print(f"gelé : {MANIFEST.name}")
        return 0
    with ProcessPoolExecutor(args.workers) as pool:
        rows = []
        for row in pool.map(measure, load(root, args.name)):
            rows.append(row)
            if len(rows) % 20 == 0:
                print(f"{len(rows)} documents", file=sys.stderr, flush=True)
    report = {"benchmark": args.name, "date": date.today().isoformat(), **summary(rows)}
    print(json.dumps(report, indent=1, ensure_ascii=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
