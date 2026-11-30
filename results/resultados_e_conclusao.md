## 4 Resultados e Discussão

> Nota para os autores: este texto foi gerado no modo de indicador substituto (tempo de CPU), porque a coleta ocorreu sem acesso ao RAPL. Remova esta nota e mantenha as declarações de limitação.

### 4.1 Verificação funcional dos cenários

Antes das medições, uma suíte de testes automatizados (`python -m unittest discover -s tests -t .`) verificou que os cenários são funcionalmente equivalentes: para as mesmas requisições, o Cenário A (Baseline) e o Cenário B (Refatorado) devolveram respostas idênticas, na mesma ordem. Os testes também confirmaram o comportamento esperado das práticas: o baseline faz 2N chamadas de rede por operação (N itens); o refatorado faz 2 chamadas (uma em lote por serviço) com o cache frio, nenhuma com o cache quente e apenas as chamadas em lote necessárias quando o cache está parcialmente quente. Assim, qualquer diferença medida a seguir decorre de **como** os dados são buscados, e não de uma diferença de funcionalidade.

### 4.2 Execuções e ambiente

Foram analisadas 96 execuções válidas (8 execuções por configuração), em 3 níveis de carga e 4 cenários.

As execuções ocorreram em Intel(R) Xeon(R) Processor @ 2.10GHz (1 núcleo lógico, 4,2 GB de RAM), sistema Linux-6.18.44-fc-v880-x86_64-with-glibc2.39, governador de frequência não identificado.

O ambiente de coleta não dispunha de acesso ao RAPL (/sys/class/powercap não existe), de modo que **a energia não foi medida**. Neste estudo, o indicador substituto é o tempo de CPU consumido pelos processos dos serviços durante a janela de medição, que acompanha o trabalho computacional realizado.

### 4.3 Uso de CPU (indicador substituto da energia)

O tempo de CPU não equivale à energia: não inclui a CPU do gerador de carga, a memória, a rede nem o restante do equipamento. Ele é usado aqui apenas como indicador do trabalho computacional dos serviços, e as conclusões sobre energia exigem medição com RAPL.

**Tabela 2** - Tempo de CPU dos serviços por janela de medição (s): média ± desvio-padrão

| Carga | Cenário | Tempo de CPU (s) |
|---|---|---|
| carga baixa (4 usuários) | Cenário A (Baseline) | 2,20 ± 0,21 |
| carga baixa (4 usuários) | Cenário B (Refatorado) | 0,36 ± 0,03 |
| carga baixa (4 usuários) | B1 (só cache) | 0,49 ± 0,04 |
| carga baixa (4 usuários) | B2 (só lote) | 1,19 ± 0,14 |
| carga média (12 usuários) | Cenário A (Baseline) | 6,67 ± 1,00 |
| carga média (12 usuários) | Cenário B (Refatorado) | 0,72 ± 0,10 |
| carga média (12 usuários) | B1 (só cache) | 0,93 ± 0,12 |
| carga média (12 usuários) | B2 (só lote) | 3,32 ± 0,48 |
| carga alta (20 usuários) | Cenário A (Baseline) | 10,75 ± 0,83 |
| carga alta (20 usuários) | Cenário B (Refatorado) | 0,89 ± 0,12 |
| carga alta (20 usuários) | B1 (só cache) | 1,08 ± 0,09 |
| carga alta (20 usuários) | B2 (só lote) | 5,52 ± 0,31 |

**Tabela 3** - Economia de tempo de CPU em relação ao baseline (positivo = gastou menos), com p-valor ajustado por Holm e tamanho de efeito (d de Cohen; negativo = o cenário usou menos que o baseline)

| Carga | Comparação | Economia | p (Holm) | d de Cohen | Significativo (5%) |
|---|---|---|---|---|---|
| carga baixa (4 usuários) | B vs A | 83,6% | p < 0,001 | -12,00 (grande) | sim |
| carga baixa (4 usuários) | B1 vs A | 77,5% | p < 0,001 | -11,08 (grande) | sim |
| carga baixa (4 usuários) | B2 vs A | 46,0% | p < 0,001 | -5,54 (grande) | sim |
| carga média (12 usuários) | B vs A | 89,2% | p < 0,001 | -8,40 (grande) | sim |
| carga média (12 usuários) | B1 vs A | 86,1% | p < 0,001 | -8,08 (grande) | sim |
| carga média (12 usuários) | B2 vs A | 50,1% | p < 0,001 | -4,28 (grande) | sim |
| carga alta (20 usuários) | B vs A | 91,7% | p < 0,001 | -16,60 (grande) | sim |
| carga alta (20 usuários) | B1 vs A | 89,9% | p < 0,001 | -16,34 (grande) | sim |
| carga alta (20 usuários) | B2 vs A | 48,7% | p < 0,001 | -8,35 (grande) | sim |

