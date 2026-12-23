"""Relit les passages trouvés avec un modèle qui compare la question et le texte mot à mot.

La première recherche compare des résumés chiffrés (le sens) et des mots communs. Elle est rapide,
mais elle place souvent le bon passage en deuxième ou troisième position. Ce second modèle lit la
question et chaque passage ensemble, puis les remet dans l'ordre.

Les réglages viennent de la partie « reglage » de evaluation/search_real_contracts.py :
- un long passage est noté par morceaux, et garde sa meilleure note : sinon, la phrase utile est noyée ;
- douze passages relus donnent le même résultat que vingt, en moins de temps ;
- la note range les passages mais n'en écarte aucun : sur de vrais contrats, elle ne sépare pas les
  questions avec et sans réponse. Le modèle de langage et le contrôle des citations s'en chargent.
"""

from __future__ import annotations

import dataclasses
import math
import threading
from pathlib import Path

from rag_service.app.retrieval.hybrid import HybridRetriever

MODEL = "BAAI/bge-reranker-v2-m3-int8"
FOLDER = "models--onnx-community--bge-reranker-v2-m3-ONNX"
TUNED = "trivium-reranker"  # écrit par ia/training/train_reranker.py install
CANDIDATES = 12
WORDS, OVERLAP = 100, 20


def model_path(cache: str | Path, tuned: bool = True) -> Path | None:
    """Le modèle affiné sur ce poste, sinon celui déjà téléchargé, sinon None. Rien n'est jamais téléchargé ici.

    `tuned=False` : toujours le modèle d'origine, pour les mesures qui comparent les deux.
    """
    if tuned and (Path(cache) / TUNED / "onnx" / "model_int8.onnx").exists():
        return Path(cache) / TUNED
    found = sorted(Path(cache).glob(f"{FOLDER}/snapshots/*/onnx/model_int8.onnx"))
    return found[-1].parent.parent if found else None


def pieces(text: str) -> list[str]:
    words = text.split()
    starts = range(0, max(1, len(words) - OVERLAP), WORDS - OVERLAP)
    return [" ".join(words[start : start + WORDS]) for start in starts]


class Reranker:
    def __init__(self, path: Path) -> None:
        self.path, self._model, self._lock = path, None, threading.Lock()

    def load(self) -> None:
        """Charge le modèle : à la première question, ou dès le démarrage de la plateforme."""
        if self._model is None:  # un audit ne le paie jamais
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._model = TextCrossEncoder(MODEL, specific_model_path=str(self.path))

    def scores(self, question: str, texts: list[str]) -> list[float]:
        """Une note entre 0 et 1 par texte, dans le même ordre."""
        with self._lock:
            self.load()
            # Un texte à la fois : aussi rapide que par lots sur processeur, avec moins de mémoire.
            raw = list(self._model.rerank(question, texts, batch_size=1))
        return [1 / (1 + math.exp(-max(-50.0, min(50.0, float(value))))) for value in raw]


class RerankingRetriever:
    """Même interface que HybridRetriever. Seules les questions passent ici, pas l'audit."""

    def __init__(self, base: HybridRetriever, reranker) -> None:
        # L'ordre final appartient au second modèle : la première recherche ne doit rien écarter.
        settings = dataclasses.replace(base.settings, RELEVANCE_THRESHOLD_HYBRID=0.0)
        self.base = HybridRetriever(base.embedder, base.vector_store, base.fulltext_index, settings)
        self.embedder, self.settings, self.reranker = base.embedder, base.settings, reranker

    def search(self, contract_id, query, top_k=None, mode="hybrid", categories=None, supplier_id=None):
        found, _ = self.base.search(
            contract_id, query, top_k=CANDIDATES, mode=mode, categories=categories, supplier_id=supplier_id
        )
        if not found:
            return [], False
        parts = [(place, piece) for place, chunk in enumerate(found) for piece in pieces(chunk.text)]
        notes = [0.0] * len(found)
        for (place, _), note in zip(parts, self.reranker.scores(query, [p for _, p in parts]), strict=True):
            notes[place] = max(notes[place], note)
        ranked = sorted(zip(notes, found, strict=True), key=lambda pair: -pair[0])
        kept = [dataclasses.replace(chunk, final_score=note, relevance_score=note) for note, chunk in ranked]
        return kept[: top_k or self.settings.TOP_K], True
