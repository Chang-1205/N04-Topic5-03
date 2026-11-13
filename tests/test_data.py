"""Test NGUOI 1 — DATA (khong dung mang)."""
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from core.cache import TTLCache
from core import cache as cache_module
from src.data import data_tools, search_strategy
from src.data.data_tools import (MAX_DOWNLOAD_BYTES, MAX_PDF_PAGES, company_aliases,
                                dedupe_documents, is_relevant, make_document, source_reliability)
from src.data.search_strategy import TIERS, build_queries, collect_research


def _mock_response(body, content_type):
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_content.return_value = [body]
    response.headers = {"content-type": content_type}
    return response


def test_document_metadata():
    d = make_document("nvda", "title", "body", "https://example.com")
    assert d.ticker == "NVDA" and d.content_hash and d.domain == "example.com"


def test_reliability_ordering():
    assert source_reliability("https://www.sec.gov/x") > source_reliability("https://blog.example.com") \
        > source_reliability("https://www.reddit.com/r/x")


def test_reliability_matches_domains_not_url_substrings():
    assert source_reliability("https://www.reuters.com/article") == 0.85
    assert source_reliability("https://reuters.com.example.org/article") == 0.55
    assert source_reliability("https://sec.gov.example.org/filing") == 0.55
    assert source_reliability("https://investor.nvidia.com", "NVDA") == 0.95
    assert source_reliability("https://investor.nvidia.com.evil.test", "NVDA") == 0.55
    assert source_reliability("https://investor.attacker.com", "NVDA") == 0.55
    assert source_reliability("https://investor.nvidia.com") == 0.55
    assert make_document("NVDA", "NVIDIA IR", "text", "https://investor.nvidia.com").reliability == 0.95


def test_extraction_status_reports_timeouts_and_empty_or_limited_pdfs(monkeypatch):
    def timeout(*_args, **_kwargs):
        raise data_tools.requests.Timeout()

    monkeypatch.setattr(data_tools.requests, "get", timeout)
    text, reason = data_tools.extract_web_content_with_status("https://example.com")
    assert not text and reason == "Request timed out."

    page_indices = []

    class Page:
        def get_text(self):
            return "Extracted page text."

    class Pdf:
        page_count = MAX_PDF_PAGES + 2

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def load_page(self, _index):
            page_indices.append(_index)
            return Page()

    monkeypatch.setitem(sys.modules, "fitz", SimpleNamespace(open=lambda **_kwargs: Pdf()))
    response = _mock_response(b"x" * (MAX_DOWNLOAD_BYTES + 1), "application/pdf")
    monkeypatch.setattr(data_tools.requests, "get", lambda *_args, **_kwargs: response)
    text, reason = data_tools.extract_web_content_with_status("https://example.com/report.pdf")
    assert text and page_indices == list(range(MAX_PDF_PAGES))
    assert reason and "byte limit" in reason and "page limit" in reason

    response = _mock_response(b"<html><body></body></html>", "text/html")
    monkeypatch.setattr(data_tools.requests, "get", lambda *_args, **_kwargs: response)
    text, reason = data_tools.extract_web_content_with_status("https://example.com/empty")
    assert not text and reason and "HTML has no text" in reason

    class EmptyPdf(Pdf):
        page_count = 1

        def load_page(self, _index):
            return SimpleNamespace(get_text=lambda: "")

    monkeypatch.setitem(sys.modules, "fitz", SimpleNamespace(open=lambda **_kwargs: EmptyPdf()))
    text, reason = data_tools.extract_web_content_with_status("https://example.com/scanned.pdf")
    assert not text and reason and "no extractable text" in reason


def test_html_extraction_preserves_financial_table_rows(monkeypatch):
    html = (
        "<html><body><p>Before table.</p><table><tr><th>Quarter</th><th>Revenue</th></tr>"
        "<tr><td>Q3 2026</td><td>$12.4 billion</td></tr></table><p>After table.</p></body></html>"
    ).encode()
    response = _mock_response(html, "text/html")
    monkeypatch.setattr(data_tools.requests, "get", lambda *_args, **_kwargs: response)

    text, reason = data_tools.extract_web_content_with_status("https://example.com/financials")

    assert "Quarter | Revenue" in text
    assert "Q3 2026 | $12.4 billion" in text
    assert text.index("Before table.") < text.index("Quarter") < text.index("After table.")
    assert reason is None


