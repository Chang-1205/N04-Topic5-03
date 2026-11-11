"""Cong cu gia cho test offline: LLM gia, collector gia, quant gia."""
from __future__ import annotations

import json

from core.models import CollectionMetrics, CollectionResult
from src.data.data_tools import make_document

DOC_TEXTS = [
    ("NVIDIA reports record data center revenue", "https://www.reuters.com/nvda-earnings",
     "NVIDIA reported record data center revenue as demand for AI accelerators remained strong. "
     "Management guided to continued growth next quarter."),
    ("Antitrust probe into NVIDIA", "https://www.bloomberg.com/nvda-antitrust",
     "Regulators opened an antitrust investigation into NVIDIA market dominance in AI accelerators. "
     "Analysts warn about customer concentration among hyperscalers."),
    ("NVDA valuation debate", "https://www.reddit.com/r/stocks/nvda-val",
     "Retail investors argue NVIDIA valuation is expensive at a high P/E multiple, "
     "while competition from AMD and custom chips is rising."),
    ("NVIDIA supply chain delays", "https://www.cnbc.com/nvda-supply",
     "Supply chain delays at advanced packaging partners could hurt NVIDIA execution this year."),
]


def fake_collection(company="NVIDIA", ticker="NVDA") -> CollectionResult:
    docs = [make_document(ticker, t, c, u, "2026-05-01", "Official News & Analysis") for t, u, c in DOC_TEXTS]
    return CollectionResult(docs, CollectionMetrics(raw_count=6, unique_count=len(docs), duplicate_count=2,
                                                    tier_counts={"Official News & Analysis": 4},
                                                    tier_seconds={"Official News & Analysis": 0.1}))


def fake_collector(company, ticker):
    return fake_collection(company, ticker)


def fake_quant(ticker):
    raw = {"last_price": 120.0, "market_cap": 3e12, "trailingPE": 40, "grossMargins": 0.7, "operatingMargins": 0.5,
           "debtToEquity": 30, "returnOnEquity": 0.9, "freeCashflow": 5e10, "revenueGrowth": 0.5,
           "longName": "NVIDIA Corporation", "currency": "USD"}
    hist = [(f"d{i}", 100 + i * 0.1) for i in range(260)]
    return raw, hist


class _Resp:
    def __init__(self, content):
        self.content = content


class FakeLLM:
    """Tra JSON hop le theo marker <<ROLE=...>>; quote lay nguyen van tu DOC_TEXTS."""
    def __init__(self, broken_first=False, bad_quote=False):
        self.calls = 0
        self.prompts = []
        self.broken_first = broken_first
        self.bad_quote = bad_quote
        self._broken_done = False

    def invoke(self, prompt):
        self.calls += 1
        self.prompts.append(prompt)
        if self.broken_first and not self._broken_done and "<<ROLE=market>>" in prompt:
            self._broken_done = True
            return _Resp("this is not valid JSON")
        if "Convert the following content into ONE valid JSON object" in prompt:
            return _Resp(json.dumps(self._market()))
        if "<<ROLE=market>>" in prompt:
            return _Resp("```json\n" + json.dumps(self._market()) + "\n```")
        if "<<ROLE=value>>" in prompt:
            return _Resp(json.dumps(self._value()))
        if "<<ROLE=devil>>" in prompt:
            return _Resp(json.dumps(self._devil()))
        return _Resp(json.dumps({"consensus_rating": "Neutral with Caution", "summary": "The evidence is mixed.",
                                 "rationale": "The outlook remains uncertain.", "key_risks": ["Regulatory risk"],
                                 "unresolved_questions": ["Will the investigation affect future revenue?"]}))

    def _market(self):
        q = "NVIDIA reported record data center revenue as demand for AI accelerators remained strong"
        return {"thesis": "AI demand is strong.", "claims": [
            {"id": "M1", "text": "Data center revenue reached a record high.", "type": "FACT", "evidence_ids": [1],
             "quote": "totally invented words that never appear anywhere" if self.bad_quote else q},
            {"id": "M2", "text": "Growth may continue.", "type": "INFERENCE", "evidence_ids": [1], "quote": ""}],
            "risks": ["High valuation and P/E [3]"], "evidence": ["Reuters [1]"], "confidence": "medium"}

    def _value(self):
        return {"thesis": "A strong moat may exist.", "valuation_view": "Fairly Valued", "swot": {"strengths": ["CUDA"]},
                "moat_assessment": "Ecosystem [1]", "moat_scores": {
                    "network_effects": {"score": 4, "evidence_ids": [1], "rationale": "Platform adoption"},
                    "switching_costs": {"score": 3, "evidence_ids": [1], "rationale": "Customer migration costs"},
                    "cost_advantage": {"score": 2, "evidence_ids": [], "rationale": "Insufficient evidence"},
                    "intangible_assets": {"score": 5, "evidence_ids": [1], "rationale": "Proprietary ecosystem"},
                    "efficient_scale": {"score": 1, "evidence_ids": [], "rationale": "Insufficient evidence"}},
                "claims": [{"id": "V1", "text": "Competition from AMD is increasing.", "type": "FACT", "evidence_ids": [3],
                            "quote": "competition from AMD and custom chips is rising"}],
                "risks": ["Increasing competition [3]"], "confidence": "medium"}

    def _devil(self):
        return {"thesis": "Regulatory risks may be material.", "counterpoints": [
            {"id": "D1", "target_claim_id": "M1", "argument": "An antitrust investigation could constrain growth.",
             "severity": "high", "type": "FACT", "evidence_ids": [2],
             "quote": "Regulators opened an antitrust investigation into NVIDIA market dominance"}],
            "risks": ["Antitrust investigation [2]", "Hyperscaler customer concentration [2]",
                      "Supply-chain delays [4]"],
            "confidence": "high"}
