"""Test NGUOI 1 — DATA (khong dung mang)."""
from src.data.data_tools import company_aliases, dedupe_documents, is_relevant, make_document, source_reliability
from src.data.search_strategy import TIERS, build_queries, collect_research


def test_document_metadata():
    d = make_document("nvda", "title", "body", "https://example.com")
    assert d.ticker == "NVDA" and d.content_hash and d.domain == "example.com"


def test_reliability_ordering():
    assert source_reliability("https://www.sec.gov/x") > source_reliability("https://blog.example.com") \
        > source_reliability("https://www.reddit.com/r/x")


def test_company_aliases_and_relevance():
    assert "nvidia" in company_aliases("NVIDIA Corporation")
    doc = make_document("NVDA", "t", "NVIDIA announced a new GPU architecture today for datacenters " * 2, "https://a.com/1")
    assert is_relevant(doc, "NVIDIA Corporation", "NVDA")
    other = make_document("NVDA", "t", "Completely different topic about cooking pasta and tomato sauce " * 3, "https://a.com/2")
    assert not is_relevant(other, "NVIDIA Corporation", "NVDA")


def test_dedupe_exact_and_near():
    base = "NVIDIA data center revenue grew strongly because of AI accelerator demand from cloud providers " * 3
    docs = [make_document("NVDA", "a", base, "https://a.com/1"),
            make_document("NVDA", "b", base, "https://a.com/2"),                      # trung hash
            make_document("NVDA", "c", base + " extra", "https://a.com/3"),           # gan giong
            make_document("NVDA", "d", "Antitrust regulators investigate NVIDIA dominance in accelerators " * 3, "https://a.com/4")]
    unique, exact, near = dedupe_documents(docs, 0.8)
    assert len(unique) == 2 and exact + near == 2   # giu ban day du nhat, loai hai ban con lai


def test_four_tiers_and_queries():
    assert len(TIERS) == 4
    q = build_queries("NVIDIA", "NVDA")
    assert all("NVIDIA" in v for v in q.values())


def test_collect_research_with_injected_search_and_fulltext():
    def search(query, kind, limit):
        return [{"url": "https://www.reuters.com/a?utm_source=x", "title": "NVIDIA news",
                 "snippet": "NVIDIA posted strong results driven by AI demand across data centers worldwide.", "date": "2026-05-01"},
                {"url": "https://www.reuters.com/a", "title": "dup", "snippet": "NVIDIA posted strong results driven by AI demand across data centers worldwide.", "date": ""}]
    full = "NVIDIA full article text. " * 40
    res = collect_research("NVIDIA", "NVDA", search_fn=search, fetch_fn=lambda u: full, use_cache=False)
    assert res.metrics.unique_count == 1 and res.metrics.raw_count >= 2
    assert res.documents[0].fulltext and res.metrics.duplicate_rate > 0


def test_collect_research_failsoft_on_search_error():
    def search(query, kind, limit):
        raise RuntimeError("boom")
    res = collect_research("NVIDIA", "NVDA", search_fn=search, fetch_fn=lambda u: "", use_cache=False)
    assert res.documents == [] and len(res.metrics.errors) == 4



def test_dedupe_can_return_auditable_duplicate_examples():
    from src.data.data_tools import dedupe_documents, make_document
    original_text = ("NVIDIA revenue growth and data center demand are strong. "
                     "The company continues to expand its accelerator platform and software ecosystem.")
    first = make_document("NVDA", "NVIDIA earnings", original_text, "https://example.com/a")
    exact = make_document("NVDA", "NVIDIA earnings copy", original_text, "https://example.com/a")
    near = make_document("NVDA", "NVIDIA earnings near copy",
                         "NVIDIA revenue growth and data center demand remain strong.", "https://example.com/b")
    unique, exact_count, near_count, examples = dedupe_documents(
        [first, exact, near], near_threshold=0.35, return_examples=True)
    assert len(unique) == 1
    assert exact_count == 1 and near_count == 1
    assert len(examples) == 2
    assert {item["type"].split(" ")[0] for item in examples} == {"Exact", "Near"}
