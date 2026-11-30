"""Verifica que os cenários são funcionalmente equivalentes e que as práticas fazem o que
dizem fazer (número de chamadas de rede e acertos de cache por operação).

Execute na raiz do projeto:  python -m unittest tests.test_stack -v
"""
import unittest

import httpx

from harness import gateway_url, start_stack, stop_stack

IDS = [3, 1, 2, 10, 999]              # 1ª e 2ª requisições
PARTIAL = [1, 2, 3, 500, 501]         # 3ª: 1, 2 e 3 já vistos; 500 e 501 novos
FAST = {"WORK_ITERATIONS": 10}        # acelera o teste; não afeta a lógica
SCENARIOS = ("A", "B", "B1", "B2")


def q(ids):
    return {"ids": ",".join(map(str, ids))}


def run_scenario(scenario: str) -> dict:
    procs = start_stack(scenario, extra_env=FAST)
    out = {}
    try:
        base = gateway_url()
        for name, ids in (("first", IDS), ("second", IDS), ("partial", PARTIAL)):
            httpx.post(f"{base}/stats/reset")
            resp = httpx.get(f"{base}/product-page", params=q(ids))
            out[name] = (resp, httpx.get(f"{base}/stats").json())
        out["metrics"] = httpx.get(f"{base}/metrics")
    finally:
        stop_stack(procs)
    return out


class TestScenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = {s: run_scenario(s) for s in SCENARIOS}

    def test_status_ok(self):
        for s, r in self.res.items():
            for step in ("first", "second", "partial"):
                self.assertEqual(r[step][0].status_code, 200, f"{s}/{step}")

    def test_respostas_identicas(self):
        n = len(IDS)
        for step in ("first", "second", "partial"):
            ref = self.res["A"][step][0].json()
            self.assertEqual(len(ref["items"]), n)
            for s in ("B", "B1", "B2"):
                self.assertEqual(self.res[s][step][0].json(), ref, f"{s}/{step} difere do baseline")
        ids_in_order = [i["id"] for i in self.res["A"]["first"][0].json()["items"]]
        self.assertEqual(ids_in_order, IDS)  # ordem preservada

    def test_baseline_a(self):
        for step in ("first", "second", "partial"):
            st = self.res["A"][step][1]
            self.assertEqual(st["downstream_calls"], 2 * len(IDS))  # 2N chamadas
            self.assertEqual(st["cache_hits"], 0)

    def test_refatorado_b(self):
        n = len(IDS)
        first, second, partial = (self.res["B"][k][1] for k in ("first", "second", "partial"))
        self.assertEqual(first["downstream_calls"], 2)               # cache frio: 1 lote por serviço
        self.assertEqual(first["cache_misses"], 2 * n)
        self.assertEqual(second["downstream_calls"], 0)              # cache quente: nenhuma chamada
        self.assertEqual(second["cache_hits"], 2 * n)
        self.assertEqual(partial["downstream_calls"], 2)             # só o que faltou, em lote
        self.assertEqual(partial["cache_hits"], 6)                   # ids 1, 2, 3 em 2 serviços
        self.assertEqual(partial["cache_misses"], 4)                 # ids 500, 501 em 2 serviços

    def test_variantes_de_ablacao(self):
        n = len(IDS)
        # B1: só cache (uma chamada por item que falta)
        self.assertEqual(self.res["B1"]["first"][1]["downstream_calls"], 2 * n)
        self.assertEqual(self.res["B1"]["second"][1]["downstream_calls"], 0)
        self.assertEqual(self.res["B1"]["partial"][1]["downstream_calls"], 4)
        # B2: só lote (2 chamadas sempre, sem cache)
        for step in ("first", "second", "partial"):
            self.assertEqual(self.res["B2"][step][1]["downstream_calls"], 2)
            self.assertEqual(self.res["B2"][step][1]["cache_hits"], 0)

    def test_metricas_prometheus(self):
        for s, r in self.res.items():
            self.assertEqual(r["metrics"].status_code, 200, s)
            text = r["metrics"].text
            self.assertIn(f'gateway_operations_total{{scenario="{s}"}}', text)
            self.assertIn("gateway_downstream_calls_total", text)


if __name__ == "__main__":
    unittest.main()
