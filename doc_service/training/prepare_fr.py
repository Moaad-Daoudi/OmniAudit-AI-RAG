"""Lit des factures françaises par OCR et écrit les mots étiquetés pour l'entraînement.

    python -m doc_service.training.prepare_fr train --limit 3000 --workers 5

Une ligne JSON par facture : mots, boîtes (0 à 1000, format LayoutLM/LiLT), étiquettes, champs
perdus. La partie *test* n'est pas acceptée : elle sert à la mesure (tools/public_benchmark.py).
Relancer la commande continue le fichier existant.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from collections.abc import Set
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from doc_service.app.extraction.document import read_document
from doc_service.app.layout.labels import FIELD_PATHS, FIELDS
from doc_service.app.layout.words import PageWord, page_words, scale_box
from doc_service.tools.batch_ocr import engine
from doc_service.tools.public_benchmark import datasets_root, image_to_pdf, truth_fr
from doc_service.training.label_words import label_words

SPLITS = {"train": "train.jsonl", "validation": "val.jsonl"}
UNSEEN_LAYOUTS = ("artisan", "banner")
"""Mises en page jamais montrées au modèle : le jeu gelé les contient, ce qui permet de savoir
s'il a appris à lire une facture ou seulement retenu huit modèles."""


def read_words(image: Path) -> tuple[list[PageWord], float, float]:
    """Mots de l'image lus exactement comme dans le service : page A4 à 200 ppp, redressée."""
    content = read_document(image_to_pdf(image.read_bytes()), engine=engine())
    page = content.pages[0]
    return page_words(page), page.width, page.height


def prepare(job: tuple[str, Path, dict, str, str]) -> dict:
    ident, image, target, layout, augment = job
    tokens, width, height = read_words(image)
    truth = truth_fr(target)
    labels, lost = label_words(
        tokens, {field: truth.get(path) for field, path in FIELD_PATHS.items()}
    )
    return {
        "id": ident,
        "layout": layout,
        "augment": augment,
        "words": [t.text for t in tokens],
        "lines": [t.line for t in tokens],
        "boxes": [scale_box(t.box, width, height) for t in tokens],
        "labels": labels,
        "lost": lost,
        "printed": [field for field, path in FIELD_PATHS.items() if truth.get(path)],
    }


def relabel(row: dict, target: dict) -> dict:
    """Noms étiquetés à nouveau sur les mots déjà lus. Leur place ne dépend que de l'ordre de
    lecture ; celle des montants et des dates dépend de la page et demande de refaire l'OCR."""
    names = {f: truth_fr(target).get(FIELD_PATHS[f]) for f in ("supplier_name", "buyer_name")}
    tokens = [
        PageWord(word, (0, 0, 0, 0), line)
        for word, line in zip(row["words"], row["lines"], strict=True)
    ]
    found, lost = label_words(tokens, names)
    others = ["O" if label[2:] in names else label for label in row["labels"]]
    return {
        **row,
        "labels": [o if o != "O" else f for o, f in zip(others, found, strict=True)],
        "lost": [f for f in row["lost"] if f not in names] + lost,
    }


def content(target: dict) -> set[str]:
    """Ce qui reconnaît une même facture sous un autre nom ou une autre mise en page."""
    return {
        f"n {target['invoice_number']}",
        "l " + json.dumps(target["lines"], sort_keys=True, ensure_ascii=False),
    }


def select(rows: list[dict], limit: int, held_out: Set[str] = frozenset()) -> list[dict]:
    """Factures dans un ordre fixe et mélangé : une limite plus grande contient la plus petite.

    ``held_out`` : contenu des factures de validation et de test. Le jeu public reprend chacune
    d'elles dans sa partie entraînement, avec d'autres noms ; ces jumelles sont écartées, sinon le
    score mesurerait en partie la mémoire du modèle."""
    kept = sorted(
        (r for r in rows if r["kind"] == "invoice" and r["layout"] not in UNSEEN_LAYOUTS),
        key=lambda r: r["id"],
    )
    random.Random(0).shuffle(kept)
    return [r for r in kept if held_out.isdisjoint(content(r["target"]))][:limit]


def invoices(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as lines:
        return [row for row in map(json.loads, lines) if row["kind"] == "invoice"]


def write(out: Path, rows: list[dict]) -> None:
    part = out.with_suffix(".part")
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("split", choices=sorted(SPLITS))
    parser.add_argument("--limit", type=int, default=3000)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument(
        "--relabel", action="store_true", help="étiquette à nouveau les noms sans refaire l'OCR"
    )
    args = parser.parse_args()
    root = datasets_root()
    held_out: set[str] = set()
    if args.split == "train":
        for part in ("val.jsonl", "test.jsonl"):
            for row in invoices(root / "fr" / part):
                held_out |= content(row["target"])
    rows = select(invoices(root / "fr" / SPLITS[args.split]), args.limit, held_out)
    out = root / "prepared" / f"fr_{args.split}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    done: set[str] = set()
    if out.is_file():
        targets = {r["id"]: r["target"] for r in rows}
        with out.open(encoding="utf-8") as lines:
            ready = [row for row in map(json.loads, lines) if row["id"] in targets]
        if args.relabel:
            ready = [relabel(row, targets[row["id"]]) for row in ready]
        write(out, ready)
        done = {row["id"] for row in ready}
    jobs = [
        (r["id"], root / "fr" / r["image"], r["target"], r["layout"], r["augment"])
        for r in rows
        if r["id"] not in done and (root / "fr" / r["image"]).is_file()
    ]
    print(f"{len(jobs)} factures à lire, {len(done)} déjà prêtes", flush=True)
    with (
        ProcessPoolExecutor(args.workers) as pool,
        out.open("a", encoding="utf-8", newline="\n") as target,
    ):
        for count, row in enumerate(pool.map(prepare, jobs, chunksize=4), 1):
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
            target.flush()
            if count % 250 == 0:
                print(f"{count}/{len(jobs)}", flush=True)

    printed, lost = Counter(), Counter()
    with out.open(encoding="utf-8") as lines:
        for row in map(json.loads, lines):
            printed.update(row["printed"])
            lost.update(row["lost"])
    for field in FIELDS:
        found = printed[field] - lost[field]
        share = 100 * found / max(1, printed[field])
        print(f"{field:<16} {found:>5}/{printed[field]:<5} {share:.1f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
