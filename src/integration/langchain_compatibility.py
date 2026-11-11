"""Compatibility helpers for legacy LangChain imports."""

import importlib
import sys


def ensure_langchain_text_splitter_compat() -> None:
    """Restore the legacy splitter import used by the upstream ResearchAgent."""
    try:
        importlib.import_module("langchain.text_splitter")
    except ModuleNotFoundError as exc:
        if exc.name != "langchain.text_splitter":
            raise
        try:
            splitters = importlib.import_module("langchain_text_splitters")
        except ModuleNotFoundError as compat_exc:
            if compat_exc.name != "langchain_text_splitters":
                raise
            raise RuntimeError(
                "The upstream ResearchAgent requires langchain-text-splitters. "
                "Install the full dependencies with: "
                ".venv\\Scripts\\python.exe -m pip install -r requirements.txt"
            ) from compat_exc
        sys.modules["langchain.text_splitter"] = splitters
