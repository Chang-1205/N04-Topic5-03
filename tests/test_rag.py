"""Test NGUOI 2 — RAG."""
from src.rag.rag_engine import DynamicRAG, audit_citations, chunk_text, verify_quote
from tests.fakes import fake_collection


def test_chunking_respects_size_and_overlap():
    sents = [f"Sentence {i} about GPU demand." for i in range(80)]
    chunks = chunk_text(" ".join(sents), chunk_words=40, overlap_words=10)
    assert len(chunks) > 3 and all(len(c.split()) <= 40 for c in chunks)
    # overlap: cau cuoi cua chunk truoc xuat hien lai o dau chunk sau
    last_sentence = chunks[0].split(". ")[-1].rstrip(".")
    assert last_sentence in chunks[1]


def test_long_unpunctuated_text_is_split():
    assert len(chunk_text("word " * 1000, chunk_words=100, overlap_words=0)) >= 10


def test_retrieval_finds_relevant_doc_and_cite_numbers():
    docs = fake_collection().documents
    rag = DynamicRAG(docs)
    chunks, ctx = rag.context("antitrust investigation regulators", top_k=2)
    assert chunks[0].cite_no == 2 and ctx.startswith("[2]") and 0 < chunks[0].score <= 1
    assert chunks[0].ticker == "NVDA" and "Ticker: NVDA" in ctx and chunks[0].source in ctx


def test_per_doc_cap_and_multi_context():
    rag = DynamicRAG(fake_collection().documents, max_chunks_per_doc=1)
    out = rag.multi_context({"a": "supply chain delays", "b": "valuation expensive P/E"}, top_k=4)
    assert out["a"][0][0].cite_no == 4 and out["b"][0][0].cite_no == 3
    for chunks, _ in out.values():
        cites = [c.cite_no for c in chunks]
        assert len(cites) == len(set(cites))


def test_empty_index_is_safe():
    rag = DynamicRAG([])
    assert rag.context("anything") == ([], "")


def test_citation_audit_structure():
    chunks = DynamicRAG(fake_collection().documents).retrieve("antitrust", 2)
    a = audit_citations("ok [2] but bad [9]", chunks)
    assert a.invalid_ids == [9] and a.citation_count == 2 and a.validity_rate == 0.5


def test_verify_quote():
    chunks = DynamicRAG(fake_collection().documents).retrieve("antitrust", 3)
    assert verify_quote("Regulators opened an antitrust investigation into NVIDIA market dominance", chunks, [2])
    assert not verify_quote("Regulators opened an antitrust investigation into NVIDIA market dominance", chunks, [3])
    assert not verify_quote("completely fabricated statement about nothing relevant here", chunks)
    assert not verify_quote("too short", chunks)
