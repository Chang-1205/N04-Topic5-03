"""NGUOI 4 — giao dien rieng cua module INTEGRATION: tong hop, dinh luong, ban goc, so sanh, hieu nang."""
from __future__ import annotations

import re

import streamlit as st

from core import ui_kit as ui
from core.models import OriginalResult, PipelineResult
from core.utils import compact_number, pct, safe_float
from src.integration.benchmark import ComparisonRow
from src.integration.orchestrator import STAGE_LABELS
from src.integration.quant_engine import SCORE_LABELS

_RATING_RE = re.compile(r"Neutral with Caution|Bullish|Bearish", re.I)


def extract_rating(text: str) -> str:
    """Lay rating xuat hien dau tien trong van ban ban goc."""
    m = _RATING_RE.search(text or "")
    if not m:
        return "N/A"
    return {"bullish": "Bullish", "bearish": "Bearish"}.get(m.group(0).lower(), "Neutral with Caution")


def _multiline(text: str) -> str:
    return ui.esc(text).replace("\n", "<br>")


# ------------------------------------------------------------------ Tong hop
def render_summary(r: PipelineResult) -> None:
    lead = r.lead
    cls = ui.rating_class(lead.consensus_rating)
    ui.html(f"<div class='verdict'><div class='rating {cls}'>{ui.esc(lead.consensus_rating)}</div>"
            f"<div class='txt'><b>Lead Analyst conclusion</b><br>{_multiline(lead.summary or 'No synthesized report is available.')}"
            f"{'<br><br><i>' + _multiline(lead.rationale) + '</i>' if lead.rationale else ''}</div></div>")
    c1, c2, c3 = st.columns([1, 1, 1.4])
    with c1:
        ui.gauge(r.confidence_score, "Evidence confidence (heuristic)", "conf", "teal")
    with c2:
        ui.gauge(r.quant.overall_score, "Overall quantitative score", "quant", "blue")
    with c3:
        if lead.key_risks:
            st.markdown("**Key risks**")
            for x in lead.key_risks:
                st.markdown(f"- {x}")
        if lead.unresolved_questions:
            st.markdown("**Unresolved questions**")
            for x in lead.unresolved_questions:
                st.markdown(f"- {x}")
    for w in r.warnings:
        ui.warning_box(w)
    st.caption("Evidence confidence measures data and citation quality for this run; it is NOT the probability that the conclusion is correct. "
               "For research purposes only; not investment advice.")


# ------------------------------------------------------------------ Dinh luong
def render_quant(r: PipelineResult) -> None:
    q, m = r.quant, r.quant.metrics
    ui.section_title("Quantitative analysis", "Yahoo Finance metrics and one-year price statistics; transparent 0–100 thresholds")
    if not q.available:
        st.warning("No quantitative data is available for this ticker (Yahoo Finance may be unavailable or the ticker may be invalid).")
        return
    ui.kpi_row([
        ("Price", f"{m['current_price']:.2f}" if m.get("current_price") else "N/A", q.currency, "teal"),
        ("Market cap", compact_number(m.get("market_cap")), q.company_name or "", "blue"),
        ("P/E (TTM)", f"{m['trailing_pe']:.1f}" if m.get("trailing_pe") else "N/A", f"Forward: {m['forward_pe']:.1f}" if m.get("forward_pe") else "", "amber"),
        ("EPS", f"{m['trailing_eps']:.2f}" if m.get("trailing_eps") else "N/A", "Trailing", "violet"),
        ("1Y return", pct(m.get("return_1y")), f"Volatility {pct(m.get('volatility'))}", "green"),
    ])
    c1, c2 = st.columns([1, 1.25])
    with c1:
        ui.radar({SCORE_LABELS[k]: v for k, v in q.scorecard.items()}, "Scorecard", "quant")
    with c2:
        if q.price_history:
            xs = [d for d, _ in q.price_history]
            ys = [p for _, p in q.price_history]
            series = {"Price": (xs, ys)}
            for n in (50, 200):
                if len(ys) >= n:
                    series[f"SMA{n}"] = (xs[n - 1:], [sum(ys[i - n + 1:i + 1]) / n for i in range(n - 1, len(ys))])
            ui.line_chart(series, "Closing price & moving averages", "price")
        else:
            st.info("No price history is available.")
    rows = [{"Metric": lbl, "Value": val} for lbl, val in [
        ("Gross margin", pct(m.get("gross_margin"))), ("Operating margin", pct(m.get("operating_margin"))),
        ("ROE", pct(m.get("return_on_equity"))), ("Revenue growth", pct(m.get("revenue_growth"))),
        ("Debt/equity (x)", f"{m['debt_to_equity']:.2f}" if m.get("debt_to_equity") is not None else "N/A"),
        ("Free cash flow", compact_number(m.get("free_cash_flow"))), ("1Y maximum drawdown", pct(m.get("max_drawdown")))]]
    c1, c2 = st.columns([1, 1])
    with c1:
        ui.table(rows)
    with c2:
        st.markdown("**Signals**")
        for s in q.signals or ["Insufficient data to generate signals."]:
            st.markdown(f"- {s}")
    with st.expander("Raw Yahoo Finance data"):
        st.json({k: (v if isinstance(v, (int, float, str, type(None))) else str(v)) for k, v in q.raw.items()})
    st.caption("Scores are descriptive heuristics based on quant_engine.THRESHOLDS, not a valuation model. Missing values are not inferred.")


