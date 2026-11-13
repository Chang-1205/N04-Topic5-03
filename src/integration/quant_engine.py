"""Quant Engine: tinh toan chi so tai chinh bang Python, khong de LLM tu tinh.

Co hai che do dung:
* Tinh thuan, offline:   ``calculate_metrics(raw, history) -> QuantResult``
* Real-time khi trinh bay: truyen ``on_step(step, message, data)`` vao ``fetch_market_data``,
  ``calculate_metrics`` hoac ``run_quant``. Moi buoc (bao gia, bao cao tai chinh, lich su gia,
  tung diem thanh phan, tin hieu) goi callback NGAY khi xong, de giao dien/terminal hien ket qua
  dan dan thay vi cho den het pipeline. Loi trong callback khong bao gio lam hong phan tich.
"""
from __future__ import annotations

import inspect
import math
import os
import statistics
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from config.settings import settings
from core.logger import get_logger
from core.models import QuantResult
from core.utils import compact_number, pct

log = get_logger(__name__)

# on_step(step, message, data): step la ma ngan ("quote", "score:valuation"...), message la cau
# hien thi cho nguoi xem, data la payload (dict/float/list) neu giao dien muon ve bieu do.
StepCallback = Callable[[str, str, Any], None]


def _emit(on_step: StepCallback | None, step: str, message: str, data: Any = None) -> None:
    """Goi callback an toan: loi hien thi khong duoc lam hong tinh toan."""
    if on_step is None:
        return
    try:
        on_step(step, message, data)
    except Exception as exc:  # noqa: BLE001
        log.debug("on_step callback failed at %s: %s", step, exc)


# (bad, good): bad -> 0 diem, good -> 100 diem.
# Neu good < bad, ham scale tu dong dao chieu.
THRESHOLDS = {
    "pe": (50.0, 15.0),
    "gross_margin": (0.20, 0.60),
    "operating_margin": (0.05, 0.30),
    "roe": (0.05, 0.25),
    "revenue_growth": (-0.05, 0.25),
    "debt_to_equity": (2.0, 0.3),
    "return_1y": (-0.20, 0.40),
    "volatility": (0.60, 0.20),
    "max_drawdown": (0.50, 0.15),
}

SCORE_LABELS = {
    "valuation": "Valuation",
    "profitability": "Profitability",
    "growth": "Growth",
    "health": "Financial health",
    "momentum": "Momentum",
    "stability": "Price stability",
}


# ------------------------------------------------------------------
# 1. KIEM TRA VA CHUAN HOA DU LIEU
# ------------------------------------------------------------------

def _number(value: Any) -> float | None:
    """Chuyen gia tri sang float; loai bool, None, NaN, inf va du lieu loi."""
    if isinstance(value, bool) or value is None:
        return None

    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None

    return number if math.isfinite(number) else None


def _mean(values: list[float | None]) -> float | None:
    """Tinh trung binh chi tren cac gia tri hop le."""
    valid_values = [v for v in values if v is not None]
    if not valid_values:
        return None

    return round(sum(valid_values) / len(valid_values), 1)


def _parse_day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _clean_history(history) -> list[tuple[str, float]]:
    """Bo gia khong hop le; sap xep theo ngay khi TAT CA ngay hop le.

    Neu co dong khong co ngay ISO (vi du du lieu mo phong "d0", "d1"...), giu nguyen thu tu
    dau vao thay vi xoa du lieu, de cac chi so khong phu thuoc lich (volatility, drawdown, SMA)
    van tinh duoc.
    """
    rows: list[tuple[date | None, str, float]] = []

    for item in history or []:
        try:
            raw_date, raw_price = item[0], item[1]
        except (TypeError, IndexError, KeyError):
            continue
        price = _number(raw_price)
        if price is None or price <= 0:
            continue
        rows.append((_parse_day(raw_date), str(raw_date)[:10], price))

    if rows and all(day is not None for day, _, _ in rows):
        rows.sort(key=lambda r: r[0])
        return [(day.isoformat(), price) for day, _, price in rows]

    return [(text, price) for _, text, price in rows]


# ------------------------------------------------------------------
# 2. CHAM DIEM
# ------------------------------------------------------------------

