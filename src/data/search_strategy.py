"""NGUOI 1 — DATA: chien luoc tim kiem 4 tang chay song song.

Luong: 4 tang search song song -> tai full-text top-N song song -> loc lien quan ->
khu trung lap -> xep hang theo do tin cay -> metrics.

``collect_research`` nhan ``search_fn`` / ``fetch_fn`` de test offline (dependency injection).
"""
from __future__ import annotations

import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeout
from dataclasses import dataclass
from typing import Callable

from config.settings import settings
from core.cache import TTLCache
from core.logger import get_logger
from core.models import CollectionMetrics, CollectionResult, ResearchDocument
from core.utils import normalize_url
from src.data.data_tools import dedupe_documents, extract_web_content, is_relevant, make_document

log = get_logger(__name__)
CACHE = TTLCache(settings.search_cache_ttl)

SearchFn = Callable[[str, str, int], list[dict]]       # (query, kind, limit) -> rows
FetchFn = Callable[[str], str]                         # url -> full text


@dataclass(frozen=True)
class SearchTier:
    name: str
    template: str
    kind: str = "text"        # text | news
    fetch_full: bool = False  # luon tai full-text (bao cao/PDF)


TIERS: tuple[SearchTier, ...] = (
    SearchTier("Official News & Analysis", '"{company}" latest news investor relations', "news"),
    SearchTier("Critical News & Sentiment",
               '"{company}" risk investigation lawsuit recall regulation competition', "news"),
    SearchTier("Retail Investor Sentiment",
               '("{company}" OR "{ticker}") (site:reddit.com/r/stocks OR site:reddit.com/r/investing '
               'OR site:seekingalpha.com OR site:fool.com)', "text"),
    SearchTier("Deep Dive Reports",
               '"{company}" annual report OR earnings presentation OR industry analysis filetype:pdf',
               "text", True),
)
TIER_NAMES = tuple(t.name for t in TIERS)


def build_queries(company: str, ticker: str) -> dict[str, str]:
    return {t.name: t.template.format(company=company, ticker=ticker) for t in TIERS}


def ddgs_search(query: str, kind: str, limit: int) -> list[dict]:
    """Backend mac dinh (DuckDuckGo qua ``ddgs``). Chuan hoa ve {url,title,snippet,date}."""
    from ddgs import DDGS  # import tre: thieu thu vien chi lam tang search fail-soft

    client = DDGS()
    rows: list[dict] = []
    if kind == "news":
        try:
            rows = list(client.news(query, region="us-en", max_results=limit) or [])
        except Exception as exc:  # noqa: BLE001
            log.info("News search failed (%s); falling back to text search", str(exc)[:60])
    if not rows:
        rows = list(client.text(query, region="us-en", max_results=limit) or [])
    return [{
        "url": r.get("url") or r.get("href") or "",
        "title": r.get("title", ""),
        "snippet": r.get("body") or r.get("snippet") or "",
        "date": r.get("date", "N/A"),
    } for r in rows]


def _search_tier(tier: SearchTier, query: str, ticker: str, limit: int,
                 search_fn: SearchFn) -> tuple[list[ResearchDocument], str | None, float]:
    started = time.perf_counter()
    docs: list[ResearchDocument] = []
    try:
        for row in search_fn(query, tier.kind, limit) or []:
            url = normalize_url(row.get("url", ""))
            if not url or not row.get("snippet"):
                continue
            docs.append(make_document(ticker, row.get("title", ""), row["snippet"], url,
                                      row.get("date", "N/A"), tier.name))
        return docs, None, time.perf_counter() - started
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {str(exc)[:120]}", time.perf_counter() - started


