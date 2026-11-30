# Monitoramento contínuo (Prometheus + Grafana)

Segue a Seção 3.2 da metodologia ("integradas a mecanismos de monitoramento contínuo").

1. Exportador de energia (RAPL):  `sudo .venv/bin/python -m measure.rapl_exporter`  (porta 9101)
2. Prometheus e Grafana:  `docker compose -f monitoring/docker-compose.yml up`
3. Rode o experimento normalmente. O gateway expõe contadores em `/metrics` (porta 8000).
4. No Grafana (http://127.0.0.1:3000), o Prometheus já vem como fonte de dados. Consultas úteis:
   - Potência da CPU (W):  `rate(rapl_energy_joules_total{domain="package"}[5s])`
   - Chamadas de rede por operação:  `rate(gateway_downstream_calls_total[10s]) / rate(gateway_operations_total[10s])`
   - Taxa de acertos do cache:  `rate(gateway_cache_hits_total[10s]) / (rate(gateway_cache_hits_total[10s]) + rate(gateway_cache_misses_total[10s]))`

Observações:
- Os números do artigo vêm do `results/raw.csv` (medição por execução, com a janela exata de carga).
  O Prometheus é complementar: acompanhamento em tempo real e conferência.
- A cada execução o gateway reinicia, então os contadores do gateway voltam a zero (o Prometheus
  trata isso como reinício de contador).
- A configuração do Docker Compose não foi testada aqui; o endpoint `/metrics` e o exportador sim
  (formato validado nos testes).