def scale(
    value: float | None,
    bad: float,
    good: float,
) -> float | None:
    """
    Anh xa gia tri ve thang diem 0-100.

    bad: moc tuong ung 0 diem.
    good: moc tuong ung 100 diem.

    Ho tro ca truong hop good < bad, vi du P/E va volatility.
    """
    value = _number(value)
    bad = _number(bad)
    good = _number(good)

    if value is None or bad is None or good is None or good == bad:
        return None

    score = 100 * (value - bad) / (good - bad)

    return round(max(0.0, min(100.0, score)), 1)


# ------------------------------------------------------------------
# 3. LAY DU LIEU THI TRUONG
# ------------------------------------------------------------------

def fetch_market_data(
    ticker: str,
    period: str | None = None,
    on_step: StepCallback | None = None,
) -> tuple[dict, list[tuple[str, float]]]:
    """
    Lay du lieu tu Yahoo Finance:
    - fast_info: gia, market cap, currency...
    - get_info: cac chi so tai chinh.
    - history: lich su gia.

    Moi nguon loi deu duoc xu ly rieng de tranh lam dung toan bo pipeline.
    ``on_step`` duoc goi ngay sau khi tung nguon tra ve ("quote", "fundamentals", "history").
    """
    import yfinance as yf

    symbol = str(ticker).strip().upper()
    stock = yf.Ticker(symbol)
    raw: dict = {}
    raw["fetched_at"] = datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M:%S (GMT+7)")

    # 1) Bao gia nhanh
    t0 = time.perf_counter()
    try:
        fast_info = stock.fast_info

        for key in (
            "last_price",
            "previous_close",
            "market_cap",
            "currency",
            "year_high",
            "year_low",
        ):
            try:
                value = fast_info.get(key)
                if value is not None:
                    raw[key] = value
            except Exception as exc:
                log.info("fast_info field %s unavailable: %s", key, str(exc)[:80])

    except Exception as exc:
        log.info("fast_info retrieval failed: %s", str(exc)[:80])

    quote_price = _number(raw.get("last_price"))
    _emit(
        on_step,
        "quote",
        f"Quote {symbol}: {compact_number(quote_price)} {raw.get('currency', '')}".strip()
        if quote_price is not None
        else f"Quote {symbol}: unavailable",
        {"seconds": round(time.perf_counter() - t0, 2), **{k: raw.get(k) for k in ("last_price", "market_cap", "currency")}},
    )

    # 2) Thong tin tai chinh
    t0 = time.perf_counter()
    try:
        info = stock.get_info() or {}

        keys = (
            "longName",
            "symbol",
            "trailingPE",
            "forwardPE",
            "trailingEps",
            "totalRevenue",
            "grossMargins",
            "operatingMargins",
            "debtToEquity",
            "returnOnEquity",
            "freeCashflow",
            "revenueGrowth",
            "profitMargins",
            "currentPrice",
            "marketCap",
            "beta",
            "sector",
            "industry",
        )

        for key in keys:
            value = info.get(key)
            if value is not None:
                raw[key] = value

    except Exception as exc:
        log.info("get_info retrieval failed: %s", str(exc)[:80])

    fundamentals = sum(
        1 for k in ("trailingPE", "grossMargins", "operatingMargins", "returnOnEquity",
                    "debtToEquity", "freeCashflow", "revenueGrowth") if k in raw
    )
    _emit(
        on_step,
        "fundamentals",
        f"Fundamentals: {raw.get('longName') or symbol} - {fundamentals}/7 core ratios available",
        {"seconds": round(time.perf_counter() - t0, 2), "company": raw.get("longName"), "ratios": fundamentals},
    )

    # 3) Lich su gia
    t0 = time.perf_counter()
    history: list[tuple[str, float]] = []

    try:
        hist = stock.history(
            period=period or settings.quant_history_period,
            auto_adjust=True,
        )

        if hist is not None and not hist.empty and "Close" in hist:
            close = hist["Close"].dropna()

            history = [
                (index.strftime("%Y-%m-%d"), float(value))
                for index, value in close.items()
                if _number(value) is not None and float(value) > 0
            ]

    except Exception as exc:
        log.info("Price-history retrieval failed: %s", str(exc)[:80])

    _emit(
        on_step,
        "history",
        f"Price history: {len(history)} trading days"
        + (f" ({history[0][0]} -> {history[-1][0]})" if history else " (unavailable)"),
        {"seconds": round(time.perf_counter() - t0, 2), "points": len(history)},
    )

    return raw, history


