"""Variante B1 (ablação): só o cache de leituras (Caching of Read Requests).

Mesmo fluxo do baseline A, mas as respostas dos serviços ficam em memória por CACHE_TTL
segundos (padrão 300). Serve para isolar o efeito do cache dentro da versão otimizada.
"""
import os

from services.gateway_core import CATALOG_URL, PRICING_URL, create_app, http_get, stats
from services.ttl_cache import TTLCache

cache = TTLCache(float(os.getenv("CACHE_TTL", "300")))


def cached_get(key, url: str):
    value = cache.get(key)
    if value is not None:
        stats.add(cache_hits=1)
        return value
    stats.add(cache_misses=1)
    value = http_get(url)
    cache.set(key, value)
    return value


def build_page(ids: list) -> list:
    items = []
    for pid in ids:
        product = cached_get(("product", pid), f"{CATALOG_URL}/products/{pid}")
        price = cached_get(("price", pid), f"{PRICING_URL}/prices/{pid}")
        items.append({**product, "price": price["price"]})
    return items


app = create_app("B1", build_page)