def test_company_aliases_and_relevance():
    assert "nvidia" in company_aliases("NVIDIA Corporation")
    doc = make_document("NVDA", "t", "NVIDIA announced a new GPU architecture today for datacenters " * 2, "https://a.com/1")
    assert is_relevant(doc, "NVIDIA Corporation", "NVDA")
    other = make_document("NVDA", "t", "Completely different topic about cooking pasta and tomato sauce " * 3, "https://a.com/2")
    assert not is_relevant(other, "NVIDIA Corporation", "NVDA")
    assert "tesla" in company_aliases("Tesla, Inc.")
    tesla = make_document(
        "TSLA", "Tesla results",
        "Tesla, Inc. reported quarterly revenue growth and improved production guidance. " * 2,
        "https://a.com/tesla")
    assert is_relevant(tesla, "Tesla, Inc.", "TSLA")


def test_ticker_requires_financial_context_when_company_name_is_absent():
    for ticker in ("NVDA", "AAPL", "MSFT", "TSLA"):
        unrelated = make_document(
            ticker, ticker, f"{ticker} appears in a discussion about cooking pasta and tomato sauce " * 3,
            f"https://a.com/{ticker.lower()}-unrelated")
        contextual = make_document(
            ticker, "Ticker report",
            f"{ticker} shares rose after earnings and revenue guidance improved. " * 3,
            f"https://a.com/{ticker.lower()}-news")
        assert not is_relevant(unrelated, f"Company for {ticker}", ticker)
        assert is_relevant(contextual, f"Company for {ticker}", ticker)

    distant_context = make_document(
        "NVDA", "NVDA",
        "NVDA appears in a cooking discussion. " +
        "Pasta recipes use tomatoes, herbs, and olive oil. " * 10 +
        "Investors discussed quarterly earnings and revenue.",
        "https://a.com/nvda-distant-context")
    assert not is_relevant(distant_context, "Company for NVDA", "NVDA")


def test_dedupe_exact_and_near():
    base = "NVIDIA data center revenue grew strongly because of AI accelerator demand from cloud providers " * 3
    docs = [make_document("NVDA", "a", base, "https://a.com/1"),
            make_document("NVDA", "b", base, "https://a.com/2"),                      # trung hash
            make_document("NVDA", "c", base + " extra", "https://a.com/3"),           # gan giong
            make_document("NVDA", "d", "Antitrust regulators investigate NVIDIA dominance in accelerators " * 3, "https://a.com/4")]
    unique, exact, near = dedupe_documents(docs, 0.8)
    assert len(unique) == 2 and exact + near == 2   # giu ban day du nhat, loai hai ban con lai


def test_dedupe_ngram_thresholds_preserve_shared_topic_content():
    """Hand-authored behavior fixture; not a benchmark of live search results."""
    base = "NVIDIA data center revenue grew strongly because of AI accelerator demand from cloud providers."
    near_copy = base + " Outlook improves."
    near_docs = [
        make_document("NVDA", "base", base, "https://a.com/base"),
        make_document("NVDA", "near", near_copy, "https://a.com/near"),
    ]
    assert dedupe_documents(near_docs, 0.6)[1:3] == (0, 1)
    assert dedupe_documents(near_docs, 0.8)[1:3] == (0, 1)
    assert dedupe_documents(near_docs, 0.9)[1:3] == (0, 0)

    same_topic = make_document(
        "NVDA", "separate report",
        "NVIDIA faces antitrust regulators over market dominance in accelerator sales. " * 2,
        "https://a.com/topic")
    assert len(dedupe_documents([near_docs[0], same_topic], 0.6)[0]) == 2

    exact_copy = make_document("NVDA", "exact", base, "https://a.com/exact")
    assert len(dedupe_documents([near_docs[0], exact_copy], 0.8)[0]) == 1


def test_dedupe_tracks_exact_copies_of_removed_near_duplicates():
    base = "NVIDIA data center revenue grew strongly because of AI accelerator demand from cloud providers."
    first = make_document("NVDA", "original", base, "https://a.com/original", fulltext=True)
    near = make_document("NVDA", "near", base + " Outlook improves.", "https://a.com/near")
    exact_near_copy = make_document(
        "NVDA", "exact copy of removed near document",
        base + " Outlook improves.", "https://a.com/near-copy")
    near.reliability = 0.9
    exact_near_copy.reliability = 0.8

    unique, exact, near_count, examples = dedupe_documents(
        [first, near, exact_near_copy], 0.8, return_examples=True)

    assert len(unique) == 1
    assert exact == 1 and near_count == 1
    assert any(item["type"] == "Exact duplicate" and
               item["matched_title"] == "near" for item in examples)


