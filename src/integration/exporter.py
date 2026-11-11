"""Export the improved research result as Markdown or JSON."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime

from core.models import OriginalResult, PERSONA_TITLES, PipelineResult
from core.utils import compact_number, pct


def to_json(result: PipelineResult) -> str:
    return json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str)


def _format_metric(key: str, value: float | None, currency: str) -> str:
    if value is None:
        return "N/A"
    if key in {
        "revenue_growth", "gross_margin", "operating_margin", "profit_margin",
        "return_on_equity", "return_1y", "volatility", "max_drawdown", "price_vs_sma200",
    }:
        return pct(value)
    if key in {"market_cap", "free_cash_flow"}:
        return f"{currency} {compact_number(value)}"
    if key in {"current_price", "sma50", "sma200"}:
        return f"{currency} {value:,.2f}"
    if key == "trailing_eps":
        return f"{currency} {value:,.2f}"
    if key in {"trailing_pe", "forward_pe", "debt_to_equity"}:
        return f"{value:,.2f}x"
    return f"{value:,.2f}"


def to_markdown(r: PipelineResult, original: OriginalResult | None = None) -> str:
    lines = [
        f"# Equity research report: {r.company} ({r.ticker})",
        f"*Generated {datetime.now():%Y-%m-%d %H:%M} · model `{r.model}` · research and educational use only; not investment advice*",
        "",
        f"## Consensus rating: **{r.lead.consensus_rating}**",
        r.lead.summary or "No synthesized summary is available.",
        "",
    ]
    if r.lead.rationale:
        lines += ["### Rating rationale", r.lead.rationale, ""]
    if r.lead.key_risks:
        lines += ["### Key risks", *[f"- {item}" for item in r.lead.key_risks], ""]
    if r.lead.unresolved_questions:
        lines += ["### Unresolved questions", *[f"- {item}" for item in r.lead.unresolved_questions], ""]

    q = r.quant
    metric_labels = {
        "current_price": "Current price", "market_cap": "Market capitalization",
        "trailing_pe": "Trailing P/E", "forward_pe": "Forward P/E", "trailing_eps": "Trailing EPS",
        "revenue_growth": "Revenue growth", "gross_margin": "Gross margin",
        "operating_margin": "Operating margin", "profit_margin": "Profit margin",
        "debt_to_equity": "Debt to equity", "return_on_equity": "Return on equity",
        "free_cash_flow": "Free cash flow", "return_1y": "1-year return",
        "volatility": "Annualized volatility", "max_drawdown": "1-year maximum drawdown",
        "sma50": "50-day moving average", "sma200": "200-day moving average",
        "price_vs_sma200": "Price vs. 200-day moving average",
    }
    lines += [
        "## Quantitative analysis",
        f"Overall score: {q.overall_score if q.overall_score is not None else 'N/A'}/100",
        "",
        "| Metric | Value |",
        "|---|---:|",
        *[f"| {label} | {_format_metric(key, q.metrics.get(key), q.currency)} |"
          for key, label in metric_labels.items()],
        "",
        "### Scorecard (heuristic, 0-100)",
        *[f"- {key.title()}: {value if value is not None else 'N/A'}"
          for key, value in q.scorecard.items()],
        "",
    ]
    if q.signals:
        lines += ["### Quantitative signals", *[f"- {signal}" for signal in q.signals], ""]

    for key, title in PERSONA_TITLES.items():
        persona = r.personas[key]
        lines += [f"## {title}", persona.thesis or "No analysis returned.", ""]
        for claim in persona.claims:
            citations = " ".join(f"[{i}]" for i in claim.evidence_ids)
            lines.append(f"- **{claim.id} · {claim.type}** {claim.text} {citations}".rstrip())
            if claim.quote:
                lines.append(f"  > Source quote: “{claim.quote}”")
        if persona.risks:
            lines += ["", "Key risks:", *[f"- {risk}" for risk in persona.risks]]
        lines.append("")

    if r.debate:
        lines += ["## Cross-examination and counterarguments", ""]
        for item in r.debate:
            citations = " ".join(f"[{i}]" for i in item.evidence_ids)
            target = f"{item.target_persona} · {item.target_claim_id}"
            lines.append(f"- **{target} ({item.severity})** {item.counter_argument} {citations}".rstrip())
        lines.append("")

    audit = r.evidence_audit
    collection = r.collection_metrics
    lines += [
        "## Evidence and data-quality audit",
        f"- Evidence Coverage Rate (ECR): {pct(audit.ecr) if audit.ecr is not None else 'N/A'} "
        f"({audit.claims_supported}/{audit.claims_verifiable} verified FACT claims)",
        f"- Risk Coverage (RCC): {sum(audit.risk_dimensions.values())}/{len(audit.risk_dimensions) or 5}",
        f"- Citation validity: {pct(audit.citation_validity)}",
        f"- Evidence confidence heuristic: {r.confidence_score}/100 (not a probability that the rating is correct)",
        f"- Documents: {collection.unique_count} unique from {collection.raw_count} search results",
        f"- Duplicate rate: {pct(collection.duplicate_rate)} "
        f"({collection.duplicate_count} exact; {collection.near_duplicate_count} near duplicates)",
        "",
    ]
    if collection.tier_counts:
        lines += ["### Search results by tier", *[
            f"- {tier}: {count}" for tier, count in collection.tier_counts.items()
        ], ""]
    if r.warnings:
        lines += ["### Data and analysis warnings", *[f"- {warning}" for warning in r.warnings], ""]

    lines += [
        "## Sources",
        *[f"{i}. [{doc.title}]({doc.source}) — {doc.tier} · {doc.published} · {doc.domain}"
          for i, doc in enumerate(r.documents, 1)],
        "",
    ]
    if original and not original.error:
        lines += ["## Appendix: original implementation", original.sections.get("final", ""), ""]
    lines += [
        f"*Total runtime: {r.total_seconds:.1f}s · LLM calls: {r.llm_calls} · Retrieval mode: {r.rag_mode}*"
    ]
    return "\n".join(lines)
