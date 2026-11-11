"""Tien ich thuan Python (khong phu thuoc mang/UI) dung chung."""
from __future__ import annotations

import hashlib
import math
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

TRACKING_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                 "gclid", "fbclid", "ref", "cmpid")

STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were will with "
    "he she they their his her we our you your not but if than then so such into over under about after "
    "before more most also can could would should may might".split()
)


def normalize_url(url: str) -> str:
    """Chuan hoa URL: bo tham so tracking, fragment, dau '/' cuoi, ha chu thuong host."""
    if not url:
        return ""
    try:
        p = urlsplit(url.strip())
        query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                 if k.lower() not in TRACKING_KEYS]
        return urlunsplit((p.scheme.lower() or "https", p.netloc.lower(),
                           p.path.rstrip("/") or "/", urlencode(query), ""))
    except Exception:  # noqa: BLE001
        return url.strip()


def extract_domain(url: str) -> str:
    try:
        host = urlsplit(url).netloc.lower()
    except Exception:  # noqa: BLE001
        return ""
    return host[4:] if host.startswith("www.") else host


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def md5_text(text: str) -> str:
    return hashlib.md5(clean_text(text).encode("utf-8")).hexdigest()


def short_id(*parts: str, length: int = 10) -> str:
    return hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()[:length]


def tokenize(text: str, drop_stopwords: bool = True) -> list[str]:
    toks = re.findall(r"\w+", (text or "").lower())
    return [t for t in toks if t not in STOPWORDS] if drop_stopwords else toks


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def parse_cites(text: str) -> list[int]:
    """Trich moi so citation dang [1], [2][3], [1, 2] trong van ban."""
    out: list[int] = []
    for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", text or ""):
        out.extend(int(x) for x in re.findall(r"\d+", group))
    return out


def safe_float(value) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def compact_number(value, prefix: str = "") -> str:
    v = safe_float(value)
    if v is None:
        return "N/A"
    for unit, scale in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(v) >= scale:
            return f"{prefix}{v / scale:,.2f}{unit}"
    return f"{prefix}{v:,.2f}"


def pct(value, digits: int = 1) -> str:
    v = safe_float(value)
    return "N/A" if v is None else f"{v * 100:.{digits}f}%"


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def truncate(text: str, n: int = 300) -> str:
    text = clean_text(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"
