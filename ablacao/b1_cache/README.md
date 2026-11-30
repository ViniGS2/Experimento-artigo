# Variante B1 (ablação): só cache de leituras

Mesmo fluxo do A, mas as respostas do `catalog` e do `pricing` ficam em um cache em memória por
`CACHE_TTL` segundos (padrão 300). Item já em cache = nenhuma chamada de rede.

- Chamadas de rede por operação: **2N × taxa de erro do cache**.
- A vantagem depende da repetição de itens na carga (`--zipf-s`) e do tamanho do catálogo.
  Registre o `cache_hit_ratio` no artigo.
- Código: `gateway.py` (classe `TTLCache`, função `cached_get` e `build_page`).

Rodar este cenário isolado (na raiz do projeto, em três terminais):

```bash
python -m uvicorn services.catalog_service:app --port 8001
python -m uvicorn services.pricing_service:app --port 8002
CACHE_TTL=300 python -m uvicorn ablacao.b1_cache.gateway:app --port 8000
```
