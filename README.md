# Experimento: energia em microsserviços (Cenário A × Cenário B)

Código do experimento descrito na metodologia do artigo *TI Verde relacionada à arquitetura de
software*. Compara duas versões da mesma aplicação:

- **Cenário A (Baseline):** implementação convencional de chamadas de rede.
- **Cenário B (Refatorado):** a mesma aplicação reescrita com as práticas selecionadas a partir de
  Xiao, Gao e Bogner [19]: cache de leituras e agrupamento de requisições.

A escolha das práticas, os critérios e os compromissos estão em
[`docs/DECISOES_ARQUITETURAIS.md`](docs/DECISOES_ARQUITETURAIS.md) (a "Síntese do Framework de
Decisão Arquitetural" da Seção 3.1).

## Metodologia → projeto

| Item da metodologia | Onde está |
|---|---|
| 3.1 Seleção das práticas e framework de decisão | `docs/DECISOES_ARQUITETURAIS.md` |
| 3.2 Microsserviço sintético, Cenário A (Baseline) | `cenario_a/`, `services/` |
| 3.2 Cenário B (Refatorado) | `cenario_b/`, `services/ttl_cache.py` |
| 3.2 Ambiente isolado, frequência de CPU fixa, processos em segundo plano | `check_environment.py` (verifica e grava `results/environment.json`) |
| 3.2 Injeção de carga | `loadtest/locustfile.py` (Locust) |
| 3.2 Telemetria RAPL | `measure/rapl.py` (medição por execução), `measure/rapl_exporter.py` (exportador) |
| 3.2 Monitoramento contínuo (Prometheus e Grafana) | `monitoring/` e endpoint `/metrics` do gateway |
| 3.3 Métricas (W, J, J/Op, CPU, RAM, *throughput*) | `run_experiment.py` → `results/raw.csv` |
| 3.4 Economia percentual e significância estatística | `analyze.py` |
| 4 a 6 Resultados, Limitações e Considerações Finais | `make_report.py` (gera o texto a partir dos dados reais) |

## O sistema sintético

Três microsserviços (processos separados que se falam por HTTP). A operação de negócio é
`GET /product-page?ids=1,2,3`, que monta uma página de produtos.

| Serviço | Porta | Onde está | Função |
|---|---|---|---|
| `gateway` | 8000 | `cenario_a/` ou `cenario_b/` | Recebe a operação e compõe a resposta |
| `catalog` | 8001 | `services/` | Dados descritivos do produto |
| `pricing` | 8002 | `services/` | Preço do produto |

`catalog` e `pricing` simulam o custo de uma consulta com trabalho de CPU (SHA-256,
`WORK_ITERATIONS` iterações por item) e são **idênticos nos dois cenários**. Só o `gateway` muda:

| Cenário | Como monta a página de N itens | Chamadas de rede por operação |
|---|---|---|
| **A** (Baseline) | Uma requisição por item e por serviço, síncrona, sem cache | 2N |
| **B** (Refatorado) | Cache primeiro; o que falta é buscado em uma chamada em lote por serviço | 0 (cache quente) a 2 |

A resposta é **idêntica** nos dois cenários (verificado em `tests/test_stack.py`). A infraestrutura
comum dos gateways está em `services/gateway_core.py`. As variantes `B1` (só cache) e `B2` (só lote),
em `ablacao/`, são opcionais e servem para isolar o efeito de cada prática.

## Requisitos e instalação

- Linux, de preferência em **máquina física**. Em VM e no WSL o RAPL costuma não existir.
- CPU com RAPL (Intel; AMD recente também expõe o mesmo caminho em `/sys/class/powercap`).
- Python 3.10+. Permissão de leitura do RAPL (normalmente root).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Passo a passo

**0. Testes e verificação do ambiente** (os testes não precisam de RAPL):
```bash
python -m unittest discover -s tests -t . -v
python check_environment.py
```
O verificador avisa sobre governador de frequência, turbo, RAPL, carga do sistema e processos em
segundo plano. Resolva os avisos antes de coletar (veja "Ambiente isolado" abaixo).

**1. Calibrar as cargas.** Roda o baseline com número crescente de usuários simulados (cada um faz
`--rate-per-user` operações/s, padrão 1):
```bash
python run_experiment.py calibrate --users 5,10,20,40,80
```
Escolha três níveis (baixo, médio, alto) em que `atingido` fique em ~100% e a CPU dos serviços não
esteja saturada. Se o baseline satura, a comparação de energia deixa de ser justa.

**2. Potência em repouso** (opcional, permite calcular a energia líquida):
```bash
sudo .venv/bin/python run_experiment.py idle --seconds 120
```

**3. Experimento.** O RAPL exige root; use o Python do ambiente virtual:
```bash
sudo .venv/bin/python run_experiment.py run --loads low:5,medium:15,high:30 --reps 30 --duration 60
```
Cada execução sobe os serviços do zero, faz 15 s de aquecimento, mede 60 s e espera 10 s. As
execuções são embaralhadas (`--seed`). Com os cenários A e B, 3 cargas e 30 repetições são 180
execuções (cerca de **4,5 horas**). Com as variantes (`--scenarios A,B,B1,B2`), cerca de 9 horas.
Se interromper, continue com `--resume`.

**4. Análise:**
```bash
python analyze.py                       # usa results/raw.csv
python analyze.py --exclude-saturated   # descarta execuções que não atingiram a taxa-alvo
```
Gera `results/summary.csv`, `results/comparison.csv` e gráficos.

**5. Texto do artigo (Resultados e Considerações Finais).** Depois da análise:
```bash
python make_report.py                   # gera results/resultados_e_conclusao.md
```
O script escreve as seções 4 (Resultados e Discussão), 5 (Limitações) e 6 (Considerações Finais) com os
**números reais** do seu `raw.csv`: tabelas, comparações com p-valor e tamanho de efeito, avaliação
automática das hipóteses H1 a H4 e a conclusão correspondente (confirmada, parcialmente confirmada ou
não confirmada). Leia e ajuste o texto antes de usá-lo. Sem medições de energia, o script se recusa a
gerar o texto. Duas alternativas para coletas feitas sem RAPL:

- `python make_report.py --proxy-cpu`: usa o **tempo de CPU dos serviços** como indicador substituto da
  energia e declara essa limitação no texto (não afirma economia de energia).
- `--allow-no-energy`: só para testar o pipeline; gera um rascunho marcado como "NÃO USAR NO ARTIGO".

## Coleta incluída neste pacote

A pasta `results/` traz uma coleta real, feita em um ambiente virtualizado com **1 CPU e sem RAPL**
(4 cenários × 3 cargas × 8 repetições = 96 execuções; cargas de 4, 12 e 20 usuários a 1 operação/s
cada; janela de 15 s; aquecimento de 5 s). Como não há RAPL, ela mede **tempo de CPU**, e não energia.
Arquivos: `raw.csv` (dados brutos), `environment.json` (ambiente), `summary.csv` e `comparison.csv`
(análise), `cpu_time_s.png` (gráfico) e `resultados_e_conclusao.md` (texto gerado com `--proxy-cpu`).
Para resultados de energia, repita a coleta em uma máquina com RAPL e rode `make_report.py` sem a opção.

**Opcional: monitoramento contínuo.** Veja `monitoring/README.md` (Prometheus e Grafana).

## O que a análise faz

Para cada nível de carga e métrica compara os cenários com o baseline A: **economia percentual**
(`savings_pct`, positivo = gastou menos), variação (`change_pct`), teste t de Welch, p-valor ajustado
por Holm, Mann-Whitney (conferência se os dados não forem normais) e d de Cohen.

| Métrica da Seção 3.3 do artigo | Coluna |
|---|---|
| Energia (J) e potência média (W) | `energy_total_j`, `energy_package_j`, `energy_dram_j`, `avg_power_w` |
| Energia por operação (J/Op) | `j_per_op` (e `j_per_op_net` com a energia líquida) |
| Uso de CPU / memória | `cpu_util_pct`, `cpu_time_s` / `rss_mb` |
| *Throughput* e tempo de resposta | `rps`, `avg_ms`, `p95_ms` |
| Para explicar os resultados | `downstream_per_op`, `cache_hit_ratio` |

## Ambiente isolado (Seção 3.2)

- Feche outros programas, desligue atualizações automáticas e não use a máquina durante a coleta.
- Fixe o governador de frequência: `sudo cpupower frequency-set -g performance`.
- Desative o turbo (Intel): `echo 1 | sudo tee /sys/devices/system/cpu/intel_pstate/no_turbo`.
- O `run_experiment.py run` registra a configuração em `results/environment.json` (CPU, kernel,
  governador, versões, parâmetros). Cite esse arquivo na metodologia.
- Se não puder rodar como root: `sudo chmod -R a+r /sys/class/powercap/intel-rapl*/` libera a
  leitura até reiniciar (avalie o risco).

## Parâmetros ajustáveis

| Parâmetro | Efeito |
|---|---|
| `--work-iterations` | Custo simulado de consulta por item (igual nos dois cenários) |
| `--items-per-op` | Itens por operação (N). Mais itens = mais chamadas no baseline |
| `--zipf-s` | Concentração de popularidade. Quanto maior, mais acertos de cache |
| `--cache-ttl` | Validade das entradas do cache |
| `--rate-per-user` | Operações/s por usuário. `0` volta ao modo de ciclo fechado |
| `--loads` | Níveis de carga, `nome:usuários` |

A vantagem do cache depende da repetição de itens e do tamanho do catálogo. Registre o
`cache_hit_ratio` no artigo.

## Limitações a declarar no artigo

- **O RAPL mede CPU e memória**, não o equipamento inteiro; os valores são aproximações.
- O gerador de carga (Locust) roda na mesma máquina e entra na energia medida. Para isolar, rode em
  outra máquina ou fixe processos em núcleos diferentes (`taskset`).
- Os serviços conversam por *loopback*, sem rede física.
- Serviços sintéticos em Python/FastAPI: os resultados valem para este cenário, não para sistemas reais.
- O experimento adapta as práticas de [19] (ver seção 10 de `docs/DECISOES_ARQUITETURAIS.md`); a
  combinação de cache e lote não foi avaliada em [19].
- Manutenibilidade e complexidade não são medidas.

## Estrutura

```
cenario_a/        gateway do Cenário A (Baseline)
cenario_b/        gateway do Cenário B (Refatorado: cache + lote)
ablacao/          variantes opcionais B1 (só cache) e B2 (só lote)
services/         catalog, pricing (compartilhados), gateway_core.py, ttl_cache.py
docs/             DECISOES_ARQUITETURAIS.md (framework de decisão arquitetural)
loadtest/         locustfile.py (carga com popularidade tipo Zipf)
measure/          rapl.py (medição) e rapl_exporter.py (Prometheus)
monitoring/       Prometheus e Grafana
harness.py        sobe e derruba a pilha de um cenário
check_environment.py  verifica e registra o ambiente
run_experiment.py calibrate | idle | run
analyze.py        estatística e gráficos
make_report.py    texto de Resultados, Limitações e Considerações Finais a partir dos dados
tests/            equivalência dos cenários, métricas e gerador de relatório
results/          saída (raw.csv, environment.json, summary.csv, comparison.csv, gráficos)
```
