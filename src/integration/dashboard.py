"""NGUOI 4 - Dashboard Streamlit: bo cuc, sidebar, pipeline va cac panel.

Moi tab la mot ham rieng; cac panel duoc tach theo module.
"""
from __future__ import annotations

import datetime as dt

import streamlit as st

from config.settings import settings
from core import ui_kit as ui
from src.analysis import panel as analysis_panel
from src.data import panel as data_panel
from src.integration import panel as main_panel
from src.integration.benchmark import compare
from src.integration.exporter import to_json, to_markdown
from src.integration.orchestrator import run_improved_analysis
from src.integration.original_runner import run_original_analysis
from src.rag import panel as rag_panel
from src.integration.demo_workspace import render_demo_workspace

PRESETS = {"NVIDIA · NVDA": ("NVIDIA Corporation", "NVDA"), "Apple · AAPL": ("Apple Inc", "AAPL"),
           "Microsoft · MSFT": ("Microsoft Corporation", "MSFT"), "Tesla · TSLA": ("Tesla Inc", "TSLA"),
           "Alphabet · GOOGL": ("Alphabet Inc", "GOOGL")}


# ------------------------------------------------------------------ trang thai & sidebar
def _init_state() -> None:
    st.session_state.setdefault("improved", None)
    st.session_state.setdefault("original", None)
    st.session_state.setdefault("history", [])
    st.session_state.setdefault("current_analysis_index", None)
    if any(not isinstance(item, dict) or "stock_ticker" not in item
           for item in st.session_state.history):
        st.session_state.history = []
        st.session_state.current_analysis_index = None
    st.session_state.setdefault("company", "NVIDIA Corporation")
    st.session_state.setdefault("ticker", "NVDA")


def _apply_preset() -> None:
    if st.session_state.preset in PRESETS:
        st.session_state.company, st.session_state.ticker = PRESETS[st.session_state.preset]


def _sidebar() -> dict:
    with st.sidebar:
        st.markdown("## ◈ MOAT TERMINAL")
        st.caption("TEAM 04 · AI FINANCIAL MOAT ANALYSIS")
        st.markdown("Extended from [eriktaylor/ai-agent-moat](https://github.com/eriktaylor/ai-agent-moat).")
        api_key = st.text_input("Gemini API key", type="password", value=settings.google_api_key,
                                help="Get a key from Google AI Studio. The key is used for this session only.")
        model = st.text_input("Gemini model", value=settings.gemini_model,
                              help="If the model returns 404, select a model supported by your API key.")
        st.divider()
        st.selectbox("Quick company preset", ["—", *PRESETS], key="preset", on_change=_apply_preset)
        company = st.text_input("Company name (optional)", key="company")
        ticker = st.text_input("Ticker", key="ticker").upper().strip()
        st.caption("A run starts with the upstream analysis, then executes the four added modules.")
        run = ui.fit(st.button, "▶  RUN FULL ANALYSIS", type="primary")
        st.divider()
        with st.expander("Architecture & module ownership"):
            st.markdown("**Module 1** DATA · **Module 2** RAG · **Module 3** ANALYSIS · **Module 4** INTEGRATION\n\n"
                        "Details: `TEAM_OWNERSHIP.md`, `docs/ARCHITECTURE.md`.")
        if ui.fit(st.button, "Clear history & results"):
            for k in ("improved", "original", "history", "current_analysis_index", "demo_research", "demo_company", "demo_ticker",
                      "demo_raw", "demo_history", "demo_rag_result", "demo_persona_result",
                      "demo_upstream_result", "demo_full_result"):
                st.session_state[k] = [] if k == "history" else None
            st.rerun()
    return {"api_key": api_key, "model": model.strip(), "company": company.strip(), "ticker": ticker,
            "run": run}


