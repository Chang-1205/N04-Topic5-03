"""NGUOI 1 — giao dien rieng cua module DATA (tab "Nguon & trich dan", phan thu thap)."""
from __future__ import annotations

import streamlit as st

from core import ui_kit as ui
from core.models import PipelineResult
from core.utils import pct, truncate


def render_collection(result: PipelineResult) -> None:
    m = result.collection_metrics
    ui.section_title("Data acquisition", "Four parallel search tiers · relevance filtering · deduplication")
    usable_count = sum(m.tier_counts.values())
    unusable_count = max(0, m.raw_count - usable_count)
    relevant_count = max(0, usable_count - m.irrelevant_count)
    ui.kpi_row([
        ("Raw results", str(m.raw_count), "Before validation", "teal"),
        ("Unusable results", str(unusable_count), "Missing required fields or invalid URL", "rose"),
        ("Relevant results", str(relevant_count), "After relevance filtering; before deduplication", "green"),
        ("Unique documents", str(m.unique_count), "After deduplication and document-retention cap", "blue"),
        ("Duplicate rate", pct(m.duplicate_rate),
         f"({m.duplicate_count} exact + {m.near_duplicate_count} near) / max(1, relevant results)", "amber"),
        ("Full-text documents", str(m.fulltext_count), "Among retained unique documents", "teal"),
        ("Collection time", f"{m.elapsed_seconds:.1f}s", "cache" if m.cache_hit else "fresh fetch", "violet"),
        ("Collection issues", str(len(m.errors)), "Search/full-text error groups", "rose"),
    ])
    c1, c2 = st.columns([1, 1])
    with c1:
        if usable_count:
            ui.donut(m.tier_counts, "Valid search results by tier")
        elif m.raw_count:
            st.warning("Search returned records, but none had a usable URL, title, and snippet.")
        else:
            st.info("No search results were returned by any tier.")
    with c2:
        if m.tier_seconds:
            ui.hbar(m.tier_seconds, "Search-tier duration (seconds)", suffix="s")
    for tier, err in m.errors.items():
        st.warning(f"Collection issue **{tier}** (fail-soft): {err}")
    if m.raw_count or m.unique_count:
        ui.grouped_bar(
            ["Documents"],
            {
                "Raw": [m.raw_count],
                "Unusable": [unusable_count],
                "Relevant": [relevant_count],
                "Unique": [m.unique_count],
            },
            "Raw, relevant, and retained unique documents",
            "data_document_counts",
        )
    if usable_count:
        ui.gauge(m.duplicate_rate * 100, "Duplicate rate · this run", "data_duplicate_rate")
    st.caption(
        "Duplicate rate = (exact + near duplicates) / max(1, relevant results before deduplication). "
        "Unique documents are the deduplicated results retained after the configured document cap."
    )
    st.caption("The upstream-versus-extended comparison for this analysis is available in the Comparison tab.")
    if m.duplicate_examples:
        with st.expander("Auditable duplicate examples"):
            st.dataframe(m.duplicate_examples, use_container_width=True, hide_index=True)


def render_documents(result: PipelineResult) -> None:
    ui.section_title("Source documents", "Citation [n] maps to the index below · reliability is a rule-based score, not a probability")
    if not result.documents:
        st.info("No web documents were collected in this run.")
        return
    for i, doc in enumerate(result.documents, start=1):
        tone = "green" if doc.reliability >= 0.8 else ("amber" if doc.reliability >= 0.5 else "rose")
        ui.source_card(
            index=i, title=doc.title, url=doc.source, meta=f"{doc.tier} · {doc.published} · {doc.domain}",
            snippet=truncate(doc.content, 420),
            badges=[(f"reliability {doc.reliability:.2f}", tone), ("full-text" if doc.fulltext else "snippet", "slate")])
