"""Cau hinh tap trung. Moi tham so chinh duoc qua bien moi truong / file .env.

Moi nhom tham so duoc gan nhan theo thanh vien so huu de de tinh chinh doc lap.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

try:  # python-dotenv la tuy chon: thieu thi bo qua, van doc duoc bien moi truong that
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    return _env(name, str(default)).lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # ---- CORE / LLM -------------------------------------------------------
    google_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    llm_temperature: float = 0.2
    llm_max_retries: int = 2
    log_level: str = "INFO"

    # ---- Nguoi 1: DATA ----------------------------------------------------
    search_results_per_tier: int = 5
    request_timeout: int = 10
    search_deadline: int = 40          # tong thoi gian toi da cho cac tang search (giay)
    fulltext_top_n: int = 6            # so trang duoc tai full-text song song
    min_content_chars: int = 80        # bo tai lieu qua ngan
    near_duplicate_threshold: float = 0.80
    max_documents: int = 24
    search_cache_ttl: int = 900

    # ---- Nguoi 2: RAG -----------------------------------------------------
    chunk_words: int = 180
    chunk_overlap_words: int = 40
    retrieval_top_k: int = 6
    max_chunks_per_doc: int = 2
    use_local_embeddings: bool = False
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # ---- Nguoi 3: ANALYSIS ------------------------------------------------
    debate_mode: str = "sequential"    # Devil nhan claim ID that tu Market Investor
    quote_match_threshold: float = 0.75

    # ---- Nguoi 4: INTEGRATION --------------------------------------------
    quant_history_period: str = "1y"


def load_settings() -> Settings:
    """Doc cau hinh tu moi truong tai thoi diem goi (tien cho test)."""
    return Settings(
        google_api_key=_env("GOOGLE_API_KEY", ""),
        gemini_model=_env("GEMINI_MODEL", Settings.gemini_model),
        llm_temperature=_float("LLM_TEMPERATURE", Settings.llm_temperature),
        llm_max_retries=_int("LLM_MAX_RETRIES", Settings.llm_max_retries),
        log_level=_env("LOG_LEVEL", Settings.log_level),
        search_results_per_tier=_int("SEARCH_RESULTS_PER_TIER", Settings.search_results_per_tier),
        request_timeout=_int("REQUEST_TIMEOUT", Settings.request_timeout),
        search_deadline=_int("SEARCH_DEADLINE", Settings.search_deadline),
        fulltext_top_n=_int("FULLTEXT_TOP_N", Settings.fulltext_top_n),
        min_content_chars=_int("MIN_CONTENT_CHARS", Settings.min_content_chars),
        near_duplicate_threshold=_float("NEAR_DUPLICATE_THRESHOLD", Settings.near_duplicate_threshold),
        max_documents=_int("MAX_DOCUMENTS", Settings.max_documents),
        search_cache_ttl=_int("SEARCH_CACHE_TTL", Settings.search_cache_ttl),
        chunk_words=_int("CHUNK_WORDS", Settings.chunk_words),
        chunk_overlap_words=_int("CHUNK_OVERLAP_WORDS", Settings.chunk_overlap_words),
        retrieval_top_k=_int("RETRIEVAL_TOP_K", Settings.retrieval_top_k),
        max_chunks_per_doc=_int("MAX_CHUNKS_PER_DOC", Settings.max_chunks_per_doc),
        use_local_embeddings=_bool("USE_LOCAL_EMBEDDINGS", Settings.use_local_embeddings),
        embedding_model=_env("EMBEDDING_MODEL", Settings.embedding_model),
        debate_mode=_env("DEBATE_MODE", Settings.debate_mode).lower(),
        quote_match_threshold=_float("QUOTE_MATCH_THRESHOLD", Settings.quote_match_threshold),
        quant_history_period=_env("QUANT_HISTORY_PERIOD", Settings.quant_history_period),
    )


settings = load_settings()
