"""Le moteur OCR du service, limité à quelques fils pour traiter plusieurs documents à la fois.

Sans limite, chaque processus ouvre un fil par cœur : trois processus se gênent et vont plus
lentement qu'un seul. Mêmes modèles et mêmes réglages de lecture que ``RapidOcrEngine``.
"""

from __future__ import annotations

import threading
from functools import lru_cache

from doc_service.app.extraction.engines import MODEL, RapidOcrEngine

THREADS = 4


class BatchOcrEngine(RapidOcrEngine):
    def __init__(self) -> None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        version, model_type = OCRVersion(MODEL["ocr_version"]), ModelType(MODEL["model_type"])
        self._ocr = RapidOCR(
            params={
                "Global.log_level": "error",
                "Det.ocr_version": version,
                "Det.model_type": model_type,
                "Rec.ocr_version": version,
                "Rec.model_type": model_type,
                "EngineConfig.onnxruntime.intra_op_num_threads": THREADS,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            }
        )
        self._lock = threading.Lock()


@lru_cache(1)
def engine() -> BatchOcrEngine:
    """Un moteur par processus, chargé à la première page."""
    return BatchOcrEngine()
