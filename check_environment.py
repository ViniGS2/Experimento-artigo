#!/usr/bin/env python3
"""Verifica e registra o ambiente de execução (Seção 3.2: ambiente isolado e controle de variáveis).

Confere: governador de frequência da CPU, turbo, leitura do RAPL, carga do sistema e processos
em segundo plano. Os avisos não impedem o experimento, mas devem ser resolvidos antes da coleta.
Uso:  python check_environment.py          (a execução do experimento também grava environment.json)
"""
import json
import os
import platform
import sys
import time
from datetime import datetime
from importlib import metadata

import psutil

from measure.rapl import RaplMeter

OWN_PROCESS_HINTS = ("uvicorn", "locust", "run_experiment", "check_environment")


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _cpu_model() -> str:
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "desconhecido"


def _busy_background(threshold: float = 5.0, interval: float = 1.0) -> list:
    """Processos (fora do próprio experimento) que usam mais de `threshold`% de CPU."""
    procs = list(psutil.process_iter(["pid", "name", "cmdline"]))
    for p in procs:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(interval)
    busy = []
    for p in procs:
        try:
            cmd = " ".join(p.info["cmdline"] or [])
            if any(h in cmd for h in OWN_PROCESS_HINTS) and "pytest" not in cmd:
                continue
            usage = p.cpu_percent(None)
            if usage >= threshold:
                busy.append({"pid": p.pid, "name": p.info["name"], "cpu_percent": round(usage, 1)})
        except psutil.Error:
            pass
    return sorted(busy, key=lambda x: -x["cpu_percent"])[:5]


def collect() -> dict:
    governors = sorted({g for g in (
        _read(f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_governor")
        for i in range(psutil.cpu_count() or 1)) if g})
    no_turbo = _read("/sys/devices/system/cpu/intel_pstate/no_turbo")
    meter = RaplMeter()
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    pkgs = {}
    for name in ("fastapi", "uvicorn", "httpx", "locust", "psutil", "pandas", "scipy"):
        try:
            pkgs[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pkgs[name] = None
    info = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "os": platform.platform(),
        "kernel": platform.release(),
        "python": sys.version.split()[0],
        "cpu_model": _cpu_model(),
        "cpu_cores_logical": psutil.cpu_count(),
        "cpu_cores_physical": psutil.cpu_count(logical=False),
        "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
        "cpu_governors": governors or None,
        "turbo_disabled": None if no_turbo is None else no_turbo == "1",
        "rapl_available": meter.available,
        "rapl_error": meter.error,
        "rapl_domains": [d["kind"] for d in meter.domains],
        "running_as_root": hasattr(os, "geteuid") and os.geteuid() == 0,
        "load_average_1min": load1,
        "busy_background_processes": _busy_background(),
        "packages": pkgs,
    }
    info["warnings"] = warnings(info)
    return info


def warnings(info: dict) -> list:
    w = []
    if not info["cpu_governors"]:
        w.append("Governador de frequência não identificado (VM/WSL?). Registre a configuração manualmente.")
    elif info["cpu_governors"] != ["performance"]:
        w.append(f"Governador de CPU = {info['cpu_governors']}; fixe em 'performance' "
                 "(sudo cpupower frequency-set -g performance).")
    if info["turbo_disabled"] is False:
        w.append("Turbo Boost ativo; considere desativar "
                 "(echo 1 | sudo tee /sys/devices/system/cpu/intel_pstate/no_turbo).")
    if not info["rapl_available"]:
        w.append(f"RAPL indisponível: {info['rapl_error']}. A energia não será medida.")
    if info["load_average_1min"] is not None and info["cpu_cores_logical"]:
        if info["load_average_1min"] > 0.25 * info["cpu_cores_logical"]:
            w.append(f"Carga do sistema alta antes de começar (load 1 min = {info['load_average_1min']:.2f}).")
    for p in info["busy_background_processes"]:
        w.append(f"Processo em segundo plano usando CPU: {p['name']} (pid {p['pid']}, {p['cpu_percent']}%).")
    return w


def main() -> None:
    info = collect()
    print(json.dumps({k: v for k, v in info.items() if k != "warnings"}, indent=2, ensure_ascii=False))
    print()
    if info["warnings"]:
        print("AVISOS:")
        for item in info["warnings"]:
            print(f"  - {item}")
    else:
        print("Ambiente OK: nenhum aviso.")


if __name__ == "__main__":
    main()
