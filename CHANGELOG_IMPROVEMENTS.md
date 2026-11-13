# Improvement Changelog

## Claim-level evidence links (Module 2 — RAG)

- Added `src/rag/evidence.py`: every claim, risk and counterargument now links each `[n]` to its original article (title, domain, date, URL tooltip) and shows an expandable "Evidence the AI read" block with the exact retrieved passage, with the claim's quote highlighted.
- Flags citations whose source was not among the passages retrieved for that persona, unknown citation numbers, and quotes not found in the retrieved passage.
- Wired into `src/analysis/panel.py` (personas, risks, cross-examination) and the persona view of `src/integration/demo_workspace.py`. Old call signatures still work; no public contract in `TEAM_OWNERSHIP.md` changed, and RAG retrieval, prompts and ratings are unchanged.
- Only `http(s)` URLs become links; all dynamic text is escaped.
- Added offline tests in `tests/test_evidence.py`.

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
