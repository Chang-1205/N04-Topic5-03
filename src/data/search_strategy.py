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
from core.utils import clean_text, extract_domain, md5_text, normalize_url
from src.data.data_tools import (dedupe_documents, extract_web_content_with_status, is_relevant,
                                 make_document)

log = get_logger(__name__)
CACHE = TTLCache(settings.search_cache_ttl)
_CACHE_VERSION = "data-v2"

SearchFn = Callable[[str, str, int], list[dict]]       # (query, kind, limit) -> rows
FetchFn = Callable[[str], str | tuple[str, str | None]]  # url -> text or (text, diagnostic)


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
    from ddgs.exceptions import DDGSException

    client = DDGS()

    def is_no_results(exc: Exception) -> bool:
        return (isinstance(exc, DDGSException) and
                str(exc).strip().rstrip(".").casefold() == "no results found")

    def search_text() -> list[dict]:
        try:
            return list(client.text(query, region="us-en", max_results=limit) or [])
        except DDGSException as exc:
            if not is_no_results(exc):
                raise
            log.info("Text search returned no results")
            return []

    rows: list[dict] = []
    if kind == "news":
        news_failed = False
        try:
            rows = list(client.news(query, region="us-en", max_results=limit) or [])
        except Exception as exc:  # noqa: BLE001
            if not is_no_results(exc):
                news_failed = True
                log.info("News search failed (%s); falling back to text search", str(exc)[:60])
        if not rows:
            if not news_failed:
                log.info("News search returned no results; falling back to text search")
            rows = search_text()
    else:
        rows = search_text()
    return [{
        "url": r.get("url") or r.get("href") or "",
        "title": r.get("title", ""),
        "snippet": r.get("body") or r.get("snippet") or "",
        "date": r.get("date", "N/A"),
    } for r in rows]


def _search_tier(tier: SearchTier, query: str, ticker: str, limit: int,
                 search_fn: SearchFn) -> tuple[list[ResearchDocument], str | None, float, int, int]:
    started = time.perf_counter()
    docs: list[ResearchDocument] = []
    try:
        rows = search_fn(query, tier.kind, limit) or []
        if not isinstance(rows, list):
            raise TypeError("Search backend must return a list of result rows.")
        raw_count = len(rows)
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw_url = row.get("url")
            title = row.get("title")
            snippet = row.get("snippet")
            if not all(isinstance(value, str) and value.strip()
                       for value in (raw_url, title, snippet)):
                continue
            url = normalize_url(raw_url.strip())
            if not url.startswith(("http://", "https://")) or not extract_domain(url):
                continue
            docs.append(make_document(ticker, title, snippet, url,
                                      row.get("date", "N/A"), tier.name))
        return docs, None, time.perf_counter() - started, raw_count, len(docs)
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {str(exc)[:120]}", time.perf_counter() - started, 0, 0


def _enrich_fulltext(docs: list[ResearchDocument], fetch_fn: FetchFn,
                     top_n: int) -> tuple[int, dict[str, str]]:
    """Tai full-text song song cho: moi PDF/Deep-Dive + top-N tai lieu tin cay nhat."""
    candidates = [d for d in docs if d.tier == TIER_NAMES[3]]
    others = sorted((d for d in docs if d.tier != TIER_NAMES[3] and d.reliability >= 0.6),
                    key=lambda d: d.reliability, reverse=True)
    selected: dict[str, ResearchDocument] = {}
    for doc in candidates + others:
        selected.setdefault(doc.source, doc)
    targets = list(selected.values())[: max(top_n, len(candidates))]
    if not targets:
        return 0, {}
    done = 0
    issues: dict[str, list[str]] = {}

    def record_issue(doc: ResearchDocument, reason: str) -> None:
        issues.setdefault(doc.tier, []).append(reason)

    pool = ThreadPoolExecutor(max_workers=min(8, len(targets)))
    futures = {pool.submit(fetch_fn, d.source): d for d in targets}
    try:
        for fut in as_completed(futures, timeout=settings.request_timeout + 8):
            doc = futures[fut]
            try:
                fetched = fut.result()
            except Exception as exc:  # noqa: BLE001
                record_issue(doc, f"{type(exc).__name__}: {str(exc)[:100]}")
                continue
            extraction_status = None
            if isinstance(fetched, tuple) and len(fetched) == 2:
                text, extraction_status = fetched
            else:
                text = fetched
            if not isinstance(text, str):
                record_issue(doc, "Fetcher returned a non-text result.")
                continue
            if extraction_status:
                record_issue(doc, extraction_status)
            fulltext = clean_text(text)
            if len(fulltext) > len(doc.content):
                for duplicate in docs:
                    if duplicate.source == doc.source:
                        duplicate.content = fulltext
                        duplicate.content_hash = md5_text(fulltext)
                        duplicate.fulltext = True
                done += 1
            elif not extraction_status:
                record_issue(doc, "Extracted text did not exceed the search snippet.")
    except FuturesTimeout:
        for fut, doc in futures.items():
            if not fut.done():
                fut.cancel()
                record_issue(doc, "Full-text download deadline exceeded.")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    errors = {
        f"Full-text · {tier}": f"{len(reasons)} document(s): {reasons[0]}"
        for tier, reasons in issues.items()
    }
    return done, errors


