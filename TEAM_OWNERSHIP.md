# Module Ownership & Contracts

Each module owns its logic, UI panel and tests. Internal implementation can evolve independently as long as public function signatures and shared data models in `core/models.py` remain compatible.

| Responsibility | Module 1 — DATA | Module 2 — RAG | Module 3 — ANALYSIS | Module 4 — INTEGRATION |
|---|---|---|---|---|
| Core logic | `src/data/data_tools.py`, `src/data/search_strategy.py` | `src/rag/rag_engine.py` | `src/analysis/persona_prompts.py`, `src/analysis/persona_analysis.py` | `src/integration/quant_engine.py`, `src/integration/orchestrator.py` |
| UI | `src/data/panel.py` | `src/rag/panel.py` | `src/analysis/panel.py` | `src/integration/panel.py`, `src/integration/dashboard.py`, `src/integration/demo_workspace.py`, `app.py` |
| Supporting code | — | — | — | `original_runner.py` (upstream report), `langchain_compatibility.py`, `benchmark.py`, `exporter.py` |
| Tests | `tests/test_data.py` | `tests/test_rag.py` | `tests/test_analysis.py` | `tests/test_quant.py`, `tests/test_orchestrator.py`, `tests/test_langchain_compatibility.py`, `tests/test_dashboard.py` |
| Environment settings | `SEARCH_*`, `FULLTEXT_TOP_N`, `NEAR_DUPLICATE_*` | `CHUNK_*`, `RETRIEVAL_TOP_K`, `USE_LOCAL_EMBEDDINGS` | `DEBATE_MODE`, `QUOTE_MATCH_THRESHOLD` | `QUANT_HISTORY_PERIOD` |

**Shared components (coordinate API changes):** `core/` (models, utils, cache, logger, timing, LLM, UI kit and theme), `config/settings.py`, and `tests/fakes.py`. The minimal upstream core in `original_github/` (`research_agent.py`, `tools.py`) is the source of the original report flow and must not be changed without updating its parity tests. Its MIT license is retained.

## Public contracts

### Module 1 — DATA

```python
collect_research(company: str, ticker: str, limit=None, *, search_fn=None, fetch_fn=None, use_cache=True) -> CollectionResult
# CollectionResult.documents: deduplicated ResearchDocument records ranked by reliability
# CollectionResult.metrics: raw/unique/duplicate/near-duplicate/irrelevant counts, tier timings, errors and duplicate examples
```

The order of `documents` defines the global citation numbering `[n]` (1-based) across the pipeline.

### Module 2 — RAG

```python
DynamicRAG(documents, *, chunk_words=None, overlap_words=None, max_chunks_per_doc=None, use_local_embeddings=None, embedding_model=None)
  .retrieve(query, top_k) -> list[Chunk]
  .context(query, top_k) -> (list[Chunk], str)
  .multi_context({key: query}, top_k) -> {key: (chunks, text)}
audit_citations(text, chunks) -> CitationAudit
verify_quote(quote, chunks, cite_ids=None, threshold=None) -> bool
```

`Chunk.cite_no` always refers to the original source document's global `[n]` ID.

### Module 3 — ANALYSIS

```python
run_personas(llm, contexts, financial_text, *, counter=None, mode=None) -> (dict[str, PersonaReport], list[DebateItem])
audit_evidence(personas, retrieved) -> EvidenceAudit
run_lead(llm, personas, debate, audit, financial_text, quant_summary, *, counter=None) -> LeadReport
risk_dimension_coverage(texts, valid_ids) -> dict[str, bool]
PERSONAS[key].retrieval_query(company, ticker)
```

Persona JSON schemas live in `persona_prompts.py`. New optional fields may be stored in `PersonaReport.extras`. Changes to `thesis`, `claims`, `risks`, `evidence` or `confidence` must be coordinated with Module 4 and reflected in tests.

### Module 4 — INTEGRATION

```python
run_improved_analysis(company, ticker, api_key=None, model=None, *, llm=None, collector=None, quant_fetcher=None, progress=None, cfg=None) -> PipelineResult
run_original_analysis(company, ticker, api_key, model, *, progress=None, agent_factory=None) -> OriginalResult
calculate_metrics(raw, history=None) -> QuantResult
compare(original, improved) -> list[ComparisonRow]
```

## Working agreements

1. Use one feature branch per module and integrate through `orchestrator.py`.
2. Run the module's tests before integration; update `core/models.py`, tests and this contract document when changing public interfaces.
3. Inject all network and LLM dependencies (`search_fn`, `fetch_fn`, `llm`, `collector`, `quant_fetcher`) so tests can run offline.
4. Optional data providers must fail softly. Never fabricate missing data or commit `.env` / API keys.
5. Use `core/ui_kit.py` for shared UI components and escape untrusted dynamic content before rendering HTML.
