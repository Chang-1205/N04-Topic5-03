"""Lay bao cao tai chinh tu Yahoo Finance (yfinance) -> financial_data cho Quant Engine.

Doc lap voi Nguoi 1: chi can ticker (+ gia/EPS da co tu tools.get_stock_info).
Fail-soft: thieu dong nao thi bo trong dong do + canh bao, KHONG bia so.
"""
from __future__ import annotations
import math
from .cache import cached_call

ROWS = {
    "net_income": ("inc", ["Net Income Common Stockholders", "Net Income"]),
    "total_revenue": ("inc", ["Total Revenue", "Operating Revenue"]),
    "ebit": ("inc", ["EBIT", "Operating Income"]),
    "_tax": ("inc", ["Tax Provision"]),
    "_pretax": ("inc", ["Pretax Income"]),
    "shareholders_equity": ("bal", ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"]),
    "total_debt": ("bal", ["Total Debt"]),
    "cash": ("bal", ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"]),
    "operating_cash_flow": ("cf", ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]),
    "capex": ("cf", ["Capital Expenditure"]),
}
US_STATUTORY_TAX = 0.21


def _latest(df, names):
    """(gia tri, nhan ky) cua cot moi nhat; (None, None) neu thieu/NaN."""
    try:
        if df is None or getattr(df, "empty", True):
            return None, None
        for n in names:
            if n in df.index:
                v = df.loc[n].iloc[0]
                v = float(v)
                if math.isnan(v):
                    continue
                return v, str(df.columns[0])[:10]
    except Exception:
        pass
    return None, None


def fetch_financial_data(ticker, base=None, yf_module=None):
    """base: dict Yahoo da parse (vd {'Current Price': 350.69, 'Trailing EPS': 8.98}).
    Tra {'financial_data': {...}, 'status': success|partial|error, 'warnings': [...]}."""
    base, warnings = base or {}, []
    fd = {"scale": "units"}
    price = base.get("Current Price") or base.get("Previous Close")
    eps = base.get("Trailing EPS")
    if isinstance(price, (int, float)):
        fd["price"] = float(price)
    if isinstance(eps, (int, float)):
        fd["eps_ttm"] = float(eps)

    frames = {"inc": None, "bal": None, "cf": None}
    try:
        yf = yf_module
        if yf is None:
            import yfinance as yf
        t = yf.Ticker(ticker)
        for key, attr in (("inc", "financials"), ("bal", "balance_sheet"), ("cf", "cashflow")):
            try:
                frames[key] = getattr(t, attr)
            except Exception as e:
                warnings.append(f"Khong lay duoc {attr}: {type(e).__name__}")
    except Exception as e:
        warnings.append(f"yfinance loi: {type(e).__name__}: {e}")

    periods, raw = {}, {}
    for field, (src, names) in ROWS.items():
        v, label = _latest(frames[src], names)
        raw[field] = v
        if v is not None and not field.startswith("_"):
            fd[field] = v
            periods[field] = label
    if periods:
        fd["periods"] = periods

    tax, pretax = raw.get("_tax"), raw.get("_pretax")
    if tax is not None and pretax and pretax > 0 and 0 <= tax / pretax <= 1:
        fd["tax_rate"] = tax / pretax
    elif any(k in fd for k in ("ebit", "net_income")):
        fd["tax_rate"] = US_STATUTORY_TAX
        warnings.append("Khong tinh duoc thue suat thuc te -> GIA DINH 21% (thue lien bang My) de tinh ROIC")

    need = ["net_income", "total_revenue", "shareholders_equity", "operating_cash_flow", "capex", "ebit"]
    missing = [k for k in need if k not in fd]
    if missing:
        warnings.append(f"Thieu truong bao cao: {missing}")
    has_any = any(k in fd for k in need + ["price", "eps_ttm"])
    status = "error" if not has_any else ("success" if not missing and not warnings else "partial")
    return {"financial_data": fd, "status": status, "warnings": warnings}


def fetch_financial_data_cached(ticker, base=None, ttl_seconds=6 * 3600):
    return cached_call(f"fin::{ticker.upper()}", ttl_seconds,
                       lambda: fetch_financial_data(ticker, base),
                       ok=lambda r: r.get("status") != "error")
