"""NGUOI 3 — giao dien rieng cua module ANALYSIS (3 persona, phan bien, kiem toan bang chung)."""
from __future__ import annotations

import streamlit as st

from core import ui_kit as ui
from core.models import PERSONA_TITLES, PersonaReport, PipelineResult
from core.utils import parse_cites, pct
from src.analysis.persona_prompts import MOAT_DIMENSIONS, RISK_DIMENSIONS
from src.rag.evidence import cite_links, evidence_details_html, evidence_for, link_inline_cites

_TYPE_TONE = {"FACT": "green", "INFERENCE": "blue", "ASSUMPTION": "amber"}
_ACCENT = {"market": "teal", "value": "blue", "devil": "rose"}
_DIM_LABEL = {"valuation": "Valuation", "competition": "Competition", "execution": "Execution",
              "regulation": "Regulation", "concentration": "Concentration"}


def _claim_html(claim, documents=None, chunks=None) -> str:
    mark = {True: ("✔ quote matched source", "green"), False: ("✖ unverified", "rose"), None: ("", "slate")}[claim.supported]
    badges = ui.badge(claim.type, _TYPE_TONE.get(claim.type, "slate"))
    if mark[0]:
        badges += ui.badge(mark[0], mark[1])
    if documents is None:  # giu tuong thich voi cach goi cu
        return (f"<div class='claim'><div>{badges} {ui.cite_chips(claim.evidence_ids)}</div>"
                f"<div class='claim-text'>{ui.esc(claim.text)}</div></div>")
    chunks = chunks or []
    # NGUOI 2: [n] bam duoc toi bai goc + doan van RAG da dua cho AI doc
    evidence = evidence_details_html(evidence_for(claim.evidence_ids, chunks, documents, claim.quote), claim.quote)
    return (f"<div class='claim'><div>{badges} {cite_links(claim.evidence_ids, documents, chunks)}</div>"
            f"<div class='claim-text'>{ui.esc(claim.text)}</div>{evidence}</div>")


def _persona_card(rep: PersonaReport, documents=None, chunks=None) -> None:
    ui.html(f"<div class='persona-head {_ACCENT[rep.key]}'><span>{ui.esc(PERSONA_TITLES[rep.key])}</span>"
            f"{ui.badge('tin cậy: ' + rep.confidence, 'slate')}</div>")
    if not rep.parsed_ok and rep.error:
        st.warning(rep.error)
    st.markdown(ui.clean_md(rep.thesis) or "_No thesis returned._")
    ex = rep.extras
    for label, key in (("Institutional sentiment", "professional_sentiment"), ("Retail sentiment", "retail_sentiment"),
                       ("Valuation", "valuation_view"), ("Competitive moat", "moat_assessment")):
        if ex.get(key):
            st.markdown(f"**{label}:** {ui.clean_md(str(ex[key]))}")
    if isinstance(ex.get("swot"), dict):
        with st.expander("SWOT"):
            for part, items in ex["swot"].items():
                st.markdown(f"**{part.capitalize()}**")
                for it in (items if isinstance(items, list) else [items]):
                    st.markdown(f"- {it}")
    if rep.claims:
        ui.html("".join(_claim_html(c, documents, chunks) for c in rep.claims))
    if rep.risks:
        st.markdown("**Risks**")
        if documents is None:
            for r in rep.risks:
                st.markdown(f"- {r}")
        else:
            items = []
            for r in rep.risks:
                ids = parse_cites(r)
                ev = evidence_details_html(evidence_for(ids, chunks or [], documents)) if ids else ""
                items.append(f"<li style='margin:4px 0'>{link_inline_cites(r, documents, chunks or [])}{ev}</li>")
            ui.html(f"<ul style='padding-left:18px;margin:0'>{''.join(items)}</ul>")


def render_personas(result: PipelineResult) -> None:
    ui.section_title("Three investment personas", "Market and Value run first; Devil's Advocate then targets Market claims by ID")
    cols = st.columns(3)
    for col, key in zip(cols, PERSONA_TITLES):
        with col, st.container(border=True):
            _persona_card(result.personas[key], result.documents, result.retrieved.get(key, []))
    moat_scores = result.personas["value"].extras.get("moat_scores", {})
    if moat_scores:
        ui.radar(
            {label: round(moat_scores.get(key, {}).get("score", 0) * 20, 1)
             for key, label in MOAT_DIMENSIONS.items()},
            "Competitive moat assessment (0–5)",
            "moat",
        )
        ui.table([{
            "Dimension": MOAT_DIMENSIONS[key],
            "Score (0–5)": moat_scores.get(key, {}).get("score", 0),
            "Evidence IDs": ", ".join(f"[{i}]" for i in moat_scores.get(key, {}).get("evidence_ids", [])) or "—",
            "Rationale": moat_scores.get(key, {}).get("rationale", "Insufficient evidence returned."),
        } for key in MOAT_DIMENSIONS])


def render_debate(result: PipelineResult) -> None:
    ui.section_title("Cross-examination", "Devil's Advocate challenges specific claims")
    if not result.debate:
        st.info("No claim-linked counterarguments were returned.")
    for d in result.debate:
        sev = {"high": "rose", "medium": "amber", "low": "slate"}.get(d.severity, "slate")
        who = PERSONA_TITLES.get(d.target_persona, "Unlinked")
        devil_chunks = result.retrieved.get("devil", [])
        ev = evidence_details_html(evidence_for(d.evidence_ids, devil_chunks, result.documents))
        ui.html(f"<div class='debate'><div class='debate-bull'><small>{ui.esc(who)} · {ui.esc(d.target_claim_id)}</small>"
                f"<p>{ui.esc(d.target_claim_text)}</p></div><div class='debate-vs'>⚔</div>"
                f"<div class='debate-bear'><small>Counterargument {ui.badge(d.severity, sev)} "
                f"{cite_links(d.evidence_ids, result.documents, devil_chunks)}</small>"
                f"<p>{ui.esc(d.counter_argument)}</p>{ev}</div></div>")


def render_evidence(result: PipelineResult) -> None:
    a = result.evidence_audit
    ui.section_title("Evidence audit", "ECR checks quote overlap with cited sources; RCC measures coverage across five risk dimensions")
    ui.kpi_row([
        ("ECR", pct(a.ecr) if a.ecr is not None else "N/A", f"{a.claims_supported}/{a.claims_verifiable} FACT claims with source-matched quotes", "green"),
        ("RCC", f"{sum(a.risk_dimensions.values())}/{len(RISK_DIMENSIONS)}", "risk dimensions with evidence", "amber"),
        ("Citation hợp lệ", pct(a.citation_validity), "IDs belong to retrieved sources", "blue"),
        ("Tổng claims", str(a.claims_total), "three personas", "violet"),
    ])
    chips = "".join(ui.badge(("✔ " if ok else "✖ ") + _DIM_LABEL[d], "green" if ok else "rose")
                    for d, ok in a.risk_dimensions.items())
    ui.html(f"<div class='chips'>{chips}</div>")
    rows = [{"Persona": PERSONA_TITLES[k], "Claims": v["claims"], "FACT": v["verifiable"], "Verified": v["supported"],
             "ECR": pct(v["ecr"]) if v["ecr"] is not None else "N/A",
             "Invalid citations": ", ".join(map(str, a.invalid_citation_ids.get(k, []))) or "—"}
            for k, v in a.per_persona.items()]
    ui.table(rows)
    st.caption("Lexical check (at least 75% of quote tokens appear in the source passage). This does not replace human semantic review.")
