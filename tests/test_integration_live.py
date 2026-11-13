"""Test + demo REAL-TIME cho module INTEGRATION (Quant Engine + Orchestrator).

Mot file, hai cach dung:

1) Kiem thu tu dong (offline, khong can mang/API key):
       pytest tests/test_integration_live.py -q

2) Chay demo khi thuyet trinh - in ket qua tung buoc NGAY KHI no xuat hien:
       python tests/test_integration_live.py NVDA                  # kich ban mo phong, co do tre nhin thay duoc
       python tests/test_integration_live.py NVDA --quant-only     # du lieu Yahoo THAT, khong can API key
       python tests/test_integration_live.py NVDA --live --key AIza...   # toan bo pipeline THAT
   (hoac dat GOOGLE_API_KEY trong .env / bien moi truong thay cho --key)

Tuy chon: --delay GIAY  do tre moi lan goi mo hinh trong che do mo phong (mac dinh 0.8)
          --no-color    tat mau ANSI
"""
from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # cho phep chay truc tiep: python tests/test_integration_live.py
    sys.path.insert(0, ROOT)

from core.models import CollectionResult, QuantResult  # noqa: E402
from src.integration import quant_engine  # noqa: E402
from src.integration.orchestrator import (PipelineEvent, run_improved_analysis,  # noqa: E402
                                           stream_analysis)
from src.integration.quant_engine import (SCORE_LABELS, calculate_metrics, price_stats,  # noqa: E402
                                          run_quant)
from tests.fakes import FakeLLM, fake_collector, fake_quant  # noqa: E402

STAGES = ["data_and_quant", "rag", "personas", "evidence_audit", "lead"]


# ======================================================================
# Cong cu gia co do tre (de nguoi xem thay ro tung buoc dang chay)
# ======================================================================
class SlowFakeLLM(FakeLLM):
    def __init__(self, delay: float = 0.0, **kw):
        super().__init__(**kw)
        self.delay = delay

    def invoke(self, prompt):
        time.sleep(self.delay)
        return super().invoke(prompt)


def slow_collector(delay: float):
    def collect(company, ticker):
        time.sleep(delay * 1.5)
        return fake_collector(company, ticker)
    return collect


def slow_quant(delay: float):
    def fetch(ticker):
        time.sleep(delay)
        return fake_quant(ticker)
    return fetch


# ======================================================================
# PHAN 1 - PYTEST (offline)
# ======================================================================
def test_quant_on_step_streams_every_stage_in_order():
    steps = []
    q = run_quant("nvda", on_step=lambda s, m, d: steps.append(s), fetcher=fake_quant)
    assert steps[0] == "fetch" and steps[1] == "price_stats"
    assert [s for s in steps if s.startswith("score:")] == [f"score:{k}" for k in SCORE_LABELS]
    assert steps.index("overall") > max(i for i, s in enumerate(steps) if s.startswith("score:"))
    assert steps.count("signal") == len(q.signals) and q.overall_score is not None


def test_quant_callback_errors_never_break_the_analysis():
    def boom(*_):
        raise RuntimeError("UI crashed")
    q = calculate_metrics({"trailingPE": 20, "grossMargins": 0.5, "revenueGrowth": 0.1}, [], on_step=boom)
    assert q.scorecard["valuation"] is not None and q.overall_score is not None


def test_quant_tolerates_undated_and_dirty_history():
    dirty = [("d0", 100.0), ("d1", None), ("d2", -5), ("d3", float("nan")), ("d4", 101.0)]
    assert price_stats(dirty)["max_drawdown"] == 0.0
    assert price_stats([])["volatility"] is None
    shuffled = [("2025-01-03", 110.0), ("2025-01-01", 100.0)]
    assert quant_engine._clean_history(shuffled) == [("2025-01-01", 100.0), ("2025-01-03", 110.0)]  # sap theo ngay
    mixed = [("2025-01-03", 110.0), ("bad", 1.0)]
    assert quant_engine._clean_history(mixed) == [("2025-01-03", 110.0), ("bad", 1.0)]               # giu thu tu


def test_quant_failed_fetch_returns_empty_result_not_exception():
    def broken(ticker):
        raise ConnectionError("offline")
    steps = []
    q = run_quant("NVDA", on_step=lambda s, m, d: steps.append(s), fetcher=broken)
    assert isinstance(q, QuantResult) and not q.available and steps == ["fetch_error"]


