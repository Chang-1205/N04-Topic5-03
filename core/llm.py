"""Lop LLM dung chung (Nguoi 3 va Nguoi 4 cung goi qua day).

* ``build_llm``  : tao ChatGoogleGenerativeAI (import tre de test khong can cai thu vien).
* ``invoke_text``: goi + retry loi tam thoi (429/5xx/timeout), tra ve chuoi thuan.
"""
from __future__ import annotations

import threading
import time

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)
_TRANSIENT = ("429", "500", "502", "503", "504", "timeout", "timed out", "unavailable",
              "overloaded", "temporarily", "deadline")


class LLMCounter:
    """Dem so lan goi LLM (ke ca retry) de bao cao hieu nang."""
    def __init__(self) -> None:
        self.calls = 0
        self._lock = threading.Lock()

    def inc(self) -> None:
        with self._lock:
            self.calls += 1


def build_llm(api_key: str, model: str | None = None, temperature: float | None = None):
    if not api_key:
        raise ValueError("Google Gemini API key is required.")
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "The Gemini integration is missing from this Python environment. "
            "Install the app dependencies with: "
            "python -m pip install -r requirements.txt. "
            "On Windows, run this using .venv\\Scripts\\python.exe."
        ) from exc
    return ChatGoogleGenerativeAI(
        model=model or settings.gemini_model,
        google_api_key=api_key,
        temperature=settings.llm_temperature if temperature is None else temperature,
    )


def response_text(response) -> str:
    """Chuan hoa phan hoi (mot so model tra content dang list cac phan)."""
    content = getattr(response, "content", response)
    if isinstance(content, list):
        parts = [p.get("text", "") if isinstance(p, dict) else str(p) for p in content]
        return "".join(parts)
    return str(content)


def invoke_text(llm, prompt: str, retries: int | None = None, counter: LLMCounter | None = None) -> str:
    retries = settings.llm_max_retries if retries is None else retries
    for attempt in range(retries + 1):
        if counter:
            counter.inc()
        try:
            return response_text(llm.invoke(prompt))
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).lower()
            transient = any(t in msg for t in _TRANSIENT)
            if attempt >= retries or not transient:
                raise
            delay = 1.5 * (2 ** attempt)
            log.warning("Temporary LLM error (%s). Retrying in %.1fs", str(exc)[:80], delay)
            time.sleep(delay)
    raise RuntimeError("unreachable")  # pragma: no cover