def fetch_market_data_cached(
    ticker: str,
    period: str | None = None,
    on_step: StepCallback | None = None,
    ttl_seconds: int | None = None,
) -> tuple[dict, list[tuple[str, float]]]:
    """
    fetch_market_data co cache dia ngan han (mac dinh 15 phut, doi bang QUANT_CACHE_TTL).

    Huu ich khi trinh bay: lan chay thu hai cung ticker tra ve gan nhu tuc thi va van song
    neu mang Wi-Fi hoi truong chap chon. Ket qua rong khong bao gio duoc cache.
    """
    from src.integration.cache import cached_call

    ttl = ttl_seconds
    if ttl is None:
        try:
            ttl = int(os.environ.get("QUANT_CACHE_TTL", "900"))
        except ValueError:
            ttl = 900

    symbol = str(ticker).strip().upper()
    period = period or settings.quant_history_period
    fetched_live = {"value": False}

    def _live():
        fetched_live["value"] = True
        raw, history = fetch_market_data(symbol, period, on_step)
        return {"raw": raw, "history": history}

    payload = cached_call(
        f"market::{symbol}::{period}",
        ttl,
        _live,
        ok=lambda r: bool(r.get("raw")) or bool(r.get("history")),
    )

    if not fetched_live["value"]:
        _emit(on_step, "cache", f"Cache hit for {symbol}: market data reused (TTL {ttl}s)", {"ttl": ttl})

    raw = payload.get("raw") or {}
    history = [(str(d), float(p)) for d, p in (payload.get("history") or [])]

    return raw, history


# ------------------------------------------------------------------
# 4. PHAN TICH LICH SU GIA
# ------------------------------------------------------------------

def price_stats(
    history: list[tuple[str, float]],
) -> dict[str, float | None]:
    """
    Tinh cac chi so tu lich su gia.

    return_1y chi duoc tinh khi co du lieu gan moc mot nam truoc
    ngay giao dich cuoi cung (sai lech toi da 7 ngay).
    """
    clean_history = _clean_history(history)

    out = {
        "return_1y": None,
        "volatility": None,
        "max_drawdown": None,
        "sma50": None,
        "sma200": None,
        "price_vs_sma200": None,
    }

    if not clean_history:
        return out

    parsed_dates = [_parse_day(d) for d, _ in clean_history]
    closes = [price for _, price in clean_history]

    # Return 1Y: so sanh voi gia tai moc gan mot nam truoc.
    if len(closes) >= 20 and all(d is not None for d in parsed_dates):
        dates = parsed_dates
        latest_date = dates[-1]
        target_date = latest_date - timedelta(days=365)

        closest_index = min(
            range(len(dates)),
            key=lambda i: abs((dates[i] - target_date).days),
        )

        date_difference = abs(
            (dates[closest_index] - target_date).days
        )

        if date_difference <= 7 and closes[closest_index] > 0:
            out["return_1y"] = (
                closes[-1] / closes[closest_index]
            ) - 1
    elif len(closes) >= 200:
        # Du lieu khong co ngay hop le: xap xi 1 nam = 252 phien gan nhat.
        base = closes[-253:][0]
        if base > 0:
            out["return_1y"] = closes[-1] / base - 1

    # Daily returns va annualized volatility.
    daily_returns = [
        closes[i] / closes[i - 1] - 1
        for i in range(1, len(closes))
        if closes[i - 1] > 0
    ]

    if len(daily_returns) >= 2:
        out["volatility"] = (
            statistics.pstdev(daily_returns) * math.sqrt(252)
        )

    # Maximum drawdown: luu duoi dang so duong.
    peak = closes[0]
    max_drawdown = 0.0

    for price in closes:
        peak = max(peak, price)
        drawdown = (peak - price) / peak
        max_drawdown = max(max_drawdown, drawdown)

    out["max_drawdown"] = max_drawdown

    # Moving averages.
    if len(closes) >= 50:
        out["sma50"] = sum(closes[-50:]) / 50

    if len(closes) >= 200:
        sma200 = sum(closes[-200:]) / 200
        out["sma200"] = sma200

        if sma200 > 0:
            out["price_vs_sma200"] = closes[-1] / sma200 - 1

    return out