Sob carga baixa (4 usuários), o Cenário B (Refatorado) usou em média 0,36 s de CPU (±0,03), contra 2,20 s de CPU (±0,21) do Cenário A (Baseline), economia de tempo de CPU de 83,6% (p < 0,001; d = -12,00, efeito grande); a diferença é estatisticamente significativa.

Sob carga média (12 usuários), o Cenário B (Refatorado) usou em média 0,72 s de CPU (±0,10), contra 6,67 s de CPU (±1,00) do Cenário A (Baseline), economia de tempo de CPU de 89,2% (p < 0,001; d = -8,40, efeito grande); a diferença é estatisticamente significativa.

Sob carga alta (20 usuários), o Cenário B (Refatorado) usou em média 0,89 s de CPU (±0,12), contra 10,75 s de CPU (±0,83) do Cenário A (Baseline), economia de tempo de CPU de 91,7% (p < 0,001; d = -16,60, efeito grande); a diferença é estatisticamente significativa.

### 4.4 Eficiência por operação e desempenho

**Tabela 4** - Eficiência por operação e métricas de desempenho (médias)

| Carga | Cenário | CPU por operação (ms) | Throughput (op/s) | Tempo médio (ms) | p95 (ms) | CPU (%) | RAM (MB) |
|---|---|---|---|---|---|---|---|
| carga baixa (4 usuários) | Cenário A (Baseline) | 39,26 | 4,3 | 146,4 | 184 | 14,1 | 160 |
| carga baixa (4 usuários) | Cenário B (Refatorado) | 6,10 | 4,2 | 21,6 | 57 | 2,3 | 160 |
| carga baixa (4 usuários) | B1 (só cache) | 8,52 | 4,2 | 27,8 | 68 | 3,2 | 161 |
| carga baixa (4 usuários) | B2 (só lote) | 21,16 | 4,3 | 73,3 | 101 | 7,6 | 160 |
| carga média (12 usuários) | Cenário A (Baseline) | 39,69 | 12,5 | 439,4 | 518 | 42,7 | 162 |
| carga média (12 usuários) | Cenário B (Refatorado) | 4,21 | 12,2 | 41,1 | 95 | 4,6 | 162 |
| carga média (12 usuários) | B1 (só cache) | 5,45 | 12,3 | 48,0 | 116 | 6,0 | 162 |
| carga média (12 usuários) | B2 (só lote) | 19,78 | 12,7 | 190,5 | 268 | 21,4 | 162 |
| carga alta (20 usuários) | Cenário A (Baseline) | 38,41 | 20,4 | 699,1 | 812 | 69,3 | 165 |
| carga alta (20 usuários) | Cenário B (Refatorado) | 3,11 | 20,6 | 46,9 | 110 | 5,7 | 164 |
| carga alta (20 usuários) | B1 (só cache) | 3,79 | 20,4 | 50,9 | 130 | 7,0 | 164 |
| carga alta (20 usuários) | B2 (só lote) | 19,71 | 20,9 | 302,4 | 419 | 35,4 | 165 |

Sob carga baixa (4 usuários), no Cenário B (Refatorado) em relação ao baseline, o tempo de CPU por operação diminuiu 84,5% (diferença significativa, p < 0,001); o tempo médio de resposta diminuiu 85,2% (diferença significativa, p < 0,001); o throughput diminuiu 0,4% (sem diferença significativa, p = 1,000).

Sob carga média (12 usuários), no Cenário B (Refatorado) em relação ao baseline, o tempo de CPU por operação diminuiu 89,4% (diferença significativa, p < 0,001); o tempo médio de resposta diminuiu 90,6% (diferença significativa, p < 0,001); o throughput diminuiu 2,4% (diferença significativa, p < 0,001).