def test_dedupe_near_duplicate_chain_only_compares_kept_documents():
    base = "NVIDIA data center revenue grew strongly because of AI accelerator demand from cloud providers."
    first = make_document("NVDA", "original", base, "https://a.com/original", fulltext=True)
    second = make_document("NVDA", "near one", base + " Outlook improves.", "https://a.com/near-one")
    third = make_document(
        "NVDA", "near two", base + " Outlook improves. Analysts revise.", "https://a.com/near-two")
    second.reliability = 0.9
    third.reliability = 0.8

    unique, exact, near = dedupe_documents([first, second, third], 0.8)

    assert len(unique) == 2
    assert exact == 0 and near == 1


def test_four_tiers_and_queries():
    assert len(TIERS) == 4
    q = build_queries("NVIDIA", "NVDA")
    assert all("NVIDIA" in v for v in q.values())


def test_news_search_falls_back_to_text_when_no_news_results(monkeypatch):
    import ddgs

    calls = []

    class FakeDDGS:
        def news(self, query, *, region, max_results):
            calls.append(("news", query, region, max_results))
            return []

        def text(self, query, *, region, max_results):
            calls.append(("text", query, region, max_results))
            return [{"href": "https://example.com/nvda", "title": "NVIDIA news", "body": "Earnings report"}]

    monkeypatch.setattr(ddgs, "DDGS", FakeDDGS)

    results = search_strategy.ddgs_search("NVIDIA earnings", "news", 5)

    assert calls == [
        ("news", "NVIDIA earnings", "us-en", 5),
        ("text", "NVIDIA earnings", "us-en", 5),
    ]
    assert results == [{
        "url": "https://example.com/nvda",
        "title": "NVIDIA news",
        "snippet": "Earnings report",
        "date": "N/A",
    }]


def test_ddgs_no_results_exception_is_empty_but_other_errors_propagate(monkeypatch):
    import ddgs
    from ddgs.exceptions import DDGSException

    class NoResultsDDGS:
        def news(self, query, *, region, max_results):
            assert isinstance(query, str) and region == "us-en" and max_results > 0
            raise DDGSException("No results found.")

        def text(self, query, *, region, max_results):
            assert isinstance(query, str) and region == "us-en" and max_results > 0
            raise DDGSException("No results found.")

    monkeypatch.setattr(ddgs, "DDGS", NoResultsDDGS)
    assert search_strategy.ddgs_search("NVIDIA earnings", "news", 5) == []
    result = collect_research("NVIDIA", "NVDA", use_cache=False)
    assert result.documents == []
    assert result.metrics.raw_count == 0
    assert result.metrics.errors == {}
    assert set(result.metrics.tier_seconds) == {tier.name for tier in TIERS}

    class FailingDDGS:
        def text(self, query, *, region, max_results):
            assert query == "NVIDIA earnings" and region == "us-en" and max_results == 5
            raise DDGSException("Rate limit exceeded.")

    monkeypatch.setattr(ddgs, "DDGS", FailingDDGS)
    try:
        search_strategy.ddgs_search("NVIDIA earnings", "text", 5)
    except DDGSException as exc:
        assert "Rate limit exceeded" in str(exc)
    else:
        raise AssertionError("Search backend errors other than no-results must propagate.")


def test_collect_research_with_injected_search_and_fulltext():
    def search(_query, _kind, _limit):
        return [{"url": "https://www.reuters.com/a?utm_source=x", "title": "NVIDIA news",
                 "snippet": "NVIDIA posted strong earnings and revenue growth driven by AI demand across data centers.", "date": "2026-05-01"},
                {"url": "https://www.reuters.com/a", "title": "dup",
                 "snippet": "NVIDIA posted strong earnings and revenue growth driven by AI demand across data centers.", "date": ""}]

    fetched = []

    def fetch(url):
        fetched.append(url)
        return full

    full = "NVIDIA reported quarterly earnings and revenue growth. " * 40
    res = collect_research("NVIDIA", "NVDA", search_fn=search, fetch_fn=fetch, use_cache=False)
    assert res.metrics.unique_count == 1 and res.metrics.raw_count >= 2
    assert res.documents[0].fulltext and res.metrics.duplicate_rate > 0
    assert res.metrics.fulltext_count == 1
    assert fetched == ["https://www.reuters.com/a"]
    assert res.documents[0].content_hash == make_document(
        "NVDA", "full", full, "https://www.reuters.com/a").content_hash


