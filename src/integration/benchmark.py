"""NGUOI 4 — So sanh ban goc va ban cai tien bang so do TINH TU KET QUA THUC cua hai luot chay.

Ca hai ben deu duoc do bang cung ham (dem citation, RCC) de cong bang. Mot luot chay chi mang
tinh minh hoa; muon ket luan can nhieu luot (xem README, muc danh gia).
"""
from __future__ import annotations

from dataclasses import dataclass

from core.models import OriginalResult, PipelineResult
from core.utils import parse_cites, pct
from src.analysis.persona_analysis import risk_dimension_coverage
from src.analysis.persona_prompts import RISK_DIMENSIONS


@dataclass
class ComparisonRow:
    metric: str
    original: str
    improved: str
    winner: str = "na"                  # improved | original | tie | na
    note: str = ""
    original_value: float | None = None
    improved_value: float | None = None


def _winner(o: float | None, i: float | None, higher_better: bool = True) -> str:
    if o is None or i is None:
        return "na"
    if abs(o - i) < 1e-9:
        return "tie"
    return "improved" if (i > o) == higher_better else "original"


def original_stats(orig: OriginalResult) -> dict:
    """So do tu van ban & nguon cua ban goc."""
    texts = [orig.sections.get(k, "") for k in ("market", "value", "devil", "final")]
    total = valid = 0
    max_sources = 0
    for key in ("market", "value", "devil"):
        n_src = len(orig.sources.get(key, []))
        max_sources = max(max_sources, n_src)
        ids = parse_cites(orig.sections.get(key, ""))
        total += len(ids)
        valid += len([i for i in ids if 1 <= i <= n_src])
    blobs = {s["content"] for lst in orig.sources.values() for s in lst}
    urls = {s["source"] for lst in orig.sources.values() for s in lst if s["source"].startswith("http")}
    cov = risk_dimension_coverage(texts, set(range(1, max_sources + 1)))
    fin_fields = sum(1 for line in orig.financial_data.splitlines()
                     if ":" in line and line.split(":", 1)[1].strip() not in ("", "N/A", "None"))
    return {"citations": total, "valid": valid, "docs": len(blobs), "urls": len(urls),
            "rcc": sum(cov.values()), "fin_fields": fin_fields}


def compare(orig: OriginalResult, imp: PipelineResult) -> list[ComparisonRow]:
    o = original_stats(orig)
    audits = list(imp.citation_audit.values())
    i_cites = sum(a.citation_count for a in audits)
    i_valid = sum(round(a.validity_rate * a.citation_count) for a in audits)
    i_urls = sum(1 for d in imp.documents if d.source.startswith("http"))
    i_fin = sum(1 for v in imp.quant.metrics.values() if v is not None)
    o_rate = (o["valid"] / o["citations"]) if o["citations"] else None
    i_rate = (i_valid / i_cites) if i_cites else None
    n_dim = len(RISK_DIMENSIONS)
    ecr = imp.evidence_audit.ecr
    ok_personas = sum(1 for p in imp.personas.values() if p.parsed_ok)
    rcc_i = sum(imp.evidence_audit.risk_dimensions.values())

    def row(metric, ov, iv, higher=True, fmt=lambda x: "N/A" if x is None else f"{x:g}", note=""):
        return ComparisonRow(metric, fmt(ov), fmt(iv), _winner(ov, iv, higher), note, ov, iv)

    rows = [
        row("Total runtime (seconds)", orig.total_seconds, imp.total_seconds, False, lambda x: f"{x:.1f}s",
            "Runs are sequential with the same model; network, cache and API quotas affect runtime."),
        row("Search tiers", 3, 4, True, note="The improved version adds a Deep Dive reports/PDF tier."),
        row("Unique sources collected", o["docs"], imp.collection_metrics.unique_count, True,
            note="Original: each query is merged into one text block; improved: individual documents after deduplication."),
        row("Sources with verifiable URLs", o["urls"], i_urls, True, note="The original version only labels sources as 'DuckDuckGo Search'."),
        row("Citations in report", o["citations"], i_cites, True),
        row("Valid citation rate", o_rate, i_rate, True, lambda x: "N/A" if x is None else pct(x),
            "Checks citation IDs only; does not establish semantic support."),
        row(f"Evidence-backed risk dimensions (/{n_dim})", o["rcc"], rcc_i, True),
        ComparisonRow("ECR (FACT claims with source-matched quotes)", "Not applicable",
                      "N/A" if ecr is None else pct(ecr), "na" if ecr is None else "improved",
                      "The original version does not produce structured claims, so this metric cannot be audited.", None, ecr),
        row("Quantitative metrics available", o["fin_fields"], i_fin, True,
            note="The improved version adds margins, ROE, growth, volatility and drawdown."),
        ComparisonRow("Structured outputs (JSON)", "0/4", f"{ok_personas}/3 persona", "improved" if ok_personas else "na"),
        row("LLM calls", 4, imp.llm_calls, False, note="The improved count includes retries and JSON repair."),
    ]
    return rows
