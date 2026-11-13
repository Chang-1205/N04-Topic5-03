"""NGUOI 4 - Orchestrator: dieu phoi toan bo pipeline va phat ket qua THEO THOI GIAN THUC.

    DATA ∥ QUANT -> RAG -> 3 PERSONA (+ phan bien cheo) -> kiem toan bang chung -> LEAD

Hai cach dung:

1. ``stream_analysis(...)`` - generator. Moi buoc xong la yield ngay mot ``PipelineEvent``;
   ket qua cuoi la event ``result``. Phu hop de in ra terminal hoac cap nhat Streamlit
   (``for ev in stream_analysis(...): placeholder.write(ev.line())``).
2. ``run_improved_analysis(...)`` - ham chan, giu nguyen chu ky cu. Co them ``on_event`` de nhan
   event; ``progress(stage, label, fraction)`` van duoc goi o dau moi giai doan va khi xong.

Pipeline chay trong luong nen; moi event di qua mot queue va duoc chuyen cho nguoi goi tren
LUONG CHINH, nen callback an toan voi Streamlit (khong goi st.* tu luong phu).

Moi phu thuoc co the tiem (``llm``, ``collector``, ``quant_fetcher``) de test offline.
"""
from __future__ import annotations

import queue
import re
import threading
import time
import dataclasses
from src.integration.company_resolver import resolve_company, distinctive_tokens
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from dataclasses import dataclass
from typing import Any, Callable

from config.settings import Settings, settings as default_settings
from core.llm import LLMCounter, build_llm
from core.logger import get_logger
from core.models import (CitationAudit, CollectionMetrics, CollectionResult, EvidenceAudit,
                         PERSONA_KEYS, PERSONA_TITLES, PipelineResult, QuantResult)
from core.timing import StageTimer
from core.utils import clean_text, truncate
from src.analysis.persona_analysis import audit_evidence, parse_json_object, run_lead, run_personas
from src.analysis.persona_prompts import PERSONAS
from src.data.search_strategy import collect_research
from src.integration.quant_engine import calculate_metrics, fetch_market_data_cached, format_for_llm
from src.rag.rag_engine import DynamicRAG, audit_citations

log = get_logger(__name__)

ProgressFn = Callable[[str, str, float], None]
EventFn = Callable[["PipelineEvent"], None]

STAGE_LABELS = {
    "data_and_quant": "Data acquisition ∥ quantitative data",
    "rag": "Build RAG index & retrieve passages",
    "personas": "Market and Value, then Devil's Advocate cross-debate",
    "evidence_audit": "Evidence audit",
    "lead": "Lead Analyst synthesis",
}
# Phan tram tien do tai thoi diem BAT DAU moi giai doan.
STAGE_START_FRACTION = {"data_and_quant": 0.05, "rag": 0.35, "personas": 0.45,
                        "evidence_audit": 0.80, "lead": 0.88}
_ROLE_TITLES = {**PERSONA_TITLES, "lead": "Lead Analyst"}
_ROLE_RE = re.compile(r"<<ROLE=(\w+)>>")


# ------------------------------------------------------------------ su kien
@dataclass
class PipelineEvent:
    """Mot su kien real-time.

    kind:
      stage_start | step | stage_done | warning | done | result | error
    ``data`` mang payload cho giao dien: o ``stage_done`` la ket qua tung phan
    (QuantResult, CollectionResult, personas, EvidenceAudit, LeadReport...); o ``result`` la
    PipelineResult; o ``error`` la chinh exception.
    """
    kind: str
    stage: str = ""
    label: str = ""
    message: str = ""
    fraction: float = 0.0
    elapsed: float = 0.0          # giay ke tu luc bat dau pipeline
    data: Any = None
    source: str = ""              # quant | data | rag | llm | audit | lead | ...

    def line(self) -> str:
        """Mot dong van ban san sang in ra man hinh."""
        tag = f"[{self.source}] " if self.source else ""
        if self.kind == "stage_start":
            body = f">> {self.label}"
        elif self.kind == "stage_done":
            body = f"OK {self.label}: {self.message}" if self.message else f"OK {self.label}"
        elif self.kind == "warning":
            body = f"!! {self.message}"
        elif self.kind == "error":
            body = f"XX {self.message}"
        else:
            body = self.message
        return f"[{self.elapsed:6.1f}s] {tag}{body}"