# ------------------------------------------------------------------ chay pipeline
def _run(cfg: dict) -> None:
    if not cfg["api_key"]:
        st.error("Enter your Gemini API key in the sidebar.")
        return
    if not cfg["ticker"]:
        st.error("Enter a stock ticker.")
        return
    company = cfg["company"] or cfg["ticker"]
    if not cfg["company"]:
        st.info(f"No company name provided; using ticker {cfg['ticker']} for research.")
    entry = {
        "company_name": company,
        "stock_ticker": cfg["ticker"],
        "date": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "pending",
        "feedback": None,
        "detailed_feedback": None,
        "original": None,
        "improved": None,
    }
    st.session_state.history.insert(0, entry)
    st.session_state.current_analysis_index = 0
    st.session_state.original = None
    st.session_state.improved = None
    bar = st.progress(0.0, text="Starting upstream analysis…")
    with st.status(f"Analyzing {company} ({cfg['ticker']})…", expanded=True) as status:
        def make_cb(start: float, end: float):
            def cb(_stage: str, label: str, frac: float) -> None:
                bar.progress(min(1.0, start + (end - start) * frac), text=label)
                status.write(f"• {label}")
            return cb
        try:
            orig = run_original_analysis(
                company, cfg["ticker"], cfg["api_key"], cfg["model"], progress=make_cb(0.0, 0.42))
            st.session_state.original = orig
            entry["original"] = orig
            if orig.error:
                status.write(f"Upstream analysis reported an error: {orig.error}")
            imp = run_improved_analysis(
                company, cfg["ticker"], cfg["api_key"], cfg["model"], progress=make_cb(0.42, 1.0))
            st.session_state.improved = imp
            entry["improved"] = imp
            entry["status"] = "partial" if orig.error else "complete"
            entry["upstream_rating"] = main_panel.extract_rating(orig.sections.get("final", "")) if not orig.error else "Error"
            entry["lead_rating"] = imp.lead.consensus_rating
            entry["improved_seconds"] = imp.total_seconds
            entry["original_seconds"] = orig.total_seconds
            bar.progress(1.0, text="Completed")
            status.update(label="Analysis completed", state="complete", expanded=False)
        except Exception as exc:  # noqa: BLE001
            entry["status"] = "error"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            status.update(label="Analysis failed", state="error")
            msg = str(exc)
            st.error(f"{type(exc).__name__}: {msg}")
            if "404" in msg or "not found" in msg.lower():
                st.info("The selected model may not be available for this API key. Change the *Gemini model* field in the sidebar.")
            elif "api key" in msg.lower() or "permission" in msg.lower() or "401" in msg or "403" in msg:
                st.info("Verify your API key in Google AI Studio.")


# ------------------------------------------------------------------ cac tab
def _landing() -> None:
    ui.hero("AI-POWERED EQUITY RESEARCH · TEAM 04", "Competitive Moat Intelligence",
            "The upstream ResearchAgent report is preserved as the analysis baseline; four independently demoable modules add retrieval, evidence auditing and quantitative analysis.",
            ["Upstream report preserved", "Four added modules", "Citations + evidence audit", "Quantitative analysis"])
    st.markdown("[Upstream project: eriktaylor/ai-agent-moat](https://github.com/eriktaylor/ai-agent-moat)")
    ui.html("""<div class='core-bar'><b>SHARED CORE</b> · config · cache · logger · timing · LLM · data contracts · UI kit</div>
<div class='arch'>
<div class='card teal'><div class='who'>Module 1</div><h4>DATA</h4><code>data_tools.py</code><code>search_strategy.py</code>
<p>Four-tier search, HTML/PDF extraction, URL normalization, deduplication and source reliability scoring.</p></div>
<div class='card blue'><div class='who'>Module 2</div><h4>RAG</h4><code>rag_engine.py</code>
<p>Sentence-aware chunking, BM25 + FAISS (RRF), global citations and quote verification.</p></div>
<div class='card violet'><div class='who'>Module 3</div><h4>ANALYSIS</h4><code>persona_analysis.py</code><code>persona_prompts.py</code>
<p>Three structured personas, claim-level cross-examination and evidence auditing (ECR/RCC).</p></div>
<div class='card amber'><div class='who'>Module 4</div><h4>INTEGRATION</h4><code>quant_engine.py</code><code>orchestrator.py</code>
<p>Quantitative metrics, parallel orchestration, original-version comparison and dashboard.</p></div></div>""")
    st.info("Enter your API key and stock ticker, then run the full analysis. The upstream report and extended analysis are kept as separate results.")


def _tab_improved(imp, orig) -> None:
    if imp is None:
        st.info("No extended analysis yet. Run the full analysis from the sidebar.")
        return
    c1, c2, _ = st.columns([1, 1, 4])
    c1.download_button("⬇ Report .md", to_markdown(imp, orig), f"{imp.ticker}_moat_report.md", "text/markdown")
    c2.download_button("⬇ Data .json", to_json(imp), f"{imp.ticker}_moat_result.json", "application/json")
    sub = st.tabs(["Summary", "Three personas", "Debate & evidence", "Quantitative analysis"])
    with sub[0]:
        main_panel.render_summary(imp)
    with sub[1]:
        analysis_panel.render_personas(imp)
    with sub[2]:
        analysis_panel.render_debate(imp)
        analysis_panel.render_evidence(imp)
    with sub[3]:
        main_panel.render_quant(imp)


