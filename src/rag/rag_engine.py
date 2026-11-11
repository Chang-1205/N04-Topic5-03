"""NGUOI 2 — RAG dong: chunking, BM25, FAISS tuy chon (hybrid RRF), citation, xac minh quote.

Mot index cho ca luot phan tich; moi persona truy van rieng (``multi_context``).
So trich dan [n] la chi so tai lieu (1-based) theo thu tu ``documents`` truyen vao.

API cong khai (hop dong voi Nguoi 3 va 4):
    DynamicRAG(documents, ...).context(query, top_k) -> (list[Chunk], str)
    DynamicRAG.multi_context({key: query}, top_k)    -> {key: (chunks, text)}
    audit_citations(text, chunks)                   -> CitationAudit
    verify_quote(quote, chunks, cite_ids, threshold)-> bool
"""
from __future__ import annotations

import math
import re
from collections import Counter

from config.settings import settings
from core.logger import get_logger
from core.models import Chunk, CitationAudit, ResearchDocument
from core.utils import clean_text, parse_cites, short_id, tokenize

log = get_logger(__name__)


# --------------------------------------------------------------- chunking
def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(\[])", clean_text(text))
    return [p for p in parts if p]


def chunk_text(text: str, chunk_words: int = 180, overlap_words: int = 40) -> list[str]:
    """Chia theo ranh gioi cau, co overlap; cau qua dai duoc cat theo tu."""
    sentences: list[str] = []
    for s in split_sentences(text):
        words = s.split()
        if len(words) <= chunk_words:
            sentences.append(s)
        else:  # van ban khong dau cau (PDF) → cat cung
            sentences.extend(" ".join(words[i:i + chunk_words]) for i in range(0, len(words), chunk_words))
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for s in sentences:
        n = len(s.split())
        if current and count + n > chunk_words:
            chunks.append(" ".join(current))
            tail: list[str] = []
            tcount = 0
            for prev in reversed(current):  # lay cac cau cuoi lam overlap
                pn = len(prev.split())
                if tcount + pn > overlap_words:
                    break
                tail.insert(0, prev)
                tcount += pn
            current, count = tail, tcount
        current.append(s)
        count += n
    if current:
        chunks.append(" ".join(current))
    return chunks


# --------------------------------------------------------------- BM25
class BM25:
    def __init__(self, corpus_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(t) for t in corpus_tokens]
        self.len = [len(t) for t in corpus_tokens]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0.0
        df: Counter = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(corpus_tokens)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def scores(self, query_tokens: list[str]) -> list[float]:
        out = []
        for tf, ln in zip(self.tf, self.len):
            s = 0.0
            for q in query_tokens:
                f = tf.get(q)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1))
                s += self.idf.get(q, 0.0) * f * (self.k1 + 1) / denom
            out.append(s)
        return out


