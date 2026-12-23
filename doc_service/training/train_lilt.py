"""Entraîne LiLT à trouver les champs d'en-tête d'une facture, puis l'exporte pour le service.

    doc_service\\training\\.venv\\Scripts\\python.exe -m doc_service.training.train_lilt train
    doc_service\\training\\.venv\\Scripts\\python.exe -m doc_service.training.train_lilt export

LiLT lit deux choses en parallèle, le texte et la position des mots. Le jeu gelé n'est jamais
ouvert ici : la meilleure époque est choisie sur les factures de validation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

# Aucun code compilé tiers ne doit être téléchargé au chargement (réglage lu par transformers).
os.environ["USE_HUB_KERNELS"] = "NO"

import numpy as np
import torch
from tokenizers import Tokenizer
from transformers import LiltForTokenClassification

from doc_service.app.layout.encode import MAX_PIECES, PAD, best_spans, merge, windows
from doc_service.app.layout.labels import FIELDS, LABEL_IDS, LABELS

BASE = "nielsr/lilt-xlm-roberta-base"
REVISION = "39325597c4"
IGNORED = -100
MAX_LOST_SHARE = 0.5
"""Au-delà, l'OCR a trop mal lu la page (fax) : ses étiquettes apprendraient à se taire."""

PAD_TO = 128
"""Longueurs arrondies : quatre tailles de lot seulement, donc une mémoire qui ne s'émiette pas."""
GPU_SHARE = 0.85
"""Part de la carte graphique réservée au plus : l'écran et les autres programmes ont le reste."""
REDUCTIONS = {"all": ["MatMul", "Gather"], "dictionary": ["Gather"]}
"""Passage en 8 bits, du plus léger au plus fidèle : tous les calculs, ou le dictionnaire seul, qui
pèse les deux tiers du modèle."""
MICRO_BATCH = 4
"""Fenêtres traitées ensemble : ce qui tient dans 8 Go avec des pages de 512 morceaux."""
EXPORT_CHECKS = 60
"""Factures de validation relues par le modèle exporté."""
MAX_QUANTIZED_LOSS = 0.5
"""Perte acceptée, en points, pour la version 8 bits."""


def root() -> Path:
    folder = os.environ.get("TRIVIUM_DATASETS")
    if not folder:
        raise SystemExit("définis TRIVIUM_DATASETS")
    return Path(folder)


def load_rows(split: str, limit: int | None = None) -> list[dict]:
    path = root() / "prepared" / f"fr_{split}.jsonl"
    with path.open(encoding="utf-8") as lines:
        rows = [json.loads(line) for line in lines]
    return rows[:limit]


def readable(row: dict) -> bool:
    return len(row["lost"]) <= MAX_LOST_SHARE * len(row["printed"])


def jitter(boxes: list[list[int]], rng: random.Random) -> list[list[int]]:
    """Page un peu décalée et étirée : le modèle ne doit pas retenir des positions exactes."""
    sx, sy = rng.uniform(0.9, 1.08), rng.uniform(0.9, 1.08)
    dx, dy = rng.uniform(-40, 40), rng.uniform(-40, 40)

    def move(value: int, scale: float, shift: float) -> int:
        return max(0, min(1000, round(value * scale + shift)))

    return [
        [move(x0, sx, dx), move(y0, sy, dy), move(x1, sx, dx), move(y1, sy, dy)]
        for x0, y0, x1, y1 in boxes
    ]


def examples(rows: list[dict], tokenizer: Tokenizer, rng: random.Random | None) -> list[dict]:
    """Une entrée par fenêtre ; seul le premier morceau d'un mot porte son étiquette."""
    out = []
    for row in rows:
        boxes = jitter(row["boxes"], rng) if rng else row["boxes"]
        for part in windows(tokenizer, row["words"], boxes):
            labels = [IGNORED] * len(part.pieces)
            for word, piece in part.first_piece.items():
                labels[piece] = LABEL_IDS[row["labels"][word]]
            out.append({"pieces": part.pieces, "boxes": part.boxes, "labels": labels})
    return out