# ------------------------------------------------------------------
# 5. TINH TOAN METRICS VA SCORECARD
# ------------------------------------------------------------------

def calculate_metrics(
    raw: dict | None,
    history: list[tuple[str, float]] | None = None,
    on_step: StepCallback | None = None,
) -> QuantResult:
    """
    Ham tinh toan thuan:
    - Khong goi API.
    - Khong su dung LLM de tinh chi so.
    - Chi tinh tren du lieu dau vao hop le.
    - ``on_step`` (tuy chon) duoc goi ngay khi xong tung nhom diem de hien thi real-time.
    """
    raw = raw if isinstance(raw, dict) else {}
    history = _clean_history(history)

    def pick(*keys: str) -> float | None:
        for key in keys:
            value = _number(raw.get(key))
            if value is not None:
                return value
        return None

    stats = price_stats(history)

    _emit(
        on_step,
        "price_stats",
        "Price statistics: "
        f"1Y return {pct(stats['return_1y'])}, volatility {pct(stats['volatility'])}, "
        f"max drawdown {pct(stats['max_drawdown'])}",
        stats,
    )

    # Debt/Equity:
    # Yahoo key debtToEquity tra ve theo phan tram.
    # Key debt_to_equity da chuan hoa duoc hieu la ty le.
    debt_equity = pick("debtToEquity")

    if debt_equity is not None:
        debt_equity /= 100.0
    else:
        debt_equity = pick("debt_to_equity")

    # Gia hien tai.
    price = pick("last_price", "currentPrice", "current_price")

    if price is None and history:
        price = _number(history[-1][1])

    # Cac metrics giu nguyen ten key cua A.
    metrics = {
        "current_price": price,
        "market_cap": pick("market_cap", "marketCap"),
        "trailing_pe": pick("trailingPE", "trailing_pe"),
        "forward_pe": pick("forwardPE", "forward_pe"),
        "trailing_eps": pick("trailingEps", "trailing_eps"),
        "revenue_growth": pick("revenueGrowth", "revenue_growth"),
        "gross_margin": pick("grossMargins", "gross_margin"),
        "operating_margin": pick("operatingMargins", "operating_margin"),
        "profit_margin": pick("profitMargins", "profit_margin"),
        "debt_to_equity": debt_equity,
        "return_on_equity": pick("returnOnEquity", "return_on_equity"),
        "free_cash_flow": pick("freeCashflow", "free_cash_flow"),
        "return_1y": stats["return_1y"],
        "volatility": stats["volatility"],
        "max_drawdown": stats["max_drawdown"],
        "sma50": stats["sma50"],
        "sma200": stats["sma200"],
        "price_vs_sma200": stats["price_vs_sma200"],
    }

    t = THRESHOLDS

    # Valuation: uu tien trailing P/E, neu thieu thi dung forward P/E.
    pe = metrics["trailing_pe"]

    if pe is None:
        pe = metrics["forward_pe"]

    if pe is not None and pe > 0:
        valuation = scale(pe, *t["pe"])
    elif pe is not None:
        # P/E am/khong duong khong duoc xem la dinh gia re.
        valuation = 5.0
    else:
        valuation = None

    # Profitability: chi tinh trung binh cac chi so co du lieu.
    profitability = _mean([
        scale(metrics["gross_margin"], *t["gross_margin"]),
        scale(metrics["operating_margin"], *t["operating_margin"]),
        scale(metrics["return_on_equity"], *t["roe"]),
    ])

    # Health: Debt/Equity va Free Cash Flow.
    fcf = metrics["free_cash_flow"]

    fcf_score = None
    if fcf is not None:
        fcf_score = 100.0 if fcf > 0 else 20.0

    health = _mean([
        scale(metrics["debt_to_equity"], *t["debt_to_equity"]),
        fcf_score,
    ])

    # Momentum: Return 1Y va vi tri gia so voi SMA200.
    sma_position = None

    if metrics["price_vs_sma200"] is not None:
        sma_position = (
            100.0
            if metrics["price_vs_sma200"] > 0
            else 30.0
        )

    momentum = _mean([
        scale(metrics["return_1y"], *t["return_1y"]),
        sma_position,
    ])

    # Stability: volatility va max drawdown.
    stability = _mean([
        scale(metrics["volatility"], *t["volatility"]),
        scale(metrics["max_drawdown"], *t["max_drawdown"]),
    ])

    scorecard = {
        "valuation": valuation,
        "profitability": profitability,
        "growth": scale(
            metrics["revenue_growth"],
            *t["revenue_growth"],
        ),
        "health": health,
        "momentum": momentum,
        "stability": stability,
    }

    for key, value in scorecard.items():
        _emit(
            on_step,
            f"score:{key}",
            f"{SCORE_LABELS[key]}: "
            + (f"{value:.1f}/100" if value is not None else "n/a (insufficient data)"),
            {"key": key, "score": value},
        )

    # Chi tinh overall khi co it nhat 3 nhom co diem.
    available_scores = [
        value
        for value in scorecard.values()
        if value is not None
    ]

    overall_score = (
        round(sum(available_scores) / len(available_scores), 1)
        if len(available_scores) >= 3
        else None
    )

    signals = build_signals(metrics)

    _emit(
        on_step,
        "overall",
        "Overall quantitative score: "
        + (f"{overall_score:.1f}/100" if overall_score is not None else "n/a (fewer than 3 groups scored)"),
        {"overall_score": overall_score},
    )
    for signal in signals:
        _emit(on_step, "signal", f"Signal: {signal}", signal)

    return QuantResult(
        metrics=metrics,
        scorecard=scorecard,
        overall_score=overall_score,
        signals=signals,
        price_history=history,
        raw=dict(raw),
        company_name=str(raw.get("longName") or ""),
        currency=str(raw.get("currency") or "USD"),
    )


