"""Four independently runnable demonstrations for the financial research pipeline."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import ui_kit as ui
from config.settings import settings
from core.llm import build_llm
from src.analysis.persona_analysis import audit_evidence, run_personas
from src.analysis.persona_prompts import PERSONAS
from src.data.search_strategy import collect_research
from src.integration.exporter import to_json, to_markdown
from src.integration.orchestrator import run_improved_analysis
from src.integration.original_runner import run_original_analysis
from src.integration.quant_engine import fetch_market_data, format_for_llm
from src.analysis.persona_prompts import MOAT_DIMENSIONS
from src.rag.rag_engine import DynamicRAG
from src.rag.evidence import cite_links, evidence_details_html, evidence_for


def _resolve_company(ticker: str) -> tuple[str, dict, list]:
    raw, history = fetch_market_data(ticker)
    return str(raw.get("longName") or raw.get("shortName") or ticker.upper()), raw, history


def _get_research(ticker: str):
    company, raw, history = _resolve_company(ticker)
    result = collect_research(company, ticker)
    st.session_state.demo_research = result
    st.session_state.demo_company = company
    st.session_state.demo_ticker = ticker
    st.session_state.demo_raw = raw
    st.session_state.demo_history = history
    return company, raw, history, result


def _ensure_research(ticker: str):
    cached = st.session_state.get("demo_research")
    if cached is not None and st.session_state.get("demo_ticker") == ticker:
        return (st.session_state.get("demo_company", ticker), st.session_state.get("demo_raw", {}),
                st.session_state.get("demo_history", []), cached)
    return _get_research(ticker)


def _render_data(ticker: str) -> None:
    st.subheader("1. Data Acquisition & Search")
    st.write("Collect company research through four parallel search tiers, enrich selected pages, filter irrelevant records and remove duplicates.")
    if st.button("Run data acquisition", type="primary", key="demo_collect"):
        with st.spinner(f"Collecting research for {ticker}..."):
            company, raw, history, result = _get_research(ticker)
        st.success(f"Collection completed for {company} ({ticker}).")
    result = st.session_state.get("demo_research")
    if result is None or st.session_state.get("demo_ticker") != ticker:
        st.info("Enter a ticker and run data acquisition to inspect collection metrics.")
        return
    m = result.metrics
    cols = st.columns(5)
    for col, label, value in zip(cols, ["Raw results", "Unique documents", "Duplicate rate", "Full-text documents", "Collection time"],
                                 [m.raw_count, m.unique_count, f"{m.duplicate_rate:.1%}", m.fulltext_count, f"{m.elapsed_seconds:.2f}s"]):
        col.metric(label, value)
    st.markdown("**Search-tier document counts**")
    if m.tier_counts:
        st.bar_chart(pd.Series(m.tier_counts, name="Documents"))
    st.markdown("**Collected documents**")
    rows = [{"Tier": d.tier, "Title": d.title, "Domain": d.domain, "Published": d.published,
             "Full text": d.fulltext, "Reliability heuristic": d.reliability, "URL": d.source} for d in result.documents]
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.warning("No relevant documents were collected. Check the ticker or search provider availability.")
    st.markdown("**Duplicate examples**")
    if m.duplicate_examples:
        st.dataframe(pd.DataFrame(m.duplicate_examples), use_container_width=True, hide_index=True)
    else:
        st.caption("No duplicate examples were detected in this collection.")
    st.caption(f"Exact duplicates: {m.duplicate_count} · Near duplicates: {m.near_duplicate_count} · Irrelevant records: {m.irrelevant_count} · Cache hit: {m.cache_hit}")
    if m.errors:
        with st.expander("Search-tier warnings"):
            st.json(m.errors)


def _render_rag(ticker: str) -> None:
    st.subheader("2. Dynamic RAG & Vector Retrieval")
    question = st.text_input("Research question", placeholder="e.g. What are the main growth drivers and valuation risks?", key="demo_rag_question")
    top_k = st.slider("Top-K passages", 1, 15, 6, key="demo_rag_topk")
    if st.button("Retrieve relevant passages", type="primary", key="demo_retrieve"):
        if not question.strip():
            st.error("Enter a research question before retrieving passages.")
            return
        with st.spinner("Building a ticker-specific retrieval index..."):
            collection = _ensure_research(ticker)[3]
            rag = DynamicRAG(collection.documents)
            chunks = rag.retrieve(question.strip(), top_k)
            st.session_state.demo_rag_result = {
                "ticker": ticker, "question": question.strip(), "mode": rag.mode, "chunks": chunks
            }
    data = st.session_state.get("demo_rag_result")
    if not data or data.get("ticker") != ticker or data.get("question") != question.strip():
        st.info("Enter a research question and retrieve passages. If needed, the module will collect data first.")
        return
    st.caption(f"Retrieval mode: {data['mode'].upper()} · Retrieved passages: {len(data['chunks'])}")
    if not data["chunks"]:
        st.warning("No matching passages were found. Try a broader question or collect more source documents.")
    for rank, chunk in enumerate(data["chunks"], 1):
        with st.container(border=True):
            st.markdown(f"**#{rank} · Citation ID [{chunk.cite_no}] · Similarity score: {chunk.score:.4f}**")
            st.markdown(f"{chunk.title}")
            st.caption(f"{chunk.ticker} · {chunk.source} · {chunk.tier} · {chunk.published} · {chunk.method}")
            st.write(chunk.text)


def _render_personas(ticker: str, api_key: str, model: str) -> None:
    st.subheader("3. Multi-Persona & Investment Analysis")
    st.write("Three independent investment perspectives are generated from the same collected evidence, then cross-examined.")
    if st.button("Run three investment personas", type="primary", key="demo_personas"):
        if not api_key:
            st.error("Enter a Gemini API key in the sidebar before running AI analysis.")
            return
        with st.spinner("Collecting evidence and running the three analyst personas..."):
            company, raw, history, collection = _ensure_research(ticker)
            rag = DynamicRAG(collection.documents)
            queries = {k: PERSONAS[k].retrieval_query(company, ticker) for k in PERSONAS}
            contexts_data = rag.multi_context(queries)
            contexts = {k: v[1] for k, v in contexts_data.items()}
            from src.integration.quant_engine import calculate_metrics
            quant = calculate_metrics(raw, history)
            financial_text, _ = format_for_llm(quant)
            llm = build_llm(api_key, model)
            reports, debate = run_personas(llm, contexts, financial_text, mode=settings.debate_mode)
            retrieved = {k: v[0] for k, v in contexts_data.items()}
            audit = audit_evidence(reports, retrieved)
            st.session_state.demo_persona_result = {"ticker": ticker, "reports": reports, "debate": debate, "audit": audit,
                                                    "documents": collection.documents, "retrieved": retrieved}
    data = st.session_state.get("demo_persona_result")
    if not data or data.get("ticker") != ticker:
        st.info("Run the personas to generate the Market Investor, Value Investor and Devil's Advocate views.")
        return
    reports = data["reports"]
    cols = st.columns(3)
    names = [("market", "Market Investor"), ("value", "Value Investor"), ("devil", "Devil's Advocate")]
    for col, (key, title) in zip(cols, names):
        rep = reports[key]
        with col, st.container(border=True):
            st.markdown(f"**{title}**")
            st.write(rep.thesis or rep.raw_text or "No analysis returned.")
            st.caption(f"Confidence: {rep.confidence} · Claims: {len(rep.claims)}")
            docs, chunks = data.get("documents"), data.get("retrieved", {}).get(key, [])
            for claim in rep.claims:
                if docs is None:
                    st.markdown(f"- **{claim.type} · {claim.id}** {claim.text} " + (f"[Evidence {claim.evidence_ids}]" if claim.evidence_ids else ""))
                    continue
                # NGUOI 2: moi nhan dinh co link toi nguon va doan van AI da doc
                ui.html(f"<div style='margin:6px 0'><b>{ui.esc(claim.type)} · {ui.esc(claim.id)}</b> "
                        f"{cite_links(claim.evidence_ids, docs, chunks)}<br>{ui.esc(claim.text)}"
                        f"{evidence_details_html(evidence_for(claim.evidence_ids, chunks, docs, claim.quote), claim.quote)}</div>")
            if rep.risks:
                st.markdown("**Key risks**")
                for risk in rep.risks:
                    st.markdown(f"- {risk}")
    moat_scores = reports["value"].extras.get("moat_scores", {})
    if moat_scores:
        ui.radar(
            {label: round(moat_scores.get(key, {}).get("score", 0) * 20, 1)
             for key, label in MOAT_DIMENSIONS.items()},
            "Competitive moat assessment (0–5)",
            "demo_moat",
        )
        st.dataframe(pd.DataFrame([{
            "Dimension": MOAT_DIMENSIONS[key],
            "Score (0–5)": moat_scores.get(key, {}).get("score", 0),
            "Evidence IDs": ", ".join(f"[{i}]" for i in moat_scores.get(key, {}).get("evidence_ids", [])) or "—",
            "Rationale": moat_scores.get(key, {}).get("rationale", "Insufficient evidence returned."),
        } for key in MOAT_DIMENSIONS]), use_container_width=True, hide_index=True)
    st.markdown("**Cross-examination and counterarguments**")
    if data["debate"]:
        for item in data["debate"]:
            st.markdown(f"- **{item.target_persona} / {item.target_claim_id} ({item.severity})** "
                        f"{'(unlinked) ' if not item.linked else ''}: {item.target_claim_text} "
                        f"— {item.counter_argument}")
    else:
        st.caption("No claim-linked counterarguments were returned.")
    a = data["audit"]
    st.caption(f"Evidence audit · ECR: {a.ecr if a.ecr is not None else 'N/A'} · RCC: {a.rcc:.1%} · Citation validity: {a.citation_validity:.1%}")
    st.dataframe(pd.DataFrame([
        {"Risk dimension": name.title(), "Evidence-backed": covered}
        for name, covered in a.risk_dimensions.items()
    ]), use_container_width=True, hide_index=True)


def _render_full_pipeline(ticker: str, api_key: str, model: str) -> None:
    st.subheader("4. Quant Engine & Lead Analyst")
    st.write("Run the original three-perspective research workflow first, then the four extended modules and Lead Analyst.")
    if st.button("Run complete investment research pipeline", type="primary", key="demo_full_pipeline"):
        if not api_key:
            st.error("Enter a Gemini API key in the sidebar before running the complete pipeline.")
            return
        with st.spinner(f"Running the complete pipeline for {ticker}..."):
            try:
                company = (st.session_state.get("demo_company", ticker)
                           if st.session_state.get("demo_ticker") == ticker else ticker)
                original = run_original_analysis(company, ticker, api_key, model)
                st.session_state.demo_upstream_result = original
                result = run_improved_analysis(company, ticker, api_key, model)
                st.session_state.demo_full_result = result
            except Exception as exc:
                st.error(f"Pipeline failed: {type(exc).__name__}: {exc}")
    result = st.session_state.get("demo_full_result")
    original = st.session_state.get("demo_upstream_result")
    if original is not None and original.ticker == ticker:
        with st.expander("Upstream ResearchAgent output (original prompts and report format)", expanded=True):
            if original.error:
                st.error(original.error)
            else:
                for key, title in (("market", "Market Investor"), ("value", "Value Investor"),
                                   ("devil", "Devil's Advocate"), ("final", "Lead Analyst final summary")):
                    st.markdown(f"**{title}**")
                    st.markdown(original.sections.get(key, "No output returned."))
    if result is None or result.ticker != ticker:
        st.info("Run the complete pipeline to display quantitative metrics, persona reports and the final research report.")
        return
    q = result.quant
    st.markdown("**Quantitative metrics**")
    metric_keys = [("Current price", "current_price"), ("Market capitalization", "market_cap"),
                   ("Trailing P/E", "trailing_pe"), ("Revenue growth", "revenue_growth"),
                   ("Return (1Y)", "return_1y"), ("Volatility (1Y)", "volatility"),
                   ("Maximum drawdown", "max_drawdown"), ("Debt / equity", "debt_to_equity")]
    cols = st.columns(4)
    for i, (label, key) in enumerate(metric_keys):
        value = q.metrics.get(key)
        shown = "N/A" if value is None else (f"{value:.2%}" if key in {"revenue_growth", "return_1y", "volatility", "max_drawdown"} else f"{value:,.2f}")
        cols[i % 4].metric(label, shown)
    st.markdown(f"**Quant score:** {q.overall_score if q.overall_score is not None else 'N/A'} / 100")
    if q.scorecard:
        st.bar_chart(pd.Series(q.scorecard, name="Score (0-100)"))
    st.markdown("**Three analyst perspectives**")
    cols = st.columns(3)
    for col, key in zip(cols, ("market", "value", "devil")):
        with col:
            st.markdown(f"**{result.personas[key].title}**")
            st.write(result.personas[key].thesis)
    st.markdown("**Consensus rating**")
    st.header(result.lead.consensus_rating)
    st.write(result.lead.summary)
    if result.lead.rationale:
        st.write(result.lead.rationale)
    st.markdown("**Final research report**")
    with st.expander("View the complete evidence-backed report", expanded=True):
        st.markdown(to_markdown(result))
    st.caption(f"Evidence confidence heuristic: {result.confidence_score:.1f}/100 · Runtime: {result.total_seconds:.2f}s · LLM calls: {result.llm_calls}")
    c1, c2 = st.columns(2)
    c1.download_button("Download full report (.md)", to_markdown(result), f"{ticker}_research_report.md", "text/markdown")
    c2.download_button("Download pipeline data (.json)", to_json(result), f"{ticker}_research_result.json", "application/json")


def render_demo_workspace(ticker: str, api_key: str, model: str) -> None:
    st.title("Four-Module Demonstration Workspace")
    st.caption("Each module can be demonstrated independently. The complete pipeline connects all four modules in sequence.")
    if not ticker.strip():
        st.info("Enter a stock ticker in the sidebar to use the demonstration workspace.")
        return
    tabs = st.tabs(["1 · Data Acquisition & Search", "2 · Dynamic RAG & Retrieval",
                   "3 · Multi-Persona Analysis", "4 · Quant Engine & Lead Analyst"])
    with tabs[0]:
        _render_data(ticker)
    with tabs[1]:
        _render_rag(ticker)
    with tabs[2]:
        _render_personas(ticker, api_key, model)
    with tabs[3]:
        _render_full_pipeline(ticker, api_key, model)