def collate(batch: list[dict], device: str) -> dict[str, torch.Tensor]:
    longest = max(len(b["pieces"]) for b in batch)
    size = min(MAX_PIECES, math.ceil(longest / PAD_TO) * PAD_TO)

    def pad(values: list, filler) -> list:
        return values + [filler] * (size - len(values))

    tensors = {
        "input_ids": [pad(b["pieces"], PAD) for b in batch],
        "bbox": [pad(b["boxes"], [0, 0, 0, 0]) for b in batch],
        "attention_mask": [pad([1] * len(b["pieces"]), 0) for b in batch],
        "labels": [pad(b["labels"], IGNORED) for b in batch],
    }
    return {k: torch.tensor(v, dtype=torch.long, device=device) for k, v in tensors.items()}


def batches(items: list[dict], size: int, rng: random.Random) -> list[list[dict]]:
    """Lots de longueurs proches (moins de remplissage), dans un ordre aléatoire."""
    order = sorted(items, key=lambda e: len(e["pieces"]) + rng.uniform(0, 40))
    lots = [order[i : i + size] for i in range(0, len(order), size)]
    rng.shuffle(lots)
    return lots


@torch.no_grad()
def predict(model, tokenizer: Tokenizer, row: dict, device: str) -> np.ndarray:
    parts = windows(tokenizer, row["words"], row["boxes"])
    items = [{"pieces": p.pieces, "boxes": p.boxes, "labels": [0] * len(p.pieces)} for p in parts]
    inputs = collate(items, device)
    inputs.pop("labels")
    with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
        logits = model(**inputs).logits
    scores = logits.float().softmax(-1).cpu().numpy()
    return merge(parts, list(scores), len(row["words"]))


def evaluate(model, tokenizer: Tokenizer, rows: list[dict], device: str) -> dict:
    """Part des champs lisibles dont le modèle désigne exactement les bons mots."""
    model.eval()
    right, wrong, invented, total = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        spans = best_spans(predict(model, tokenizer, row, device), row["lines"])
        for field in FIELDS:
            truth = [i for i, label in enumerate(row["labels"]) if label[2:] == field]
            span = spans.get(field)
            if truth:
                total[field] += 1
                if span and [span.start, span.end] == [truth[0], truth[-1] + 1]:
                    right[field] += 1
                elif span:
                    wrong[field] += 1
            elif span and field not in row["printed"]:
                invented[field] += 1
    return {
        "exact_pct": round(100 * sum(right.values()) / max(1, sum(total.values())), 2),
        "by_field_pct": {f: round(100 * right[f] / total[f], 1) for f in FIELDS if total[f]},
        "wrong_words": sum(wrong.values()),
        "invented": sum(invented.values()),
    }


