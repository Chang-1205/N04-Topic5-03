"""NGUOI 4 — Quant engine: lay du lieu thi truong, tinh chi so, cham diem minh bach.

Ham tinh toan la THUAN (khong mang) nen test duoc offline:
    calculate_metrics(raw, history) -> QuantResult
Cac nguong cham diem nam trong ``THRESHOLDS`` de nhom tinh chinh; day la heuristic mo ta,
khong phai mo hinh dinh gia.
"""
from __future__ import annotations

import math
import statistics

from config.settings import settings
from core.logger import get_logger
from core.models import QuantResult
from core.utils import compact_number, pct, safe_float

log = get_logger(__name__)

# (xau, tot): gia tri <= "xau" → 0 diem, >= "tot" → 100 diem (dao chieu neu tot < xau)
THRESHOLDS = {
    "pe": (50.0, 15.0), "gross_margin": (0.20, 0.60), "operating_margin": (0.05, 0.30),
    "roe": (0.05, 0.25), "revenue_growth": (-0.05, 0.25), "debt_to_equity": (2.0, 0.3),
    "return_1y": (-0.20, 0.40), "volatility": (0.60, 0.20), "max_drawdown": (0.50, 0.15),
}
SCORE_LABELS = {"valuation": "Valuation", "profitability": "Profitability", "growth": "Growth",
                "health": "Financial health", "momentum": "Momentum", "stability": "Price stability"}


def scale(value: float | None, bad: float, good: float) -> float | None:
    """Anh xa tuyen tinh ve 0–100 (kep hai dau)."""
    if value is None:
        return None
    return round(100 * max(0.0, min(1.0, (value - bad) / (good - bad))), 1)


