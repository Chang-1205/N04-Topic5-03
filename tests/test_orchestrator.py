"""Test NGUOI 4 — Orchestrator, benchmark, exporter (LLM/collector/quant deu gia)."""
from core.models import OriginalResult
from src.integration.benchmark import compare, original_stats
from src.integration.exporter import to_json, to_markdown
from src.integration.original_runner import run_original_analysis
from src.integration.orchestrator import compute_confidence, reconcile, run_improved_analysis
from tests.fakes import FakeLLM, fake_collector, fake_quant


def _run(**kw):
    stages = []
    res = run_improved_analysis("NVIDIA", "nvda", llm=FakeLLM(**kw.pop("llm_kw", {})), collector=kw.pop("collector", fake_collector),
                                quant_fetcher=kw.pop("quant_fetcher", fake_quant),
                                progress=lambda s, l, f: stages.append(s), **kw)
    return res, stages


def test_full_pipeline_offline():
    res, stages = _run()
    assert res.ticker == "NVDA" and res.lead.consensus_rating == "Neutral with Caution"
    assert stages == ["data_and_quant", "rag", "personas", "evidence_audit", "lead", "done"]
    assert set(res.timings) == {"data_and_quant", "rag", "personas", "evidence_audit", "lead"}
    assert res.evidence_audit.ecr == 1.0 and res.llm_calls == 4 and 0 < res.confidence_score <= 100
    assert len(res.retrieved["devil"]) > 0 and res.quant.overall_score is not None
    assert res.debate[0].target_claim_id == "M1"


def test_pipeline_survives_quant_and_data_failure():
    def broken_quant(t): raise RuntimeError("yahoo down")
    from core.models import CollectionResult
    res, _ = _run(collector=lambda c, t: CollectionResult(), quant_fetcher=broken_quant)
    assert any("market data" in w for w in res.warnings) and any("web research" in w for w in res.warnings)
    assert res.collection_metrics.unique_count == 0


def test_all_personas_failing_raises():
    class Dead:
        def invoke(self, p): raise ValueError("invalid api key")
    try:
        run_improved_analysis("X", "X", llm=Dead(), collector=fake_collector, quant_fetcher=fake_quant)
    except RuntimeError as exc:
        assert "invalid api key" in str(exc)
    else:
        raise AssertionError("phải raise")


def test_reconcile_and_confidence():
    res, _ = _run(llm_kw={"bad_quote": True})
    assert res.evidence_audit.ecr < 1
    assert any("FACT" in w for w in reconcile("Bullish", res.quant, res.evidence_audit)) or res.evidence_audit.ecr >= 0.5
    from core.models import EvidenceAudit, QuantResult
    assert compute_confidence(EvidenceAudit(), QuantResult(), 0) < 30


class _FakeOriginalAgent:
    cache = {"context_NVIDIA_NVDA": ("Current Price: 120\nMarket Cap: N/A\nTrailing P/E: 40", [])}
    calls = []
    class _Doc:
        metadata = {"title": "Official", "source": "DuckDuckGo Search"}
        page_content = "blob of search text"
    def _out(self, text): return {"answer": text, "sources": [self._Doc()]}
    def generate_market_outlook(self, c, t):
        self.calls.append("market")
        return self._out("Valuation is expensive [1]. Competition rising [1].")
    def generate_value_analysis(self, c, t):
        self.calls.append("value")
        return self._out("Moat is wide [1].")
    def generate_devils_advocate_view(self, c, t):
        self.calls.append("devil")
        return self._out("Regulation risk [2].")
    def generate_final_summary(self, c, m, v, d):
        self.calls.append("final")
        return "**Bullish**"


def test_original_runner_with_injected_agent_and_comparison():
    _FakeOriginalAgent.calls = []
    orig = run_original_analysis("NVIDIA", "NVDA", "k", "m", agent_factory=lambda k, m: _FakeOriginalAgent())
    assert not orig.error and set(orig.sections) == {"market", "value", "devil", "final"}
    assert _FakeOriginalAgent.calls == ["market", "value", "devil", "final"]
    assert orig.sections["final"] == "**Bullish**"
    stats = original_stats(orig)
    assert stats["citations"] == 4 and stats["valid"] == 3 and stats["urls"] == 0 and stats["fin_fields"] == 2
    res, _ = _run()
    rows = {r.metric: r for r in compare(orig, res)}
    assert rows["Sources with verifiable URLs"].winner == "improved"
    assert rows["Search tiers"].improved == "4"
    assert rows["ECR (FACT claims with source-matched quotes)"].original == "Not applicable"


def test_original_runner_reports_missing_dependency():
    def boom(k, m): raise ImportError("No module named langchain")
    r = run_original_analysis("A", "A", "k", "m", agent_factory=boom)
    assert "pip install" in r.error


def test_original_agent_reuses_vector_index_for_same_sources(monkeypatch):
    import importlib

    from langchain_core.documents import Document
    from langchain_core.runnables import RunnableLambda

    from src.integration.langchain_compatibility import ensure_langchain_text_splitter_compat
    from src.integration.original_runner import _original_imports

    ensure_langchain_text_splitter_compat()
    with _original_imports():
        upstream = importlib.import_module("research_agent")

    builds = []

    class FakeVectorStore:
        def as_retriever(self):
            return RunnableLambda(lambda _query: sources)

    def fake_from_documents(_cls, documents, embedding):
        builds.append((documents, embedding))
        return FakeVectorStore()

    monkeypatch.setattr(upstream.FAISS, "from_documents", classmethod(fake_from_documents))
    sources = [Document(page_content="same source", metadata={"title": "Source"})]
    agent = upstream.ResearchAgent(RunnableLambda(lambda value: value), object(), None)

    first = agent._create_rag_chain("Market report {context_formatted}", sources)
    second = agent._create_rag_chain("Value report {context_formatted}", sources)
    assert first is not second
    assert len(builds) == 1

    agent._create_rag_chain("Updated report {context_formatted}", [
        Document(page_content="updated source", metadata={"title": "Source"})
    ])
    assert len(builds) == 2


def test_exporters():
    res, _ = _run()
    md = to_markdown(res, OriginalResult("A", "A", "m", sections={"final": "x"}))
    assert all(text in md for text in (
        "NVIDIA", "Consensus rating", "Quantitative analysis", "Market Investor",
        "Cross-examination and counterarguments", "ECR", "reuters.com",
        "Source quote:", "Unresolved questions",
    ))
    assert '"ticker": "NVDA"' in to_json(res)
