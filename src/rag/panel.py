"""NGUOI 2 - giao dien rieng cua module RAG."""
from __future__ import annotations

import streamlit as st

from core import ui_kit as ui
from core.models import PERSONA_TITLES, PipelineResult
from core.utils import pct, truncate
from src.rag.evidence import cite_links, evidence_details_html, evidence_for


def _cited_ids(audit) -> list[int]:
    """Cac so [n] persona da trich (hop le truoc, khong hop le sau), giu thu tu, khong trung."""
    if not audit:
        return []
    return list(dict.fromkeys([*audit.cited_ids, *audit.invalid_ids]))


def render_retrieval(result: PipelineResult) -> None:
    ui.section_title("RAG retrieval", f"Mode: {result.rag_mode.upper()} · one index per run · separate query per persona")
    cols = st.columns(3)
    for col, (key, title) in zip(cols, PERSONA_TITLES.items()):
        chunks = result.retrieved.get(key, [])
        audit = result.citation_audit.get(key)
        with col:
            st.markdown(f"**{title}**")
            ui.mini_stats([
                ("passages", str(len(chunks))),
                ("citations", str(audit.citation_count if audit else 0)),
                ("valid", pct(audit.validity_rate) if audit else "N/A"),
            ])
            if audit and audit.invalid_ids:
                st.warning(f"Invalid citation IDs: {audit.invalid_ids}")
            # NGUOI 2: moi so [n] persona da trich -> link toi nguon + doan van RAG da dua cho AI doc
            ids = _cited_ids(audit)
            if ids:
                ui.html(f"<div style='margin:6px 0 2px;font-size:12.5px'>Sources cited: "
                        f"{cite_links(ids, result.documents, chunks)}</div>"
                        f"{evidence_details_html(evidence_for(ids, chunks, result.documents))}")
    with st.expander("Retrieved passage details"):
        for key, title in PERSONA_TITLES.items():
            st.markdown(f"##### {title}")
            for c in result.retrieved.get(key, []):
                ui.source_card(index=c.cite_no, title=c.title, url=c.source,
                               meta=f"normalized score {c.score:.2f} · {c.method} · {c.tier}",
                               snippet=truncate(c.text, 320), badges=[])
    st.caption("Citation audit only checks whether IDs belong to retrieved sources; "
               "quote verification is available in the Persona tab (Evidence Audit). "
               "Click a [n]↗ to open the source; expand \"Evidence the AI read\" to see the exact passage retrieved for that persona.")
