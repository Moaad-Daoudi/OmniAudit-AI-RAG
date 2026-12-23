"""Compare local LLMs on the contract questions, with the real retrieval pipeline.

The pipeline is the one used by rag_service (hybrid search, prompt, citation check);
only the stores are in memory, so neither PostgreSQL nor Docker is needed.

    python -m evaluation.compare_llms --models qwen2.5:7b phi3.5:3.8b

Reading the numbers:
* refusals are scored on the questions the contract does not answer;
* a citation counts only if the quoted text really is in the cited clause;
* the 47 questions are a development set, written by the team on synthetic contracts.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import httpx

from rag_service.app.config import Settings
from rag_service.app.embeddings.fastembed_adapter import FastEmbedEmbedder
from rag_service.app.rag.ollama_client import OllamaClient
from rag_service.app.rag.pipeline import RagError, RagPipeline
from rag_service.eval import metrics
from rag_service.eval.run_eval import build_local_retriever, load_gold

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "results"


def rate(hits: int, total: int) -> float | None:
    return round(100 * hits / total, 1) if total else None


def score(rows: list[dict]) -> dict:
    """Aggregate per-question rows. Failed generations count as wrong everywhere."""
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    times = sorted(r["seconds"] for r in rows)
    return {
        "questions": len(rows),
        "answered_with_right_clause_pct": rate(sum(r["right_clause"] for r in answerable), len(answerable)),
        "wrongly_refused_pct": rate(sum(r["found"] is False for r in answerable), len(answerable)),
        "correct_refusals_pct": rate(sum(r["found"] is False for r in unanswerable), len(unanswerable)),
        "failed_generations": sum(r["found"] is None for r in rows),
        "median_seconds": round(statistics.median(times), 1) if times else None,
        "slowest_seconds": round(times[-1], 1) if times else None,
    }


def run_model(model: str, retriever, settings: Settings, gold: list[dict]) -> dict:
    pipeline = RagPipeline(
        retriever, OllamaClient(settings.OLLAMA_BASE_URL, model_tag=model, settings=settings), settings
    )
    rows = []
    for number, entry in enumerate(gold, 1):
        start = time.perf_counter()
        try:
            answer = pipeline.answer(entry["contract_id"], entry["question"])
            found, cited, text = answer.evidence_found, [c.clause_number for c in answer.citations], answer.answer
        except (RagError, httpx.HTTPError) as exc:  # invalid JSON, or no answer before LLM_TIMEOUT_S
            found, cited, text = None, [], f"{type(exc).__name__}: {exc}"
        relevant = entry["relevant_clause_numbers"]
        rows.append(
            {
                "id": entry["id"],
                "answerable": bool(entry["expected_evidence_found"]),
                "found": found,
                "cited": cited,
                "right_clause": bool(found and relevant and metrics.citation_accuracy(cited, relevant) > 0),
                "seconds": round(time.perf_counter() - start, 2),
                "answer": text,
            }
        )
        print(f"{model} {number}/{len(gold)} {rows[-1]['seconds']}s", flush=True)
    return {"model": model, "scores": score(rows), "rows": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--limit", type=int, default=None, help="only the first N questions (smoke test)")
    args = parser.parse_args()

    settings = Settings.from_env()
    embedder = FastEmbedEmbedder(
        settings.EMBEDDING_MODEL, settings.EMBEDDING_DIM, cache_dir=str(ROOT / ".model-cache"), local_files_only=True
    )
    retriever = build_local_retriever(settings, embedder)
    gold = load_gold()[: args.limit]
    OUT.mkdir(exist_ok=True)
    for model in args.models:
        result = run_model(model, retriever, settings, gold)
        result["date"] = datetime.now().isoformat(timespec="seconds")
        result["embedding"] = settings.EMBEDDING_MODEL
        name = model.replace(":", "_").replace("/", "_") + ("_smoke" if args.limit else "")
        (OUT / f"llm_{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({model: result["scores"]}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
