"""Phan giai ticker -> ten cong ty de cac pipeline khong tim kiem bang ticker tran."""
from __future__ import annotations

import re
from functools import lru_cache

_SUFFIX = re.compile(r",?\s*(N\.V\.|Inc\.?|Corp\.?|Corporation|Ltd\.?|PLC|S\.A\.|Co\.?)\s*$", re.I)
_GENERIC = {"group", "holdings", "holding", "inc", "corp", "corporation", "company", "co", "ltd", "plc", "the"}


@lru_cache(maxsize=256)
def resolve_company(ticker: str) -> str:
    """Tra ve ten ngan (vd 'Nebius Group'); chuoi rong neu khong tra duoc."""
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info or {}
        name = info.get("longName") or info.get("shortName") or ""
        return _SUFFIX.sub("", name).strip()
    except Exception:  # noqa: BLE001
        return ""


def distinctive_tokens(company: str) -> list[str]:
    """Tu dac trung de doi chieu noi dung ('Nebius' tu 'Nebius Group')."""
    words = re.findall(r"[A-Za-z0-9]+", company.lower())
    return [w for w in words if w not in _GENERIC and len(w) > 2]