"""Versioned configuration for the contract RAG service (stdlib only).

Every field of ``Settings`` is read from the environment variable of the same
name by ``Settings.from_env`` and falls back to its default only when that
variable is unset.

Score semantics (later tasks rely on them)
------------------------------------------
* Every channel score and every ``final_score`` is in [0, 1].
* ``vector_score = max(0, cosine)``.
* ``keyword_score = raw / (raw + saturation)`` with the backend-specific
  saturation constant (``KEYWORD_SCORE_SATURATION_BM25`` or
  ``KEYWORD_SCORE_SATURATION_PG``).
* ``final_score``:
    - ``weighted``: ``(VECTOR_WEIGHT*v + KEYWORD_WEIGHT*k) /
      (VECTOR_WEIGHT + KEYWORD_WEIGHT)``;
    - ``rrf``: the RRF sum divided by its maximum ``2 / (RRF_K + 1)``;
    - single-channel modes use that channel's score.
* The evidence threshold is applied to ``relevance_score``. It equals
  ``final_score`` except in ``rrf`` mode, where RRF is rank-only and
  ``relevance_score`` is the weighted absolute score.
* The threshold depends on the search mode: ``RELEVANCE_THRESHOLD_VECTOR``,
  ``RELEVANCE_THRESHOLD_KEYWORD`` or ``RELEVANCE_THRESHOLD_HYBRID``.
* All threshold values are provisional and will be calibrated on the gold set.
"""

import dataclasses
import functools
import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional
from urllib.parse import urlparse

CATEGORIES = [
    "pricing",
    "discount",
    "transport",
    "tax",
    "price_revision",
    "payment_terms",
    "penalties",
    "delivery",
    "quantity",
    "termination",
    "liability",
    "other",
]

# Availability in FastEmbed is to be verified by the benchmark.
EMBEDDING_CANDIDATES = [
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "intfloat/multilingual-e5-small",
    "BAAI/bge-small-en-v1.5",
]

_FUSION_METHODS = ("rrf", "weighted")
_PROFILES = ("local", "production")
_TRUE_VALUES = ("1", "true", "yes")

_DEFAULT_SAMPLES_DIR = str(
    (Path(__file__).resolve().parent.parent / "data" / "samples")
)


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in _TRUE_VALUES


@dataclass(frozen=True)
class Settings:
    CHUNK_MAX_TOKENS: int = 350
    CHUNK_MIN_TOKENS: int = 50
    CHUNK_OVERLAP_RATIO: float = 0.12
    CHUNK_PREPEND_TITLE: bool = True
    TOP_K: int = 5
    FUSION_METHOD: str = "rrf"
    RRF_K: int = 60
    VECTOR_WEIGHT: float = 0.5
    KEYWORD_WEIGHT: float = 0.5
    KEYWORD_SCORE_SATURATION_BM25: float = 2.0
    KEYWORD_SCORE_SATURATION_PG: float = 0.1
    RELEVANCE_THRESHOLD_VECTOR: float = 0.20
    RELEVANCE_THRESHOLD_KEYWORD: float = 0.20
    RELEVANCE_THRESHOLD_HYBRID: float = 0.15
    # Embeddings (default stays provisional until the T-027 benchmark)
    EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_MODEL_STATUS: str = "provisional"
    EMBEDDING_DIM: int = 384
    EMBEDDING_CACHE_DIR: str = ""
    EMBEDDING_LOCAL_FILES_ONLY: bool = True
    LLM_OLLAMA_TAG: str = "phi3.5"
    LLM_LABEL: str = "phi-3.5-mini-q4"
    LLM_TEMPERATURE: float = 0.1
    LLM_MAX_CONTEXT_CHUNKS: int = 4
    LLM_MAX_RETRIES: int = 2
    LLM_TIMEOUT_S: int = 120
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_ALLOWED_HOSTS: str = "localhost,127.0.0.1,::1,ollama"
    PG_DSN: str = "postgresql://localhost/trivium"
    FTS_CONFIG_FR: str = "french"
    FTS_CONFIG_EN: str = "english"
    FTS_CONFIG_DEFAULT: str = "simple"
    # MinIO (credentials come from the environment only, never logged)
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_BUCKET: str = "contracts"
    MINIO_SECURE: bool = False
    MINIO_ACCESS_KEY: str = field(default="", repr=False)
    MINIO_SECRET_KEY: str = field(default="", repr=False)
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_TASK_ALWAYS_EAGER: bool = False
    SAMPLES_DIR: str = _DEFAULT_SAMPLES_DIR
    RAG_PROFILE: str = "local"
    RETRIEVAL_CONFIG_VERSION: str = "v1"

    def __post_init__(self):
        if self.FUSION_METHOD not in _FUSION_METHODS:
            raise ValueError(
                f"FUSION_METHOD must be one of {_FUSION_METHODS}, got {self.FUSION_METHOD!r}"
            )
        if self.RAG_PROFILE not in _PROFILES:
            raise ValueError(
                f"RAG_PROFILE must be one of {_PROFILES}, got {self.RAG_PROFILE!r}"
            )

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "Settings":
        if environ is None:
            environ = os.environ
        values = {}
        for f in dataclasses.fields(cls):
            raw = environ.get(f.name)
            if raw is None:
                continue
            if f.type is bool:
                values[f.name] = _parse_bool(raw)
            elif f.type is int:
                values[f.name] = int(raw.strip())
            elif f.type is float:
                values[f.name] = float(raw.strip())
            else:
                values[f.name] = raw
        return cls(**values)


@functools.lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()


def reset_settings_cache() -> None:
    get_settings.cache_clear()


def threshold_for_mode(settings: Settings, mode: str) -> float:
    if mode == "vector":
        return settings.RELEVANCE_THRESHOLD_VECTOR
    if mode == "keyword":
        return settings.RELEVANCE_THRESHOLD_KEYWORD
    if mode == "hybrid":
        return settings.RELEVANCE_THRESHOLD_HYBRID
    raise ValueError(f"unknown search mode: {mode!r}")


def fts_config_for(settings: Settings, language: Optional[str]) -> str:
    if language == "fr":
        return settings.FTS_CONFIG_FR
    if language == "en":
        return settings.FTS_CONFIG_EN
    return settings.FTS_CONFIG_DEFAULT


def model_info(settings: Settings, embedding_model_name: str, llm_model_name: str) -> dict:
    """Report the models that actually produced a result (B4)."""
    llm = settings.LLM_LABEL if llm_model_name == settings.LLM_OLLAMA_TAG else llm_model_name
    return {
        "embedding": embedding_model_name,
        "llm": llm,
        "retrieval_config": settings.RETRIEVAL_CONFIG_VERSION,
    }


def model_fingerprint(settings: Settings, embedding_model_name: str) -> str:
    return (
        f"embedding={embedding_model_name};llm={settings.LLM_LABEL};"
        f"ollama_tag={settings.LLM_OLLAMA_TAG};"
        f"retrieval_config={settings.RETRIEVAL_CONFIG_VERSION}"
    )


def is_allowed_ollama_url(settings: Settings, url: str) -> bool:
    """True only for http/https URLs on an allow-listed host or a loopback/private IP."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        parsed.port  # raises ValueError on an invalid port
    except (ValueError, AttributeError):
        return False
    if parsed.scheme not in ("http", "https") or not host:
        return False
    host = host.lower()
    allowed = {h.strip().lower() for h in settings.OLLAMA_ALLOWED_HOSTS.split(",") if h.strip()}
    if host in allowed:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private
