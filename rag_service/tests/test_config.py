import subprocess
import sys
from pathlib import Path

import pytest

from rag_service.app.config import (
    CATEGORIES,
    EMBEDDING_CANDIDATES,
    Settings,
    fts_config_for,
    get_settings,
    is_allowed_ollama_url,
    model_fingerprint,
    model_info,
    reset_settings_cache,
    threshold_for_mode,
)


def test_defaults(settings_factory):
    s = Settings.from_env({})
    assert s.CHUNK_MAX_TOKENS == 350
    assert s.CHUNK_MIN_TOKENS == 50
    assert s.CHUNK_OVERLAP_RATIO == 0.12
    assert s.CHUNK_PREPEND_TITLE is True
    assert s.TOP_K == 5
    assert s.FUSION_METHOD == "rrf"
    assert s.RRF_K == 60
    assert s.VECTOR_WEIGHT == 0.5 and s.KEYWORD_WEIGHT == 0.5
    assert s.KEYWORD_SCORE_SATURATION_BM25 == 2.0
    assert s.KEYWORD_SCORE_SATURATION_PG == 0.1
    assert s.RELEVANCE_THRESHOLD_VECTOR == 0.20
    assert s.RELEVANCE_THRESHOLD_KEYWORD == 0.20
    assert s.RELEVANCE_THRESHOLD_HYBRID == 0.15
    assert s.EMBEDDING_MODEL == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert s.EMBEDDING_MODEL_STATUS == "provisional"
    assert s.EMBEDDING_DIM == 384
    assert s.EMBEDDING_CACHE_DIR == ""
    assert s.EMBEDDING_LOCAL_FILES_ONLY is True
    assert s.LLM_OLLAMA_TAG == "phi3.5"
    assert s.LLM_LABEL == "phi-3.5-mini-q4"
    assert s.LLM_TEMPERATURE == 0.1
    assert s.LLM_MAX_CONTEXT_CHUNKS == 4
    assert s.LLM_MAX_RETRIES == 2
    assert s.LLM_TIMEOUT_S == 120
    assert s.OLLAMA_BASE_URL == "http://localhost:11434"
    assert s.OLLAMA_ALLOWED_HOSTS == "localhost,127.0.0.1,::1,ollama"
    assert s.PG_DSN == "postgresql://localhost/trivium"
    assert (s.FTS_CONFIG_FR, s.FTS_CONFIG_EN, s.FTS_CONFIG_DEFAULT) == ("french", "english", "simple")
    assert s.MINIO_ENDPOINT == "localhost:9000"
    assert s.MINIO_BUCKET == "contracts"
    assert s.MINIO_SECURE is False
    assert s.MINIO_ACCESS_KEY == "" and s.MINIO_SECRET_KEY == ""
    assert s.CELERY_BROKER_URL == "redis://localhost:6379/0"
    assert s.CELERY_RESULT_BACKEND == "redis://localhost:6379/1"
    assert s.CELERY_TASK_ALWAYS_EAGER is False
    assert s.RAG_PROFILE == "local"
    assert s.RETRIEVAL_CONFIG_VERSION == "v1"


def test_default_samples_dir_is_absolute_data_samples():
    s = Settings.from_env({})
    p = Path(s.SAMPLES_DIR)
    assert p.is_absolute()
    assert p.parts[-2:] == ("data", "samples")


def test_samples_dir_env_override(settings_factory, tmp_path):
    assert settings_factory(SAMPLES_DIR=str(tmp_path)).SAMPLES_DIR == str(tmp_path)


def test_env_override_and_parsing(settings_factory):
    s = settings_factory(
        TOP_K="9",
        VECTOR_WEIGHT="0.7",
        CHUNK_PREPEND_TITLE="no",
        MINIO_SECURE="Yes",
        CELERY_TASK_ALWAYS_EAGER="1",
        FUSION_METHOD="weighted",
    )
    assert s.TOP_K == 9
    assert s.VECTOR_WEIGHT == 0.7
    assert s.CHUNK_PREPEND_TITLE is False
    assert s.MINIO_SECURE is True
    assert s.CELERY_TASK_ALWAYS_EAGER is True
    assert s.FUSION_METHOD == "weighted"