Sob carga alta (20 usuários), no Cenário B (Refatorado) em relação ao baseline, o tempo de CPU por operação diminuiu 91,9% (diferença significativa, p < 0,001); o tempo médio de resposta diminuiu 93,3% (diferença significativa, p < 0,001); o throughput aumentou 1,0% (sem diferença significativa, p = 0,725).

### 4.5 Mecanismo: chamadas de rede e cache

**Tabela 5** - Chamadas de rede por operação e taxa de acerto do cache (médias)

| Carga | Cenário | Chamadas por operação | Acerto do cache |
|---|---|---|---|
| carga baixa (4 usuários) | Cenário A (Baseline) | 20,00 | — |
| carga baixa (4 usuários) | Cenário B (Refatorado) | 1,15 | 82,4% |
| carga baixa (4 usuários) | B1 (só cache) | 3,50 | 82,5% |
| carga baixa (4 usuários) | B2 (só lote) | 2,00 | — |
| carga média (12 usuários) | Cenário A (Baseline) | 20,00 | — |
| carga média (12 usuários) | Cenário B (Refatorado) | 1,08 | 88,8% |
| carga média (12 usuários) | B1 (só cache) | 2,21 | 89,0% |
| carga média (12 usuários) | B2 (só lote) | 2,00 | — |
| carga alta (20 usuários) | Cenário A (Baseline) | 20,00 | — |
| carga alta (20 usuários) | Cenário B (Refatorado) | 0,92 | 91,9% |
| carga alta (20 usuários) | B1 (só cache) | 1,62 | 91,9% |
| carga alta (20 usuários) | B2 (só lote) | 2,00 | — |

Em média, o Cenário A (Baseline) fez 20,0 chamadas de rede por operação, contra 1,1 do Cenário B (Refatorado). Essa redução é o mecanismo esperado pelo qual a refatoração pode economizar recursos: menos chamadas significam menos serialização, processamento de requisições e tráfego entre os serviços.

### 4.6 Avaliação das hipóteses

**Tabela 6** - Resultado das hipóteses e evidência numérica em relação ao baseline

| Hipótese | Enunciado | Resultado | Evidência |
|---|---|---|---|
| H1 | B usa menos CPU que A em carga média e alta (indicador substituto da energia) | Confirmada | economia de CPU, carga média: 89,2% (p < 0,001); economia de CPU, carga alta: 91,7% (p < 0,001) |
| H2 | Em carga baixa a diferença não é significativa | Não confirmada | economia de CPU, carga baixa: 83,6% (p < 0,001) |
| H3 | B reduz o tempo de CPU por operação sem reduzir a vazão | Confirmada | economia por operação, carga média: 89,4%; economia por operação, carga alta: 91,9% |
| H4 | B não piora o tempo de resposta em carga média e alta | Confirmada | variação do tempo de resposta, carga média: -90,6%; variação do tempo de resposta, carga alta: -93,3% |

Na avaliação de H3, uma redução de throughput só foi considerada relevante se superasse 5%, pois, com taxa fixa de operações por usuário, o throughput é limitado pela carga oferecida e diferenças pequenas refletem a variação da janela de medição. Houve diferença estatisticamente significativa, porém abaixo dessa tolerância, em: carga média (12 usuários) (queda de 2,4%).

### 4.7 Discussão

Nas cargas média e alta, a economia de tempo de CPU do Cenário B (Refatorado) variou de 89,2% a 91,7%. Em [19], a economia de energia por prática foi de 2,6% a 4,4%; como o indicador aqui é outro (tempo de CPU, e não energia medida por RAPL), a comparação é apenas qualitativa, e [19] não avaliou a combinação das duas práticas.

Ao contrário do esperado a partir de [19], em que nenhum dos dois padrões teve efeito significativo na energia sob carga baixa, aqui houve economia de tempo de CPU de 83,6% já sob carga baixa. Isso é coerente com o fato de que o cache evita o trabalho de consulta independentemente do nível de carga, e a diferença em relação a [19] reforça a dependência do resultado em relação ao sistema e à carga usados.

A economia observada é muito superior à relatada em [19]. Isso decorre, em grande parte, do desenho do sistema sintético: o custo de consulta simulado é igual nos dois cenários e é integralmente evitado quando o item está no cache, cuja taxa média de acertos no Cenário B (Refatorado) foi de 87,7%, de modo que o resultado depende diretamente da taxa de acertos, do custo de consulta, do tamanho do catálogo e da concentração de popularidade definidos pelos autores. Por isso, a magnitude não deve ser tomada como estimativa do ganho em sistemas reais, e sim como evidência de que, nas condições estudadas, as práticas reduziram fortemente o trabalho computacional dos serviços.