def test_collect_research_failsoft_on_search_error():
    def search(_query, _kind, _limit):
        raise RuntimeError("boom")

    res = collect_research("NVIDIA", "NVDA", search_fn=search, fetch_fn=lambda _url: "", use_cache=False)
    assert res.documents == [] and len(res.metrics.errors) == 4


def test_one_search_tier_can_fail_without_losing_other_tiers():
    failed_query = build_queries("NVIDIA", "NVDA")[TIERS[1].name]
    snippet = "NVIDIA reported strong earnings and revenue growth from data center demand. " * 2

    def search(query, _kind, _limit):
        if query == failed_query:
            raise RuntimeError("tier unavailable")
        return [{"url": "https://example.com/nvda", "title": "NVIDIA results", "snippet": snippet}]

    result = collect_research(
        "NVIDIA", "NVDA", search_fn=search,
        fetch_fn=lambda _url: snippet * 3, use_cache=False)
    assert result.metrics.errors == {TIERS[1].name: "RuntimeError: tier unavailable"}
    assert result.metrics.raw_count == 3
    assert result.metrics.unique_count == 1


def test_collect_metrics_count_raw_rows_and_report_fulltext_failures():
    def search(_query, _kind, _limit):
        return [
            {"url": "https://example.com/nvda", "title": "NVIDIA results",
             "snippet": "NVIDIA reported strong earnings and revenue growth from data center demand. " * 2},
            {"url": "", "title": "Unusable result", "snippet": "No usable URL for this search result."},
            {"url": "https://example.com/no-title",
             "snippet": "This result has no title and should be counted as unusable."},
            {"url": "https://example.com/no-snippet", "title": "Missing snippet"},
        ]

    def failed_fetch(_url):
        raise TimeoutError("download timeout")

    res = collect_research(
        "NVIDIA", "NVDA", search_fn=search, fetch_fn=failed_fetch, use_cache=False)
    assert res.metrics.raw_count == 16
    assert sum(res.metrics.tier_counts.values()) == 4
    assert res.metrics.raw_count - sum(res.metrics.tier_counts.values()) == 12
    assert res.metrics.irrelevant_count == 0
    assert res.metrics.unique_count == 1
    fulltext_errors = [value for key, value in res.metrics.errors.items() if key.startswith("Full-text · ")]
    assert fulltext_errors and "TimeoutError: download timeout" in fulltext_errors[0]


def test_unique_count_reflects_retained_documents_after_configured_cap(monkeypatch):
    settings = SimpleNamespace(
        search_results_per_tier=1,
        request_timeout=10,
        search_deadline=40,
        fulltext_top_n=0,
        min_content_chars=80,
        near_duplicate_threshold=0.8,
        max_documents=1,
    )
    monkeypatch.setattr(search_strategy, "settings", settings)

    def search(query, kind, limit):
        assert "NVIDIA" in query and kind in {"news", "text"} and limit == 1
        return [
            {"url": "https://example.com/earnings", "title": "NVIDIA earnings",
             "snippet": "NVIDIA reported strong earnings and quarterly revenue growth. " * 3},
            {"url": "https://example.com/investigation", "title": "NVIDIA antitrust investigation",
             "snippet": "NVIDIA faces an antitrust investigation over competition in chip sales. " * 3},
        ]

    def empty_fetch(url):
        assert url.startswith("https://")
        return ""

    result = collect_research(
        "NVIDIA", "NVDA", limit=1, search_fn=search,
        fetch_fn=empty_fetch, use_cache=False)

    assert result.metrics.raw_count == 8
    assert result.metrics.irrelevant_count == 0
    assert result.metrics.unique_count == 1
    assert len(result.documents) == 1


