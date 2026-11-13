"""NGUOI 4 — Chay pipeline GOC (original_github/, khong sua) de so sanh cong bang voi ban cai tien.

Dung cung API key va cung model. Import tre + fail-soft: thieu langchain/FAISS thi tra loi ro rang,
phan con lai cua dashboard van hoat dong.
"""
from __future__ import annotations

import importlib
import sys
import time
from src.integration.company_resolver import resolve_company
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Callable

from core.llm import response_text
from core.logger import get_logger
from core.models import OriginalResult
from src.integration.langchain_compatibility import ensure_langchain_text_splitter_compat

log = get_logger(__name__)
ORIGINAL_ROOT = Path(__file__).resolve().parents[2] / "original_github"
_ORIGINAL_MODULES = ("research_agent", "tools", "display_utils")


@contextmanager
def _original_imports():
    saved = {n: sys.modules.pop(n, None) for n in _ORIGINAL_MODULES}
    path_before = list(sys.path)
    sys.path.insert(0, str(ORIGINAL_ROOT))
    try:
        yield
    finally:
        sys.path[:] = path_before
        for name, mod in saved.items():
            sys.modules.pop(name, None)
            if mod is not None:
                sys.modules[name] = mod


@lru_cache(maxsize=1)
def _embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings
    try:
        return HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    except Exception:  # noqa: BLE001 — giong fallback cua ban goc
        return HuggingFaceEmbeddings(model_name="intfloat/e5-small-v2")


def _build_agent(api_key: str, model: str):
    ensure_langchain_text_splitter_compat()
    with _original_imports():
        ResearchAgent = getattr(importlib.import_module("research_agent"), "ResearchAgent")
    from langchain_google_genai import ChatGoogleGenerativeAI
    llm = ChatGoogleGenerativeAI(model=model, temperature=0.2, api_key=api_key)  # dung tham so ban goc
    try:
        from langchain_community.tools import DuckDuckGoSearchRun
        search = DuckDuckGoSearchRun()
    except Exception as exc:  # noqa: BLE001
        log.warning("DuckDuckGoSearchRun is unavailable: %s", exc)
        search = None
    return ResearchAgent(llm=llm, embeddings_model=_embeddings(), search_tool=search)


def _sources(section: dict) -> list[dict[str, str]]:
    out = []
    for doc in (section.get("sources") or []):
        meta = getattr(doc, "metadata", {}) or {}
        out.append({"title": str(meta.get("title", "")), "source": str(meta.get("source", "")),
                    "content": str(getattr(doc, "page_content", ""))})
    return out


def run_original_analysis(company: str, ticker: str, api_key: str, model: str, *,
                          progress: Callable[[str, str, float], None] | None = None,
                          agent_factory: Callable[[str, str], object] | None = None) -> OriginalResult:
    ticker = (ticker or "").strip().upper()
    company = (company or "").strip()
    if not company or company.upper() == ticker:
        company = resolve_company(ticker) or company or ticker

    notify = progress or (lambda *_: None)
    result = OriginalResult(company=company, ticker=ticker, model=model)
    started = time.perf_counter()
    try:
        notify("orig_init", "Initializing the original agent (the first embedding download may take longer)", 0.05)
        agent = (agent_factory or _build_agent)(api_key, model)
        steps = (("market", "Market Outlook", lambda: agent.generate_market_outlook(company, ticker)),
                 ("value", "Value Analysis", lambda: agent.generate_value_analysis(company, ticker)),
                 ("devil", "Devil's Advocate", lambda: agent.generate_devils_advocate_view(company, ticker)))
        for i, (key, label, fn) in enumerate(steps):
            notify(f"orig_{key}", f"[Original] {label}", 0.1 + 0.25 * i)
            t = time.perf_counter()
            out = fn()
            result.timings[key] = round(time.perf_counter() - t, 3)
            result.sections[key] = response_text(out.get("answer", "")) if isinstance(out, dict) else str(out)
            result.sources[key] = _sources(out) if isinstance(out, dict) else []
        notify("orig_final", "[Original] Final Summary", 0.85)
        t = time.perf_counter()
        result.sections["final"] = response_text(agent.generate_final_summary(
            company, result.sections["market"], result.sections["value"], result.sections["devil"]))
        result.timings["final"] = round(time.perf_counter() - t, 3)
        cached = getattr(agent, "cache", {}).get(f"context_{company}_{ticker}")
        result.financial_data = cached[0] if cached else ""
    except Exception as exc:  # noqa: BLE001
        log.error("Original implementation failed: %s", exc)
        hint = " (install the full dependencies with: pip install -r requirements.txt)" if isinstance(exc, ImportError) else ""
        result.error = f"{type(exc).__name__}: {exc}{hint}"
    result.total_seconds = round(time.perf_counter() - started, 3)
    return result