def train(args: argparse.Namespace) -> None:
    from huggingface_hub import snapshot_download

    random.seed(0)
    np.random.seed(0)
    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda":
        torch.cuda.set_per_process_memory_fraction(GPU_SHARE)
    folder = snapshot_download(BASE, revision=REVISION, allow_patterns=["*.json", "*.safetensors"])
    tokenizer = Tokenizer.from_file(str(Path(folder) / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    model = LiltForTokenClassification.from_pretrained(
        folder,
        num_labels=len(LABELS),
        id2label=dict(enumerate(LABELS)),
        label2id=LABEL_IDS,
    ).to(device)

    every = [r for r in load_rows("train", args.limit) if r["layout"] not in args.without]
    rows = [row for row in every if readable(row)]
    checks = load_rows("validation", args.limit)
    print(
        f"{len(rows)} factures ({len(every) - len(rows)} illisibles écartées), "
        f"{len(checks)} de validation, {device}",
        flush=True,
    )

    # Le dictionnaire de 250 000 morceaux reste tel quel : quelques milliers de factures n'en
    # verraient qu'une petite partie, et il prendrait à lui seul 3 Go de carte graphique.
    model.lilt.embeddings.word_embeddings.requires_grad_(False)
    learned = [p for p in model.parameters() if p.requires_grad]
    decay = [p for p in learned if p.ndim > 1]
    plain = [p for p in learned if p.ndim <= 1]
    optimizer = torch.optim.AdamW(
        [{"params": decay, "weight_decay": 0.01}, {"params": plain, "weight_decay": 0.0}],
        lr=args.rate,
        fused=device == "cuda",
    )
    rng = random.Random(0)
    per_epoch = math.ceil(len(examples(rows, tokenizer, None)) / args.batch)
    steps = per_epoch * args.epochs
    warmup = max(1, steps // 10)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer,
        lambda s: min(1.0, (s + 1) / warmup) * max(0.0, 1 - max(0, s - warmup) / (steps - warmup)),
    )
    out = root() / "runs" / args.name
    out.mkdir(parents=True, exist_ok=True)
    history, best = [], -1.0
    for epoch in range(1, args.epochs + 1):
        model.train()
        started, losses = time.perf_counter(), []
        for lot in batches(examples(rows, tokenizer, rng), args.batch, rng):
            for piece in range(0, len(lot), MICRO_BATCH):
                part = lot[piece : piece + MICRO_BATCH]
                with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                    loss = model(**collate(part, device)).loss * len(part) / len(lot)
                loss.backward()
                losses.append(loss.item() * len(lot) / len(part))
            torch.nn.utils.clip_grad_norm_(learned, 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad(set_to_none=True)
        scores = evaluate(model, tokenizer, checks, device)
        seconds = round(time.perf_counter() - started)
        if device == "cuda":
            memory = round(torch.cuda.max_memory_reserved() / 1e9, 1)
            print(f"mémoire réservée au plus : {memory} Go", flush=True)
        history.append({"epoch": epoch, "loss": round(float(np.mean(losses)), 4), **scores})
        print(json.dumps({**history[-1], "seconds": seconds}, ensure_ascii=False), flush=True)
        if scores["exact_pct"] > best:
            best = scores["exact_pct"]
            model.save_pretrained(out / "model")
            tokenizer.save(str(out / "model" / "tokenizer.json"))
    report = {
        "date": date.today().isoformat(),
        "base": BASE,
        "revision": REVISION,
        "train_documents": len(rows),
        "layouts": sorted({row["layout"] for row in rows}),
        "unreadable_removed": len(every) - len(rows),
        "validation_documents": len(checks),
        "settings": {"epochs": args.epochs, "batch": args.batch, "rate": args.rate, "seed": 0},
        "best_validation_exact_pct": best,
        "history": history,
    }
    (out / "training.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


class Logits(torch.nn.Module):
    """Sortie unique, pour un graphe ONNX sans surprise."""

    def __init__(self, model) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids, bbox, attention_mask):
        return self.model(
            input_ids=input_ids, bbox=bbox, attention_mask=attention_mask, return_dict=False
        )[0]


def export(args: argparse.Namespace) -> None:
    """Écrit le modèle en ONNX, vérifie qu'il répond comme l'original, puis le réduit en 8 bits.

    Une version réduite n'est gardée que si elle est aussi juste sur la validation, à
    ``MAX_QUANTIZED_LOSS`` point près ; sinon le modèle garde sa précision d'origine.
    """
    import onnxruntime
    from onnxruntime.quantization import QuantType, quantize_dynamic

    folder = root() / "runs" / args.name
    model = LiltForTokenClassification.from_pretrained(
        folder / "model", attn_implementation="eager"
    ).eval()
    tokenizer = Tokenizer.from_file(str(folder / "model" / "tokenizer.json"))
    rows = load_rows("validation", args.limit or EXPORT_CHECKS)
    names = ("input_ids", "bbox", "attention_mask")

    def feeds(row: dict) -> list[dict[str, torch.Tensor]]:
        """Une fenêtre à la fois et sans remplissage, comme dans le service."""
        return [
            {
                "input_ids": torch.tensor([p.pieces]),
                "bbox": torch.tensor([p.boxes]),
                "attention_mask": torch.ones((1, len(p.pieces)), dtype=torch.long),
            }
            for p in windows(tokenizer, row["words"], row["boxes"])
        ]

    # Avant l'export : il remet le modèle en mode entraînement, où il répond au hasard.
    expected = []
    for row in rows:
        spans = best_spans(predict(model, tokenizer, row, "cpu"), row["lines"])
        expected.append({field: (span.start, span.end) for field, span in spans.items()})

    out = folder / "onnx"
    out.mkdir(exist_ok=True)
    full, small = out / "full.onnx", out / "model.onnx"
    first = feeds(rows[0])[0]
    torch.onnx.export(
        Logits(model).eval(),
        tuple(first[name] for name in names),
        str(full),
        input_names=list(names),
        output_names=["logits"],
        dynamic_axes={name: {0: "batch", 1: "pieces"} for name in (*names, "logits")},
        opset_version=17,
        dynamo=False,
    )

    def answers(path: Path) -> list[dict[str, tuple[int, int]]]:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 8
        session = onnxruntime.InferenceSession(
            str(path), options, providers=["CPUExecutionProvider"]
        )
        found = []
        for row in rows:
            scores = []
            for feed in feeds(row):
                logits = session.run(None, {n: feed[n].numpy() for n in names})[0][0]
                scores.append(torch.tensor(logits).softmax(-1).numpy())
            parts = windows(tokenizer, row["words"], row["boxes"])
            spans = best_spans(merge(parts, scores, len(row["words"])), row["lines"])
            found.append({field: (span.start, span.end) for field, span in spans.items()})
        return found

    def exact(found: list[dict[str, tuple[int, int]]]) -> float:
        right = total = 0
        for row, spans in zip(rows, found, strict=True):
            for field in FIELDS:
                truth = [i for i, label in enumerate(row["labels"]) if label[2:] == field]
                if truth:
                    total += 1
                    right += spans.get(field) == (truth[0], truth[-1] + 1)
        return round(100 * right / total, 2)

    del model  # 1,1 Go de mémoire rendus avant d'ouvrir la version exportée
    if answers(full) != expected:
        raise SystemExit("l'export ONNX ne désigne pas les mêmes mots que le modèle entraîné")
    before, reduced, tried = exact(expected), "none", {}
    for name, operations in REDUCTIONS.items():
        quantize_dynamic(
            str(full),
            str(small),
            weight_type=QuantType.QInt8,
            per_channel=True,
            op_types_to_quantize=operations,
        )
        tried[name] = exact(answers(small))
        if tried[name] >= before - MAX_QUANTIZED_LOSS:
            reduced = name
            break
    if reduced == "none":
        full.replace(small)
    else:
        full.unlink()
    tokenizer.save(str(out / "tokenizer.json"))
    card = {
        "labels": list(LABELS),
        "sha256": hashlib.sha256(small.read_bytes()).hexdigest(),
        "reduced": reduced,
        "validation_documents": len(rows),
        "exact_pct_trained": before,
        "exact_pct_reduced": tried,
    }
    (out / "model.json").write_text(json.dumps(card, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"mo": round(small.stat().st_size / 1e6), **card}, ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("train", "export"))
    parser.add_argument("--name", default="lilt-fr")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--rate", type=float, default=5e-5)
    parser.add_argument(
        "--without",
        nargs="*",
        default=[],
        help="mises en page cachées, pour régler la double lecture sur de l'inconnu",
    )
    parser.add_argument("--limit", type=int, help="petit essai sur quelques factures")
    args = parser.parse_args()
    {"train": train, "export": export}[args.command](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
