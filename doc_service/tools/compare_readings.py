"""Compare trois lectures des mêmes factures : règles seules, modèle seul, double lecture.

    python -m doc_service.tools.compare_readings development --model <dossier onnx>
    python -m doc_service.tools.compare_readings frozen --model <dossier onnx> --out rapport.json

``development`` sert à régler la double lecture ; ``frozen`` est le jeu gelé, mesuré à la fin.
L'OCR n'est fait qu'une fois par document : les trois lectures partent du même texte, gardé avec
les jeux de données, hors du dépôt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from doc_service.app.classification.classifier import classify
from doc_service.app.evaluation.value_accuracy import flatten
from doc_service.app.extraction.document import read_document
from doc_service.app.extraction.models import DocumentContent
from doc_service.app.fields.extract import extract_fields
from doc_service.app.fields.models import FieldExtraction
from doc_service.app.layout.fusion import combine
from doc_service.app.layout.labels import FIELD_PATHS
from doc_service.app.layout.reader import LayoutReader
from doc_service.app.validation.build import build_result
from doc_service.tools.public_benchmark import (
    CORRECT,
    OUTCOMES,
    datasets_root,
    image_to_pdf,
    load,
    outcome,
    share,
    truth_fr,
)
from doc_service.training.prepare_fr import UNSEEN_LAYOUTS

VARIANTS = ("rules", "model", "both")
DEVELOPMENT_PER_LAYOUT = 20
FLAGGED = ("correct_flagged", "wrong_flagged", "invalid")
WRONG = ("wrong_silent", "wrong_flagged", "invalid", "invented")
RESAMPLES = 1000


def development(root: Path) -> list[tuple[str, Path, dict, dict]]:
    """Factures de validation des mises en page connues ; le jeu gelé n'y est pas."""
    with (root / "fr" / "val.jsonl").open(encoding="utf-8") as lines:
        rows = sorted(map(json.loads, lines), key=lambda r: r["id"])
    taken: Counter = Counter()
    documents = []
    for row in rows:
        layout = row["layout"]
        if row["kind"] != "invoice" or layout in UNSEEN_LAYOUTS:
            continue
        if taken[layout] < DEVELOPMENT_PER_LAYOUT:
            taken[layout] += 1
            groups = {"layout": layout, "image": row["augment"]}
            documents.append(
                (row["id"], root / "fr" / row["image"], truth_fr(row["target"]), groups)
            )
    return documents


def frozen(root: Path) -> list[tuple[str, Path, dict, dict]]:
    with (root / "fr" / "test.jsonl").open(encoding="utf-8") as lines:
        layouts = {row["id"]: row["layout"] for row in map(json.loads, lines)}
    return [
        (ident, image, truth, {"layout": layouts[ident], "image": augment})
        for ident, image, truth, augment in load(root, "fr")
    ]


def read_page(job: tuple[Path, Path]) -> None:
    """OCR d'une image, gardé à côté des jeux de données."""
    from doc_service.tools.batch_ocr import engine

    image, target = job
    content = read_document(image_to_pdf(image.read_bytes()), engine=engine())
    part = target.with_suffix(".part")
    part.write_text(content.model_dump_json(), encoding="utf-8")
    part.replace(target)


def read_all(root: Path, documents: list, workers: int) -> dict[str, DocumentContent]:
    folder = root / "ocr"
    folder.mkdir(exist_ok=True)
    targets = {
        ident: folder / f"{ident}-{hashlib.sha256(image.read_bytes()).hexdigest()[:16]}.json"
        for ident, image, *_ in documents
    }
    jobs = [(image, targets[i]) for i, image, *_ in documents if not targets[i].is_file()]
    if jobs:
        with ProcessPoolExecutor(workers) as pool:
            for done, _ in enumerate(pool.map(read_page, jobs), start=1):
                if done % 40 == 0:
                    print(f"{done}/{len(jobs)} pages lues", file=sys.stderr, flush=True)
    return {
        ident: DocumentContent.model_validate_json(path.read_text(encoding="utf-8"))
        for ident, path in targets.items()
    }


def outcomes(ident: str, content: DocumentContent, reader: LayoutReader, truth: dict) -> dict:
    """Résultat de chaque champ pour les trois lectures, statuts et contrôles compris."""
    classification = classify(content)
    rules = extract_fields(content, classification)
    started = time.perf_counter()
    readings = reader.read(content)
    seconds = time.perf_counter() - started
    empty = FieldExtraction(document_type=rules.document_type, fields={}, line_count=0, notes=[])
    model, _ = combine(classification.document_type, empty, readings)
    both, _ = combine(classification.document_type, rules, readings)
    found = {}
    for name, extraction in zip(VARIANTS, (rules, model, both), strict=True):
        document = build_result(ident, content, classification, extraction).document
        fields = dict(flatten(document)) if document is not None else {}
        found[name] = {}
        for path, expected in truth.items():
            field = fields.get(path)
            value = field.model_dump(mode="json")["value"] if field is not None else None
            status = field.status if field is not None else None
            found[name][path] = outcome(path, expected, value, status)
    return {"seconds": seconds, "type": classification.document_type, "found": found}


