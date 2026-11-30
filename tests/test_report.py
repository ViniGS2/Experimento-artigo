"""Testa o gerador de relatório com dados SINTÉTICOS (fixtures de teste, não são resultados).

Verifica o formato do texto, a avaliação das hipóteses e a proteção contra o uso sem energia.
"""
import os
import re
import tempfile
import unittest

import numpy as np
import pandas as pd

from make_report import build_report

LOADS = [("low", 5), ("medium", 15), ("high", 30)]


def make_raw(path: str, with_energy: bool = True, reps: int = 10, saving_b: float = 0.04) -> None:
    rng = np.random.default_rng(7)
    factors = {"A": 1.0, "B": 1 - saving_b, "B1": 1 - saving_b * 0.7, "B2": 1 - saving_b * 0.5}
    calls = {"A": 20.0, "B": 0.8, "B1": 3.0, "B2": 2.0}
    rows = []
    for load, users in LOADS:
        for scen, fac in factors.items():
            fac_eff = 1.0 if load == "low" else fac   # sem efeito em carga baixa
            for rep in range(1, reps + 1):
                e = rng.normal(1000 * (users / 5) ** 0.3 * fac_eff, 8)
                req = int(rng.normal(60 * users, 2))
                rows.append(dict(
                    run_id=f"{scen}-{load}-{rep}", timestamp="t", scenario=scen, load=load, users=users, rep=rep,
                    window_s=61.0, target_rps=float(users), requests=req, failures=0,
                    rps=users + rng.normal(0, 0.05), avg_ms=rng.normal(50 * (0.9 if scen != "A" else 1), 1),
                    p95_ms=rng.normal(80, 2),
                    energy_package_j=e * 0.9 if with_energy else "", energy_dram_j=e * 0.1 if with_energy else "",
                    energy_total_j=e if with_energy else "", avg_power_w=e / 61 if with_energy else "",
                    j_per_op=e / req if with_energy else "",
                    cpu_time_s=rng.normal(30 * fac_eff, 0.5), cpu_util_pct=20.0, rss_mb=300.0,
                    operations=req, downstream_calls=int(req * calls[scen]), downstream_per_op=calls[scen],
                    cache_hits=0, cache_misses=0, cache_hit_ratio=0.9 if scen in ("B", "B1") else ""))
    pd.DataFrame(rows).to_csv(path, index=False)


class TestReport(unittest.TestCase):
    def test_relatorio_com_energia(self):
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "raw.csv")
            make_raw(raw)
            text = build_report(raw)
        for trecho in ("4.1 Verificação funcional", "4.3 Consumo energético", "Tabela 2", "Tabela 3",
                       "4.6 Avaliação das hipóteses", "## 5 Limitações", "## 6 Considerações Finais"):
            self.assertIn(trecho, text)
        self.assertRegex(text, r"\d+,\d")                      # vírgula decimal
        self.assertNotRegex(text, r"\d\.\d%")                  # sem ponto decimal em percentuais
        self.assertIn("Tabela 7", text)                        # combinação vs práticas isoladas
        h = {l.split("|")[1].strip(): l for l in text.splitlines() if l.startswith("| H")}
        self.assertIn("Confirmada", h["H1"])                   # economia em carga média e alta
        self.assertIn("Confirmada", h["H2"])                   # sem efeito em carga baixa
        self.assertIn("menos energia", text.split("## 6 Considerações Finais")[1])

    def test_sem_efeito_gera_conclusao_negativa(self):
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "raw.csv")
            make_raw(raw, saving_b=0.0)
            text = build_report(raw)
        concl = text.split("## 6 Considerações Finais")[1]
        self.assertIn("não houve redução estatisticamente significativa", concl)

    def test_recusa_sem_energia(self):
        with tempfile.TemporaryDirectory() as d:
            raw = os.path.join(d, "raw.csv")
            make_raw(raw, with_energy=False)
            with self.assertRaises(SystemExit):
                build_report(raw)
            text = build_report(raw, allow_no_energy=True)
        self.assertIn("NÃO USAR NO ARTIGO", text)
        self.assertNotIn("Considerações Finais", text)


if __name__ == "__main__":
    unittest.main()
