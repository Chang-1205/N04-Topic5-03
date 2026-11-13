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
MAX_PDF_PAGES = 20

# Rule-based source scores, not calibrated probabilities.
_OFFICIAL_DOMAINS = ("sec.gov",)
_COMPANY_DOMAINS = {
    "NVDA": ("nvidia.com",),
    "AAPL": ("apple.com",),
    "MSFT": ("microsoft.com",),
    "TSLA": ("tesla.com",),
}
_FINANCIAL_NEWS_DOMAINS = (
    "reuters.com", "bloomberg.com", "wsj.com", "ft.com", "apnews.com", "cnbc.com",
)
_FINANCIAL_REFERENCE_DOMAINS = (
    "barrons.com", "marketwatch.com", "finance.yahoo.com", "morningstar.com",
    "forbes.com", "fool.com", "seekingalpha.com", "investopedia.com",
)
_FORUM_DOMAINS = ("reddit.com", "stocktwits.com", "quora.com", "x.com", "twitter.com")
_RELEVANCE_CONTEXT = frozenset(
    "stock stocks share shares traded trading investor investors investment market "
    "earnings revenue profit profits sales quarter quarterly analyst analysts price valuation "
    "guidance forecast dividend financial fiscal cash margin growth business product products "
    "manufacturing production supplier suppliers customer customers shipment chip gpu datacenter "
    "cloud launch launches launched announced acquisition antitrust lawsuit investigation "
    "regulation regulatory competition demand supply".split()
)

_COMPANY_SUFFIX = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|holdings|group|sa|nv|ag)\b\.?",
    re.I)


def source_reliability(url: str, ticker: str = "") -> float:
    host = extract_domain(url).split(":", 1)[0].rstrip(".")

    def is_domain(domain: str) -> bool:
        return host == domain or host.endswith(f".{domain}")

    if any(is_domain(domain) for domain in _OFFICIAL_DOMAINS) or host.endswith(".gov"):
        return 0.95
    company_domains = _COMPANY_DOMAINS.get(ticker.strip().upper(), ())
    if any(is_domain(domain) for domain in company_domains):
        return 0.95
    if any(is_domain(domain) for domain in _FINANCIAL_NEWS_DOMAINS):
        return 0.85
    if any(is_domain(domain) for domain in _FINANCIAL_REFERENCE_DOMAINS):
        return 0.75
    if any(is_domain(domain) for domain in _FORUM_DOMAINS):
        return 0.40
    return 0.55


def extract_web_content_with_status(
    url: str, timeout: int = 10, max_chars: int = 12000
) -> tuple[str, str | None]:
    """Extract HTML/PDF text and return a diagnostic when extraction is incomplete."""
    url = normalize_url(url)
    if not url.startswith(("http://", "https://")):
        return "", "URL must use HTTP or HTTPS."
    if not extract_domain(url):
        return "", "URL does not contain a valid host."
    download_truncated = False
    try:
        with requests.get(url, headers=HEADERS, timeout=timeout, stream=True) as resp:
            resp.raise_for_status()
            payload = bytearray()
            for part in resp.iter_content(65536):
                remaining = MAX_DOWNLOAD_BYTES - len(payload)
                if remaining == 0:
                    download_truncated = bool(part)
                    break
                if len(part) > remaining:
                    download_truncated = True
                payload.extend(part[:remaining])
            ctype = resp.headers.get("content-type", "").lower()
        payload = bytes(payload)
    except requests.Timeout:
        return "", "Request timed out."
    except requests.HTTPError as exc:
        status = getattr(exc.response, "status_code", None)
        return "", f"HTTP request failed ({status or 'status unavailable'})."
    except requests.RequestException as exc:
        return "", f"Network request failed ({type(exc).__name__})."
    except ValueError as exc:
        return "", f"Invalid response ({type(exc).__name__})."

    is_pdf = "pdf" in ctype or url.lower().endswith(".pdf")
    notices: list[str] = []
    if is_pdf:
        try:
            import fitz  # PyMuPDF (tuy chon)
        except ImportError:
            return "", "PDF extraction unavailable: PyMuPDF is not installed."
        try:
            with fitz.open(stream=payload, filetype="pdf") as pdf:
                page_count = pdf.page_count
                text = "\n".join(
                    pdf.load_page(index).get_text()
                    for index in range(min(page_count, MAX_PDF_PAGES))
                )
        except Exception as exc:  # noqa: BLE001
            return "", f"PDF extraction failed ({type(exc).__name__}: {str(exc)[:100]})."
        if page_count > MAX_PDF_PAGES:
            notices.append(f"PDF page limit reached; only the first {MAX_PDF_PAGES} pages were read.")
        if not clean_text(text):
            return "", "PDF has no extractable text; it may be scanned or image-only."
    else:
        try:
            soup = BeautifulSoup(payload, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
                tag.decompose()
            content_parts = []
            for node in soup.find_all(["h1", "h2", "h3", "p", "li", "table"]):
                if node.name == "table":
                    if node.find_parent("table"):
                        continue
                    rows = []
                    for row in node.find_all("tr"):
                        if row.find_parent("table") is not node:
                            continue
                        cells = [
                            clean_text(cell.get_text(" ", strip=True))
                            for cell in row.find_all(["th", "td"], recursive=False)
                        ]
                        cells = [cell for cell in cells if cell]
                        if cells:
                            rows.append(" | ".join(cells))
                    if rows:
                        content_parts.append(" ; ".join(rows))
                elif not node.find_parent("table"):
                    content_parts.append(node.get_text(" ", strip=True))
            text = " ".join(content_parts)
        except Exception as exc:  # noqa: BLE001
            return "", f"HTML extraction failed ({type(exc).__name__}: {str(exc)[:100]})."
        if not clean_text(text):
            return "", "HTML has no text in the supported content elements or tables."

    text = clean_text(text)
    if download_truncated:
        notices.append(f"Download reached the {MAX_DOWNLOAD_BYTES}-byte limit; extracted text may be incomplete.")
    if len(text) > max_chars:
        notices.append(f"Extracted text limited to {max_chars} characters.")
    return text[:max_chars], "; ".join(notices) or None


def extract_web_content(url: str, timeout: int = 10, max_chars: int = 12000) -> str:
    """Return extracted HTML/PDF text; use ``extract_web_content_with_status`` for diagnostics."""
    text, _ = extract_web_content_with_status(url, timeout, max_chars)
    return text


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
        reliability=source_reliability(url, ticker),
        domain=extract_domain(url),
        fulltext=fulltext,
    )


