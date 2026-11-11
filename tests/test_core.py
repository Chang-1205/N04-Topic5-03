"""Test CORE dung chung."""
from core.cache import TTLCache
from core.llm import response_text
from core.timing import StageTimer
from core.utils import clean_text, jaccard, md5_text, normalize_url, parse_cites, safe_float, tokenize


def test_url_tracking_removed():
    assert normalize_url("HTTPS://Example.com/a/?utm_source=x") == "https://example.com/a"


def test_md5_stable():
    assert md5_text("hello  world") == md5_text("hello world")


def test_parse_cites_variants():
    assert parse_cites("a [1][2] b [3, 4] [x]") == [1, 2, 3, 4]


def test_safe_float():
    assert safe_float("3.5") == 3.5 and safe_float(None) is None and safe_float(float("nan")) is None


def test_cache_ttl_and_eviction():
    c = TTLCache(ttl_seconds=60, max_items=2)
    c.set("a", 1); c.set("b", 2); c.set("c", 3)
    assert len(c) == 2 and c.get("c") == 3
    expired = TTLCache(ttl_seconds=-1)
    expired.set("x", 1)
    assert expired.get("x") is None


def test_response_text_handles_list_parts():
    class R:
        content = [{"type": "text", "text": "ab"}, {"type": "text", "text": "cd"}]
    assert response_text(R()) == "abcd"


def test_timer_records_stage():
    t = StageTimer()
    with t.stage("x"):
        pass
    assert "x" in t.stages and t.total >= 0


def test_jaccard_and_tokenize():
    assert jaccard({"a", "b"}, {"b", "c"}) == 1 / 3
    assert "the" not in tokenize("the GPU demand")
    assert clean_text("a \n b") == "a b"