# ------------------------------------------------------------------
# 6. TAO TIN HIEU PHAN TICH
# ------------------------------------------------------------------

def build_signals(metrics: dict) -> list[str]:
    signals: list[str] = []

    pe = metrics.get("trailing_pe")

    if pe is not None:
        if pe > 35:
            signals.append(
                "High P/E (>35): substantial growth expectations may already be priced in."
            )
        elif pe <= 0:
            signals.append(
                "Negative P/E: the company is not profitable on a trailing basis."
            )
        elif pe < 15:
            signals.append(
                "Low P/E (<15): inexpensive on earnings; verify earnings quality."
            )
        else:
            signals.append(f"P/E is in a mid-range ({pe:.1f}).")

    gross_margin = metrics.get("gross_margin")

    if gross_margin is not None and gross_margin >= 0.50:
        signals.append(
            f"Gross margin {pct(gross_margin)}: potential pricing-power/intangible-asset signal (a moat proxy, not proof)."
        )

    operating_margin = metrics.get("operating_margin")

    if operating_margin is not None and operating_margin >= 0.25:
        signals.append(
            f"Operating margin {pct(operating_margin)} is high, indicating strong operating efficiency."
        )

    roe = metrics.get("return_on_equity")

    if roe is not None and roe >= 0.20:
        signals.append(
            f"ROE {pct(roe)} >= 20%: strong return on equity."
        )

    debt = metrics.get("debt_to_equity")

    if debt is not None and debt > 1.5:
        signals.append(
            f"High leverage (debt/equity {debt:.2f}x)."
        )

    fcf = metrics.get("free_cash_flow")

    if fcf is not None and fcf < 0:
        signals.append("Free cash flow is negative.")

    drawdown = metrics.get("max_drawdown")

    if drawdown is not None and drawdown > 0.35:
        signals.append(
            f"1Y maximum drawdown of {pct(drawdown)} indicates substantial price volatility."
        )

    sma_position = metrics.get("price_vs_sma200")

    if sma_position is not None:
        if sma_position > 0:
            signals.append("Price is above SMA200 (positive long-term trend).")
        else:
            signals.append("Price is below SMA200 (weak long-term trend).")

    if not signals:
        signals.append(
            "Insufficient data for threshold signals; interpret available metrics in industry context."
        )

    return signals


