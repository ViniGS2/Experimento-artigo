"""Cenário B (versão otimizada): reúne as práticas selecionadas a partir de [19].

Combina duas práticas, ambas implementáveis no código dos serviços:

  1. Cache de leituras (Caching of Read Requests): o que já foi buscado fica em memória por
     CACHE_TTL segundos (padrão 300), e o item em cache não gera chamada de rede.
  2. Agrupamento de requisições (Request Bundle): o que NÃO está em cache é buscado em
     UMA chamada em lote por serviço, em vez de uma chamada por item.

Resultado: com cache quente, a operação não faz nenhuma chamada de rede; com cache frio,
faz no máximo 2 (uma ao catalog e uma ao pricing), qualquer que seja o número de itens.
O estilo arquitetural é o mesmo do baseline (microsserviços com gateway).
"""
import os

from services.gateway_core import CATALOG_URL, PRICING_URL, create_app, http_post, stats
from services.ttl_cache import TTLCache

cache = TTLCache(float(os.getenv("CACHE_TTL", "300")))


def _lookup(kind: str, ids: list):
    """Separa os ids em (encontrados no cache, faltantes), contando acertos e erros."""
    found, missing = {}, []
    for pid in ids:
        value = cache.get((kind, pid))
        if value is not None:
            stats.add(cache_hits=1)
            found[pid] = value
        else:
            stats.add(cache_misses=1)
            if pid not in missing:
                missing.append(pid)
    return found, missing


def _fetch_missing(kind: str, url: str, found: dict, missing: list) -> dict:
    """Uma única chamada em lote para tudo o que faltou, e guarda o resultado no cache."""
    if missing:
        for item in http_post(url, missing):
            cache.set((kind, item["id"]), item)
            found[item["id"]] = item
    return found


def build_page(ids: list) -> list:
    products, missing_p = _lookup("product", ids)
    prices, missing_r = _lookup("price", ids)
    products = _fetch_missing("product", f"{CATALOG_URL}/products/batch", products, missing_p)
    prices = _fetch_missing("price", f"{PRICING_URL}/prices/batch", prices, missing_r)
    return [{**products[pid], "price": prices[pid]["price"]} for pid in ids]


app = create_app("B", build_page)