def _mean(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


# ------------------------------------------------------------------ lay du lieu (mang)
def fetch_market_data(ticker: str, period: str | None = None) -> tuple[dict, list[tuple[str, float]]]:
    """Mot lan lay: fast_info + info (du phong) + lich su gia. Moi loi deu fail-soft."""
    import yfinance as yf

    stock = yf.Ticker(ticker)
    raw: dict = {}
    try:
        fi = stock.fast_info
        for key in ("last_price", "previous_close", "market_cap", "currency", "year_high", "year_low"):
            try:
                raw[key] = fi.get(key)
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        log.info("fast_info retrieval failed: %s", str(exc)[:80])
    try:
        info = stock.get_info()
        for k in ("longName", "symbol", "trailingPE", "forwardPE", "trailingEps", "totalRevenue", "grossMargins",
                  "operatingMargins", "debtToEquity", "returnOnEquity", "freeCashflow", "revenueGrowth",
                  "profitMargins", "currentPrice", "sector", "industry"):
            if info.get(k) is not None:
                raw[k] = info[k]
    except Exception as exc:  # noqa: BLE001
        log.info("get_info retrieval failed: %s", str(exc)[:80])
    history: list[tuple[str, float]] = []
    try:
        hist = stock.history(period=period or settings.quant_history_period, auto_adjust=True)
        close = hist["Close"].dropna()
        history = [(idx.strftime("%Y-%m-%d"), float(v)) for idx, v in close.items()]
    except Exception as exc:  # noqa: BLE001
        log.info("Price-history retrieval failed: %s", str(exc)[:80])
    return raw, history


# ------------------------------------------------------------------ tinh toan thuan
def price_stats(history: list[tuple[str, float]]) -> dict[str, float | None]:
    closes = [p for _, p in history if p and p > 0]
    out: dict[str, float | None] = {"return_1y": None, "volatility": None, "max_drawdown": None,
                                    "sma50": None, "sma200": None, "price_vs_sma200": None}
    if len(closes) < 20:
        return out
    out["return_1y"] = closes[-1] / closes[0] - 1
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    out["volatility"] = statistics.pstdev(rets) * math.sqrt(252)
    peak, mdd = closes[0], 0.0
    for p in closes:
        peak = max(peak, p)
        mdd = max(mdd, (peak - p) / peak)
    out["max_drawdown"] = mdd
    if len(closes) >= 50:
        out["sma50"] = sum(closes[-50:]) / 50
    if len(closes) >= 200:
        out["sma200"] = sum(closes[-200:]) / 200
        out["price_vs_sma200"] = closes[-1] / out["sma200"] - 1
    return out


def calculate_metrics(raw: dict, history: list[tuple[str, float]] | None = None) -> QuantResult:
    history = history or []

    def pick(*keys):
        for k in keys:
            v = safe_float(raw.get(k))
            if v is not None:
                return v
        return None

    stats = price_stats(history)
    de_pct = pick("debtToEquity")
    price = pick("last_price", "currentPrice") or (history[-1][1] if history else None)
    metrics = {
        "current_price": price, "market_cap": pick("market_cap", "marketCap"),
        "trailing_pe": pick("trailingPE"), "forward_pe": pick("forwardPE"), "trailing_eps": pick("trailingEps"),
        "revenue_growth": pick("revenueGrowth"), "gross_margin": pick("grossMargins"),
        "operating_margin": pick("operatingMargins"), "profit_margin": pick("profitMargins"),
        "debt_to_equity": de_pct / 100 if de_pct is not None else None,   # Yahoo tra theo %, doi sang ty le
        "return_on_equity": pick("returnOnEquity"), "free_cash_flow": pick("freeCashflow"), **stats,
    }
    t = THRESHOLDS
    pe = metrics["trailing_pe"] if metrics["trailing_pe"] is not None else metrics["forward_pe"]
    valuation = scale(pe, *t["pe"]) if (pe is not None and pe > 0) else (5.0 if pe is not None else None)
    fcf = metrics["free_cash_flow"]
    sma_pos = None if metrics["price_vs_sma200"] is None else (100.0 if metrics["price_vs_sma200"] > 0 else 30.0)
    scorecard = {
        "valuation": valuation,
        "profitability": _mean([scale(metrics["gross_margin"], *t["gross_margin"]),
                                scale(metrics["operating_margin"], *t["operating_margin"]),
                                scale(metrics["return_on_equity"], *t["roe"])]),
        "growth": scale(metrics["revenue_growth"], *t["revenue_growth"]),
        "health": _mean([scale(metrics["debt_to_equity"], *t["debt_to_equity"]),
                         None if fcf is None else (100.0 if fcf > 0 else 20.0)]),
        "momentum": _mean([scale(metrics["return_1y"], *t["return_1y"]), sma_pos]),
        "stability": _mean([scale(metrics["volatility"], *t["volatility"]),
                            scale(metrics["max_drawdown"], *t["max_drawdown"])]),
    }
    available = [v for v in scorecard.values() if v is not None]
    overall = round(sum(available) / len(available), 1) if len(available) >= 3 else None
    return QuantResult(metrics=metrics, scorecard=scorecard, overall_score=overall,
                       signals=build_signals(metrics), price_history=history, raw=raw,
                       company_name=str(raw.get("longName") or ""), currency=str(raw.get("currency") or "USD"))


def build_signals(m: dict) -> list[str]:
    signals: list[str] = []
    pe = m.get("trailing_pe")
    if pe is not None:
        signals.append("High P/E (>35): substantial growth expectations may already be priced in." if pe > 35 else
                       "Low P/E (<15): inexpensive on earnings; verify earnings quality." if 0 < pe < 15 else
                       f"P/E is in a mid-range ({pe:.1f}).")
    if (gross := m.get("gross_margin")) is not None and gross >= 0.5:
        signals.append(f"Gross margin {pct(gross)}: potential pricing-power/intangible-asset signal (a moat proxy, not proof).")
    if (operating := m.get("operating_margin")) is not None and operating >= 0.25:
        signals.append(f"Operating margin {pct(operating)} is high, indicating strong operating efficiency.")
    if (roe := m.get("return_on_equity")) is not None and roe >= 0.20:
        signals.append(f"ROE {pct(roe)} ≥ 20%: strong return on equity.")
    if (debt := m.get("debt_to_equity")) is not None and debt > 1.5:
        signals.append(f"High leverage (debt/equity {debt:.2f}x).")
    if (fcf := m.get("free_cash_flow")) is not None and fcf < 0:
        signals.append("Free cash flow is negative.")
    if (drawdown := m.get("max_drawdown")) is not None and drawdown > 0.35:
        signals.append(f"1Y maximum drawdown of {pct(drawdown)} indicates substantial price volatility.")
    if (sma_position := m.get("price_vs_sma200")) is not None:
        signals.append("Price is above SMA200 (positive long-term trend)." if sma_position > 0 else
                       "Price is below SMA200 (weak long-term trend).")
    return signals


def format_for_llm(q: QuantResult) -> tuple[str, str]:
    """(financial_text, quant_summary) dua vao prompt."""
    m = q.metrics
    lines = [f"Company: {q.company_name or 'N/A'}", f"Price: {compact_number(m.get('current_price'))} {q.currency}",
             f"Market cap: {compact_number(m.get('market_cap'))}",
             f"Trailing P/E: {m.get('trailing_pe')}", f"Forward P/E: {m.get('forward_pe')}",
             f"Trailing EPS: {m.get('trailing_eps')}", f"Revenue growth: {pct(m.get('revenue_growth'))}",
             f"Gross margin: {pct(m.get('gross_margin'))}", f"Operating margin: {pct(m.get('operating_margin'))}",
             f"ROE: {pct(m.get('return_on_equity'))}", f"Debt/Equity (x): {m.get('debt_to_equity')}",
             f"Free cash flow: {compact_number(m.get('free_cash_flow'))}",
             f"1Y return: {pct(m.get('return_1y'))}", f"Annualized volatility: {pct(m.get('volatility'))}",
             f"Max drawdown 1Y: {pct(m.get('max_drawdown'))}"]
    fin = "\n".join(lines) if q.available else "No financial data available."
    summary = "; ".join(f"{SCORE_LABELS[k]}={v}" for k, v in q.scorecard.items() if v is not None) or "insufficient data"
    summary += f" | overall={q.overall_score} | signals: " + " ".join(q.signals[:5])
    return fin, summary
