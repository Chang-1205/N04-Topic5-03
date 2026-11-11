"""NGUOI 4 — Orchestrator: dieu phoi toan bo pipeline cai tien.

DATA ∥ QUANT → RAG (1 index, truy van rieng/persona) → 3 PERSONA ∥ → kiem toan bang chung → LEAD.

Moi phu thuoc co the tiem (``llm``, ``collector``, ``quant_fetcher``) de test offline.
Callback ``progress(stage, label, fraction)`` luon duoc goi tu luong chinh (an toan cho Streamlit).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from config.settings import Settings, settings as default_settings
from core.llm import LLMCounter, build_llm
from core.logger import get_logger
from core.models import (CitationAudit, EvidenceAudit, PERSONA_KEYS, PipelineResult, QuantResult)
from core.timing import StageTimer
from src.analysis.persona_analysis import audit_evidence, run_lead, run_personas
from src.analysis.persona_prompts import PERSONAS
from src.data.search_strategy import collect_research
from src.integration.quant_engine import calculate_metrics, fetch_market_data, format_for_llm
from src.rag.rag_engine import DynamicRAG, audit_citations

log = get_logger(__name__)
ProgressFn = Callable[[str, str, float], None]

STAGE_LABELS = {
    "data_and_quant": "Data acquisition ∥ quantitative data",
    "rag": "Build RAG index & retrieve passages",
    "personas": "Market and Value, then Devil's Advocate cross-debate",
    "evidence_audit": "Evidence audit",
    "lead": "Lead Analyst synthesis",
}


def compute_confidence(audit: EvidenceAudit, quant: QuantResult, n_docs: int) -> float:
    """Diem 0–100 phan anh CHAT LUONG BANG CHUNG cua luot chay (khong phai xac suat dung/sai cua rating)."""
    ecr = audit.ecr if audit.ecr is not None else 0.3
    score = (35 * ecr + 15 * audit.citation_validity + 20 * min(1.0, n_docs / 10)
             + 15 * audit.rcc + 15 * (1.0 if quant.overall_score is not None else 0.0))
    return round(score, 1)


def reconcile(rating: str, quant: QuantResult, audit: EvidenceAudit) -> list[str]:
    """Canh bao khi ket luan LLM lech tin hieu dinh luong hoac bang chung yeu."""
    out: list[str] = []
    q = quant.overall_score
    if q is not None and rating == "Bullish" and q < 40:
        out.append(f"Lead Analyst selected Bullish, but the quantitative score is low ({q}/100); review the conclusion.")
    if q is not None and rating == "Bearish" and q > 70:
        out.append(f"Lead Analyst selected Bearish, but the quantitative score is high ({q}/100); review the conclusion.")
    if audit.claims_verifiable and (audit.ecr or 0) < 0.5:
        out.append(f"Only {audit.claims_supported}/{audit.claims_verifiable} FACT claims were verified by source quotes; confidence should be reduced.")
    return out


def run_improved_analysis(company: str, ticker: str, api_key: str | None = None, model: str | None = None, *,
                          llm=None, collector=None, quant_fetcher=None, progress: ProgressFn | None = None,
                          cfg: Settings | None = None) -> PipelineResult:
    cfg = cfg or default_settings
    ticker = ticker.upper().strip()
    notify = progress or (lambda *_: None)
    timer, counter = StageTimer(), LLMCounter()
    warnings: list[str] = []
    model_name = model or cfg.gemini_model
    if llm is None:
        llm = build_llm(api_key or cfg.google_api_key, model_name)
    collector = collector or collect_research
    quant_fetcher = quant_fetcher or fetch_market_data

    # 1) DATA ∥ QUANT
    notify("data_and_quant", STAGE_LABELS["data_and_quant"], 0.05)
    with timer.stage("data_and_quant"), ThreadPoolExecutor(max_workers=2) as pool:
        f_data = pool.submit(collector, company, ticker)
        f_quant = pool.submit(quant_fetcher, ticker)
        research = f_data.result()
        try:
            raw, history = f_quant.result()
        except Exception as exc:  # noqa: BLE001 — quant la nguon phu, fail-soft
            log.warning("Quantitative data retrieval failed: %s", exc)
            raw, history = {}, []
            warnings.append(f"Unable to retrieve market data ({type(exc).__name__}).")
    quant = calculate_metrics(raw, history)
    if not quant.available:
        warnings.append("Financial data is unavailable (Yahoo Finance); the analysis will rely on web research only.")
    if not research.documents:
        warnings.append("No web research documents were collected; personas will not have source passages to cite.")
    warnings += [f"Search tier '{t}' failed: {e}" for t, e in research.metrics.errors.items()]

    # 2) RAG
    notify("rag", STAGE_LABELS["rag"], 0.35)
    with timer.stage("rag"):
        rag = DynamicRAG(research.documents, use_local_embeddings=cfg.use_local_embeddings,
                         embedding_model=cfg.embedding_model)
        queries = {k: PERSONAS[k].retrieval_query(company, ticker) for k in PERSONA_KEYS}
        per_persona = rag.multi_context(queries, cfg.retrieval_top_k)
    retrieved = {k: v[0] for k, v in per_persona.items()}
    contexts = {k: v[1] for k, v in per_persona.items()}
    financial_text, quant_summary = format_for_llm(quant)

    # 3) PERSONAS ∥
    notify("personas", STAGE_LABELS["personas"], 0.45)
    with timer.stage("personas"):
        personas, debate = run_personas(llm, contexts, financial_text, counter=counter, mode=cfg.debate_mode)
    failed = [k for k, p in personas.items() if not p.parsed_ok and not p.thesis]
    if len(failed) == len(personas):
        raise RuntimeError("All three personas failed: " + "; ".join(p.error for p in personas.values() if p.error))
    warnings += [f"Persona '{k}' did not return valid JSON: {personas[k].error}" for k in personas
                 if not personas[k].parsed_ok and personas[k].error]

    # 4) KIEM TOAN
    notify("evidence_audit", STAGE_LABELS["evidence_audit"], 0.8)
    with timer.stage("evidence_audit"):
        evidence = audit_evidence(personas, retrieved)
        citation_audit: dict[str, CitationAudit] = {
            k: audit_citations(" ".join([p.thesis, *p.risks, *[c.text + "".join(f"[{i}]" for i in c.evidence_ids) for c in p.claims]]),
                               retrieved.get(k, [])) for k, p in personas.items()}

    # 5) LEAD
    notify("lead", STAGE_LABELS["lead"], 0.88)
    with timer.stage("lead"):
        lead = run_lead(llm, personas, debate, evidence, financial_text, quant_summary, counter=counter)
    if not lead.parsed_ok and lead.error:
        warnings.append(f"Lead Analyst: {lead.error}")
    warnings += reconcile(lead.consensus_rating, quant, evidence)
    notify("done", "Completed", 1.0)

    return PipelineResult(
        company=company, ticker=ticker, model=model_name, quant=quant, personas=personas, debate=debate,
        lead=lead, documents=research.documents, collection_metrics=research.metrics, retrieved=retrieved,
        citation_audit=citation_audit, evidence_audit=evidence,
        confidence_score=compute_confidence(evidence, quant, len(research.documents)),
        warnings=warnings, timings={k: round(v, 3) for k, v in timer.stages.items()},
        total_seconds=round(timer.total, 3), rag_mode=rag.mode, llm_calls=counter.calls)