def _tab_sources(imp) -> None:
    if imp is None:
        st.info("Run the full analysis to inspect extended sources and citations.")
        return
    data_panel.render_collection(imp)
    rag_panel.render_retrieval(imp)
    data_panel.render_documents(imp)


def _header(imp, orig) -> None:
    r = imp
    if r:
        ui.html(f"<div class='kicker'>ANALYSIS</div><h2 style='margin:0 0 10px'>{ui.esc(r.company)} · "
                f"<span style='color:var(--teal)'>{ui.esc(r.ticker)}</span></h2>")
    elif orig:
        ui.html(f"<div class='kicker'>ORIGINAL ANALYSIS</div><h2 style='margin:0 0 10px'>{ui.esc(orig.company)} · "
                f"<span style='color:var(--teal)'>{ui.esc(orig.ticker)}</span></h2>")


def _history() -> None:
    st.subheader("Analysis history")
    if not st.session_state.history:
        st.caption("No previous analyses.")
        return
    for i, entry in enumerate(st.session_state.history):
        with st.container(border=True):
            c1, c2, c3 = st.columns([4, 2, 2])
            c1.markdown(f"**{entry['company_name']} ({entry['stock_ticker'].upper()})**")
            c1.caption(entry["date"])
            status = entry.get("status", "pending")
            if status == "complete":
                c2.success("Complete")
            elif status == "partial":
                c2.warning("Partial")
            elif status == "error":
                c2.error("Failed")
            else:
                c2.info("Pending")
            if entry.get("feedback") == "upvoted":
                c2.caption("Liked")
            elif entry.get("feedback") == "downvoted":
                c2.caption("Disliked")
            if status in ("complete", "partial", "error"):
                if c3.button("View", key=f"history_view_{i}", use_container_width=True):
                    st.session_state.current_analysis_index = i
                    st.session_state.original = entry.get("original")
                    st.session_state.improved = entry.get("improved")
                    st.rerun()
            if c3.button("Delete", key=f"history_delete_{i}", use_container_width=True):
                current = st.session_state.current_analysis_index
                st.session_state.history.pop(i)
                if current == i:
                    st.session_state.current_analysis_index = None
                    st.session_state.original = None
                    st.session_state.improved = None
                elif current is not None and current > i:
                    st.session_state.current_analysis_index = current - 1
                st.rerun()


# ------------------------------------------------------------------ main
def main() -> None:
    st.set_page_config(page_title="MOAT | Intelligence Terminal", page_icon="◈", layout="wide")
    ui.inject_theme()
    _init_state()
    cfg = _sidebar()
    if cfg["run"]:
        _run(cfg)
    demo_tab, pipeline_tab = st.tabs(["Four-Module Demo Workspace", "Full Pipeline & Upstream Comparison"])
    with demo_tab:
        render_demo_workspace(cfg["ticker"], cfg["api_key"], cfg["model"])
    with pipeline_tab:
        index = st.session_state.current_analysis_index
        if index is not None and 0 <= index < len(st.session_state.history):
            selected = st.session_state.history[index]
            imp, orig = selected.get("improved"), selected.get("original")
        else:
            selected = None
            imp, orig = st.session_state.improved, st.session_state.original
        if imp is None and orig is None:
            _landing()
        else:
            _header(imp, orig)
            tabs = st.tabs(["Upstream Results", "Extended Analysis", "Comparison", "Sources & Citations", "Performance"])
            with tabs[0]:
                main_panel.render_original(orig, selected)
            with tabs[1]:
                _tab_improved(imp, orig)
            with tabs[2]:
                rows = compare(orig, imp) if (imp is not None and orig is not None and not orig.error) else None
                main_panel.render_comparison(rows, orig, imp)
            with tabs[3]:
                _tab_sources(imp)
            with tabs[4]:
                main_panel.render_performance(imp, orig)
        _history()
    st.caption("Research and educational use only — not investment advice. Market and web data may be delayed, incomplete or unavailable.")