# ------------------------------------------------------------------ Ban goc
def render_original(orig: OriginalResult | None, history_record: dict | None = None) -> None:
    if orig is None:
        st.info("The upstream report has not been run yet.")
        return
    if orig.error:
        st.error(f"Original implementation failed: {orig.error}")
        return
    ui.section_title("Upstream implementation results",
                     f"Upstream ResearchAgent workflow · model {orig.model} · {orig.total_seconds:.1f}s")
    rating = extract_rating(orig.sections.get("final", ""))
    ui.html(f"<div class='verdict'><div class='rating {ui.rating_class(rating)}'>{ui.esc(rating)}</div>"
            "<div class='txt'><b>Final Consensus Summary</b></div></div>")
    with st.container(border=True):
        st.markdown(ui.clean_md(orig.sections.get("final", "")))
    financial_data = {
        key.strip(): value.strip()
        for line in orig.financial_data.splitlines()
        if ":" in line
        for key, value in [line.split(":", 1)]
    }
    if financial_data and safe_float(financial_data.get("Current Price")) is not None:
        price = safe_float(financial_data.get("Current Price") or financial_data.get("Previous Close"))
        market_cap = safe_float(financial_data.get("Market Cap"))
        pe = safe_float(financial_data.get("Trailing P/E"))
        eps = safe_float(financial_data.get("Trailing EPS"))
        cols = st.columns(4)
        cols[0].metric("Current Price", f"${price:.2f}" if price is not None else "N/A")
        cols[1].metric("Market Cap", compact_number(market_cap, "$"))
        cols[2].metric("P/E Ratio", f"{pe:.2f}" if pe is not None else "N/A")
        cols[3].metric("EPS", f"{eps:.2f}" if eps is not None else "N/A")
    elif orig.financial_data:
        st.warning("Financial data is currently unavailable for this stock.")
    if orig.financial_data:
        with st.expander("Raw upstream financial data"):
            st.code(orig.financial_data, language=None)
    tabs = st.tabs(["Market Outlook", "Value Analysis", "Devil's Advocate", "Original sources", "Feedback"])
    for tab, key in zip(tabs[:3], ("market", "value", "devil")):
        with tab, st.container(border=True):
            st.markdown(ui.clean_md(orig.sections.get(key, "")))
    with tabs[3]:
        for key in ("market", "value", "devil"):
            for i, s in enumerate(orig.sources.get(key, []), 1):
                ui.source_card(i, s["title"] or "Untitled", s["source"], f"section: {key}", s["content"][:350], [])
        st.caption("The original implementation merges each query into one text block and labels the source as DuckDuckGo Search (individual article URLs are not retained).")
    with tabs[4]:
        st.markdown("**Was this analysis helpful?**")
        if history_record is None:
            st.info("Feedback is available for analyses saved in this session's history.")
        elif history_record.get("feedback") is None:
            c1, c2, c3, _ = st.columns([1, 1, 1, 3])
            if c1.button("👍 Upvote", key=f"up_{history_record['date']}", use_container_width=True):
                history_record["feedback"] = "upvoted"
                st.rerun()
            if c2.button("👎 Downvote", key=f"down_{history_record['date']}", use_container_width=True):
                history_record["feedback"] = "downvoted"
                st.rerun()
            if c3.button("⚠️ Report Error", key=f"err_{history_record['date']}", use_container_width=True):
                history_record["feedback"] = "error"
                st.rerun()
        if history_record is not None and history_record.get("feedback") == "downvoted":
            feedback = st.text_area("What could be improved in this analysis?",
                                    value=history_record.get("detailed_feedback") or "",
                                    key=f"text_{history_record['date']}")
            if st.button("Submit Detailed Feedback", key=f"submit_{history_record['date']}"):
                history_record["detailed_feedback"] = feedback
                st.rerun()
        elif history_record is not None and history_record.get("feedback") is not None:
            st.info("Thank you for your feedback on this report.")


