# Improvement Changelog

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