def _enrich_fulltext(docs: list[ResearchDocument], fetch_fn: FetchFn, top_n: int) -> int:
    """Tai full-text song song cho: moi PDF/Deep-Dive + top-N tai lieu tin cay nhat."""
    candidates = [d for d in docs if d.tier == TIER_NAMES[3]]
    others = sorted((d for d in docs if d.tier != TIER_NAMES[3] and d.reliability >= 0.6),
                    key=lambda d: d.reliability, reverse=True)
    targets = (candidates + others)[: max(top_n, len(candidates))]
    if not targets:
        return 0
    done = 0
    with ThreadPoolExecutor(max_workers=min(8, len(targets))) as pool:
        futures = {pool.submit(fetch_fn, d.source): d for d in targets}
        try:
            for fut in as_completed(futures, timeout=settings.request_timeout + 8):
                doc = futures[fut]
                try:
                    text = fut.result()
                except Exception:  # noqa: BLE001
                    continue
                if text and len(text) > len(doc.content):
                    doc.content = text
                    doc.fulltext = True
                    done += 1
        except FuturesTimeout:
            log.warning("Some full-text downloads timed out; retaining search snippets.")
    return done


def collect_research(company: str, ticker: str, limit: int | None = None, *,
                     search_fn: SearchFn | None = None, fetch_fn: FetchFn | None = None,
                     use_cache: bool = True) -> CollectionResult:
    """Thu thap tai lieu nghien cuu. Hop dong dau ra: ``CollectionResult``."""
    limit = limit or settings.search_results_per_tier
    search_fn = search_fn or ddgs_search
    injected = search_fn is not ddgs_search or fetch_fn is not None
    fetch_fn = fetch_fn or (lambda u: extract_web_content(u, timeout=settings.request_timeout, max_chars=10000))
    cache_key = f"{company.lower()}::{ticker.upper()}::{limit}"
    if use_cache and not injected:
        cached = CACHE.get(cache_key)
        if cached:
            return CollectionResult(cached.documents, dataclasses.replace(cached.metrics, cache_hit=True,
                                                                          elapsed_seconds=0.0))
    started = time.perf_counter()
    queries = build_queries(company, ticker)
    raw_docs: list[ResearchDocument] = []
    errors: dict[str, str] = {}
    tier_counts: dict[str, int] = {}
    tier_seconds: dict[str, float] = {}

    pool = ThreadPoolExecutor(max_workers=len(TIERS))
    futures = {pool.submit(_search_tier, t, queries[t.name], ticker, limit, search_fn): t for t in TIERS}
    try:
        for fut in as_completed(futures, timeout=settings.search_deadline):
            tier = futures[fut]
            docs, err, secs = fut.result()
            raw_docs.extend(docs)
            tier_counts[tier.name] = len(docs)
            tier_seconds[tier.name] = round(secs, 3)
            if err:
                errors[tier.name] = err
    except FuturesTimeout:
        for fut, tier in futures.items():
            if not fut.done():
                errors[tier.name] = "Search deadline exceeded."
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    fulltext_count = _enrich_fulltext(raw_docs, fetch_fn, settings.fulltext_top_n) if raw_docs else 0

    relevant = [d for d in raw_docs if is_relevant(d, company, ticker, settings.min_content_chars)]
    irrelevant = len(raw_docs) - len(relevant)
    unique, exact, near, duplicate_examples = dedupe_documents(
        relevant, settings.near_duplicate_threshold, return_examples=True)
    unique.sort(key=lambda d: (d.reliability, d.fulltext), reverse=True)
    unique = unique[: settings.max_documents]

    metrics = CollectionMetrics(
        raw_count=len(raw_docs), unique_count=len(unique), duplicate_count=exact,
        near_duplicate_count=near, irrelevant_count=irrelevant,
        duplicate_rate=round((exact + near) / max(1, len(relevant)), 4),
        fulltext_count=fulltext_count, tier_counts=tier_counts, tier_seconds=tier_seconds,
        errors=errors, elapsed_seconds=round(time.perf_counter() - started, 3),
        duplicate_examples=duplicate_examples)
    result = CollectionResult(unique, metrics)
    if use_cache and not injected and unique:
        CACHE.set(cache_key, result)
    return result