def test_market_data_cache_second_call_does_not_hit_network(monkeypatch, tmp_path):
    monkeypatch.setenv("QUANT_CACHE_DIR", str(tmp_path))
    calls = []

    def fake_fetch(ticker, period=None, on_step=None):
        calls.append(ticker)
        return {"trailingPE": 20.0, "longName": "Demo Inc"}, [("2025-01-01", 10.0), ("2025-01-02", 11.0)]

    monkeypatch.setattr(quant_engine, "fetch_market_data", fake_fetch)
    steps = []
    first = quant_engine.fetch_market_data_cached("demo", on_step=lambda s, m, d: steps.append(s))
    second = quant_engine.fetch_market_data_cached("DEMO", on_step=lambda s, m, d: steps.append(s))
    assert calls == ["DEMO"] and steps == ["cache"]
    assert first[0] == second[0] and second[1] == [("2025-01-01", 10.0), ("2025-01-02", 11.0)]


def test_stream_emits_events_in_stage_order_and_ends_with_result():
    events = list(stream_analysis("NVIDIA", "nvda", llm=FakeLLM(), collector=fake_collector,
                                  quant_fetcher=fake_quant))
    assert events[-1].kind == "result" and events[-1].data.ticker == "NVDA"
    starts = [e.stage for e in events if e.kind == "stage_start"]
    dones = [e.stage for e in events if e.kind == "stage_done"]
    assert starts == dones == STAGES
    order = [e.stage for e in events if e.kind in ("stage_start", "stage_done")]
    assert order == [s for stage in STAGES for s in (stage, stage)]          # start/done xen ke dung thu tu
    assert all(a.elapsed <= b.elapsed for a, b in zip(events, events[1:-1]))  # thoi gian don dieu


def test_partial_results_are_available_before_the_pipeline_finishes():
    seen = {}
    for e in stream_analysis("NVIDIA", "NVDA", llm=FakeLLM(), collector=fake_collector, quant_fetcher=fake_quant):
        if e.kind == "stage_done":
            seen[e.stage] = e.data
        if e.kind == "stage_done" and e.stage == "data_and_quant":
            assert "lead" not in seen and e.data["quant"].overall_score is not None
            assert len(e.data["research"].documents) == 4
        if e.kind == "stage_done" and e.stage == "personas":
            assert set(e.data["personas"]) == {"market", "value", "devil"} and e.data["debate"]
    assert seen["lead"]["lead"].consensus_rating == "Neutral with Caution"


def test_llm_progress_is_reported_per_persona_and_lead():
    events = list(stream_analysis("NVIDIA", "NVDA", llm=FakeLLM(), collector=fake_collector, quant_fetcher=fake_quant))
    llm = [e.data for e in events if e.source == "llm"]
    for role in ("market", "value", "devil", "lead"):
        phases = [d["phase"] for d in llm if d["role"] == role]
        assert phases == ["start", "done"], (role, phases)
    done_lines = [e.message for e in events if e.source == "llm" and e.data["phase"] == "done"]
    assert any("AI demand is strong" in m for m in done_lines)               # co xem truoc luan diem


def test_events_really_arrive_while_pipeline_is_still_running():
    """Chung minh tinh real-time: event dau den truoc khi pipeline ket thuc (khong bi gom lai)."""
    t0 = time.perf_counter()
    arrival = []
    for e in stream_analysis("NVIDIA", "NVDA", llm=SlowFakeLLM(0.15), collector=fake_collector,
                             quant_fetcher=fake_quant):
        arrival.append((time.perf_counter() - t0, e))
    first_llm_done = min(t for t, e in arrival if e.source == "llm" and e.data["phase"] == "done")
    finished = arrival[-1][0]
    assert finished > 0.4 and first_llm_done < finished - 0.1


def test_run_improved_analysis_keeps_progress_and_adds_on_event():
    stages, kinds = [], []
    res = run_improved_analysis("NVIDIA", "nvda", llm=FakeLLM(), collector=fake_collector, quant_fetcher=fake_quant,
                                progress=lambda s, l, f: stages.append((s, f)), on_event=lambda e: kinds.append(e.kind))
    assert [s for s, _ in stages] == STAGES + ["done"]
    assert [f for _, f in stages] == sorted(f for _, f in stages) and stages[-1][1] == 1.0
    assert "step" in kinds and kinds[-1] == "result" and res.llm_calls == 4


