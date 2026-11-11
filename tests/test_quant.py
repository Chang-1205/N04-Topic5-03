"""Test NGUOI 4 — Quant (thuan, khong mang)."""
from src.integration.quant_engine import calculate_metrics, format_for_llm, price_stats, scale


def test_scale_both_directions_and_clamp():
    assert scale(15, 50, 15) == 100 and scale(50, 50, 15) == 0 and scale(0.0, 50, 15) == 100
    assert scale(0.3, 0.2, 0.6) == 25.0 and scale(None, 1, 2) is None


def test_price_stats():
    hist = [(str(i), 100.0 + i) for i in range(260)]
    s = price_stats(hist)
    assert s["return_1y"] > 0 and s["max_drawdown"] == 0 and s["sma200"] is not None
    assert price_stats(hist[:5])["return_1y"] is None


def test_debt_to_equity_normalised_from_percent():
    q = calculate_metrics({"debtToEquity": 150})
    assert q.metrics["debt_to_equity"] == 1.5


def test_empty_data_is_safe():
    q = calculate_metrics({}, [])
    assert not q.available and q.overall_score is None
    assert format_for_llm(q)[0] == "No financial data available."


def test_scorecard_and_signals():
    raw = {"trailingPE": 45, "grossMargins": 0.75, "operatingMargins": 0.5, "returnOnEquity": 0.5,
           "debtToEquity": 20, "freeCashflow": 1e9, "revenueGrowth": 0.4}
    q = calculate_metrics(raw, [(str(i), 100 + i * 0.2) for i in range(260)])
    assert q.scorecard["profitability"] == 100 and q.scorecard["valuation"] < 20
    assert q.overall_score and any("High P/E" in s for s in q.signals)
