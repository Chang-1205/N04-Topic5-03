from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.models import OriginalResult


def test_upstream_report_history_and_feedback_controls():
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    record = {
        "company_name": "NVIDIA",
        "stock_ticker": "NVDA",
        "date": "2026-11-11 15:00:00",
        "status": "complete",
        "feedback": None,
        "detailed_feedback": None,
        "original": OriginalResult(
            "NVIDIA",
            "NVDA",
            "test-model",
            sections={"market": "Market report", "value": "Value report",
                      "devil": "Devil report", "final": "**Bullish**"},
            financial_data="Current Price: 120\nMarket Cap: 1000000000\nTrailing P/E: 20\nTrailing EPS: 6",
        ),
        "improved": None,
    }
    app.session_state["history"] = [record]
    app.session_state["current_analysis_index"] = 0
    app.run(timeout=45)

    next(tab for tab in app.tabs if tab.label == "Full Pipeline & Upstream Comparison").run()
    assert not app.exception
    assert any(button.label == "👍 Upvote" for button in app.button)
    assert any(button.label == "View" for button in app.button)

    next(button for button in app.button if button.label == "👎 Downvote").click().run(timeout=45)
    assert app.session_state["history"][0]["feedback"] == "downvoted"
    assert any(field.label == "What could be improved in this analysis?"
               for field in app.text_area)
