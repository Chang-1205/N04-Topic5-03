"""NGUOI 3 — Phan tich 3 persona, phan bien cheo, kiem toan bang chung, Lead Analyst.

Hop dong cong khai:
    run_personas(llm, contexts, financial_text, *, counter=None, mode=None)
        -> (dict[str, PersonaReport], list[DebateItem])
    audit_evidence(personas, retrieved) -> EvidenceAudit        (gan claim.supported)
    run_lead(llm, personas, debate, audit, financial_text, quant_summary, *, counter=None) -> LeadReport
    risk_dimension_coverage(texts, valid_ids) -> dict[str, bool]  (Nguoi 4 cung dung cho ban goc)
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

from config.settings import settings
from core.llm import LLMCounter, invoke_text
from core.logger import get_logger
from core.models import (Chunk, Claim, DebateItem, EvidenceAudit, LeadReport, PERSONA_KEYS,
                         PERSONA_TITLES, PersonaReport, RATINGS)
from core.utils import clean_text, parse_cites
from src.analysis.persona_prompts import LEAD_PROMPT, MOAT_DIMENSIONS, PERSONAS, RISK_DIMENSIONS
from src.rag.rag_engine import verify_quote

log = get_logger(__name__)
_CLAIM_TYPES = ("FACT", "INFERENCE", "ASSUMPTION")


# ------------------------------------------------------------------ JSON
def parse_json_object(text: str) -> dict | None:
    """Trich doi tuong JSON tu phan hoi (chiu duoc ```json fences va van ban thua)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.I)
    candidates = [text]
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _ids(value) -> list[int]:
    if value is None:
        return []
    return sorted({int(x) for x in re.findall(r"\d+", str(value))})


def _str_list(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    out = []
    for item in value:
        if isinstance(item, dict):
            txt = str(item.get("text") or item.get("risk") or item.get("description") or "")
            ids = _ids(item.get("evidence_ids"))
            out.append(txt + ("".join(f" [{i}]" for i in ids) if txt and ids and "[" not in txt else ""))
        elif item:
            out.append(str(item))
    return [clean_text(x) for x in out if clean_text(x)]


def _claim(prefix: str, i: int, raw) -> Claim | None:
    if isinstance(raw, str):
        raw = {"text": raw}
    if not isinstance(raw, dict):
        return None
    text = clean_text(raw.get("text") or raw.get("argument") or raw.get("claim") or "")
    if not text:
        return None
    ctype = str(raw.get("type", "INFERENCE")).upper()
    return Claim(id=str(raw.get("id") or f"{prefix}{i}"), text=text,
                 type=ctype if ctype in _CLAIM_TYPES else "INFERENCE",
                 evidence_ids=_ids(raw.get("evidence_ids")), quote=clean_text(raw.get("quote", "")),
                 severity=str(raw.get("severity", "")).lower())


def _moat_scores(value) -> dict[str, dict]:
    if not isinstance(value, dict):
        return {}
    scores = {}
    for key in MOAT_DIMENSIONS:
        item = value.get(key)
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if not 0 <= score <= 5:
            continue
        scores[key] = {
            "score": score,
            "evidence_ids": _ids(item.get("evidence_ids")),
            "rationale": clean_text(item.get("rationale", "")),
        }
    return scores


_KNOWN = {"thesis", "claims", "counterpoints", "risks", "evidence", "confidence"}


def normalize_persona(key: str, data: dict | None, raw_text: str = "") -> PersonaReport:
    title = PERSONA_TITLES[key]
    if data is None:
        return PersonaReport(key=key, title=title, thesis=clean_text(raw_text)[:1500], parsed_ok=False,
                             raw_text=raw_text, error="Could not parse valid JSON from the model.")
    prefix = key[0].upper()
    raw_claims = data.get("counterpoints") if key == "devil" else data.get("claims")
    claims = [c for i, r in enumerate(raw_claims or [], 1) if (c := _claim(prefix, i, r))]
    extras = {k: v for k, v in data.items() if k not in _KNOWN}
    if key == "value":
        extras["moat_scores"] = _moat_scores(data.get("moat_scores"))
    if key == "devil":
        extras["counterpoints"] = [r for r in (raw_claims or []) if isinstance(r, dict)]
    return PersonaReport(key=key, title=title, thesis=clean_text(data.get("thesis", "")), claims=claims,
                         risks=_str_list(data.get("risks")), evidence=_str_list(data.get("evidence")),
                         confidence=str(data.get("confidence", "unknown")).lower(), extras=extras,
                         raw_text=raw_text)


# ------------------------------------------------------------------ chay persona
def _peer_block(personas: dict[str, PersonaReport] | None) -> tuple[str, str]:
    if not personas:
        return "No Market Investor claims were available to challenge.\n", "an exact Market Investor claim ID"
    market = personas.get("market")
    lines = [f"- {c.id}: {c.text}" for c in market.claims] if market else []
    block = ("Claims to challenge (use the exact claim ID in the target field):\n" + "\n".join(lines) + "\n\n") if lines else ""
    return block, "an exact Market Investor claim ID, for example M1"


def _run_one(llm, key: str, context: str, financial_text: str, counter: LLMCounter | None,
             peers: dict[str, PersonaReport] | None = None) -> PersonaReport:
    spec = PERSONAS[key]
    prompt = spec.prompt
    if key == "devil":
        block, hint = _peer_block(peers)
        prompt = prompt.replace("{peer_block}", block).replace("{target_hint}", hint)
    prompt = f"{prompt}\n\nFINANCIAL DATA:\n{financial_text}\n\nCONTEXT:\n{context or '(no web research documents available)'}"
    try:
        text = invoke_text(llm, prompt, counter=counter)
        data = parse_json_object(text)
        if data is None:  # thu sua 1 lan
            fix = invoke_text(llm, "Convert the following content into ONE valid JSON object matching the existing schema. "
                                   f"Return JSON only, with no additional text:\n{text[:6000]}", counter=counter)
            data, text = parse_json_object(fix), fix
        return normalize_persona(key, data, text)
    except Exception as exc:  # noqa: BLE001
        log.error("Persona %s failed: %s", key, exc)
        return PersonaReport(key=key, title=PERSONA_TITLES[key], parsed_ok=False, error=f"{type(exc).__name__}: {exc}")


def link_debate(personas: dict[str, PersonaReport]) -> list[DebateItem]:
    """Link each Devil counterpoint to an exact Market Investor claim ID."""
    devil = personas.get("devil")
    if not devil:
        return []
    market = personas.get("market")
    bull = [("market", c) for c in market.claims] if market else []
    by_id = {c.id.upper(): (k, c) for k, c in bull}
    items: list[DebateItem] = []
    raw_points = {str(p.get("id")): p for p in devil.extras.get("counterpoints", [])}
    for cp in devil.claims:
        point = raw_points.get(cp.id, {})
        target = str(point.get("target_claim_id") or point.get("target") or "").strip()
        match = by_id.get(target.upper()) if target else None
        if match:
            items.append(DebateItem(match[0], match[1].id, match[1].text, cp.text, cp.severity or "medium",
                                    cp.evidence_ids, True))
        else:
            items.append(DebateItem("—", "—", target or "(target claim not specified)", cp.text,
                                    cp.severity or "medium", cp.evidence_ids, False))
    return items


def run_personas(llm, contexts: dict[str, str], financial_text: str, *, counter: LLMCounter | None = None,
                 mode: str | None = None) -> tuple[dict[str, PersonaReport], list[DebateItem]]:
    """Run Market/Value first, then Devil so cross-debate can target a real Market claim."""
    mode = (mode or settings.debate_mode).lower()
    reports: dict[str, PersonaReport] = {}
    if mode == "sequential":
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = {k: pool.submit(_run_one, llm, k, contexts.get(k, ""), financial_text, counter)
                    for k in ("market", "value")}
            reports.update({k: f.result() for k, f in futs.items()})
        reports["devil"] = _run_one(llm, "devil", contexts.get("devil", ""), financial_text, counter, reports)
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {k: pool.submit(_run_one, llm, k, contexts.get(k, ""), financial_text, counter)
                    for k in PERSONA_KEYS}
            reports.update({k: f.result() for k, f in futs.items()})
    return {k: reports[k] for k in PERSONA_KEYS}, link_debate(reports)


# ------------------------------------------------------------------ kiem toan bang chung
def risk_dimension_coverage(texts: list[str], valid_ids: set[int]) -> dict[str, bool]:
    """Chieu rui ro duoc tinh la 'co bang chung' neu mot cau nhac toi no kem citation hop le."""
    covered = {dim: False for dim in RISK_DIMENSIONS}
    for text in texts:
        for sentence in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
            low = sentence.lower()
            if not any(i in valid_ids for i in parse_cites(sentence)):
                continue
            for dim, kws in RISK_DIMENSIONS.items():
                if any(k in low for k in kws):
                    covered[dim] = True
    return covered


def audit_evidence(personas: dict[str, PersonaReport], retrieved: dict[str, list[Chunk]]) -> EvidenceAudit:
    """ECR: claim FACT co quote khop nguon duoc trich / tong claim FACT.
    RCC: so chieu rui ro co bang chung / 5. (Kiem tra tu vung, khong thay the danh gia ngu nghia.)"""
    audit = EvidenceAudit()
    all_valid: set[int] = set()
    risk_texts: list[str] = []
    total_ids = bad_ids = 0
    for key, rep in personas.items():
        chunks = retrieved.get(key, [])
        valid = {c.cite_no for c in chunks}
        all_valid |= valid
        verifiable = supported = 0
        invalid: set[int] = set()
        for claim in rep.claims:
            total_ids += len(claim.evidence_ids)
            invalid |= {i for i in claim.evidence_ids if i not in valid}
            bad_ids += len([i for i in claim.evidence_ids if i not in valid])
            if claim.type == "FACT":
                verifiable += 1
                good_ids = [i for i in claim.evidence_ids if i in valid]
                claim.supported = bool(good_ids) and verify_quote(claim.quote, chunks, good_ids,
                                                                  settings.quote_match_threshold)
                supported += claim.supported
            else:
                claim.supported = None
            risk_texts.append(claim.text + "".join(f" [{i}]" for i in claim.evidence_ids))
        for text in rep.risks:
            ids = parse_cites(text)
            total_ids += len(ids)
            bad = [i for i in ids if i not in valid]
            bad_ids += len(bad)
            invalid |= set(bad)
            risk_texts.append(text)
        for item in rep.extras.get("moat_scores", {}).values():
            ids = item.get("evidence_ids", [])
            total_ids += len(ids)
            bad = [i for i in ids if i not in valid]
            bad_ids += len(bad)
            invalid |= set(bad)
        audit.claims_total += len(rep.claims)
        audit.claims_verifiable += verifiable
        audit.claims_supported += supported
        audit.invalid_citation_ids[key] = sorted(invalid)
        audit.per_persona[key] = {"claims": len(rep.claims), "verifiable": verifiable, "supported": supported,
                                  "ecr": (supported / verifiable) if verifiable else None}
    audit.ecr = (audit.claims_supported / audit.claims_verifiable) if audit.claims_verifiable else None
    audit.risk_dimensions = risk_dimension_coverage(risk_texts, all_valid)
    audit.rcc = sum(audit.risk_dimensions.values()) / len(RISK_DIMENSIONS)
    audit.citation_validity = 1 - bad_ids / total_ids if total_ids else 1.0
    return audit


# ------------------------------------------------------------------ Lead
def normalize_rating(value: str) -> str:
    low = str(value or "").lower()
    if "bull" in low or "tăng" in low:
        return RATINGS[0]
    if "bear" in low or "giảm" in low:
        return RATINGS[1]
    if "neutral" in low or "caution" in low or "trung lập" in low:
        return RATINGS[2]
    return "N/A"


def _digest(personas: dict[str, PersonaReport], debate: list[DebateItem], audit: EvidenceAudit) -> str:
    out = {}
    for k, p in personas.items():
        out[k] = {"thesis": p.thesis, "confidence": p.confidence, "risks": p.risks[:5],
                  "claims": [{"id": c.id, "text": c.text, "type": c.type, "evidence_ids": c.evidence_ids,
                              "verified": c.supported} for c in p.claims]}
    out["debate"] = [{"target": d.target_claim_id, "counter": d.counter_argument, "severity": d.severity} for d in debate]
    out["evidence_quality"] = {"ECR": audit.ecr, "RCC": audit.rcc, "citation_validity": audit.citation_validity}
    return json.dumps(out, ensure_ascii=False, default=str)


def run_lead(llm, personas: dict[str, PersonaReport], debate: list[DebateItem], audit: EvidenceAudit,
             financial_text: str, quant_summary: str, *, counter: LLMCounter | None = None) -> LeadReport:
    prompt = (f"{LEAD_PROMPT}\n\nFINANCIAL DATA:\n{financial_text}\n\nQUANT SCORECARD:\n{quant_summary}\n\n"
              f"PERSONA REPORTS:\n{_digest(personas, debate, audit)}")
    try:
        text = invoke_text(llm, prompt, counter=counter)
        data = parse_json_object(text)
        if data is None:
            return LeadReport(summary=clean_text(text)[:1500], parsed_ok=False, raw_text=text,
                              error="Could not parse valid JSON from the Lead Analyst.")
        return LeadReport(consensus_rating=normalize_rating(data.get("consensus_rating")),
                          summary=clean_text(data.get("summary", "")), rationale=clean_text(data.get("rationale", "")),
                          key_risks=_str_list(data.get("key_risks")),
                          unresolved_questions=_str_list(data.get("unresolved_questions")), raw_text=text)
    except Exception as exc:  # noqa: BLE001
        log.error("Lead Analyst failed: %s", exc)
        return LeadReport(parsed_ok=False, error=f"{type(exc).__name__}: {exc}")
