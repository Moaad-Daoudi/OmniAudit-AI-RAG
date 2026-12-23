"""Le modèle LiLT entraîné, exécuté par ONNX Runtime sur le processeur.

Le dossier du modèle contient ``model.onnx``, ``tokenizer.json`` et ``model.json`` (étiquettes et
empreinte). Il est produit par ``doc_service.training.train_lilt export`` et reste hors du dépôt.
"""

import hashlib
import json
import logging
import threading
from pathlib import Path

import numpy as np

from doc_service.app.extraction.models import DocumentContent, PageContent
from doc_service.app.fields.models import FieldCandidate
from doc_service.app.layout.encode import Span, best_spans, merge, windows
from doc_service.app.layout.labels import FIELD_PATHS, LABELS
from doc_service.app.layout.words import PageWord, page_words, scale_box

logger = logging.getLogger("doc_service")
MAX_PAGES = 5
"""Pages lues au plus : les champs d'en-tête et les totaux sont sur les premières."""
THREADS = 4


class LayoutModelError(Exception):
    """Dossier absent, incomplet, ou fichier différent de celui qui a été exporté."""


class LayoutReader:
    def __init__(self, folder: Path, *, threads: int = THREADS) -> None:
        self._folder = Path(folder)
        self._threads = threads
        self._loaded = None
        self._error: LayoutModelError | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        """Charge le modèle une seule fois. Un échec est définitif jusqu'au redémarrage."""
        with self._lock:
            if self._error is not None:
                raise self._error
            if self._loaded is None:
                try:
                    self._loaded = _open(self._folder, self._threads)
                except LayoutModelError as exc:
                    self._error = exc
                    raise

    def prepare(self) -> None:
        """Charge en arrière-plan au démarrage : la première facture n'attend pas."""
        threading.Thread(target=self._try_load, daemon=True).start()

    def _try_load(self) -> None:
        try:
            self.load()
        except LayoutModelError as exc:
            logger.warning("rules only: %s", exc)

    @property
    def state(self) -> str:
        if self._error is not None:
            return "failed"
        return "ready" if self._loaded is not None else "loading"

    def scores(self, words: list[PageWord], width: float, height: float) -> np.ndarray:
        """Probabilité de chaque étiquette pour chaque mot."""
        self.load()
        session, tokenizer = self._loaded
        boxes = [scale_box(w.box, width, height) for w in words]
        parts = windows(tokenizer, [w.text for w in words], boxes)
        found = []
        for part in parts:
            size = len(part.pieces)
            feed = {
                "input_ids": np.array([part.pieces], dtype=np.int64),
                "bbox": np.array([part.boxes], dtype=np.int64).reshape(1, size, 4),
                "attention_mask": np.ones((1, size), dtype=np.int64),
            }
            logits = session.run(None, feed)[0][0]
            powers = np.exp(logits - logits.max(axis=-1, keepdims=True))
            found.append(powers / powers.sum(axis=-1, keepdims=True))
        return merge(parts, found, len(words))

    def read(self, content: DocumentContent) -> dict[str, FieldCandidate]:
        """La lecture la plus sûre de chaque champ, avec sa page et sa boîte."""
        best: dict[str, FieldCandidate] = {}
        for page in content.pages[:MAX_PAGES]:
            words = page_words(page)
            if not words:
                continue
            scores = self.scores(words, page.width, page.height)
            for field, span in best_spans(scores, [w.line for w in words]).items():
                candidate = _candidate(page, words, span)
                path = FIELD_PATHS[field]
                if path not in best or candidate.confidence > best[path].confidence:
                    best[path] = candidate
        return best


def _open(folder: Path, threads: int):
    try:
        card = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        digest = hashlib.sha256((folder / "model.onnx").read_bytes()).hexdigest()
    except (OSError, ValueError) as exc:
        raise LayoutModelError(f"layout model not readable in {folder.name}") from exc
    if tuple(card.get("labels", ())) != LABELS:
        raise LayoutModelError("layout model trained for other fields")
    if card.get("sha256") != digest:
        raise LayoutModelError("model.onnx differs from the exported file")
    try:
        import onnxruntime
        from tokenizers import Tokenizer

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        session = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    except Exception as exc:
        raise LayoutModelError(f"layout model cannot start: {type(exc).__name__}") from exc
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return session, tokenizer


def _candidate(page: PageContent, words: list[PageWord], span: Span) -> FieldCandidate:
    chosen = words[span.start : span.end]
    boxes = [w.evidence for w in chosen]
    reading = sum(w.confidence for w in chosen) / len(chosen)
    return FieldCandidate(
        raw_text=" ".join(w.text for w in chosen),
        page=page.number,
        bbox=(
            round(min(b[0] for b in boxes), 2),
            round(min(b[1] for b in boxes), 2),
            round(max(b[2] for b in boxes), 2),
            round(max(b[3] for b in boxes), 2),
        ),
        source=page.text_source,
        confidence=round(min(1.0, span.score * reading), 4),
        method="layout_model",
    )
