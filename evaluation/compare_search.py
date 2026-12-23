"""Mesure la recherche de clauses : par le sens, par les mots, puis les deux ensemble.

    python -m evaluation.compare_search

Mêmes 47 questions, même découpage et même modèle de recherche que le service contrats ; seules
les bases sont en mémoire. Les questions ont été écrites par l'équipe sur des contrats synthétiques.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from rag_service.app.config import Settings
from rag_service.app.embeddings.fastembed_adapter import FastEmbedEmbedder
from rag_service.eval.run_eval import MODES, build_local_retriever, evaluate, load_gold

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "results" / "search_modes.json"


def report(scores: dict[str, dict]) -> dict:
    """Pourcentages arrondis ; le rang moyen inverse (MRR) reste entre 0 et 1."""
    first = next(iter(scores.values()))
    return {
        "questions": first["n"],
        "answerable": first["n_answerable"],
        "modes": {
            mode: {
                **{f"recall_at_{k}_pct": round(100 * found[f"recall@{k}"], 1) for k in (1, 3, 5)},
                "mrr": round(found["mrr"], 3),
                "evidence_pct": round(100 * found["evidence_accuracy"], 1),
            }
            for mode, found in scores.items()
        },
    }


def main() -> int:
    settings = Settings(EMBEDDING_CACHE_DIR=str(ROOT / ".model-cache"), EMBEDDING_LOCAL_FILES_ONLY=True)
    embedder = FastEmbedEmbedder(
        settings.EMBEDDING_MODEL,
        settings.EMBEDDING_DIM,
        cache_dir=settings.EMBEDDING_CACHE_DIR,
        local_files_only=True,
    )
    retriever = build_local_retriever(settings, embedder)
    gold = load_gold()
    result = report({mode: evaluate(retriever, gold, mode=mode) for mode in MODES})
    result |= {"date": date.today().isoformat(), "embedding": settings.EMBEDDING_MODEL}
    text = json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    print(text)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
