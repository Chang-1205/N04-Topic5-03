# Improved Architecture

The single Streamlit entry point runs the preserved upstream workflow first. Its original
Market, Value, Devil's Advocate and Final Summary outputs are displayed separately from
the four added modules, so the enhancements do not replace the baseline reports.

```text
                         SHARED CORE
          config · cache · logger · timing · LLM · data contracts · UI

┌────────────────────────────── UPSTREAM CORE ────────────────────────────────┐
│ ResearchAgent: Yahoo Finance → 3 DuckDuckGo tiers → FAISS → 3 reports → Lead │
└─────────────────────────────────────┬──────────────────────────────────────┘
                                      │ Original report text remains available
 Module 1: DATA          Module 2: RAG          Module 3: ANALYSIS       Module 4: INTEGRATION
┌──────────────────┐   ┌──────────────────┐   ┌────────────────────┐   ┌──────────────────────┐
│ Four search tiers│──▶│ Sentence chunks  │──▶│ Structured views   │──▶│ Quant engine         │
│ Full-text enrich │   │ BM25 (+FAISS/RRF)│   │ Debate + ECR/RCC   │   │ Orchestrator         │
│ Filter / dedupe  │   │ Global citations │   │ Moat assessment   │   │ Extended Lead + UI   │
└──────────────────┘   └──────────────────┘   └────────────────────┘   └──────────────────────┘
```

## End-to-end orchestration

1. **UPSTREAM CORE** — run the original ResearchAgent methods and preserve their unmodified report strings.
2. **DATA ∥ QUANT** — collect extended research documents and market data concurrently.
3. **RAG** — build one ticker-specific index; retrieve separate contexts for each persona.
4. **THREE PERSONAS** — run Market and Value first, then Devil's Advocate with Market claim IDs for cross-debate.
5. **EVIDENCE AUDIT** — verify quote overlap against cited passages (ECR), risk-dimension coverage (RCC), and citation validity.
6. **EXTENDED LEAD ANALYST** — synthesize extended perspectives, quantitative scorecard and evidence quality; `reconcile()` flags conflicts.

## Upstream → Improved implementation

| Area | Upstream implementation | Improved implementation | Module |
|---|---|---|---|
| Search | Three sequential queries merged into text blocks; generic source labels | Four parallel news/text tiers; per-article URLs and dates; HTML/PDF full-text extraction; source reliability heuristic | 1 |
| Data quality | Not available | URL normalization, MD5 and Jaccard near-duplicate detection, relevance filtering | 1 |
| RAG | FAISS rebuilt per persona on a small set of merged documents | One index per run; sentence-aware chunks; BM25 with optional FAISS/RRF; persona-specific retrieval | 2 |
| Citations | Citation numbering may vary between persona calls | Global `[n]` IDs mapped to source order; structural audit and quote verification | 2 |
| Personas | Free-form text | Structured JSON with FACT/INFERENCE/ASSUMPTION, evidence IDs and quotes; JSON repair retry | 3 |
| Debate | Independent Devil's Advocate response | Counterpoints linked to specific claims; sequential mode exposes peer claim IDs | 3 |
| Evidence audit | Not available | ECR, five-dimension RCC and citation validity | 3 |
| Quantitative analysis | Raw Yahoo Finance fields | Margins, ROE, growth, normalized D/E, volatility, drawdown, moving averages and six-dimension scorecard | 4 |
| Synthesis | Prompt-level rubric | Rubric plus evidence quality and quantitative reconciliation | 4 |
| Interface | Streamlit interface | One application, preserved upstream reports, four independent module demos, extended pipeline, charts and Markdown/JSON export | 4 |

## Why ECR uses exact quotes

The model may write English or another language while the retrieved sources are predominantly English. Comparing a translated claim directly with source text is unreliable. Each FACT claim therefore includes a short verbatim quote from the cited source. The lexical audit checks whether at least 75% of quote tokens occur in the cited passage. This can detect fabricated quotations, but it does not prove that the claim's reasoning is correct.

## Extension points

- Add a persona by defining a `PersonaSpec` in `persona_prompts.py` and registering its key in `PERSONA_KEYS`.
- Replace the search provider by injecting another `search_fn` into `collect_research`.
- Replace the LLM integration in `core/llm.py`.
- Add a module view in its `panel.py` and register it in `dashboard.py` or `demo_workspace.py`.
