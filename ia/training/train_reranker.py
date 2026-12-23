"""Affine le second modèle de recherche avec LoRA, puis l'exporte pour la plateforme.

    doc_service\\training\\.venv\\Scripts\\python.exe -m ia.training.train_reranker train
    doc_service\\training\\.venv\\Scripts\\python.exe -m ia.training.train_reranker export
    doc_service\\training\\.venv\\Scripts\\python.exe -m ia.training.train_reranker install

LoRA garde les 568 millions de poids du modèle tels quels et apprend de petites matrices à côté
(moins de 1 % du total) : c'est ce qui tient dans une carte de 8 Go. Pour chaque question, le modèle doit donner
la meilleure note au passage qui répond, face à sept autres du même contrat. La version gardée est choisie
sur 30 contrats de validation ; les contrats des mesures ne sont jamais ouverts ici (ia/training/pairs.py).
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import random
import shutil
import time
from datetime import date
from pathlib import Path

os.environ["USE_HUB_KERNELS"] = "NO"  # aucun code compilé tiers téléchargé au chargement

import numpy as np
import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForSequenceClassification, AutoTokenizer

BASE, REVISION = "BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
MAX_TOKENS, GROUPS_PER_STEP, GPU_SHARE = 288, 4, 0.9
TUNED = "trivium-reranker"  # même nom que dans ia/rerank.py
RANK, ALPHA, DROPOUT = 16, 32, 0.05
CHECKS, MAX_LOST = 40, 2  # questions relues après l'export ; bons premiers passages perdus au plus


def folder() -> Path:
    return Path(os.environ["TRIVIUM_DATASETS"]) / "trivium" / "models" / "reranker"


def load(name: str) -> list[dict]:
    with (folder() / f"{name}.jsonl").open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


def encode(tokenizer, rows: list[dict]):
    asked = [row["question"] for row in rows for _ in row["passages"]]
    read = [piece for row in rows for piece in row["passages"]]
    return tokenizer(asked, read, truncation="only_second", max_length=MAX_TOKENS, padding=True, return_tensors="pt")


def ranks(notes: list[list[float]]) -> dict:
    """Le bon passage est toujours le premier du groupe ; à égalité, il ne gagne pas."""
    places = [1 + sum(other >= row[0] for other in row[1:]) for row in notes]
    return {
        "right_first_pct": round(100 * sum(p == 1 for p in places) / len(places), 2),
        "mrr": round(sum(1 / p for p in places) / len(places), 4),
    }


@torch.no_grad()
def notes(model, tokenizer, rows: list[dict], device: str) -> list[list[float]]:
    model.eval()
    found = []
    for start in range(0, len(rows), GROUPS_PER_STEP):
        part = rows[start : start + GROUPS_PER_STEP]
        with torch.autocast(device, dtype=torch.bfloat16):
            logits = model(**encode(tokenizer, part).to(device)).logits
        found += logits.float().view(len(part), -1).tolist()
    return found


def train(args: argparse.Namespace) -> None:
    random.seed(0)
    np.random.seed(0)
    torch.manual_seed(0)
    torch.cuda.set_per_process_memory_fraction(GPU_SHARE)
    tokenizer = AutoTokenizer.from_pretrained(folder() / "base")
    model = AutoModelForSequenceClassification.from_pretrained(folder() / "base", dtype=torch.float32).to("cuda")
    settings = LoraConfig(
        task_type="SEQ_CLS",
        r=RANK,
        lora_alpha=ALPHA,
        lora_dropout=DROPOUT,
        target_modules=["query", "key", "value"],
        modules_to_save=["classifier"],
    )
    model = get_peft_model(model, settings)
    learned = [p for p in model.parameters() if p.requires_grad]
    total = sum(p.numel() for p in model.parameters())
    rows, checks = load("train")[: args.limit], load("validation")[: args.limit]
    print(f"{len(rows)} questions, {sum(p.numel() for p in learned)} poids appris sur {total}", flush=True)
    history = [{"epoch": 0, **ranks(notes(model, tokenizer, checks, "cuda"))}]
    print(json.dumps(history[0]), flush=True)
    best, out = history[0]["mrr"], folder() / "lora"
    optimizer = torch.optim.AdamW(learned, lr=args.rate, weight_decay=0.01, fused=True)
    per_epoch = math.ceil(len(rows) / GROUPS_PER_STEP)
    steps, warmup = per_epoch * args.epochs, max(1, per_epoch * args.epochs // 10)
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min(1.0, (s + 1) / warmup) * max(0.0, 1 - max(0, s - warmup) / (steps - warmup))
    )
    for epoch in range(1, args.epochs + 1):
        model.train()
        random.shuffle(rows)
        started, losses = time.perf_counter(), []
        for start in range(0, len(rows), GROUPS_PER_STEP):
            part = rows[start : start + GROUPS_PER_STEP]
            total_loss = 0.0
            for row in part:  # une question à la fois en mémoire, un seul pas pour les quatre
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    logits = model(**encode(tokenizer, [row]).to("cuda")).logits
                right = torch.zeros(1, dtype=torch.long, device="cuda")
                loss = torch.nn.functional.cross_entropy(logits.float().view(1, -1), right) / len(part)
                loss.backward()
                total_loss += loss.item()
            torch.nn.utils.clip_grad_norm_(learned, 1.0)
            optimizer.step()
            schedule.step()
            optimizer.zero_grad(set_to_none=True)
            losses.append(total_loss)
            if len(losses) % 100 == 0:
                print(f"  {len(losses)}/{per_epoch} perte {np.mean(losses[-100:]):.3f}", flush=True)
        scores = ranks(notes(model, tokenizer, checks, "cuda"))
        history.append({"epoch": epoch, "loss": round(float(np.mean(losses)), 4), **scores})
        print(json.dumps({**history[-1], "seconds": round(time.perf_counter() - started)}), flush=True)
        if scores["mrr"] > best:
            best = scores["mrr"]
            model.save_pretrained(out)
    report = {
        "date": date.today().isoformat(),
        "base": BASE,
        "revision": REVISION,
        "method": {"lora_rank": RANK, "alpha": ALPHA, "dropout": DROPOUT, "rate": args.rate, "seed": 0},
        "learned_weights": sum(p.numel() for p in learned),
        "all_weights": total,
        "train": {"contracts": len({r["contract"] for r in rows}), "questions": len(rows)},
        "validation": {"contracts": len({r["contract"] for r in checks}), "questions": len(checks)},
        "topics": sorted({r["topic"] for r in rows}),
        "history": history,
    }
    text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    (folder() / "training.json").write_text(text, encoding="utf-8", newline="\n")


class Logits(torch.nn.Module):
    """Sortie unique, pour un graphe ONNX sans surprise."""

    def __init__(self, model) -> None:
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask):
        return self.model(input_ids=input_ids, attention_mask=attention_mask, return_dict=False)[0]


def export(args: argparse.Namespace) -> None:
    """Fond LoRA dans le modèle, l'écrit en ONNX 8 bits et vérifie qu'il classe comme l'original."""
    import onnxruntime
    from onnxruntime.quantization import QuantType, quantize_dynamic

    tokenizer = AutoTokenizer.from_pretrained(folder() / "base")
    rows = load("validation")[:CHECKS]
    model = AutoModelForSequenceClassification.from_pretrained(
        folder() / "base", dtype=torch.float32, attn_implementation="eager"
    )
    model = PeftModel.from_pretrained(model, folder() / "lora").merge_and_unload().eval()
    expected = ranks(notes(model.to("cuda"), tokenizer, rows, "cuda"))
    model = model.to("cpu")
    out, work = folder() / "platform", folder() / "work"
    (out / "onnx").mkdir(parents=True, exist_ok=True)
    work.mkdir(exist_ok=True)
    full, small = work / "full.onnx", out / "onnx" / "model_int8.onnx"
    sample = encode(tokenizer, rows[:1])
    names = ["input_ids", "attention_mask"]
    torch.onnx.export(
        Logits(model).eval(),
        tuple(sample[name] for name in names),
        str(full),
        input_names=names,
        output_names=["logits"],
        dynamic_axes={**{name: {0: "batch", 1: "pieces"} for name in names}, "logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    del model  # la mémoire est rendue avant la réduction
    gc.collect()
    # Mêmes réglages que la version 8 bits publiée du modèle d'origine : la comparaison reste juste.
    quantize_dynamic(str(full), str(small), weight_type=QuantType.QInt8, per_channel=True, reduce_range=True)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 8
    session = onnxruntime.InferenceSession(str(small), options, providers=["CPUExecutionProvider"])
    found = []
    for row in rows:
        inputs = encode(tokenizer, [row])
        found.append(session.run(None, {n: inputs[n].numpy() for n in names})[0][:, 0].tolist())
    reduced = ranks(found)
    for name in ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json"):
        shutil.copy(folder() / "base" / name, out / name)
    card = {
        "base": BASE,
        "sha256": hashlib.sha256(small.read_bytes()).hexdigest(),
        "questions_checked": len(rows),
        "trained": expected,
        "reduced": reduced,
    }
    (out / "model.json").write_text(json.dumps(card, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"mo": round(small.stat().st_size / 1e6), **card}))
    if reduced["right_first_pct"] < expected["right_first_pct"] - 100 * MAX_LOST / len(rows):
        raise SystemExit("La version 8 bits classe nettement moins bien que le modèle entraîné.")
    shutil.rmtree(work)


def install(args: argparse.Namespace) -> None:
    """Copie le modèle exporté là où la plateforme le cherche ; supprimer ce dossier rend le modèle d'origine."""
    source, target = folder() / "platform", Path(__file__).resolve().parents[2] / ".model-cache" / TUNED
    card = json.loads((source / "model.json").read_text(encoding="utf-8"))
    if hashlib.sha256((source / "onnx" / "model_int8.onnx").read_bytes()).hexdigest() != card["sha256"]:
        raise SystemExit("Le modèle exporté a changé depuis son contrôle.")
    shutil.copytree(source, target, dirs_exist_ok=True)
    print(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("train", "export", "install"))
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--rate", type=float, default=1e-4)
    parser.add_argument("--limit", type=int, help="petit essai sur quelques questions")
    args = parser.parse_args()
    {"train": train, "export": export, "install": install}[args.command](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
