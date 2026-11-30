"""Carga do experimento: usuários que pedem "páginas de produto" ao gateway.

Variáveis de ambiente:
  CATALOG_SIZE   tamanho do catálogo                      (padrão 1000)
  ITEMS_PER_OP   itens por operação                        (padrão 10)
  ZIPF_S         expoente da popularidade (maior = mais repetição de itens, mais acertos de cache)
  RATE_PER_USER  operações por segundo de cada usuário (taxa fixa). Se > 0, tem prioridade sobre
                 THINK_TIME e faz todos os cenários receberem a MESMA taxa de operações,
                 desde que o sistema não sature.
  THINK_TIME     pausa entre operações de cada usuário, s, usada se RATE_PER_USER = 0 (padrão 0.05)
  SEED           semente da escolha dos itens
"""
import os
import random

from locust import HttpUser, constant, constant_throughput, task

CATALOG_SIZE = int(os.getenv("CATALOG_SIZE", "1000"))
ITEMS_PER_OP = int(os.getenv("ITEMS_PER_OP", "10"))
ZIPF_S = float(os.getenv("ZIPF_S", "1.1"))
THINK_TIME = float(os.getenv("THINK_TIME", "0.05"))
RATE_PER_USER = float(os.getenv("RATE_PER_USER", "0"))
SEED = int(os.getenv("SEED", "42"))

random.seed(SEED)
POPULATION = list(range(1, CATALOG_SIZE + 1))
WEIGHTS = [1.0 / (k ** ZIPF_S) for k in POPULATION]


def pick_ids() -> list:
    """Sorteia ITEMS_PER_OP ids distintos com popularidade tipo Zipf."""
    chosen = []
    while len(chosen) < ITEMS_PER_OP:
        for pid in random.choices(POPULATION, weights=WEIGHTS, k=ITEMS_PER_OP):
            if pid not in chosen:
                chosen.append(pid)
            if len(chosen) == ITEMS_PER_OP:
                break
    return chosen


class ShopUser(HttpUser):
    wait_time = constant_throughput(RATE_PER_USER) if RATE_PER_USER > 0 else constant(THINK_TIME)

    @task
    def product_page(self):
        ids = ",".join(map(str, pick_ids()))
        self.client.get("/product-page", params={"ids": ids}, name="/product-page")
