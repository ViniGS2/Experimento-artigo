# Cenário A (Baseline)

Implementação convencional: para cada item da página, o gateway chama o `catalog` e o `pricing`,
uma requisição por item e por serviço, de forma síncrona e **sem cache**.

- Chamadas de rede por operação: **2N** (N = itens por operação).
- Código: `gateway.py` (só a função `build_page`).

Rodar isolado (na raiz do projeto, em três terminais):

```bash
python -m uvicorn services.catalog_service:app --port 8001
python -m uvicorn services.pricing_service:app --port 8002
python -m uvicorn cenario_a.gateway:app --port 8000
```

Teste: `curl "http://127.0.0.1:8000/product-page?ids=1,2,3"` e `curl http://127.0.0.1:8000/stats`.
