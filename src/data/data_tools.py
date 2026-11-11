"""NGUOI 1 — DATA: cong cu thu thap & chuan hoa tai lieu.

Gom: trich noi dung HTML/PDF, cham do tin cay theo ten mien, tao ResearchDocument,
loc lien quan va khu trung lap (URL, MD5, near-duplicate Jaccard).
"""
from __future__ import annotations

import re

import requests
from bs4 import BeautifulSoup

from core.models import ResearchDocument
from core.utils import (clean_text, extract_domain, jaccard, md5_text, normalize_url,
                        short_id, tokenize)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MoatResearch/2.0; educational use)"}
MAX_DOWNLOAD_BYTES = 6_000_000

# Do tin cay theo ten mien: HEURISTIC de xep hang, khong phai danh gia chat luong tuyet doi.
_RELIABILITY = (
    (0.95, ("sec.gov", "investor.", "ir.", ".gov")),
    (0.85, ("reuters.com", "bloomberg.com", "wsj.com", "ft.com", "apnews.com", "cnbc.com")),
    (0.75, ("barrons.com", "marketwatch.com", "finance.yahoo.com", "morningstar.com",
            "forbes.com", "fool.com", "seekingalpha.com", "investopedia.com")),
    (0.40, ("reddit.com", "stocktwits.com", "quora.com", "x.com", "twitter.com")),
)

_COMPANY_SUFFIX = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|holdings|group|sa|nv|ag)\b\.?",
    re.I)


def source_reliability(url: str) -> float:
    host = extract_domain(url)
    for score, patterns in _RELIABILITY:
        if any(p in host or host.startswith(p) for p in patterns):
            return score
    return 0.55


def extract_web_content(url: str, timeout: int = 10, max_chars: int = 12000) -> str:
    """Tai va trich van ban doc duoc tu HTML hoac PDF. Loi → chuoi rong (fail-soft)."""
    url = normalize_url(url)
    if not url.startswith(("http://", "https://")):
        return ""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout, stream=True)
        resp.raise_for_status()
        payload = b""
        for part in resp.iter_content(65536):
            payload += part
            if len(payload) >= MAX_DOWNLOAD_BYTES:
                break
        ctype = resp.headers.get("content-type", "").lower()
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            try:
                import fitz  # PyMuPDF (tuy chon)
                with fitz.open(stream=payload, filetype="pdf") as pdf:
                    text = "\n".join(page.get_text() for page in list(pdf)[:20])
            except Exception:  # noqa: BLE001
                return ""
        else:
            soup = BeautifulSoup(payload, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
                tag.decompose()
            text = " ".join(n.get_text(" ", strip=True) for n in soup.find_all(["h1", "h2", "h3", "p", "li"]))
        return clean_text(text)[:max_chars]
    except requests.RequestException:
        return ""


def make_document(ticker: str, title: str, content: str, url: str,
                  published: str = "N/A", tier: str = "unknown", fulltext: bool = False) -> ResearchDocument:
    url = normalize_url(url)
    content = clean_text(content)
    return ResearchDocument(
        doc_id=short_id(url, content[:80]),
        ticker=ticker.upper(),
        title=clean_text(title) or "Untitled",
        content=content,
        source=url,
        published=str(published or "N/A"),
        tier=tier,
        content_hash=md5_text(content),
        reliability=source_reliability(url),
        domain=extract_domain(url),
        fulltext=fulltext,
    )


def company_aliases(company: str) -> list[str]:
    """'NVIDIA Corporation' -> ['nvidia corporation', 'nvidia']."""
    full = clean_text(company).lower()
    short = clean_text(_COMPANY_SUFFIX.sub(" ", full))
    return [a for a in dict.fromkeys([full, short]) if a]


def is_relevant(doc: ResearchDocument, company: str, ticker: str, min_chars: int = 80) -> bool:
    """Giu tai lieu du dai va nhac toi cong ty hoac ticker."""
    if len(doc.content) < min_chars:
        return False
    hay = f"{doc.title} {doc.content}".lower()
    if any(alias in hay for alias in company_aliases(company)):
        return True
    t = ticker.strip()
    if len(t) >= 3:
        return re.search(rf"\b{re.escape(t)}\b", hay, re.I) is not None
    return re.search(rf"\b{re.escape(t.upper())}\b", f"{doc.title} {doc.content}") is not None


def _shingle_set(text: str, limit: int = 400) -> set:
    return set(tokenize(text)[:limit])


def dedupe_documents(docs: list[ResearchDocument], near_threshold: float = 0.80, *,
                     return_examples: bool = False):
    """Khu trung lap. Tra (unique, so trung chinh xac, so trung gan giong).

    Uu tien giu ban co full-text, do tin cay cao, noi dung dai hon.
    """
    ordered = sorted(docs, key=lambda d: (d.fulltext, d.reliability, len(d.content)), reverse=True)
    seen_url: set[str] = set()
    seen_hash: set[str] = set()
    kept: list[tuple[ResearchDocument, set]] = []
    exact = near = 0
    examples: list[dict[str, str]] = []
    for d in ordered:
        if d.source in seen_url or d.content_hash in seen_hash:
            exact += 1
            if len(examples) < 8:
                examples.append({"type": "Exact duplicate", "kept_title": next((x.title for x, _ in kept if x.source == d.source or x.content_hash == d.content_hash), ""),
                                 "duplicate_title": d.title, "url": d.source})
            continue
        sig = _shingle_set(d.content)
        match = next(((x, jaccard(sig, other)) for x, other in kept if jaccard(sig, other) >= near_threshold), None)
        if match:
            near += 1
            if len(examples) < 8:
                examples.append({"type": f"Near duplicate ({match[1]:.0%} Jaccard)", "kept_title": match[0].title,
                                 "duplicate_title": d.title, "url": d.source})
            continue
        seen_url.add(d.source)
        seen_hash.add(d.content_hash)
        kept.append((d, sig))
    result = ([d for d, _ in kept], exact, near, examples)
    return result if return_examples else result[:3]
