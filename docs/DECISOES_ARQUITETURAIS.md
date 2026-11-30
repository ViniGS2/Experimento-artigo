# Síntese do Framework de Decisão Arquitetural

Documento da etapa 3.1 da metodologia: registra **quais decisões arquiteturais sustentáveis foram
escolhidas, por quê e onde estão no código**. A base é o experimento de Xiao, Gao e Bogner [19] e a
síntese de táticas de Xiao [18].

## 1. Como a escolha foi feita

[19] **não elege uma técnica "melhor"**: os efeitos dependem da carga e cada técnica tem
compromissos. Por isso a seleção usa critérios explícitos, aplicados aos dados de [19]:

| Critério | Pergunta |
|---|---|
| C1 | Reduziu a energia, com significância, em carga média e alta? |
| C2 | É implementável no código dos serviços, sem orquestração (Kubernetes, Istio) ou hardware especial? |
| C3 | Não piorou o tempo de resposta em carga média e alta? |
| C4 | Preserva o estilo arquitetural (serviços independentes)? |

## 2. Estilo arquitetural

**Decisão: microsserviços com um *gateway* que compõe as respostas, nos dois cenários.**
Motivo: é o objeto do estudo. [19] estuda só microsserviços e não compara estilos. Comparações entre
monólito e microsserviços ([15], [16]) mostram que o resultado depende da carga e da replicação,
então "o melhor estilo" não se decide com a literatura usada. O estilo é, portanto, uma
**variável controlada** (igual em A e B), e o que varia são as práticas.

## 3. Candidatas de [19]

Valores de [19] (variação em relação ao baseline; "—" = sem efeito significativo).

| Técnica | Energia média / alta | Tempo de resposta baixa / média / alta | Manutenibilidade | C1 | C2 | C3 | C4 | Decisão |
|---|---|---|---|---|---|---|---|---|
| T1 Distribuir *pods* em nós | −5,5% / −3,6% | — | sem mudança no código | ✓ | ✗ | ✓ | ✓ | Não adotada (exige Kubernetes) |
| T2 Agrupar microsserviços por afinidade | −3,3% / −4,0% | — / — / +6,3% | pior (duplicação) | ✓ | ✗ | ✗ | ✗ | Não adotada |
| T3 *Proxies* diferentes | −5,6% / −3,8% | +25,9% / −11,5% / −7,8% | sem mudança no código | ✓ | ✗ | ✓ | ✓ | Não adotada (exige Istio) |
| P1 *Backends for Frontends* | −4,4% / −3,8% | — / — / +3,6% | pior (duplicação) | ✓ | ✓ | ✗ | ✓ | Não adotada (o sistema tem um só tipo de cliente) |
| **P2 *Request Bundle*** | −2,6% / −4,4% | +12,2% / −59,0% / −52,3% | **melhor** | ✓ | ✓ | ✓ | ✓ | **Adotada** |
| **P3 *Caching of Read Requests*** | −3,3% / −4,2% | −52,0% / −81,5% / −72,5% | pior (acoplamento) | ✓ | ✓ | ✓ | ✓ | **Adotada** |

Sob carga baixa, só T3 teve efeito significativo na energia (−1,5%) em [19].

## 4. Decisões adotadas no Cenário B (Refatorado)

| Id | Decisão | Origem |
|---|---|---|
| D1 | Toda leitura passa primeiro por um **cache** (validade de `CACHE_TTL` s) antes de qualquer chamada de rede | P3 de [19] |
| D2 | O que **não** está no cache é buscado em **uma chamada em lote por serviço**, e não item a item | P2 de [19] |
| D3 | **Combinação:** cache primeiro, lote só para os itens que faltaram. Com cache quente, a operação não faz chamada de rede; com cache frio, faz no máximo 2 | síntese deste trabalho |

A **combinação (D3) não foi avaliada em [19]**: os autores a apontam como trabalho futuro. Não se
deve supor que os ganhos se somem. As variantes de ablação (B1 = só D1, B2 = só D2, pasta
`ablacao/`) existem para isolar o efeito de cada prática, se desejado.

## 5. O que é igual nos dois cenários (variáveis controladas)

Estilo (microsserviços + gateway), comunicação síncrona por HTTP, serviços `catalog` e `pricing`,
custo simulado de consulta (`WORK_ITERATIONS`), carga, repetições, ambiente e medição. A resposta
da operação é idêntica (verificado em `tests/test_stack.py`).

## 6. Os quatro elementos da arquitetura (Richards e Ford [6])

| Elemento | No experimento |
|---|---|
| Estrutura | Microsserviços: `gateway`, `catalog`, `pricing` |
| Características | Eficiência energética (alvo) e desempenho (restrição) |
| Decisões | D1, D2 e D3 acima |
| Princípios de design | Evitar chamadas de rede e processamento repetidos; preferir poucas chamadas maiores a muitas pequenas |

(Os princípios são formulação deste trabalho, não uma afirmação de [6] ou [19].)

## 7. Riscos e compromissos conhecidos

- **Cache:** dados podem ficar desatualizados até o fim da validade (aqui os dados são estáticos).
  [19] reporta piora de manutenibilidade (acoplamento entre módulos).
- **Lote:** em carga baixa, [19] observou aumento do tempo de resposta (+12,2%) e nenhum efeito na energia.
- **Combinação:** efeito desconhecido; pode ser menor que a soma dos efeitos isolados.
- **Dependência da carga:** a vantagem do cache depende da repetição de itens (`--zipf-s`).

## 8. Hipóteses

- **H1:** em carga média e alta, B consome menos energia que A (ordem de 3% a 4% por prática em [19]).
- **H2:** em carga baixa, a diferença não é significativa.
- **H3:** B reduz a energia por operação (J/Op) sem reduzir a vazão.
- **H4:** B não piora o tempo de resposta em carga média e alta.

## 9. Onde está no código

| Decisão | Arquivo |
|---|---|
| Baseline (A) | `cenario_a/gateway.py` |
| D1, D2, D3 (B) | `cenario_b/gateway.py`, `services/ttl_cache.py` |
| Ablação B1 e B2 | `ablacao/b1_cache/`, `ablacao/b2_lote/` |
| Serviços comuns | `services/catalog_service.py`, `services/pricing_service.py` |

## 10. Diferenças em relação a [19]

[19] usou o Online Boutique (10 serviços, 5 linguagens, Kubernetes) e implementou o cache em cada
serviço e o lote em endpoints que agregam até 3 respostas. Aqui o sistema é sintético (3 serviços
em Python), o cache fica no gateway e o lote agrupa os N itens de uma operação. É uma
**adaptação** das práticas, e não uma réplica. Os valores de [19] servem como ordem de grandeza.
