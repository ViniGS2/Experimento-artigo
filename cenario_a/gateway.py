"""Cenário A (baseline): chamadas síncronas, sem cache, uma requisição por item e por serviço.

Para N itens, cada operação faz 2N chamadas de rede (N ao catalog e N ao pricing), em sequência.
"""
from services.gateway_core import CATALOG_URL, PRICING_URL, create_app, http_get


def build_page(ids: list) -> list:
    items = []
    for pid in ids:
        product = http_get(f"{CATALOG_URL}/products/{pid}")
        price = http_get(f"{PRICING_URL}/prices/{pid}")
        items.append({**product, "price": price["price"]})
    return items


app = create_app("A", build_page)
