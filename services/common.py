"""Funções compartilhadas pelos serviços sintéticos."""
import hashlib
import os

# Número de produtos no catálogo (ids de 1 a CATALOG_SIZE).
CATALOG_SIZE = int(os.getenv("CATALOG_SIZE", "1000"))

# Custo simulado de acesso a dados por item, em iterações de SHA-256.
# Representa o trabalho de uma consulta ao banco. É o mesmo em todos os cenários;
# ajuste conforme o experimento.
WORK_ITERATIONS = int(os.getenv("WORK_ITERATIONS", "2000"))


def simulate_work(seed: str) -> str:
    """Trabalho de CPU determinístico, que não pode ser descartado pelo interpretador."""
    digest = seed.encode()
    for _ in range(WORK_ITERATIONS):
        digest = hashlib.sha256(digest).digest()
    return digest.hex()[:8]