def test_pipeline_errors_and_failures_surface_correctly():
    import pytest
    with pytest.raises(ValueError):
        run_improved_analysis("X", "  ", llm=FakeLLM(), collector=fake_collector, quant_fetcher=fake_quant)

    class Dead:
        def invoke(self, prompt):
            raise ValueError("invalid api key")
    with pytest.raises(RuntimeError, match="invalid api key"):
        run_improved_analysis("X", "X", llm=Dead(), collector=fake_collector, quant_fetcher=fake_quant)

    def broken_collector(c, t):
        raise TimeoutError("search down")
    def broken_quant(t):
        raise RuntimeError("yahoo down")
    res = run_improved_analysis("X", "X", llm=FakeLLM(), collector=broken_collector, quant_fetcher=broken_quant)
    assert any("Web research failed" in w for w in res.warnings) and any("market data" in w for w in res.warnings)
    assert isinstance(res.quant, QuantResult) and not res.quant.available
    assert isinstance(CollectionResult(), CollectionResult)


def test_lead_receives_quant_summary_and_financial_text_in_correct_order():
    llm = FakeLLM()
    run_improved_analysis("NVIDIA", "NVDA", llm=llm, collector=fake_collector, quant_fetcher=fake_quant)
    lead_prompt = next(p for p in llm.prompts if "<<ROLE=lead>>" in p)
    assert "Valuation=" in lead_prompt and "overall=" in lead_prompt          # quant_summary
    assert "Company: NVIDIA Corporation" in lead_prompt                        # financial_text


def test_lead_prompt_carries_data_quality_note_and_no_invention_rule():
    from core.models import CollectionMetrics, CollectionResult
    llm = FakeLLM()
    def partial_collector(company, ticker):
        base = fake_collector(company, ticker)
        return CollectionResult(base.documents, CollectionMetrics(
            raw_count=4, unique_count=4, tier_counts={"Official News & Analysis": 4},
            errors={"Deep Dive Reports": "no results"}))
    res = run_improved_analysis("NVIDIA", "NVDA", llm=llm, collector=partial_collector, quant_fetcher=fake_quant)
    lead_prompt = next(p for p in llm.prompts if "<<ROLE=lead>>" in p)
    assert "DATA QUALITY" in lead_prompt and "Deep Dive Reports" in lead_prompt
    assert "Do not infer trends" in lead_prompt and "not real-time" in lead_prompt
    persona_prompt = next(p for p in llm.prompts if "<<ROLE=market>>" in p)
    assert "DATA QUALITY" not in persona_prompt                      # chi Lead nhan ghi chu nay
    assert any("Deep Dive Reports" in w for w in res.warnings)       # tang loi hien thanh canh bao
    assert any("days old" in w for w in res.warnings)                # nguon 2026-05-01 qua cu


def test_data_quality_note_handles_undated_and_empty_sources():
    from datetime import date
    from core.models import CollectionResult
    from src.integration.orchestrator import build_data_quality_note
    note, warns = build_data_quality_note(CollectionResult(), QuantResult(), today=date(2026, 11, 12))
    assert "unavailable for all 0 documents" in note and "unknown" in note and warns == []
    docs = fake_collector("N", "NVDA").documents
    docs[0].published = "N/A"
    note, _ = build_data_quality_note(CollectionResult(docs), QuantResult(), today=date(2026, 5, 10))
    assert "1 of 4 documents have no date" in note and "9 days ago" in note


def test_reconcile_flags_rating_that_contradicts_quant_signals():
    from core.models import EvidenceAudit
    from src.integration.orchestrator import reconcile
    q = calculate_metrics({"freeCashflow": -5e9, "trailingPE": 15, "grossMargins": 0.5, "revenueGrowth": 0.2},
                          [(f"2025-01-{i % 28 + 1:02d}", 100.0) for i in range(5)])
    q.metrics["price_vs_sma200"] = -0.133
    warns = reconcile("Bullish", q, EvidenceAudit(ecr=1.0))
    assert any("free cash flow is negative" in w for w in warns) and any("13% below" in w for w in warns)
    assert not any("free cash flow" in w for w in reconcile("Neutral with Caution", q, EvidenceAudit(ecr=1.0)))


def test_financial_text_states_price_date():
    q = run_quant("NVDA", fetcher=lambda t: ({"trailingPE": 20, "grossMargins": .5}, [("2026-11-11", 100.0)] * 3))
    assert "Price as of: 2026-11-11 daily close" in quant_engine.format_for_llm(q)[0]