def test_invalid_fusion_method_and_profile(settings_factory):
    with pytest.raises(ValueError):
        settings_factory(FUSION_METHOD="bogus")
    with pytest.raises(ValueError):
        settings_factory(RAG_PROFILE="staging")


def test_settings_frozen():
    s = Settings.from_env({})
    with pytest.raises(Exception):
        s.TOP_K = 1  # type: ignore[misc]


def test_get_settings_cached_and_reset(monkeypatch):
    reset_settings_cache()
    a = get_settings()
    assert get_settings() is a
    monkeypatch.setenv("TOP_K", "11")
    reset_settings_cache()
    assert get_settings().TOP_K == 11
    monkeypatch.delenv("TOP_K")
    reset_settings_cache()
    assert get_settings().TOP_K == 5


def test_threshold_for_mode():
    s = Settings.from_env({})
    assert threshold_for_mode(s, "vector") == 0.20
    assert threshold_for_mode(s, "keyword") == 0.20
    assert threshold_for_mode(s, "hybrid") == 0.15
    with pytest.raises(ValueError):
        threshold_for_mode(s, "other")


def test_fts_config_for():
    s = Settings.from_env({})
    assert fts_config_for(s, "fr") == "french"
    assert fts_config_for(s, "en") == "english"
    assert fts_config_for(s, None) == "simple"
    assert fts_config_for(s, "ar") == "simple"


def test_model_info():
    s = Settings.from_env({})
    info = model_info(s, "my-embedder@1", "phi3.5")
    assert set(info) == {"embedding", "llm", "retrieval_config"}
    assert info["embedding"] == "my-embedder@1"
    assert info["embedding"] != s.EMBEDDING_MODEL
    assert info["retrieval_config"] == "v1"
    assert model_info(s, "e", "phi3.5")["llm"] == "phi-3.5-mini-q4"
    assert model_info(s, "e", "fake-llm@v1")["llm"] == "fake-llm@v1"


def test_model_fingerprint():
    s = Settings.from_env({})
    fp = model_fingerprint(s, "emb-x")
    assert "emb-x" in fp
    assert s.LLM_OLLAMA_TAG in fp
    assert s.LLM_LABEL in fp
    assert s.RETRIEVAL_CONFIG_VERSION in fp


def test_secrets_not_in_repr(settings_factory):
    s = settings_factory(MINIO_SECRET_KEY="super-secret-value", MINIO_ACCESS_KEY="access-id-value")
    assert s.MINIO_SECRET_KEY == "super-secret-value"
    assert "MINIO_SECRET_KEY" not in repr(s)
    assert "super-secret-value" not in repr(s)
    assert "access-id-value" not in repr(s)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://ollama:11434",
        "http://OLLAMA:11434/api/generate",
        "http://10.0.0.5:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
    ],
)
def test_allowed_ollama_urls(url):
    assert is_allowed_ollama_url(Settings.from_env({}), url)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com",
        "ftp://localhost",
        "http://8.8.8.8:11434",
        "localhost:11434",
        "",
    ],
)
def test_rejected_ollama_urls(url):
    assert not is_allowed_ollama_url(Settings.from_env({}), url)


def test_constants():
    assert CATEGORIES == [
        "pricing", "discount", "transport", "tax", "price_revision", "payment_terms",
        "penalties", "delivery", "quantity", "termination", "liability", "other",
    ]
    assert EMBEDDING_CANDIDATES == [
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "intfloat/multilingual-e5-small",
        "BAAI/bge-small-en-v1.5",
    ]


def test_config_imports_stdlib_only(repo_root):
    code = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import rag_service.app.config\n"
        "new = {m.split('.')[0] for m in set(sys.modules) - before}\n"
        "std = set(sys.stdlib_module_names) | {'rag_service'}\n"
        "bad = sorted(m for m in new if m not in std and not m.startswith('_'))\n"
        "print(bad)\n"
        "sys.exit(1 if bad else 0)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=str(repo_root), capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