# ------------------------------------------------------------------ So sanh
def render_comparison(rows: list[ComparisonRow] | None, orig: OriginalResult | None, imp: PipelineResult | None) -> None:
    if not rows or orig is None or imp is None:
        st.info("Run the full analysis to produce an upstream-versus-extended comparison.")
        return
    wins = sum(1 for r in rows if r.winner == "improved")
    comparable = sum(1 for r in rows if r.winner in ("improved", "original", "tie"))
    ui.section_title("Upstream ↔ Extended comparison", f"Metrics calculated from the two runs · {imp.ticker}")
    ro, ri = extract_rating(orig.sections.get("final", "")), imp.lead.consensus_rating
    ui.kpi_row([("Metrics won by improved version", f"{wins}/{comparable}", "among comparable metrics", "teal"),
                ("Original rating", ro, "Original Final Summary", "slate"),
                ("Improved rating", ri, "Lead Analyst", "blue"),
                ("Agreement", "Hit" if ro == ri else "Different", "Do both versions agree?" if ro == ri else "see both result tabs", "green" if ro == ri else "amber")])
    table = [{"Metric": r.metric, "Original": r.original, "Improved": r.improved, "Note": r.note,
              "_win": {"improved": "Improved", "original": "Original"}.get(r.winner, "")} for r in rows]
    ui.table(table)
    keys = ["Unique sources collected", "Sources with verifiable URLs", "Citations in report"]
    picked = [r for r in rows if r.metric in keys or r.metric.startswith("Evidence-backed risk") or r.metric.startswith("Quantitative metrics")]
    if picked:
        ui.grouped_bar([p.metric for p in picked], {"Original": [p.original_value or 0 for p in picked],
                                                     "Improved": [p.improved_value or 0 for p in picked]},
                       "Data and evidence coverage", "cmp")
    st.warning("This is **one run** and is illustrative only. LLM outputs are non-deterministic; network and cache affect runtime. "
               "For a robust comparison, repeat at least 10 runs, separate cold/warm cache and report median/p95.")


# ------------------------------------------------------------------ Hieu nang
def render_performance(imp: PipelineResult | None, orig: OriginalResult | None) -> None:
    if imp is None and orig is None:
        st.info("No runs yet.")
        return
    ui.section_title("Performance", "Stage durations; parallel stages are measured in wall-clock time")
    if imp:
        ui.kpi_row([("Total (improved)", f"{imp.total_seconds:.1f}s", "wall-clock", "teal"),
                    ("LLM calls", str(imp.llm_calls), "including retries and JSON repair", "violet"),
                    ("RAG mode", imp.rag_mode.upper(), "bm25 | hybrid (FAISS)", "blue"),
                    ("Collection cache", "Hit" if imp.collection_metrics.cache_hit else "Miss", "TTL process-local", "amber")])
        ui.hbar({STAGE_LABELS.get(k, k): v for k, v in imp.timings.items()}, "Stage duration — improved version", "s", "perf_imp")
    if orig and not orig.error:
        names = {"market": "Market (search + RAG)", "value": "Value", "devil": "Devil's Advocate", "final": "Final Summary"}
        ui.hbar({names[k]: v for k, v in orig.timings.items()}, "Step duration — original version (sequential)", "s", "perf_orig")
    if imp and orig and not orig.error:
        ui.grouped_bar(["Total runtime (s)"], {"Original": [orig.total_seconds], "Improved": [imp.total_seconds]}, "Total runtime", "time")
    st.caption("Runtime depends on Yahoo Finance, DuckDuckGo, Gemini, network conditions, first-time embedding downloads and cache. "
               "The 30–40 second target is a benchmark goal, not a guarantee.")