# ======================================================================
# PHAN 2 - DEMO CLI REAL-TIME
# ======================================================================
class Style:
    def __init__(self, enabled: bool) -> None:
        self.on = enabled

    def c(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.on else text


SOURCE_COLORS = {"quant": "36", "data": "34", "rag": "35", "llm": "33", "": "37"}


def _bar(value: float | None, width: int = 20) -> str:
    if value is None:
        return "." * width + "  n/a"
    filled = round(width * value / 100)
    return "#" * filled + "-" * (width - filled) + f"  {value:5.1f}"


def print_event(ev: PipelineEvent, st: Style) -> None:
    color = {"stage_start": "1;32", "stage_done": "32", "warning": "1;33", "error": "1;31",
             "done": "1;32"}.get(ev.kind, SOURCE_COLORS.get(ev.source, "37"))
    if ev.kind == "stage_start":
        print()
    print(st.c(ev.line(), color), flush=True)


def print_summary(res, st: Style) -> None:
    print("\n" + st.c("=" * 72, "1"))
    print(st.c(f" {res.company} ({res.ticker})  -  {res.lead.consensus_rating}", "1;32"))
    print(st.c("=" * 72, "1"))
    if res.lead.summary:
        print(res.lead.summary)
    print("\nQuant scorecard")
    for key, label in SCORE_LABELS.items():
        print(f"  {label:<16} {_bar(res.quant.scorecard.get(key))}")
    print(f"  {'OVERALL':<16} {_bar(res.quant.overall_score)}")
    print(f"\nEvidence confidence (heuristic): {res.confidence_score:.1f}/100 | "
          f"ECR {res.evidence_audit.ecr if res.evidence_audit.ecr is not None else 'n/a'} | "
          f"RCC {res.evidence_audit.rcc:.2f} | model calls {res.llm_calls} | RAG {res.rag_mode}")
    print("Timings: " + ", ".join(f"{k} {v:.1f}s" for k, v in res.timings.items()) + f" | total {res.total_seconds:.1f}s")
    for w in res.warnings:
        print(st.c(f"  ! {w}", "33"))


def demo_quant_only(ticker: str, st: Style) -> int:
    print(st.c(f"Quant Engine - live Yahoo Finance data for {ticker}\n", "1"))
    t0 = time.perf_counter()

    def on_step(step: str, message: str, _data) -> None:
        color = "33" if step == "signal" else "1;32" if step == "overall" else "36"
        print(st.c(f"[{time.perf_counter() - t0:6.1f}s] {message}", color), flush=True)

    q = run_quant(ticker, on_step=on_step, use_cache=True)
    if not q.available:
        print(st.c("No market data returned (offline or ticker not found).", "1;31"))
        return 1
    print("\nScorecard")
    for key, label in SCORE_LABELS.items():
        print(f"  {label:<16} {_bar(q.scorecard.get(key))}")
    print(f"  {'OVERALL':<16} {_bar(q.overall_score)}")
    return 0


def demo_pipeline(args, st: Style) -> int:
    if args.live:
        api_key = args.key or os.environ.get("GOOGLE_API_KEY", "")
        if not api_key:
            print(st.c("--live requires a Gemini key: use --key or set GOOGLE_API_KEY.", "1;31"))
            return 2
        kwargs = dict(api_key=api_key, model=args.model)
        company = args.company or args.ticker
        print(st.c(f"LIVE pipeline for {args.ticker} (real Yahoo Finance, web search, Gemini)", "1"))
    else:
        kwargs = dict(llm=SlowFakeLLM(args.delay), collector=slow_collector(args.delay),
                      quant_fetcher=slow_quant(args.delay / 2))
        company = args.company or "NVIDIA"
        print(st.c(f"SIMULATED pipeline for {args.ticker} (no network - fixture data, "
                   f"{args.delay:.1f}s per model call)", "1"))
    result = None
    for ev in stream_analysis(company, args.ticker, **kwargs):
        if ev.kind == "result":
            result = ev.data
        elif ev.kind == "error":
            print_event(ev, st)
            return 1
        else:
            print_event(ev, st)
    print_summary(result, st)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker", nargs="?", default="NVDA")
    ap.add_argument("--company", help="ten cong ty (mac dinh: ticker / NVIDIA o che do mo phong)")
    ap.add_argument("--live", action="store_true", help="chay pipeline THAT (Yahoo + web + Gemini)")
    ap.add_argument("--quant-only", action="store_true", help="chi Quant Engine voi du lieu Yahoo that")
    ap.add_argument("--key", help="Gemini API key (hoac GOOGLE_API_KEY)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--delay", type=float, default=0.8)
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)
    args.ticker = args.ticker.strip().upper()
    if os.name == "nt":
        os.system("")  # bat ANSI tren Windows 10+
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    st = Style(sys.stdout.isatty() and not args.no_color)
    return demo_quant_only(args.ticker, st) if args.quant_only else demo_pipeline(args, st)


if __name__ == "__main__":
    sys.exit(main())