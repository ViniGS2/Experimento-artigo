"""Sobe e derruba a pilha de microsserviços (catalog, pricing e gateway) como processos locais."""
import os
import subprocess
import sys
import time

import httpx

ROOT = os.path.dirname(os.path.abspath(__file__))
PORTS = {"gateway": 8000, "catalog": 8001, "pricing": 8002}
# catalog e pricing são os mesmos em todos os cenários; só o gateway muda.
APPS = {
    "catalog": "services.catalog_service:app",
    "pricing": "services.pricing_service:app",
}
GATEWAYS = {
    "A": "cenario_a.gateway:app",           # versão base (convencional)
    "B": "cenario_b.gateway:app",           # versão otimizada (cache + lote)
    "B1": "ablacao.b1_cache.gateway:app",   # variante: só cache (opcional)
    "B2": "ablacao.b2_lote.gateway:app",    # variante: só lote (opcional)
}


def start_stack(scenario: str, extra_env: dict | None = None, ports: dict = PORTS) -> dict:
    """Inicia os três serviços e espera até estarem saudáveis. Devolve {nome: Popen}."""
    if scenario not in GATEWAYS:
        raise ValueError(f"cenário inválido: {scenario!r}. Use A, B, B1 ou B2.")
    apps = {**APPS, "gateway": GATEWAYS[scenario]}
    env = os.environ.copy()
    env.update({
        "CATALOG_URL": f"http://127.0.0.1:{ports['catalog']}",
        "PRICING_URL": f"http://127.0.0.1:{ports['pricing']}",
        "PYTHONPATH": ROOT,
    })
    if extra_env:
        env.update({k: str(v) for k, v in extra_env.items()})

    procs = {}
    try:
        for name in ("catalog", "pricing", "gateway"):
            procs[name] = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", apps[name],
                 "--host", "127.0.0.1", "--port", str(ports[name]),
                 "--log-level", "warning", "--no-access-log"],
                cwd=ROOT, env=env,
            )
        wait_healthy(ports)
    except Exception:
        stop_stack(procs)
        raise
    return procs


def wait_healthy(ports: dict = PORTS, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    pending = set(ports)
    while pending and time.monotonic() < deadline:
        for name in list(pending):
            try:
                if httpx.get(f"http://127.0.0.1:{ports[name]}/health", timeout=1.0).status_code == 200:
                    pending.discard(name)
            except httpx.HTTPError:
                pass
        if pending:
            time.sleep(0.2)
    if pending:
        raise RuntimeError(f"serviços não ficaram saudáveis a tempo: {sorted(pending)}")


def stop_stack(procs: dict) -> None:
    for p in procs.values():
        p.terminate()
    for p in procs.values():
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def gateway_url(ports: dict = PORTS) -> str:
    return f"http://127.0.0.1:{ports['gateway']}"
