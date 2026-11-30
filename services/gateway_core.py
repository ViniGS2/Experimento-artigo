"""Infraestrutura comum aos gateways dos três cenários.

Aqui ficam só as partes que NÃO podem variar entre cenários (cliente HTTP, contadores e
endpoints), para que a única diferença entre A, B1 e B2 seja a prática testada, que fica
em cenario_a/gateway.py, cenario_b1/gateway.py e cenario_b2/gateway.py.

A operação de negócio é GET /product-page?ids=1,2,3 e devolve, para cada id, os dados do
catálogo mais o preço. A resposta é idêntica nos três cenários.
"""
import os
import threading
from typing import Callable

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse

CATALOG_URL = os.getenv("CATALOG_URL", "http://127.0.0.1:8001")
PRICING_URL = os.getenv("PRICING_URL", "http://127.0.0.1:8002")

# Cliente HTTP síncrono, compartilhado (thread-safe), com reaproveitamento de conexões.
client = httpx.Client(
    timeout=10.0,
    limits=httpx.Limits(max_connections=200, max_keepalive_connections=100),
)


class Stats:
    """Contadores usados para explicar os resultados (chamadas por operação, acertos de cache)."""

    FIELDS = ("operations", "downstream_calls", "cache_hits", "cache_misses")

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            for f in self.FIELDS:
                setattr(self, f, 0)

    def add(self, **kw):
        with self._lock:
            for k, v in kw.items():
                setattr(self, k, getattr(self, k) + v)

    def snapshot(self) -> dict:
        with self._lock:
            return {f: getattr(self, f) for f in self.FIELDS}


stats = Stats()

METRIC_HELP = {
    "operations": "Operações de negócio concluídas (páginas de produto montadas)",
    "downstream_calls": "Chamadas de rede feitas pelo gateway aos serviços dependentes",
    "cache_hits": "Consultas ao cache que encontraram o item",
    "cache_misses": "Consultas ao cache que não encontraram o item",
}


def http_get(url: str):
    """GET a um serviço dependente (conta como uma chamada de rede)."""
    r = client.get(url)
    r.raise_for_status()
    stats.add(downstream_calls=1)
    return r.json()


def http_post(url: str, ids: list):
    """POST em lote a um serviço dependente (conta como uma chamada de rede)."""
    r = client.post(url, json={"ids": ids})
    r.raise_for_status()
    stats.add(downstream_calls=1)
    return r.json()


def create_app(scenario: str, build_page: Callable[[list], list]) -> FastAPI:
    """Monta o gateway de um cenário. `build_page(ids)` é a única parte que muda."""
    app = FastAPI(title=f"gateway-{scenario}")

    @app.get("/health")
    def health():
        return {"status": "ok", "scenario": scenario}

    @app.get("/product-page")
    def product_page(ids: str = Query(..., description="ids separados por vírgula")):
        try:
            id_list = [int(x) for x in ids.split(",") if x]
        except ValueError:
            raise HTTPException(status_code=400, detail="ids inválidos")
        try:
            items = build_page(id_list)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"falha em serviço dependente: {exc}")
        stats.add(operations=1)
        return {"items": items}

    @app.get("/stats")
    def get_stats():
        return {"scenario": scenario, **stats.snapshot()}

    @app.post("/stats/reset")
    def reset_stats():
        stats.reset()
        return {"status": "reset"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics():
        """Contadores no formato de texto do Prometheus (monitoramento contínuo)."""
        snap = stats.snapshot()
        lines = []
        for field, help_text in METRIC_HELP.items():
            name = f"gateway_{field}_total"
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} counter")
            lines.append(f'{name}{{scenario="{scenario}"}} {snap[field]}')
        return "\n".join(lines) + "\n"

    return app
