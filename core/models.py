"""HOP DONG DU LIEU dung chung giua 4 module.

Quy uoc trich dan: so [n] trong van ban == vi tri (bat dau tu 1) cua tai lieu trong
``PipelineResult.documents``. Nho vay ca 3 persona va tab "Nguon" dung chung mot he so.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PERSONA_KEYS = ("market", "value", "devil")
PERSONA_TITLES = {"market": "Market Investor", "value": "Value Investor", "devil": "Devil's Advocate"}
RATINGS = ("Bullish", "Bearish", "Neutral with Caution")


class _Dictable:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------------ Nguoi 1
@dataclass
class ResearchDocument(_Dictable):
    doc_id: str
    ticker: str
    title: str
    content: str
    source: str                      # URL da chuan hoa
    published: str = "N/A"
    tier: str = "unknown"
    content_hash: str = ""
    reliability: float = 0.55        # 0..1, heuristic theo ten mien
    domain: str = ""
    fulltext: bool = False           # True neu da tai noi dung day du (khong chi snippet)


@dataclass
class CollectionMetrics(_Dictable):
    raw_count: int = 0
    unique_count: int = 0
    duplicate_count: int = 0         # trung URL/hash
    near_duplicate_count: int = 0    # trung gan giong (Jaccard)
    irrelevant_count: int = 0        # khong nhac cong ty/ticker hoac qua ngan
    duplicate_rate: float = 0.0
    fulltext_count: int = 0
    tier_counts: dict[str, int] = field(default_factory=dict)
    tier_seconds: dict[str, float] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    elapsed_seconds: float = 0.0
    cache_hit: bool = False
    duplicate_examples: list[dict[str, str]] = field(default_factory=list)


@dataclass
class CollectionResult(_Dictable):
    documents: list[ResearchDocument] = field(default_factory=list)
    metrics: CollectionMetrics = field(default_factory=CollectionMetrics)


# ------------------------------------------------------------------ Nguoi 2
@dataclass
class Chunk(_Dictable):
    chunk_id: str
    cite_no: int                     # so trich dan [n] cua tai lieu goc
    doc_id: str
    text: str
    ticker: str = ""
    title: str = ""
    source: str = ""
    tier: str = ""
    published: str = "N/A"
    score: float = 0.0               # 0..1 tuong doi trong luot truy van
    method: str = "bm25"             # bm25 | hybrid


@dataclass
class CitationAudit(_Dictable):
    """Kiem tra CAU TRUC citation (ID co hop le khong). Khong chung minh ngu nghia."""
    cited_ids: list[int] = field(default_factory=list)
    invalid_ids: list[int] = field(default_factory=list)
    citation_count: int = 0
    validity_rate: float = 1.0
    source_coverage: float = 0.0     # so nguon duoc trich / so nguon duoc retrieve


# ------------------------------------------------------------------ Nguoi 3
@dataclass
class Claim(_Dictable):
    id: str
    text: str
    type: str = "INFERENCE"          # FACT | INFERENCE | ASSUMPTION
    evidence_ids: list[int] = field(default_factory=list)
    quote: str = ""                  # trich nguyen van ngan tu nguon (de kiem chung)
    supported: bool | None = None    # None = khong ap dung/chua kiem
    severity: str = ""               # dung cho counterpoint cua Devil


@dataclass
class PersonaReport(_Dictable):
    key: str
    title: str
    thesis: str = ""
    claims: list[Claim] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    confidence: str = "unknown"
    extras: dict[str, Any] = field(default_factory=dict)   # swot, moat, valuation_view...
    parsed_ok: bool = True
    error: str = ""
    raw_text: str = ""


@dataclass
class DebateItem(_Dictable):
    target_persona: str
    target_claim_id: str
    target_claim_text: str
    counter_argument: str
    severity: str = "medium"
    evidence_ids: list[int] = field(default_factory=list)
    linked: bool = True              # False neu khong ghep duoc voi claim cu the


@dataclass
class LeadReport(_Dictable):
    consensus_rating: str = "N/A"
    summary: str = ""
    rationale: str = ""
    key_risks: list[str] = field(default_factory=list)
    unresolved_questions: list[str] = field(default_factory=list)
    parsed_ok: bool = True
    error: str = ""
    raw_text: str = ""


@dataclass
class EvidenceAudit(_Dictable):
    claims_total: int = 0
    claims_verifiable: int = 0       # claim loai FACT
    claims_supported: int = 0        # FACT co quote khop nguon duoc trich
    ecr: float | None = None         # Evidence Coverage Rate
    rcc: float = 0.0                 # Risk Coverage: so chieu rui ro co bang chung / 5
    risk_dimensions: dict[str, bool] = field(default_factory=dict)
    invalid_citation_ids: dict[str, list[int]] = field(default_factory=dict)
    citation_validity: float = 1.0
    per_persona: dict[str, dict[str, Any]] = field(default_factory=dict)


# ------------------------------------------------------------------ Nguoi 4
@dataclass
class QuantResult(_Dictable):
    metrics: dict[str, float | None] = field(default_factory=dict)
    scorecard: dict[str, float | None] = field(default_factory=dict)   # 0..100
    overall_score: float | None = None
    signals: list[str] = field(default_factory=list)
    price_history: list[tuple[str, float]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    company_name: str = ""
    currency: str = "USD"

    @property
    def available(self) -> bool:
        return any(v is not None for v in self.metrics.values())


@dataclass
class PipelineResult(_Dictable):
    company: str
    ticker: str
    model: str
    quant: QuantResult
    personas: dict[str, PersonaReport]
    debate: list[DebateItem]
    lead: LeadReport
    documents: list[ResearchDocument]
    collection_metrics: CollectionMetrics
    retrieved: dict[str, list[Chunk]]              # theo persona
    citation_audit: dict[str, CitationAudit]
    evidence_audit: EvidenceAudit
    confidence_score: float = 0.0                  # 0..100, heuristic
    warnings: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    total_seconds: float = 0.0
    rag_mode: str = "bm25"
    llm_calls: int = 0


@dataclass
class OriginalResult(_Dictable):
    """Ket qua chay pipeline GOC (original_github/) de so sanh."""
    company: str
    ticker: str
    model: str
    sections: dict[str, str] = field(default_factory=dict)       # market/value/devil/final
    sources: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    financial_data: str = ""
    timings: dict[str, float] = field(default_factory=dict)
    total_seconds: float = 0.0
    error: str = ""