def count(rows: list[dict], variant: str) -> Counter:
    return sum((Counter(row["found"][variant].values()) for row in rows), Counter())


def precision_recall_f1(counts: Counter) -> tuple[float, float, float]:
    """Précision : part des valeurs données qui sont justes. Rappel : part des valeurs imprimées qui
    sont lues justes. Une valeur fausse compte contre les deux."""
    right = sum(counts[o] for o in CORRECT)
    given = right + sum(counts[o] for o in WRONG)
    expected = sum(counts[o] for o in OUTCOMES)
    precision = right / given if given else 0.0
    recall = right / expected if expected else 0.0
    both = precision + recall
    return precision, recall, 2 * precision * recall / both if both else 0.0


def whole(rows: list[dict], variant: str) -> float:
    """Part des factures dont tous les champs notés sont justes, absences comprises."""
    fine = {*CORRECT, "absent"}
    return sum(fine.issuperset(row["found"][variant].values()) for row in rows) / len(rows)


def interval(rows: list[dict], score) -> list[float]:
    """Intervalle de confiance à 95 %. Le tirage porte sur des factures entières : les champs d'une
    même facture se trompent souvent ensemble."""
    rng = random.Random(0)
    found = sorted(score(rng.choices(rows, k=len(rows))) for _ in range(RESAMPLES))
    return [round(100 * found[int(RESAMPLES * q)], 1) for q in (0.025, 0.975)]


def quality(rows: list[dict], variant: str) -> dict:
    counts = count(rows, variant)
    precision, recall, f1 = precision_recall_f1(counts)
    flagged = sum(counts[o] for o in FLAGGED)
    wrong = sum(counts[o] for o in WRONG)
    caught = counts["wrong_flagged"] + counts["invalid"]
    return {
        "precision_pct": round(100 * precision, 1),
        "recall_pct": round(100 * recall, 1),
        "f1_pct": round(100 * f1, 1),
        "f1_interval_pct": interval(rows, lambda r: precision_recall_f1(count(r, variant))[2]),
        "recall_interval_pct": interval(rows, lambda r: precision_recall_f1(count(r, variant))[1]),
        "whole_invoice_pct": round(100 * whole(rows, variant), 1),
        "whole_invoice_interval_pct": interval(rows, lambda r: whole(r, variant)),
        "invented": counts["invented"],
        "flagged": flagged,
        "flagged_wrong": caught,
        "wrong": wrong,
    }


def table(rows: list[dict], variant: str) -> dict:
    """Bilan d'une lecture : justesse, erreurs silencieuses, détail par champ et par groupe."""
    fields: dict[str, Counter] = defaultdict(Counter)
    groups: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for row in rows:
        for path, name in row["found"][variant].items():
            fields[path][name] += 1
            for kind, group in row["groups"].items():
                groups[kind][group][name] += 1
            seen = "unseen" if row["groups"]["layout"] in row["hidden"] else "seen"
            groups["known"][seen][name] += 1
    total = sum(fields.values(), Counter())
    read = Counter()
    for path in FIELD_PATHS.values():
        read += fields[path]
    given = sum(total[o] for o in ("correct", "wrong_silent"))
    return {
        "accuracy_pct": share(total),
        "accuracy_model_fields_pct": share(read),
        "values_scored": sum(total[o] for o in OUTCOMES),
        **quality(rows, variant),
        "outcomes": dict(sorted(total.items())),
        "silent_error_pct": round(100 * total["wrong_silent"] / given, 1) if given else None,
        "by_field_pct": {path: share(c) for path, c in sorted(fields.items())},
        "silent_by_field": {p: c["wrong_silent"] for p, c in sorted(fields.items())},
        **{
            f"by_{kind}_pct": {g: share(c) for g, c in sorted(found.items())}
            for kind, found in sorted(groups.items())
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("name", choices=("development", "frozen"))
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--hidden", nargs="*", default=list(UNSEEN_LAYOUTS))
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = datasets_root()
    documents = (development if args.name == "development" else frozen)(root)
    contents = read_all(root, documents, args.workers)
    reader = LayoutReader(args.model, threads=8)
    rows = []
    for ident, _, truth, groups in documents:
        row = outcomes(ident, contents[ident], reader, truth)
        rows.append({**row, "groups": groups, "hidden": args.hidden})
    seconds = sorted(row["seconds"] for row in rows)

    def gain(sample: list[dict]) -> float:
        before, after = (precision_recall_f1(count(sample, v))[1] for v in ("rules", "both"))
        return after - before

    report = {
        "set": args.name,
        "date": date.today().isoformat(),
        "documents": len(rows),
        "read_as_invoice": sum(row["type"] == "invoice" for row in rows),
        "hidden_layouts": sorted(args.hidden),
        "model_sha256": json.loads((args.model / "model.json").read_text("utf-8"))["sha256"],
        "model_median_seconds": round(seconds[len(seconds) // 2], 2),
        "recall_gain_pct": round(100 * gain(rows), 1),
        "recall_gain_interval_pct": interval(rows, gain),
        **{variant: table(rows, variant) for variant in VARIANTS},
    }
    text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    print(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