def company_aliases(company: str) -> list[str]:
    """'NVIDIA Corporation' -> ['nvidia corporation', 'nvidia']."""
    full = clean_text(company).lower()
    short = clean_text(_COMPANY_SUFFIX.sub(" ", full))
    short = clean_text(re.sub(r"[^\w\s]", " ", short))
    return [a for a in dict.fromkeys([full, short]) if a]


def _has_context_near_entity(text: str, entity: str, window: int = 8) -> bool:
    pattern = re.compile(rf"(?<!\w){re.escape(entity)}(?!\w)", re.I)
    words = list(re.finditer(r"\w+", text.lower()))
    for mention in pattern.finditer(text):
        entity_words = [
            i for i, word in enumerate(words)
            if word.start() < mention.end() and word.end() > mention.start()
        ]
        if not entity_words:
            continue
        start = max(0, entity_words[0] - window)
        end = min(len(words), entity_words[-1] + window + 1)
        if any(
            i not in entity_words and words[i].group(0) in _RELEVANCE_CONTEXT
            for i in range(start, end)
        ):
            return True
    return False


def is_relevant(doc: ResearchDocument, company: str, ticker: str, min_chars: int = 80) -> bool:
    """Keep sufficiently long documents with business/financial context near an entity mention."""
    if len(doc.content) < min_chars:
        return False
    hay = f"{doc.title} {doc.content}"
    entities = company_aliases(company)
    normalized_ticker = ticker.strip()
    if normalized_ticker:
        entities.append(normalized_ticker)
    return any(_has_context_near_entity(hay, entity) for entity in entities)


def _shingle_set(text: str, limit: int = 1200, size: int = 3) -> set[tuple[str, ...]]:
    """Create bounded sets of consecutive word shingles to preserve local phrasing."""
    tokens = tokenize(text, drop_stopwords=False)[:limit]
    return {tuple(tokens[i:i + size]) for i in range(max(0, len(tokens) - size + 1))}


def dedupe_documents(docs: list[ResearchDocument], near_threshold: float = 0.80, *,
                     return_examples: bool = False):
    """Khu trung lap. Tra (unique, so trung chinh xac, so trung gan giong).

    Uu tien giu ban co full-text, do tin cay cao, noi dung dai hon.
    """
    ordered = sorted(docs, key=lambda d: (d.fulltext, d.reliability, len(d.content)), reverse=True)
    seen_url: dict[str, ResearchDocument] = {}
    seen_hash: dict[str, ResearchDocument] = {}
    kept: list[tuple[ResearchDocument, set[tuple[str, ...]]]] = []
    exact = near = 0
    examples: list[dict[str, str]] = []
    for d in ordered:
        exact_match = seen_url.get(d.source) or seen_hash.get(d.content_hash)
        if exact_match:
            exact += 1
            if len(examples) < 8:
                examples.append({"type": "Exact duplicate", "matched_title": exact_match.title,
                                 "duplicate_title": d.title, "url": d.source})
            continue
        seen_url.setdefault(d.source, d)
        seen_hash.setdefault(d.content_hash, d)
        sig = _shingle_set(d.content)
        match = None
        for existing, existing_sig in kept:
            similarity = jaccard(sig, existing_sig)
            if similarity >= near_threshold:
                match = existing, similarity
                break
        if match:
            near += 1
            if len(examples) < 8:
                examples.append({"type": f"Near duplicate ({match[1]:.0%} Jaccard)", "matched_title": match[0].title,
                                 "duplicate_title": d.title, "url": d.source})
            continue
        kept.append((d, sig))
    result = ([d for d, _ in kept], exact, near, examples)
    return result if return_examples else result[:3]
