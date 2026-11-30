"""Cache em memória com validade (TTL), usado pela versão otimizada e pela variante B1."""
import threading
import time


class TTLCache:
    def __init__(self, ttl: float):
        self.ttl = ttl
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key):
        now = time.monotonic()
        with self._lock:
            item = self._data.get(key)
            if item is not None and item[0] > now:
                return item[1]
            return None

    def set(self, key, value):
        with self._lock:
            self._data[key] = (time.monotonic() + self.ttl, value)
