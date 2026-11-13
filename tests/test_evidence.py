"""Test NGUOI 2 — bang chung cho tung nhan dinh (link nguon + doan van AI da doc)."""
from core.models import Chunk
from src.rag.evidence import (cite_links, evidence_details_html, evidence_for, highlight_quote,
                              link_inline_cites)
from src.rag.rag_engine import DynamicRAG
from tests.fakes import fake_collection

QUOTE = "Regulators opened an antitrust investigation into NVIDIA market dominance"


def _setup():
    docs = fake_collection().documents
    # co dinh che do BM25 de test khong phu thuoc cau hinh USE_LOCAL_EMBEDDINGS
    chunks = DynamicRAG(docs, use_local_embeddings=False).retrieve("antitrust investigation regulators", top_k=2)
    return docs, chunks


def test_evidence_links_to_retrieved_passage_and_url():
    docs, chunks = _setup()
    ev = evidence_for([2], chunks, docs, QUOTE)[0]
    assert ev.cite_no == 2 and ev.in_context and ev.exists
    assert ev.url == "https://www.bloomberg.com/nvda-antitrust" and ev.title == "Antitrust probe into NVIDIA"
    assert "antitrust investigation" in ev.passages[0] and ev.quote_found is True


def test_cited_source_not_retrieved_is_flagged():
    docs, chunks = _setup()
    assert all(c.cite_no != 4 for c in chunks)
    ev = evidence_for([4], chunks, docs, "Supply chain delays at advanced packaging partners")[0]
    assert ev.exists and not ev.in_context and ev.passages == [] and ev.quote_found is False
    assert "not among the passages retrieved" in evidence_details_html([ev])
    assert "not in the passages the AI read" in cite_links([4], docs, chunks)


def test_unknown_cite_number_and_dedup():
    docs, chunks = _setup()
    out = evidence_for([2, 2, 99], chunks, docs)
    assert [e.cite_no for e in out] == [2, 99] and out[1].exists is False and out[0].quote_found is None


def test_chips_are_clickable_links_with_tooltip():
    docs, chunks = _setup()
    html = cite_links([2], docs, chunks)
    assert "href='https://www.bloomberg.com/nvda-antitrust'" in html and "target='_blank'" in html
    assert "Antitrust probe into NVIDIA" in html and "[2]" in html


def test_quote_is_highlighted_and_html_escaped():
    out = highlight_quote("Before <b>x</b>. Regulators opened an antitrust investigation. After.", "regulators opened an antitrust")
    assert "<mark>Regulators opened an antitrust</mark>" in out and "&lt;b&gt;" in out and "<b>" not in out


def test_inline_cites_in_risk_text():
    docs, chunks = _setup()
    html = link_inline_cites("Regulatory risk <script> [2] and supply [4, 2].", docs, chunks)
    assert html.count("href='https://www.bloomberg.com/nvda-antitrust'") == 2
    assert "&lt;script&gt;" in html and "<script>" not in html


def test_unsafe_url_is_not_linked():
    docs, _ = _setup()
    docs[0].source = "javascript:alert(1)"
    chunk = Chunk(chunk_id="x", cite_no=1, doc_id=docs[0].doc_id, text="text")
    assert "href" not in cite_links([1], docs, [chunk])
    assert evidence_for([1], [chunk], docs)[0].url == ""


def test_rag_panel_cited_ids_order_and_dedup():
    from core.models import CitationAudit
    from src.rag.panel import _cited_ids
    assert _cited_ids(CitationAudit(cited_ids=[2, 1], invalid_ids=[9, 2])) == [2, 1, 9]
    assert _cited_ids(None) == []
