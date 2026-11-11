"""Cache TTL trong tien trinh (thread-safe), khong can dich vu ngoai."""
from __future__ import annotations

import threading
import time


class TTLCache:
    def __init__(self, ttl_seconds: int = 900, max_items: int = 128):
        self.ttl = ttl_seconds
        self.max_items = max_items
        self._data: dict = {}
        self._lock = threading.RLock()

    def get(self, key):
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expires, value = item
            if time.time() > expires:
                self._data.pop(key, None)
                return None
            return value

    def set(self, key, value) -> None:
        with self._lock:
            if len(self._data) >= self.max_items:  # loai phan tu het han som nhat
                oldest = min(self._data, key=lambda k: self._data[k][0])
                self._data.pop(oldest, None)
            self._data[key] = (time.time() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        return len(self._data)
