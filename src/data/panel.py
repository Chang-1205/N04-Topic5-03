"""NGUOI 1 — giao dien rieng cua module DATA (tab "Nguon & trich dan", phan thu thap)."""
from __future__ import annotations

import streamlit as st

from core import ui_kit as ui
from core.models import PipelineResult
from core.utils import pct, truncate


def render_collection(result: PipelineResult) -> None:
    m = result.collection_metrics
    ui.section_title("Data acquisition", "Four parallel search tiers · relevance filtering · deduplication")
    ui.kpi_row([
        ("Raw results", str(m.raw_count), "Before filtering", "teal"),
        ("Unique documents", str(m.unique_count), f"{m.fulltext_count} with full text", "blue"),
        ("Duplicate rate", pct(m.duplicate_rate), f"{m.duplicate_count} exact + {m.near_duplicate_count} near duplicates", "amber"),
        ("Irrelevant records", str(m.irrelevant_count), "No company/ticker match", "rose"),
        ("Collection time", f"{m.elapsed_seconds:.1f}s", "cache" if m.cache_hit else "fresh fetch", "violet"),
    ])
    c1, c2 = st.columns([1, 1])
    with c1:
        if m.tier_counts:
            ui.donut(m.tier_counts, "Documents by search tier")
    with c2:
        if m.tier_seconds:
            ui.hbar(m.tier_seconds, "Search-tier duration (seconds)", suffix="s")
    for tier, err in m.errors.items():
        st.warning(f"Search tier **{tier}** failed (skipped; fail-soft): {err}")
    if m.duplicate_examples:
        with st.expander("Auditable duplicate examples"):
            st.dataframe(m.duplicate_examples, use_container_width=True, hide_index=True)


def render_documents(result: PipelineResult) -> None:
    ui.section_title("Source documents", "Citation [n] in the report maps to the document index below")
    if not result.documents:
        st.info("No web documents were collected in this run.")
        return
    for i, doc in enumerate(result.documents, start=1):
        tone = "green" if doc.reliability >= 0.8 else ("amber" if doc.reliability >= 0.5 else "rose")
        ui.source_card(
            index=i, title=doc.title, url=doc.source, meta=f"{doc.tier} · {doc.published} · {doc.domain}",
            snippet=truncate(doc.content, 420),
            badges=[(f"reliability {doc.reliability:.2f}", tone), ("full-text" if doc.fulltext else "snippet", "slate")])
