"""Test NGUOI 3 — ANALYSIS."""
from core.models import PERSONA_KEYS
from src.analysis.persona_analysis import (audit_evidence, link_debate, normalize_persona, normalize_rating,
                                           parse_json_object, risk_dimension_coverage, run_lead, run_personas)
from src.rag.rag_engine import DynamicRAG
from tests.fakes import FakeLLM, fake_collection


def _contexts_and_chunks():
    rag = DynamicRAG(fake_collection().documents)
    all_chunks = rag.retrieve("NVIDIA antitrust valuation competition supply chain revenue", 12)
    return {k: "ctx" for k in PERSONA_KEYS}, {k: all_chunks for k in PERSONA_KEYS}


def test_json_parsing_variants():
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('Kết quả: {"a": 2} hết') == {"a": 2}
    assert parse_json_object("there is no json") is None


def test_normalize_is_tolerant():
    rep = normalize_persona("market", {"thesis": "t", "claims": ["string value", {"text": "x", "type": "weird", "evidence_ids": "[1, 2]"}],
                                       "risks": [{"text": "rủi ro", "evidence_ids": [3]}]})
    assert [c.type for c in rep.claims] == ["INFERENCE", "INFERENCE"] and rep.claims[1].evidence_ids == [1, 2]
    assert rep.risks == ["rủi ro [3]"]
    bad = normalize_persona("value", None, "raw")
    assert not bad.parsed_ok and bad.thesis == "raw"


def test_value_persona_normalizes_moat_radar_scores():
    rep = normalize_persona("value", {"moat_scores": {
        "network_effects": {"score": 4, "evidence_ids": ["[2]"], "rationale": "Platform adoption"},
        "switching_costs": {"score": 8, "evidence_ids": [1], "rationale": "Out of range"},
        "unknown": {"score": 3},
    }})
    assert rep.extras["moat_scores"] == {
        "network_effects": {"score": 4.0, "evidence_ids": [2], "rationale": "Platform adoption"}
    }


def test_run_personas_parallel_and_debate_links_claim():
    ctx, _ = _contexts_and_chunks()
    reports, debate = run_personas(FakeLLM(), ctx, "fin", mode="parallel")
    assert set(reports) == set(PERSONA_KEYS) and all(r.parsed_ok for r in reports.values())
    assert debate and debate[0].linked and debate[0].target_claim_id == "M1" and debate[0].target_persona == "market"


def test_json_repair_retry():
    ctx, _ = _contexts_and_chunks()
    llm = FakeLLM(broken_first=True)
    reports, _ = run_personas(llm, ctx, "fin")
    assert reports["market"].parsed_ok and reports["market"].claims


def test_sequential_mode_runs():
    ctx, _ = _contexts_and_chunks()
    llm = FakeLLM()
    reports, debate = run_personas(llm, ctx, "fin", mode="sequential")
    assert reports["devil"].claims and debate
    devil_prompt = next(prompt for prompt in llm.prompts if "<<ROLE=devil>>" in prompt)
    assert "target_claim_id" in devil_prompt and "- M1: Data center revenue reached a record high." in devil_prompt


def test_cross_debate_does_not_fuzzy_link_invalid_claim_ids():
    ctx, _ = _contexts_and_chunks()
    reports, _ = run_personas(FakeLLM(), ctx, "fin", mode="sequential")
    reports["devil"].extras["counterpoints"][0]["target_claim_id"] = "a vaguely similar revenue claim"
    debate = link_debate(reports)
    assert len(debate) == 1 and not debate[0].linked


def test_evidence_audit_ecr_rcc():
    ctx, chunks = _contexts_and_chunks()
    reports, _ = run_personas(FakeLLM(), ctx, "fin")
    a = audit_evidence(reports, chunks)
    assert a.claims_verifiable == 3 and a.claims_supported == 3 and a.ecr == 1.0
    assert reports["market"].claims[1].supported is None        # INFERENCE khong bi kiem quote
    assert a.risk_dimensions["regulation"] and a.risk_dimensions["valuation"] and a.risk_dimensions["concentration"]
    assert a.rcc >= 0.8 and a.citation_validity == 1.0


def test_evidence_audit_catches_fabricated_quote():
    ctx, chunks = _contexts_and_chunks()
    reports, _ = run_personas(FakeLLM(bad_quote=True), ctx, "fin")
    a = audit_evidence(reports, chunks)
    assert reports["market"].claims[0].supported is False and a.ecr < 1.0


def test_audit_flags_invalid_citation_ids():
    ctx, chunks = _contexts_and_chunks()
    reports, _ = run_personas(FakeLLM(), ctx, "fin")
    reports["value"].risks.append("rủi ro bịa [99]")
    reports["value"].extras["moat_scores"]["network_effects"]["evidence_ids"] = [98]
    a = audit_evidence(reports, chunks)
    assert {98, 99}.issubset(a.invalid_citation_ids["value"]) and a.citation_validity < 1.0


def test_risk_dimension_requires_valid_citation():
    assert not any(risk_dimension_coverage(["Valuation looks expensive."], {1}).values())
    assert risk_dimension_coverage(["Valuation looks expensive [1]."], {1})["valuation"]
    assert not risk_dimension_coverage(["Valuation looks expensive [7]."], {1})["valuation"]


def test_lead_and_rating_normalization():
    ctx, chunks = _contexts_and_chunks()
    reports, debate = run_personas(FakeLLM(), ctx, "fin")
    audit = audit_evidence(reports, chunks)
    lead = run_lead(FakeLLM(), reports, debate, audit, "fin", "quant")
    assert lead.consensus_rating == "Neutral with Caution" and lead.parsed_ok
    assert normalize_rating("BULLISH!") == "Bullish" and normalize_rating("gấu bearish") == "Bearish"
    assert normalize_rating("???") == "N/A"