**Tabela 7** - Efeito da combinação em relação às práticas isoladas (economia de CPU). O valor esperado supõe que as duas práticas atuam de forma independente: 1 − (1 − B1) × (1 − B2)

| Carga | B (combinado) | B1 (só cache) | B2 (só lote) | Esperado se independentes |
|---|---|---|---|---|
| carga média (12 usuários) | 89,2% | 86,1% | 50,1% | 93,0% |
| carga alta (20 usuários) | 91,7% | 89,9% | 48,7% | 94,8% |

Em média, a economia da combinação foi 3,4 pontos percentuais abaixo do valor esperado para efeitos independentes, ou seja, um efeito menor que o esperado para efeitos independentes. Em relação à melhor prática isolada, a combinação foi 2,5 pontos percentuais melhor.

Os resultados valem para o sistema sintético, o ambiente e os níveis de carga deste estudo, e não devem ser extrapolados para sistemas reais sem novos experimentos.

## 5 Limitações

A principal limitação é que **a energia não foi medida**: o ambiente de coleta não tinha acesso ao RAPL, e o tempo de CPU dos serviços foi usado como indicador substituto, que não inclui a CPU do gerador de carga, a memória, a rede nem o restante do equipamento. A coleta ocorreu em ambiente virtualizado, sem controle verificável da frequência da CPU e com um único núcleo lógico para os serviços e o gerador de carga juntos, o que aumenta o ruído e os tempos de resposta. A comunicação entre os serviços ocorre por *loopback*, sem rede física. O estudo usa um sistema sintético, em um único ambiente e com níveis de carga definidos pelos autores, então os resultados valem para esse cenário e não para sistemas reais. As práticas foram adaptadas de [19] e a combinação delas não foi avaliada naquele estudo. Além disso, avalia desempenho e consumo, mas não a manutenibilidade, que a literatura aponta como possível custo dessas práticas [19]. Por fim, a seleção das práticas apoia-se em uma revisão rápida ainda em pré-publicação [18] e em um único estudo experimental [19], o que limita a abrangência do catálogo considerado.

## 6 Considerações Finais

Este trabalho investigou em que medida decisões arquiteturais sustentáveis, aplicadas a um conjunto de microsserviços, reduzem o uso de recursos computacionais em comparação a uma implementação convencional. Como o ambiente de coleta não permitiu medir a energia (sem acesso ao RAPL), usou-se o tempo de CPU dos serviços como indicador substituto. Nas condições do experimento, a versão refatorada, que combina cache de leituras e agrupamento de requisições, usou de 89,2% a 91,7% menos tempo de CPU que o baseline nas cargas média e alta, com diferenças estatisticamente significativas (tamanho de efeito estatístico, d de Cohen, grande no melhor caso). Esses resultados indicam uma redução do trabalho computacional dos serviços, mas não demonstram economia de energia, o que exige medição com RAPL, não realizada neste estudo.

A refatoração reduziu as chamadas de rede por operação de 20,0 para 1,1, o que é coerente com a redução de tempo de CPU observada. A hipótese de menor tempo de CPU por operação sem perda de vazão (H3) foi confirmada; a de que o tempo de resposta não piora em carga média e alta (H4) foi confirmada. A hipótese de que, sob carga baixa, a diferença não é significativa (H2) não foi confirmada, pois houve economia significativa também sob carga baixa.

A relevância prática da economia depende do contexto: um ganho percentual pequeno por operação pode ser expressivo em sistemas de grande escala, mas deve ser ponderado frente ao esforço de refatoração e a possíveis custos de manutenção das práticas adotadas [19]. Os resultados são restritos ao sistema sintético e ao ambiente descritos nas limitações.

Como trabalhos futuros, indicam-se a repetição do experimento em máquina com RAPL, para medir a energia diretamente, o estudo de outras práticas, incluindo táticas de implantação, a análise de sistemas reais e de outras linguagens, a inclusão de métricas de manutenibilidade e a extensão da análise para as emissões de carbono, que ainda estão em estágio inicial na literatura [18].