# ------------------------------------------------------------------ LLM quan sat duoc
class _ObservedLLM:
    """Boc LLM de bao ngay khi tung persona/Lead bat dau va xong, khong sua module phan tich."""

    def __init__(self, llm, emit: Callable[..., None]) -> None:
        self._llm = llm
        self._emit = emit
        self.stage = "personas"

    def __getattr__(self, name: str):
        return getattr(self._llm, name)

    @staticmethod
    def _role(prompt: str) -> str:
        if "Convert the following content into ONE valid JSON" in prompt:
            return "repair"
        match = _ROLE_RE.search(prompt)
        return match.group(1) if match else "llm"

    @staticmethod
    def _preview(role: str, text: str) -> str:
        data = parse_json_object(text)
        if data:
            if role == "lead":
                head = f"{data.get('consensus_rating', 'N/A')}: {data.get('summary', '')}"
                return truncate(head, 170)
            if data.get("thesis"):
                return truncate(str(data["thesis"]), 170)
        return truncate(clean_text(text), 170)

    def invoke(self, prompt, *args, **kwargs):
        role = self._role(str(prompt))
        title = "JSON repair" if role == "repair" else _ROLE_TITLES.get(role, role)
        self._emit("step", self.stage, f"{title}: calling the model...", source="llm",
                   data={"role": role, "phase": "start"})
        started = time.perf_counter()
        try:
            response = self._llm.invoke(prompt, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self._emit("step", self.stage, f"{title}: model error - {type(exc).__name__}: {str(exc)[:120]}",
                       source="llm", data={"role": role, "phase": "error"})
            raise
        text = getattr(response, "content", response)
        text = text if isinstance(text, str) else str(text)
        seconds = time.perf_counter() - started
        self._emit("step", self.stage, f"{title} finished in {seconds:.1f}s - {self._preview(role, text)}",
                   source="llm", data={"role": role, "phase": "done", "seconds": round(seconds, 2)})
        return response


# ------------------------------------------------------------------ chat luong du lieu
STALE_SOURCE_DAYS = 45


def build_data_quality_note(research: CollectionResult, quant: QuantResult,
                            today: date | None = None) -> tuple[str, list[str]]:
    """Mo ta DO MOI va DO DAY DU cua dau vao de Lead Analyst (va nguoi xem) biet gioi han cua bang chung.

    Tra ve (doan van ban dua vao prompt cua Lead, danh sach canh bao).
    """
    today = today or date.today()
    warnings: list[str] = []
    docs = research.documents
    dates: list[date] = []
    for doc in docs:
        try:
            dates.append(date.fromisoformat(str(doc.published)[:10]))
        except ValueError:
            pass
    undated = len(docs) - len(dates)

    ok_tiers = [t for t, n in research.metrics.tier_counts.items() if n]
    failed = sorted(t for t in research.metrics.errors if t != "collector")
    price_day = quant.price_history[-1][0] if quant.price_history else "unknown"

    lines = ["DATA QUALITY (read before concluding):",
             f"- Market data: price as of {price_day} daily close (not real-time); "
             "fundamentals are from the latest reported quarter.",
             f"- Web research: {len(docs)} documents; tiers with results: {', '.join(ok_tiers) or 'none'}; "
             f"tiers that FAILED: {', '.join(failed) or 'none'}."]
    if dates:
        newest, oldest = max(dates), min(dates)
        age = (today - newest).days
        lines.append(f"- Source dates: newest {newest} ({age} days ago), oldest {oldest}; "
                     f"{undated} of {len(docs)} documents have no date.")
        if age > STALE_SOURCE_DAYS:
            warnings.append(f"The newest dated source is {age} days old; recent events may be missing.")
    else:
        lines.append(f"- Source dates: unavailable for all {len(docs)} documents.")
        if docs:
            warnings.append("No source has a publication date; freshness cannot be assessed.")
    if failed:
        warnings.append("Search tiers without results: " + ", ".join(failed) + ".")
    lines.append("- Use ONLY the figures and facts stated in this prompt. Do not infer trends or events "
                 "(for example debt growth, acquisitions, or changes over time) that are not explicitly given.")
    return "\n".join(lines), warnings


# ------------------------------------------------------------------ diem so / doi chieu
def compute_confidence(audit: EvidenceAudit, quant: QuantResult, document_count: int) -> float:
    """Diem 0-100 phan anh CHAT LUONG BANG CHUNG (heuristic minh bach, khong phai xac suat dung)."""
    evidence = 0.0 if audit.ecr is None else max(0.0, min(1.0, audit.ecr))
    citations = max(0.0, min(1.0, audit.citation_validity))
    risk = max(0.0, min(1.0, audit.rcc))
    quant_coverage = sum(v is not None for v in quant.metrics.values()) / max(1, len(quant.metrics))
    source_coverage = min(1.0, max(0, document_count) / 8.0)
    score = 35 * evidence + 20 * citations + 15 * risk + 20 * quant_coverage + 10 * source_coverage
    return round(max(0.0, min(100.0, score)), 2)


def reconcile(rating: str, quant: QuantResult, audit: EvidenceAudit) -> list[str]:
    """Canh bao khi ket luan LLM lech tin hieu dinh luong hoac bang chung yeu."""
    out: list[str] = []
    q = quant.overall_score
    if q is not None and rating == "Bullish" and q < 40:
        out.append(f"Lead Analyst selected Bullish, but the quantitative score is low ({q}/100); review the conclusion.")
    if q is not None and rating == "Bearish" and q > 70:
        out.append(f"Lead Analyst selected Bearish, but the quantitative score is high ({q}/100); review the conclusion.")
    fcf = quant.metrics.get("free_cash_flow")
    trend = quant.metrics.get("price_vs_sma200")
    if rating == "Bullish" and fcf is not None and fcf < 0:
        out.append("Lead Analyst selected Bullish while free cash flow is negative; check that the rationale addresses it.")
    if rating == "Bullish" and trend is not None and trend < -0.10:
        out.append(f"Lead Analyst selected Bullish while the price is {abs(trend):.0%} below its 200-day average.")
    if rating == "Bearish" and fcf is not None and fcf > 0 and trend is not None and trend > 0:
        out.append("Lead Analyst selected Bearish although free cash flow is positive and the price is above its 200-day average.")
    if audit.claims_verifiable and (audit.ecr or 0) < 0.5:
        out.append(f"Only {audit.claims_supported}/{audit.claims_verifiable} FACT claims were verified by source quotes; "
                   "confidence should be reduced.")
    if audit.citation_validity < 1:
        out.append("Some citations refer to sources not retrieved for the corresponding persona.")
    if not quant.available:
        out.append("Quantitative financial data is unavailable; consensus is not quant-verified.")
    elif sum(v is not None for v in quant.metrics.values()) < 3:
        out.append("Fewer than three quantitative metrics are available.")
    if rating not in ("Bullish", "Bearish", "Neutral with Caution"):
        out.append("Lead Analyst did not return a recognized consensus rating.")
    return out


# ------------------------------------------------------------------ loi pipeline
def _normalise_market_data(market) -> tuple[dict, list]:
    if isinstance(market, tuple) and len(market) == 2:
        return market
    if isinstance(market, dict):
        return market, []
    raise TypeError("quant_fetcher must return (raw_dict, history) or raw_dict")

BLOCK_DOMAINS = ("dcsa.mil", "dote.osd.mil", "law.justia.com")

def _is_on_topic(doc, tokens: list[str]) -> bool:
    url = str(getattr(doc, "source", "")).lower()
    if any(d in url for d in BLOCK_DOMAINS):
        return False
    text = f"{getattr(doc, 'title', '')} {getattr(doc, 'content', '')}".lower()
    return any(t in text for t in tokens)


def _on_topic_collector(base, company: str, warn):
    tokens = distinctive_tokens(company)

    def run(c, t):
        res = base(c, t)
        if not tokens:
            return res
        kept = [d for d in res.documents if _is_on_topic(d, tokens)]
        dropped = len(res.documents) - len(kept)
        if dropped:
            warn(f"Dropped {dropped} off-topic document(s) not mentioning '{company}'.")
            metrics = dataclasses.replace(res.metrics, unique_count=len(kept),
                                          irrelevant_count=res.metrics.irrelevant_count + dropped)
            res = CollectionResult(kept, metrics)
        return res
    return run

def _execute(company: str, ticker: str, api_key: str | None, model: str | None, *, llm, collector,
             quant_fetcher, cfg: Settings | None, sink: Callable[[PipelineEvent], None]) -> PipelineResult:
    cfg = cfg or default_settings
    ticker = str(ticker or "").strip().upper()
    company = str(company or ticker).strip()
    if not ticker:
        raise ValueError("Ticker must not be empty.")
    model_name = model or cfg.gemini_model
    if llm is None:
        llm = build_llm(api_key or cfg.google_api_key, model_name)

    timer, counter = StageTimer(), LLMCounter()
    warnings: list[str] = []
    started = time.perf_counter()

    def emit(kind: str, stage: str = "", message: str = "", *, fraction: float = 0.0, data: Any = None,
             source: str = "", label: str | None = None) -> None:
        sink(PipelineEvent(kind, stage, STAGE_LABELS.get(stage, stage) if label is None else label, message,
                           fraction, time.perf_counter() - started, data, source))

    def warn(message: str) -> None:
        warnings.append(message)
        emit("warning", message=message)

    def start(stage: str) -> None:
        emit("stage_start", stage, fraction=STAGE_START_FRACTION[stage])

    if company.upper() == ticker:          # nguoi dung khong nhap ten rieng
        resolved = resolve_company(ticker)
        if resolved:
            company = resolved
            emit("step", "data_and_quant", f"Resolved {ticker} -> {company}", source="data")
        else:
            warn(f"Could not resolve a company name for '{ticker}'; web results may be unrelated.")

    observed = _ObservedLLM(llm, emit)
    collector = _on_topic_collector(collector or collect_research, company, warn)

    # ---- 1) DATA ∥ QUANT: ket qua cua nhanh nao xong truoc duoc phat ngay
    start("data_and_quant")

    def do_data() -> CollectionResult:
        emit("step", "data_and_quant", f"Searching the web for {company} ({ticker})...", source="data")
        try:
            result = collector(company, ticker)
            if not isinstance(result, CollectionResult):
                raise TypeError("collector must return CollectionResult")
        except Exception as exc:  # noqa: BLE001 - nguon co the loi, pipeline van chay tiep
            log.warning("Web research failed: %s", exc)
            warn(f"Web research failed: {type(exc).__name__}: {exc}")
            return CollectionResult(metrics=CollectionMetrics(errors={"collector": str(exc)}))
        m = result.metrics
        emit("step", "data_and_quant",
             f"Collected {len(result.documents)} unique documents "
             f"(raw {m.raw_count}, duplicate rate {m.duplicate_rate:.0%}, {m.elapsed_seconds:.1f}s)",
             source="data", data=result)
        return result

    def do_quant() -> QuantResult:
        def on_step(step: str, message: str, data: Any = None) -> None:
            emit("step", "data_and_quant", message, source="quant", data={"step": step, "data": data})

        try:
            if quant_fetcher is None:
                raw, history = fetch_market_data_cached(ticker, on_step=on_step)
            else:
                raw, history = _normalise_market_data(quant_fetcher(ticker))
            result = calculate_metrics(raw, history, on_step=on_step)
        except Exception as exc:  # noqa: BLE001
            log.warning("Quantitative data retrieval failed: %s", exc)
            warn(f"Unable to retrieve market data ({type(exc).__name__}: {str(exc)[:100]}).")
            return QuantResult()
        emit("step", "data_and_quant",
             f"Quant ready: score {result.overall_score if result.overall_score is not None else 'n/a'}/100, "
             f"{len(result.signals)} signals", source="quant", data=result)
        return result

    with timer.stage("data_and_quant"), ThreadPoolExecutor(max_workers=2) as pool:
        f_data, f_quant = pool.submit(do_data), pool.submit(do_quant)
        research, quant = f_data.result(), f_quant.result()
    if not quant.available:
        warn("Financial data is unavailable (Yahoo Finance); the analysis will rely on web research only.")
    if not research.documents:
        warn("No web research documents were collected; personas will not have source passages to cite.")
    for tier, err in research.metrics.errors.items():
        if tier != "collector":
            warn(f"Search tier '{tier}' failed: {err}")
    quality_note, quality_warnings = build_data_quality_note(research, quant)
    for message in quality_warnings:
        warn(message)
    emit("step", "data_and_quant", quality_note.split("\n")[2].lstrip("- ") + " | "
         + quality_note.split("\n")[3].lstrip("- "), source="audit", data=quality_note)
    emit("stage_done", "data_and_quant",
         f"{len(research.documents)} documents | quant score "
         f"{quant.overall_score if quant.overall_score is not None else 'n/a'}/100",
         fraction=STAGE_START_FRACTION["rag"], data={"quant": quant, "research": research})

    # ---- 2) RAG
    start("rag")
    with timer.stage("rag"):
        rag = DynamicRAG(research.documents, use_local_embeddings=cfg.use_local_embeddings,
                         embedding_model=cfg.embedding_model)
        queries = {k: PERSONAS[k].retrieval_query(company, ticker) for k in PERSONA_KEYS}
        per_persona = rag.multi_context(queries, cfg.retrieval_top_k)
    retrieved = {k: v[0] for k, v in per_persona.items()}
    contexts = {k: v[1] for k, v in per_persona.items()}
    for key in PERSONA_KEYS:
        chunks = retrieved.get(key, [])
        best = max((c.score for c in chunks), default=0.0)
        emit("step", "rag", f"{PERSONA_TITLES[key]}: {len(chunks)} passages retrieved (top score {best:.2f})",
             source="rag", data={"persona": key, "chunks": chunks})
    emit("stage_done", "rag", f"{sum(len(v) for v in retrieved.values())} passages via {rag.mode}",
         fraction=STAGE_START_FRACTION["personas"], data={"retrieved": retrieved, "mode": rag.mode})

    # ---- 3) PERSONAS (+ phan bien cheo)
    financial_text, quant_summary = format_for_llm(quant)
    start("personas")
    observed.stage = "personas"
    with timer.stage("personas"):
        personas, debate = run_personas(observed, contexts, financial_text, counter=counter, mode=cfg.debate_mode)
    failed = [k for k, p in personas.items() if not p.parsed_ok and not p.thesis]
    if len(failed) == len(personas):
        raise RuntimeError("All three personas failed: " + "; ".join(p.error for p in personas.values() if p.error))
    for key, report in personas.items():
        if not report.parsed_ok and report.error:
            warn(f"Persona '{key}' did not return valid JSON: {report.error}")
    emit("stage_done", "personas",
         f"{sum(len(p.claims) for p in personas.values())} claims, {len(debate)} cross-examination points",
         fraction=STAGE_START_FRACTION["evidence_audit"], data={"personas": personas, "debate": debate})

    # ---- 4) KIEM TOAN
    start("evidence_audit")
    with timer.stage("evidence_audit"):
        evidence = audit_evidence(personas, retrieved)
        citation_audit: dict[str, CitationAudit] = {
            k: audit_citations(" ".join([p.thesis, *p.risks,
                                         *[c.text + "".join(f"[{i}]" for i in c.evidence_ids) for c in p.claims]]),
                               retrieved.get(k, [])) for k, p in personas.items()}
    ecr = "n/a" if evidence.ecr is None else f"{evidence.ecr:.0%}"
    emit("stage_done", "evidence_audit",
         f"ECR {ecr} ({evidence.claims_supported}/{evidence.claims_verifiable} FACT supported) | "
         f"RCC {evidence.rcc:.0%} | citation validity {evidence.citation_validity:.0%}",
         fraction=STAGE_START_FRACTION["lead"], data={"evidence": evidence, "citation_audit": citation_audit})

    # ---- 5) LEAD
    start("lead")
    observed.stage = "lead"
    with timer.stage("lead"):
        lead = run_lead(observed, personas, debate, evidence, financial_text + "\n\n" + quality_note,
                        quant_summary, counter=counter)
    if not lead.parsed_ok and lead.error:
        warn(f"Lead Analyst: {lead.error}")
    for message in reconcile(lead.consensus_rating, quant, evidence):
        warn(message)
    emit("stage_done", "lead", f"Consensus rating: {lead.consensus_rating}", fraction=1.0, data={"lead": lead})

    result = PipelineResult(
        company=company, ticker=ticker, model=model_name, quant=quant, personas=personas, debate=debate,
        lead=lead, documents=research.documents, collection_metrics=research.metrics, retrieved=retrieved,
        citation_audit=citation_audit, evidence_audit=evidence,
        confidence_score=compute_confidence(evidence, quant, len(research.documents)),
        warnings=warnings, timings={k: round(v, 3) for k, v in timer.stages.items()},
        total_seconds=round(timer.total, 3), rag_mode=rag.mode, llm_calls=counter.calls)
    emit("done", "done", f"Completed in {result.total_seconds:.1f}s - {result.llm_calls} model calls, "
         f"confidence {result.confidence_score:.0f}/100", fraction=1.0, label="Completed")
    return result


# ------------------------------------------------------------------ API cong khai
_END = object()


def stream_analysis(company: str, ticker: str, api_key: str | None = None, model: str | None = None, *,
                    llm=None, collector=None, quant_fetcher=None, cfg: Settings | None = None
                    ) -> Iterator[PipelineEvent]:
    """Chay pipeline o luong nen va yield tung PipelineEvent ngay khi no xuat hien.

    Event cuoi cung la ``result`` (data=PipelineResult) hoac ``error`` (data=exception).
    """
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        started = time.perf_counter()
        try:
            result = _execute(company, ticker, api_key, model, llm=llm, collector=collector,
                              quant_fetcher=quant_fetcher, cfg=cfg, sink=events.put)
            events.put(PipelineEvent("result", "done", "Completed", "Pipeline finished.", 1.0,
                                     time.perf_counter() - started, result))
        except Exception as exc:  # noqa: BLE001 - chuyen sang luong goi
            log.error("Pipeline failed: %s", exc)
            events.put(PipelineEvent("error", "", "Failed", f"{type(exc).__name__}: {exc}", 0.0,
                                     time.perf_counter() - started, exc))
        finally:
            events.put(_END)

    threading.Thread(target=worker, name="pipeline-worker", daemon=True).start()
    while True:
        item = events.get()
        if item is _END:
            return
        yield item


def run_improved_analysis(company: str, ticker: str, api_key: str | None = None, model: str | None = None, *,
                          llm=None, collector=None, quant_fetcher=None, progress: ProgressFn | None = None,
                          on_event: EventFn | None = None, cfg: Settings | None = None) -> PipelineResult:
    """Chay day du pipeline (ham chan). Callback duoc goi tren luong cua nguoi goi.

    progress(stage, label, fraction): dau moi giai doan va khi xong ("done").
    on_event(PipelineEvent): moi su kien chi tiet, real-time.
    """
    result: PipelineResult | None = None
    for event in stream_analysis(company, ticker, api_key, model, llm=llm, collector=collector,
                                 quant_fetcher=quant_fetcher, cfg=cfg):
        if event.kind == "error":
            raise event.data
        if event.kind == "result":
            result = event.data
        if on_event:
            on_event(event)
        if progress and event.kind in ("stage_start", "done"):
            progress(event.stage, event.label, event.fraction)
    if result is None:  # pragma: no cover - khong the xay ra neu worker ket thuc binh thuong
        raise RuntimeError("Pipeline ended without a result.")
    return result