"""Cenário B2: agrupamento de requisições (Request Bundle).

Em vez de uma chamada por item, o gateway envia todos os ids de uma vez a cada serviço:
são 2 chamadas de rede por operação, independentemente do número de itens N.
"""
from services.gateway_core import CATALOG_URL, PRICING_URL, create_app, http_post


def build_page(ids: list) -> list:
    products = http_post(f"{CATALOG_URL}/products/batch", ids)
    prices = http_post(f"{PRICING_URL}/prices/batch", ids)
    price_by_id = {p["id"]: p["price"] for p in prices}
    return [{**p, "price": price_by_id[p["id"]]} for p in products]


app = create_app("B2", build_page)
