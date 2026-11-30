# Variantes de ablação (opcionais)

Isolam o efeito de cada prática do Cenário B. Não fazem parte da comparação principal (A × B).

| Pasta | Cenário | O que tem |
|---|---|---|
| `b1_cache/` | B1 | só o cache de leituras |
| `b2_lote/` | B2 | só o agrupamento em lote |

Para incluí-las no experimento: `python run_experiment.py run --scenarios A,B,B1,B2`.