# ------------------------------------------------------------------
# 6b. CHAY TRON GOI (DUNG CHO DEMO REAL-TIME)
# ------------------------------------------------------------------

def _accepts_on_step(fn: Callable) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "on_step" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def run_quant(
    ticker: str,
    on_step: StepCallback | None = None,
    fetcher: Callable[..., tuple[dict, list]] | None = None,
    use_cache: bool = False,
) -> QuantResult:
    """
    Lay du lieu + tinh toan trong mot lenh, phat su kien tung buoc.

    fetcher: ham (ticker) -> (raw, history) de thay Yahoo Finance (test/offline). Neu fetcher
    nhan duoc tham so ``on_step`` thi no duoc truyen vao; neu khong, chi phat su kien o buoc tinh.
    """
    symbol = str(ticker).strip().upper()
    if not symbol:
        raise ValueError("Ticker must not be empty.")

    if fetcher is None:
        fetcher = fetch_market_data_cached if use_cache else fetch_market_data

    try:
        if _accepts_on_step(fetcher):
            raw, history = fetcher(symbol, on_step=on_step)
        else:
            raw, history = fetcher(symbol)
            _emit(
                on_step,
                "fetch",
                f"Fetched {len(raw or {})} fields and {len(history or [])} price points",
                None,
            )
    except Exception as exc:
        log.warning("Market data fetch failed for %s: %s", symbol, exc)
        _emit(on_step, "fetch_error", f"Market data fetch failed: {type(exc).__name__}: {exc}", None)
        return QuantResult()

    return calculate_metrics(raw, history, on_step=on_step)


# ------------------------------------------------------------------
# 7. DINH DANG DU LIEU CHO LLM
# ------------------------------------------------------------------

def format_for_llm(q: QuantResult) -> tuple[str, str]:
    """Tra ve (financial_text, quant_summary) de dua vao prompt."""
    metrics = q.metrics

    lines = [
        f"Company: {q.company_name or 'N/A'}",
        f"Price: {compact_number(metrics.get('current_price'))} {q.currency}",
        f"Data retrieved at: {q.raw.get('fetched_at', 'N/A')}",
        f"Market cap: {compact_number(metrics.get('market_cap'))}",
        f"Trailing P/E: {metrics.get('trailing_pe')}",
        f"Forward P/E: {metrics.get('forward_pe')}",
        f"Trailing EPS: {metrics.get('trailing_eps')}",
        f"Revenue growth: {pct(metrics.get('revenue_growth'))}",
        f"Gross margin: {pct(metrics.get('gross_margin'))}",
        f"Operating margin: {pct(metrics.get('operating_margin'))}",
        f"ROE: {pct(metrics.get('return_on_equity'))}",
        f"Debt/Equity (x): {metrics.get('debt_to_equity')}",
        f"Free cash flow: {compact_number(metrics.get('free_cash_flow'))}",
        f"1Y return: {pct(metrics.get('return_1y'))}",
        f"Annualized volatility: {pct(metrics.get('volatility'))}",
        f"Max drawdown 1Y: {pct(metrics.get('max_drawdown'))}",
        f"Price vs SMA200: {pct(metrics.get('price_vs_sma200'))}",
    ]

    if q.price_history:
        lines.insert(
            0,
            f"Price as of: {q.price_history[-1][0]} daily close "
            "(delayed, not real-time); ratios come from the latest reported quarter.",
        )

    financial_text = (
        "\n".join(lines)
        if q.available
        else "No financial data available."
    )

    quant_summary = "; ".join(
        f"{SCORE_LABELS[key]}={value}"
        for key, value in q.scorecard.items()
        if value is not None
    ) or "insufficient data"

    quant_summary += (
        f" | overall={q.overall_score} | signals: "
        + " ".join(q.signals[:5])
    )

    return financial_text, quant_summary