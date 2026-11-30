# Variante B2 (ablação): só agrupamento de requisições

O gateway envia todos os ids de uma vez a cada serviço, usando os endpoints em lote
(`/products/batch` e `/prices/batch`).

- Chamadas de rede por operação: **2**, independentemente de N.
- Reduz o custo de comunicação, mas não o trabalho de consulta por item (que é o mesmo do A).
- Código: `gateway.py` (só a função `build_page`).

Rodar este cenário isolado (na raiz do projeto, em três terminais):

```bash
python -m uvicorn services.catalog_service:app --port 8001
python -m uvicorn services.pricing_service:app --port 8002
python -m uvicorn ablacao.b2_lote.gateway:app --port 8000
```
