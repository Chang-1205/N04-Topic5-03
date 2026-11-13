# Improvement Changelog

## Source links and retrieved-passage evidence (Module 2 — RAG)

- Added `src/rag/evidence.py`: turns citation IDs `[n]` into clickable source links (title, domain, date tooltip) and an expandable "Evidence the AI read" block showing the exact passage retrieved for that persona, with an optional quote highlighted.
- `src/rag/panel.py` (RAG retrieval section): for each persona, lists the `[n]` it cited as links plus the retrieved passages behind them; flags citations outside the retrieved passages and unknown citation numbers.
- Changes are limited to the RAG module (`src/rag/`); other modules' files, public contracts, retrieval, prompts and ratings are unchanged. Only `http(s)` URLs are linked; all dynamic text is escaped.
- Added offline tests in `tests/test_evidence.py`.
- Default retrieval mode is now **hybrid** (`USE_LOCAL_EMBEDDINGS=true` in `config/settings.py` and `.env.example`): on 4 tickers × 6 investor questions it beat BM25-only on both precision@5 (36% → 40%) and recall@5 (34% → 46%). Set `USE_LOCAL_EMBEDDINGS=false` for the lightweight BM25-only mode; if the embedding model cannot load, retrieval still falls back to BM25.

## English-language and report consistency update

- Standardized first-party interface copy, progress labels, validation messages, logs and generated research text on English; retained Vietnamese build guidance in the README and transliterated Vietnamese code notes to ASCII.
- Added persistent attribution to the upstream [eriktaylor/ai-agent-moat](https://github.com/eriktaylor/ai-agent-moat) project and retained the MIT license.
- Made the company name optional when running the main analysis with a ticker.
- Required an explicit question for RAG retrieval and stopped showing results for a different question as if they were current.
- Expanded the final Markdown report with formatted quantitative metrics, persona claims and quotes, counterarguments, audit results, data-quality metrics, warnings and linked sources.
- Aligned comparison-table and chart labels with their English column names.

## Four-module demonstration release

- Added an independent demonstration workspace for Data Acquisition & Search, Dynamic RAG & Retrieval, Multi-Persona Analysis, and Quant Engine & Lead Analyst.
- Added auditable exact and near-duplicate examples to collection metrics while preserving the original three-value `dedupe_documents()` contract by default.
- Added Top-K retrieval inspection with normalized retrieval score, source URL, tier, method and global citation ID.
- Updated persona and Lead Analyst prompts to produce English investment research outputs.
- Updated quantitative signal descriptions, Markdown exports, primary dashboard labels and module panels to English.
- Reworked the README as a Vietnamese installation and demonstration guide.
- Kept the upstream `ResearchAgent` and finance tools as the full-report baseline.
- Added an offline regression test for duplicate-example reporting.

## Single-app integration and source cleanup

- The only Streamlit entry point now runs the upstream report first, then the extended pipeline; both outputs remain separately visible.
- Removed the separate upstream launcher, its standalone app, Colab/Notebook variants, and redundant lightweight/two-app launch setup.
- Retained only the upstream `ResearchAgent`, its finance tools and MIT license because the integrated application still calls that code.
- Kept upstream report history, financial data, sources and user feedback within the single-app interface.
