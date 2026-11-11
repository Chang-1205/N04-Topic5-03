import importlib
import sys

import pytest

from src.integration.langchain_compatibility import ensure_langchain_text_splitter_compat


def test_upstream_langchain_text_splitter_import_compatibility():
    splitters = pytest.importorskip("langchain_text_splitters")
    previous = sys.modules.pop("langchain.text_splitter", None)
    try:
        ensure_langchain_text_splitter_compat()
        legacy_module = importlib.import_module("langchain.text_splitter")
        assert legacy_module.RecursiveCharacterTextSplitter is splitters.RecursiveCharacterTextSplitter
    finally:
        sys.modules.pop("langchain.text_splitter", None)
        if previous is not None:
            sys.modules["langchain.text_splitter"] = previous
