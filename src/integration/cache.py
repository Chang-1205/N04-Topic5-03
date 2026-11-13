"""Cache JSON tren dia (TTL). Khong cache ket qua loi. Thu muc: .cache/quant (doi bang bien QUANT_CACHE_DIR)."""
from __future__ import annotations
import hashlib, json, os, pathlib, time


def _path(key, cache_dir=None):
    d = pathlib.Path(cache_dir or os.environ.get("QUANT_CACHE_DIR", ".cache/quant"))
    return d, d / (hashlib.md5(key.encode("utf-8")).hexdigest() + ".json")


def cached_call(key, ttl_seconds, fn, ok=lambda r: True, cache_dir=None):
    """Tra ket qua cache neu con han; neu khong goi fn(). Chi luu khi ok(result) la True."""
    d, p = _path(key, cache_dir)
    try:
        if p.exists() and time.time() - p.stat().st_mtime < ttl_seconds:
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass  # cache hong -> bo qua, goi lai fn
    result = fn()
    try:
        if ok(result):
            d.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:
        pass  # khong ghi duoc cache cung khong duoc lam hong ket qua
    return result
