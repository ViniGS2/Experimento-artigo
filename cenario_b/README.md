# Cenário B (Refatorado)

Mesma aplicação e mesmo estilo do baseline, reescrita com as práticas selecionadas a partir de [19]
(ver `docs/DECISOES_ARQUITETURAIS.md`):

1. **Cache de leituras** (*Caching of Read Requests*): item já visto não gera chamada de rede.
2. **Agrupamento de requisições** (*Request Bundle*): o que falta é buscado em uma chamada em lote
   por serviço.

- Chamadas de rede por operação: **0** com cache quente; **no máximo 2** com cache frio.
- Código: `gateway.py` (e `services/ttl_cache.py`).

Rodar isolado (na raiz do projeto, em três terminais):

```bash
python -m uvicorn services.catalog_service:app --port 8001
python -m uvicorn services.pricing_service:app --port 8002
CACHE_TTL=300 python -m uvicorn cenario_b.gateway:app --port 8000
```