def test_fulltext_deadline_does_not_wait_for_a_running_fetch(monkeypatch):
    started = threading.Event()
    release = threading.Event()
    original_as_completed = search_strategy.as_completed

    def short_deadline_after_worker_starts(futures, timeout):
        assert timeout == search_strategy.settings.request_timeout + 8
        assert started.wait(timeout=1)
        return original_as_completed(futures, timeout=0.05)

    def blocked_fetch(_url):
        started.set()
        release.wait(timeout=2)
        return ""

    monkeypatch.setattr(search_strategy, "as_completed", short_deadline_after_worker_starts)
    doc = make_document(
        "NVDA", "NVIDIA earnings",
        "NVIDIA reported strong earnings and revenue growth from data center demand. " * 2,
        "https://www.sec.gov/nvda", tier=TIERS[0].name)
    started_at = time.perf_counter()
    try:
        _, errors = search_strategy._enrich_fulltext([doc], blocked_fetch, top_n=1)
        elapsed = time.perf_counter() - started_at
    finally:
        release.set()

    assert elapsed < 0.5
    assert "Full-text · " + TIERS[0].name in errors
    assert "deadline exceeded" in errors["Full-text · " + TIERS[0].name]


def test_collection_cache_returns_fresh_result_without_researching(monkeypatch):
    searches = []
    now = [100.0]

    def search(query, _kind, _limit):
        searches.append(query)
        return [{"url": "https://example.com/cache", "title": "NVIDIA earnings",
                 "snippet": "NVIDIA reported strong earnings and revenue growth from data center demand. " * 2}]

    monkeypatch.setattr(search_strategy, "ddgs_search", search)
    monkeypatch.setattr(
        search_strategy, "extract_web_content_with_status", lambda *_args, **_kwargs: ("", "empty"))
    monkeypatch.setattr(cache_module.time, "time", lambda: now[0])
    monkeypatch.setattr(search_strategy, "CACHE", TTLCache(10))

    first = collect_research("NVIDIA", "NVDA", limit=1)
    cached = collect_research("NVIDIA", "NVDA", limit=1)

    assert not first.metrics.cache_hit
    assert cached.metrics.cache_hit and cached.metrics.elapsed_seconds == 0
    assert len(searches) == len(TIERS)
    now[0] = 111.0
    refreshed = collect_research("NVIDIA", "NVDA", limit=1)
    assert not refreshed.metrics.cache_hit
    assert len(searches) == 2 * len(TIERS)


def test_full_collection_pipeline_with_multiple_tickers():
    cases = (("NVIDIA", "NVDA"), ("Apple", "AAPL"), ("Microsoft", "MSFT"), ("Tesla", "TSLA"))
    for company, ticker in cases:
        snippet = f"{company} reported strong quarterly revenue and earnings growth as investors reacted to guidance. " * 2
        fulltext = snippet * 4
        fetched = []

        def search(_query, _kind, _limit):
            return [{"url": f"https://news.example/{ticker}", "title": f"{company} earnings",
                     "snippet": snippet}]

        def fetch(url):
            fetched.append(url)
            return fulltext

        result = collect_research(company, ticker, search_fn=search, fetch_fn=fetch, use_cache=False)
        assert result.metrics.raw_count == len(TIERS)
        assert sum(result.metrics.tier_counts.values()) == len(TIERS)
        assert result.metrics.unique_count == 1
        assert result.metrics.fulltext_count == 1
        assert len(fetched) == 1


def test_dedupe_can_return_auditable_duplicate_examples():
    from src.data.data_tools import dedupe_documents, make_document
    original_text = ("NVIDIA revenue growth and data center demand are strong. "
                     "The company continues to expand its accelerator platform and software ecosystem.")
    first = make_document("NVDA", "NVIDIA earnings", original_text, "https://example.com/a")
    exact = make_document("NVDA", "NVIDIA earnings copy", original_text, "https://example.com/a")
    near = make_document("NVDA", "NVIDIA earnings near copy",
                         original_text.replace("software ecosystem", "software platform"),
                         "https://example.com/b")
    unique, exact_count, near_count, examples = dedupe_documents(
        [first, exact, near], near_threshold=0.8, return_examples=True)
    assert len(unique) == 1
    assert exact_count == 1 and near_count == 1
    assert len(examples) == 2
    assert {item["type"].split(" ")[0] for item in examples} == {"Exact", "Near"}
