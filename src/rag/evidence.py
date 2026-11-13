"""NGUOI 2 — Bang chung cho tung nhan dinh: [n] -> doan van RAG da dua cho AI doc + link bai goc.

Khong thay doi hop dong cong khai cua module RAG. Chi doc du lieu da co trong PipelineResult:
  - ResearchDocument (thu tu = so trich dan toan cuc [n]): tieu de, URL, ngay, ten mien
  - Chunk da retrieve cho tung persona: doan van thuc su duoc dua vao prompt

API:
    evidence_for(cite_ids, chunks, documents, quote="") -> list[EvidenceLink]
    highlight_quote(passage, quote)                    -> HTML (da escape), cau trich duoc <mark>
    cite_links(cite_ids, documents, chunks)            -> HTML cac chip [n] bam duoc
    link_inline_cites(text, documents, chunks)         -> HTML van ban, moi [n] thanh link
    evidence_details_html(links, label=...)            -> HTML <details> "Evidence the AI read"

Moi noi dung dong deu duoc escape (theo quy uoc cua core/ui_kit).
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from core.models import Chunk, ResearchDocument
from core.utils import parse_cites

esc = _html.escape
_WORD = re.compile(r"\w+", re.UNICODE)
_CITE_GROUP = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass
class EvidenceLink:
    cite_no: int
    title: str = ""
    url: str = ""
    published: str = "N/A"
    domain: str = ""
    tier: str = ""
    passages: list[str] = field(default_factory=list)   # doan van AI da doc (tu chunk da retrieve)
    in_context: bool = False        # nguon nay co nam trong phan RAG dua cho AI khong
    exists: bool = True             # so [n] co tro toi tai lieu that khong
    quote_found: bool | None = None  # cau trich co xuat hien trong doan van khong (None = khong co quote)


def _tokens(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())


def _safe_url(url: str) -> str:
    """Chi cho phep http(s) de tranh javascript: va cac scheme khac."""
    u = (url or "").strip()
    return u if urlparse(u).scheme in ("http", "https") else ""


def _domain(doc: ResearchDocument) -> str:
    if doc.domain:
        return doc.domain
    try:
        return urlparse(doc.source).netloc.replace("www.", "")
    except ValueError:
        return ""


def _overlap(quote: str, passage: str) -> float:
    q = set(_tokens(quote))
    if not q:
        return 0.0
    return len(q & set(_tokens(passage))) / len(q)


def evidence_for(cite_ids, chunks: list[Chunk], documents: list[ResearchDocument], quote: str = "",
                 threshold: float = 0.75) -> list[EvidenceLink]:
    """Gom bang chung cho mot nhan dinh. Doan van uu tien khop cau trich nhat len dau."""
    out: list[EvidenceLink] = []
    for n in dict.fromkeys(int(i) for i in (cite_ids or [])):
        if not 1 <= n <= len(documents):
            out.append(EvidenceLink(cite_no=n, exists=False))
            continue
        doc = documents[n - 1]
        passages = [c.text for c in chunks if c.cite_no == n]
        if quote and passages:
            passages.sort(key=lambda p: _overlap(quote, p), reverse=True)
        found = None
        if quote:
            found = bool(passages) and _overlap(quote, passages[0]) >= threshold
        out.append(EvidenceLink(cite_no=n, title=doc.title, url=_safe_url(doc.source), published=doc.published or "N/A",
                                domain=_domain(doc), tier=doc.tier, passages=passages, in_context=bool(passages),
                                quote_found=found))
    return out


def highlight_quote(passage: str, quote: str) -> str:
    """Escape doan van; to sang cau trich (khop nguyen van, neu khong thi cau co nhieu tu trung nhat)."""
    if not quote:
        return esc(passage)
    i = passage.lower().find(quote.strip().lower())
    if i >= 0:
        j = i + len(quote.strip())
        return esc(passage[:i]) + "<mark>" + esc(passage[i:j]) + "</mark>" + esc(passage[j:])
    sentences = re.split(r"(?<=[.!?])\s+", passage)
    best = max(range(len(sentences)), key=lambda k: _overlap(quote, sentences[k]))
    if _overlap(quote, sentences[best]) < 0.5:
        return esc(passage)
    return " ".join(("<mark>" + esc(s) + "</mark>") if k == best else esc(s) for k, s in enumerate(sentences))


def _chip(n: int, documents: list[ResearchDocument], chunks: list[Chunk]) -> str:
    if not 1 <= n <= len(documents):
        return f"<span class='cite' title='No source with this number' style='color:#f87171'>[{n}]⚠</span>"
    doc = documents[n - 1]
    in_ctx = any(c.cite_no == n for c in chunks)
    tip = esc(f"{doc.title} · {_domain(doc)} · {doc.published or 'N/A'}"
              + ("" if in_ctx else " · not in the passages the AI read"), quote=True)
    warn = "" if in_ctx else "⚠"
    url = _safe_url(doc.source)
    if not url:
        return f"<span class='cite' title='{tip}'>[{n}]{warn}</span>"
    return (f"<a class='cite' href='{esc(url, quote=True)}' target='_blank' rel='noopener noreferrer' "
            f"title='{tip}' style='text-decoration:none'>[{n}]↗{warn}</a>")


def cite_links(cite_ids, documents: list[ResearchDocument], chunks: list[Chunk]) -> str:
    return "".join(_chip(int(i), documents, chunks) for i in dict.fromkeys(cite_ids or []))


def link_inline_cites(text: str, documents: list[ResearchDocument], chunks: list[Chunk]) -> str:
    """Escape van ban va bien moi cum [n] / [n, m] thanh chip link."""
    out, last = [], 0
    for m in _CITE_GROUP.finditer(text or ""):
        out.append(esc(text[last:m.start()]))
        out.append(cite_links(parse_cites(m.group(0)), documents, chunks))
        last = m.end()
    out.append(esc((text or "")[last:]))
    return "".join(out)


_BOX = ("margin:6px 0 2px;padding:6px 10px;border:1px solid rgba(148,163,184,.25);border-radius:8px;"
        "background:rgba(15,23,42,.35);font-size:12.5px;line-height:1.5")


def evidence_details_html(links: list[EvidenceLink], quote: str = "", label: str = "Evidence the AI read") -> str:
    """Khoi <details> co the mo ra: tung nguon, link, ngay, doan van AI da doc (cau trich duoc to sang)."""
    if not links:
        return ""
    rows = []
    for ev in links:
        if not ev.exists:
            rows.append(f"<div style='color:#f87171'>[{ev.cite_no}] ⚠ No source with this number.</div>")
            continue
        title = esc(ev.title or "Untitled source")
        head = (f"<a href='{esc(ev.url, quote=True)}' target='_blank' rel='noopener noreferrer'>{title} ↗</a>"
                if ev.url else title)
        meta = esc(" · ".join(x for x in (ev.domain, ev.published, ev.tier) if x and x != "N/A") or "no date")
        status = ""
        if ev.quote_found is True:
            status = " <span style='color:#4ade80'>✔ quote found in this passage</span>"
        elif ev.quote_found is False:
            status = " <span style='color:#fbbf24'>⚠ quote not found in the passages the AI read</span>"
        body = ("".join(f"<blockquote style='margin:4px 0 4px 8px;padding-left:8px;border-left:2px solid #64748b;"
                        f"color:#cbd5e1'>{highlight_quote(p, quote)}</blockquote>" for p in ev.passages[:2])
                if ev.in_context else
                "<div style='color:#fbbf24'>⚠ This source was cited but was not among the passages retrieved "
                "for this persona, so the AI did not read it in this step.</div>")
        rows.append(f"<div style='margin:4px 0'><b>[{ev.cite_no}]</b> {head} <small style='color:#94a3b8'>· {meta}</small>"
                    f"{status}{body}</div>")
    return (f"<details style='{_BOX}'><summary style='cursor:pointer;color:#93c5fd'>{esc(label)} "
            f"({len(links)})</summary>{''.join(rows)}</details>")