def collect_research(company: str, ticker: str, limit: int | None = None, *,
                     search_fn: SearchFn | None = None, fetch_fn: FetchFn | None = None,
                     use_cache: bool = True) -> CollectionResult:
    """Thu thap tai lieu nghien cuu. Hop dong dau ra: ``CollectionResult``."""
    limit = limit or settings.search_results_per_tier
    search_fn = search_fn or ddgs_search
    injected = search_fn is not ddgs_search or fetch_fn is not None
    fetch_fn = fetch_fn or (lambda u: extract_web_content_with_status(
        u, timeout=settings.request_timeout, max_chars=10000))
    cache_key = f"{_CACHE_VERSION}::{company.lower()}::{ticker.upper()}::{limit}"
    if use_cache and not injected:
        cached = CACHE.get(cache_key)
        if cached:
            return CollectionResult(cached.documents, dataclasses.replace(cached.metrics, cache_hit=True,
                                                                          elapsed_seconds=0.0))
    started = time.perf_counter()
    queries = build_queries(company, ticker)
    raw_docs: list[ResearchDocument] = []
    errors: dict[str, str] = {}
    tier_counts: dict[str, int] = {tier.name: 0 for tier in TIERS}
    tier_raw_counts: dict[str, int] = {tier.name: 0 for tier in TIERS}
    tier_seconds: dict[str, float] = {}

    pool = ThreadPoolExecutor(max_workers=len(TIERS))
    futures = {pool.submit(_search_tier, t, queries[t.name], ticker, limit, search_fn): t for t in TIERS}
    try:
        for fut in as_completed(futures, timeout=settings.search_deadline):
            tier = futures[fut]
            docs, err, secs, raw_count, usable_count = fut.result()
            raw_docs.extend(docs)
            tier_raw_counts[tier.name] = raw_count
            tier_counts[tier.name] = usable_count
            tier_seconds[tier.name] = round(secs, 3)
            if err:
                errors[tier.name] = err
    except FuturesTimeout:
        for fut, tier in futures.items():
            if not fut.done():
                errors[tier.name] = "Search deadline exceeded."
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    fulltext_errors: dict[str, str] = {}
    if raw_docs:
        _, fulltext_errors = _enrich_fulltext(raw_docs, fetch_fn, settings.fulltext_top_n)
    errors.update(fulltext_errors)

    relevant = [d for d in raw_docs if is_relevant(d, company, ticker, settings.min_content_chars)]
    raw_count = sum(tier_raw_counts.values())
    irrelevant = sum(tier_counts.values()) - len(relevant)
    unique, exact, near, duplicate_examples = dedupe_documents(
        relevant, settings.near_duplicate_threshold, return_examples=True)
    unique.sort(key=lambda d: (d.reliability, d.fulltext), reverse=True)
    unique = unique[: settings.max_documents]
    fulltext_count = sum(d.fulltext for d in unique)

    metrics = CollectionMetrics(
        raw_count=raw_count, unique_count=len(unique), duplicate_count=exact,
        near_duplicate_count=near, irrelevant_count=irrelevant,
        duplicate_rate=round((exact + near) / max(1, len(relevant)), 4),
        fulltext_count=fulltext_count, tier_counts=tier_counts, tier_seconds=tier_seconds,
        errors=errors, elapsed_seconds=round(time.perf_counter() - started, 3),
        duplicate_examples=duplicate_examples)
    result = CollectionResult(unique, metrics)
    if use_cache and not injected and unique:
        CACHE.set(cache_key, result)
    return result