# --------------------------------------------------------------- engine
class DynamicRAG:
    """Index mot lan/luot chay. BM25 luon co; FAISS+embedding bat qua ``use_local_embeddings``."""

    def __init__(self, documents: list[ResearchDocument], *, chunk_words: int | None = None,
                 overlap_words: int | None = None, max_chunks_per_doc: int | None = None,
                 use_local_embeddings: bool | None = None, embedding_model: str | None = None):
        self.documents = documents or []
        self.chunk_words = chunk_words or settings.chunk_words
        self.overlap_words = settings.chunk_overlap_words if overlap_words is None else overlap_words
        self.max_per_doc = max_chunks_per_doc or settings.max_chunks_per_doc
        self.mode = "bm25"
        self.chunks: list[Chunk] = []
        self._vectorstore = None
        self._build_chunks()
        self._bm25 = BM25([tokenize(c.text) for c in self.chunks]) if self.chunks else None
        use_vec = settings.use_local_embeddings if use_local_embeddings is None else use_local_embeddings
        if use_vec and self.chunks:
            self._build_vectors(embedding_model or settings.embedding_model)

    # ---- build
    def _build_chunks(self) -> None:
        for cite_no, doc in enumerate(self.documents, start=1):
            for i, text in enumerate(chunk_text(doc.content, self.chunk_words, self.overlap_words)):
                self.chunks.append(Chunk(
                    chunk_id=short_id(doc.doc_id, str(i)), cite_no=cite_no, doc_id=doc.doc_id, text=text,
                    ticker=doc.ticker, title=doc.title, source=doc.source, tier=doc.tier,
                    published=doc.published))

    def _build_vectors(self, model_name: str) -> None:
        try:
            from langchain_community.vectorstores import FAISS
            from langchain_core.documents import Document
            from langchain_huggingface import HuggingFaceEmbeddings
            emb = HuggingFaceEmbeddings(model_name=model_name, model_kwargs={"device": "cpu"},
                                        encode_kwargs={"normalize_embeddings": True})
            docs = [Document(page_content=c.text, metadata={"index": i}) for i, c in enumerate(self.chunks)]
            self._vectorstore = FAISS.from_documents(docs, emb)
            self.mode = "hybrid"
        except Exception as exc:  # noqa: BLE001
            log.warning("Unable to initialize FAISS/embeddings (%s). Falling back to BM25.", str(exc)[:100])
            self._vectorstore, self.mode = None, "bm25"

    # ---- retrieve
    def _bm25_ranking(self, query: str, depth: int) -> list[tuple[int, float]]:
        scores = self._bm25.scores(tokenize(query))
        ranked = sorted(((i, s) for i, s in enumerate(scores) if s > 0), key=lambda x: x[1], reverse=True)
        return ranked[:depth]

    def _vector_ranking(self, query: str, depth: int) -> list[tuple[int, float]]:
        try:
            pairs = self._vectorstore.similarity_search_with_score(query, k=min(depth, len(self.chunks)))
            # embedding da chuan hoa: cosine = 1 - d²/2 (d la khoang cach L2 cua FAISS)
            return [(d.metadata["index"], 1 - float(dist) / 2) for d, dist in pairs]
        except Exception as exc:  # noqa: BLE001
            log.warning("Vector search failed (%s); falling back to BM25.", str(exc)[:80])
            return []

    def retrieve(self, query: str, top_k: int | None = None) -> list[Chunk]:
        top_k = top_k or settings.retrieval_top_k
        if not self.chunks:
            return []
        depth = top_k * 4
        lex = self._bm25_ranking(query, depth)
        vec = self._vector_ranking(query, depth) if self._vectorstore else []
        fused: dict[int, float] = {}
        if vec:  # Reciprocal Rank Fusion
            for ranking in (lex, vec):
                for rank, (idx, _) in enumerate(ranking):
                    fused[idx] = fused.get(idx, 0.0) + 1.0 / (60 + rank + 1)
        else:
            fused = {idx: s for idx, s in lex}
        if not fused:
            return []
        top = max(fused.values())
        # Uu tien nhe nguon dang tin: he so 0.85–1.15
        rel = {c: 0.85 + 0.30 * self.documents[self.chunks[c].cite_no - 1].reliability for c in fused}
        ordered = sorted(fused, key=lambda i: fused[i] * rel[i], reverse=True)
        picked: list[Chunk] = []
        per_doc: Counter = Counter()
        for idx in ordered:
            ch = self.chunks[idx]
            if per_doc[ch.doc_id] >= self.max_per_doc:
                continue
            per_doc[ch.doc_id] += 1
            picked.append(Chunk(**{**ch.to_dict(), "score": round(fused[idx] / top, 4),
                                   "method": "hybrid" if vec else "bm25"}))
            if len(picked) >= top_k:
                break
        return picked

    @staticmethod
    def format_context(chunks: list[Chunk]) -> str:
        return "\n\n".join(
            f"[{c.cite_no}] Ticker: {c.ticker} | {c.title} | {c.tier} | "
            f"{c.published} | {c.source}\n{c.text}" for c in chunks)

    def context(self, query: str, top_k: int | None = None) -> tuple[list[Chunk], str]:
        chunks = self.retrieve(query, top_k)
        return chunks, self.format_context(chunks)

    def multi_context(self, queries: dict[str, str], top_k: int | None = None
                      ) -> dict[str, tuple[list[Chunk], str]]:
        return {key: self.context(q, top_k) for key, q in queries.items()}


# --------------------------------------------------------------- audit
def audit_citations(text: str, chunks: list[Chunk]) -> CitationAudit:
    """Kiem tra cau truc: citation [n] co nam trong cac nguon da retrieve khong."""
    valid = {c.cite_no for c in chunks}
    ids = parse_cites(text)
    ok = [i for i in ids if i in valid]
    bad = sorted({i for i in ids if i not in valid})
    return CitationAudit(
        cited_ids=sorted(set(ok)), invalid_ids=bad, citation_count=len(ids),
        validity_rate=round(len(ok) / len(ids), 4) if ids else 1.0,
        source_coverage=round(len(set(ok)) / max(1, len(valid)), 4))


def _norm_tokens(text: str) -> list[str]:
    return re.findall(r"\w+", (text or "").lower())


def verify_quote(quote: str, chunks: list[Chunk], cite_ids: list[int] | None = None,
                 threshold: float | None = None) -> bool:
    """Quote co (gan) xuat hien nguyen van trong chunk cua nguon duoc trich khongD

    Do phu token cua quote trong chunk >= threshold (mac dinh 0.75) — kiem tra theo tu vung,
    khong thay the danh gia ngu nghia cua con nguoi.
    """
    threshold = settings.quote_match_threshold if threshold is None else threshold
    q = _norm_tokens(quote)
    if len(q) < 4:
        return False
    pool = [c for c in chunks if not cite_ids or c.cite_no in cite_ids]
    qset = set(q)
    for c in pool:
        text_tokens = set(_norm_tokens(c.text))
        if len(qset & text_tokens) / len(qset) >= threshold:
            return True
    return False
