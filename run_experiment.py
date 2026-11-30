#!/usr/bin/env python3
"""Executa o experimento: cenários x níveis de carga x repetições.

Para cada execução (run):
  1. sobe os 3 microsserviços com o cenário escolhido (cache e processos zerados);
  2. aquecimento (carga sem medição);
  3. mede, durante a janela de carga: energia (RAPL), tempo de CPU, memória, vazão e latência;
  4. derruba tudo e espera um tempo de resfriamento.

As execuções são embaralhadas (seed fixa) para que deriva térmica ou ruído do sistema não
fiquem concentrados em um único cenário. Cada linha do CSV é uma execução.

Uso:
  python run_experiment.py calibrate                         # acha os níveis de carga adequados
  python run_experiment.py idle --seconds 60                 # potência em repouso (opcional)
  python run_experiment.py run --reps 30 --duration 60       # experimento completo
  python run_experiment.py run --reps 1 --duration 5 --warmup 2 --cooldown 0   # teste rápido
"""
import argparse
import csv
import json
import os
import random
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime

import httpx
import psutil

from check_environment import collect as collect_environment
from harness import ROOT, gateway_url, start_stack, stop_stack
from measure.rapl import RaplMeter

FIELDS = [
    "run_id", "timestamp", "scenario", "load", "users", "rep", "window_s", "target_rps",
    "requests", "failures", "rps", "avg_ms", "p95_ms",
    "energy_package_j", "energy_dram_j", "energy_total_j", "avg_power_w", "j_per_op",
    "cpu_time_s", "cpu_util_pct", "rss_mb",
    "operations", "downstream_calls", "downstream_per_op",
    "cache_hits", "cache_misses", "cache_hit_ratio",
]


def parse_loads(text: str) -> dict:
    loads = {}
    for part in text.split(","):
        name, users = part.split(":")
        loads[name.strip()] = int(users)
    return loads


class RssSampler(threading.Thread):
    """Amostra a memória residente somada dos serviços, a cada segundo."""

    def __init__(self, pids):
        super().__init__(daemon=True)
        self.pids = pids
        self.samples = []
        self._halt = threading.Event()

    def run(self):
        procs = [psutil.Process(p) for p in self.pids]
        while not self._halt.wait(1.0):
            try:
                self.samples.append(sum(p.memory_info().rss for p in procs) / 1e6)
            except psutil.Error:
                pass

    def stop(self) -> float:
        self._halt.set()
        self.join()
        return statistics.mean(self.samples) if self.samples else float("nan")


def cpu_seconds(pids) -> float:
    total = 0.0
    for pid in pids:
        t = psutil.Process(pid).cpu_times()
        total += t.user + t.system
    return total


def run_locust(users: int, seconds: float, env: dict, csv_prefix: str | None = None) -> None:
    cmd = [
        sys.executable, "-m", "locust", "-f", os.path.join(ROOT, "loadtest", "locustfile.py"),
        "--headless", "-u", str(users), "-r", str(users), "-t", f"{int(seconds)}s",
        "--host", gateway_url(), "--only-summary", "--loglevel", "WARNING",
        "--exit-code-on-error", "0",
    ]
    if csv_prefix:
        cmd += ["--csv", csv_prefix]
    subprocess.run(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parse_locust_csv(prefix: str) -> dict:
    with open(prefix + "_stats.csv", newline="") as f:
        for row in csv.DictReader(f):
            if row["Name"] == "Aggregated":
                return {
                    "requests": int(row["Request Count"]),
                    "failures": int(row["Failure Count"]),
                    "avg_ms": float(row["Average Response Time"]),
                    "p95_ms": float(row["95%"]),
                    "rps": float(row["Requests/s"]),
                }
    raise RuntimeError("linha 'Aggregated' não encontrada no CSV do Locust")


def one_run(run_id, scenario, load_name, users, rep, args, meter) -> dict:
    stack_env = {
        "WORK_ITERATIONS": args.work_iterations,
        "CACHE_TTL": args.cache_ttl,
        "CATALOG_SIZE": args.catalog_size,
    }
    locust_env = os.environ.copy()
    locust_env.update({
        "CATALOG_SIZE": str(args.catalog_size),
        "ITEMS_PER_OP": str(args.items_per_op),
        "ZIPF_S": str(args.zipf_s),
        "THINK_TIME": str(args.think_time),
        "RATE_PER_USER": str(args.rate_per_user),
        "SEED": str(args.seed + rep),  # mesma carga para A, B1 e B2 na mesma repetição
    })
    prefix = os.path.join(args.out_dir, "locust_tmp")

    procs = start_stack(scenario, extra_env=stack_env)
    try:
        pids = [p.pid for p in procs.values()]
        if args.warmup > 0:
            run_locust(users, args.warmup, locust_env)
        base = gateway_url()
        httpx.post(f"{base}/stats/reset")

        sampler = RssSampler(pids)
        sampler.start()
        cpu0 = cpu_seconds(pids)
        meter.start()
        t0 = time.monotonic()
        run_locust(users, args.duration, locust_env, csv_prefix=prefix)
        window = time.monotonic() - t0
        energy = meter.stop()
        cpu_time = cpu_seconds(pids) - cpu0
        rss = sampler.stop()
        gw = httpx.get(f"{base}/stats").json()
    finally:
        stop_stack(procs)

    perf = parse_locust_csv(prefix)
    ok = perf["requests"] - perf["failures"]
    ops = gw["operations"]
    lookups = gw["cache_hits"] + gw["cache_misses"]
    row = {
        "run_id": run_id, "timestamp": datetime.now().isoformat(timespec="seconds"),
        "scenario": scenario, "load": load_name, "users": users, "rep": rep,
        "window_s": round(window, 3),
        "target_rps": round(users * args.rate_per_user, 3) if args.rate_per_user > 0 else "",
        **perf,
        "cpu_time_s": round(cpu_time, 3),
        "cpu_util_pct": round(cpu_time / (window * psutil.cpu_count()) * 100, 2),
        "rss_mb": round(rss, 1),
        "operations": ops, "downstream_calls": gw["downstream_calls"],
        "downstream_per_op": round(gw["downstream_calls"] / ops, 3) if ops else "",
        "cache_hits": gw["cache_hits"], "cache_misses": gw["cache_misses"],
        "cache_hit_ratio": round(gw["cache_hits"] / lookups, 4) if lookups else "",
    }
    if energy is not None:
        row.update({
            "energy_package_j": round(energy["package_j"], 3),
            "energy_dram_j": round(energy["dram_j"], 3),
            "energy_total_j": round(energy["total_j"], 3),
            "avg_power_w": round(energy["avg_power_w"], 3),
            "j_per_op": round(energy["total_j"] / ok, 6) if ok else "",
        })
    return row


def cmd_run(args) -> None:
    os.makedirs(args.out_dir, exist_ok=True)
    out_csv = os.path.join(args.out_dir, "raw.csv")
    loads = parse_loads(args.loads)
    scenarios = [s.strip().upper() for s in args.scenarios.split(",")]

    meter = RaplMeter()
    if meter.available:
        print(f"RAPL ativo ({len(meter.domains)} domínio(s)).")
    else:
        print(f"AVISO: RAPL indisponível ({meter.error}). A energia NÃO será medida; "
              "serão registrados só desempenho e tempo de CPU.")

    # Registro do ambiente (Seção 3.2: ambiente isolado e controle de variáveis)
    env_info = collect_environment()
    env_info["experiment_parameters"] = {k: v for k, v in vars(args).items() if k != "func"}
    with open(os.path.join(args.out_dir, "environment.json"), "w") as f:
        json.dump(env_info, f, indent=2, ensure_ascii=False)
    for item in env_info["warnings"]:
        print(f"AVISO DE AMBIENTE: {item}")

    combos = [(s, ln, u, rep) for s in scenarios for ln, u in loads.items() for rep in range(1, args.reps + 1)]
    random.Random(args.seed).shuffle(combos)

    done = set()
    if args.resume and os.path.exists(out_csv):
        with open(out_csv, newline="") as f:
            done = {r["run_id"] for r in csv.DictReader(f)}

    new_file = not os.path.exists(out_csv) or not args.resume
    with open(out_csv, "w" if new_file else "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for i, (scenario, load_name, users, rep) in enumerate(combos, 1):
            run_id = f"{scenario}-{load_name}-{rep}"
            if run_id in done:
                continue
            print(f"[{i}/{len(combos)}] {run_id} ({users} usuários)", flush=True)
            row = one_run(run_id, scenario, load_name, users, rep, args, meter)
            writer.writerow(row)
            f.flush()
            if args.cooldown > 0:
                time.sleep(args.cooldown)
    print(f"Concluído. Resultados em {out_csv}")


def cmd_calibrate(args) -> None:
    """Executa só o cenário A com cargas crescentes. Escolha níveis baixo/médio/alto em que o
    alvo de operações/s é atingido (atingido ~ 100%) e a CPU dos serviços não está saturada."""
    os.makedirs(args.out_dir, exist_ok=True)
    meter = RaplMeter()
    print("usuários  alvo_ops/s  obtido_ops/s  atingido  lat_média_ms  p95_ms  cpu_serviços_%")
    for users in [int(u) for u in args.users.split(",")]:
        row = one_run(f"calib-{users}", "A", "calib", users, 1, args, meter)
        target = users * args.rate_per_user if args.rate_per_user > 0 else float("nan")
        reached = row["rps"] / target * 100 if target == target else float("nan")
        print(f"{users:8d}  {target:10.1f}  {row['rps']:12.1f}  {reached:7.0f}%  "
              f"{row['avg_ms']:12.1f}  {row['p95_ms']:6.0f}  {row['cpu_util_pct']:14.1f}", flush=True)


def cmd_idle(args) -> None:
    os.makedirs(args.out_dir, exist_ok=True)
    meter = RaplMeter()
    if not meter.available:
        sys.exit(f"RAPL indisponível: {meter.error}")
    print(f"Medindo o sistema em repouso por {args.seconds}s (não use a máquina durante a medição)...")
    meter.start()
    time.sleep(args.seconds)
    res = meter.stop()
    res["timestamp"] = datetime.now().isoformat(timespec="seconds")
    path = os.path.join(args.out_dir, "idle.json")
    with open(path, "w") as f:
        json.dump(res, f, indent=2)
    print(f"Potência média em repouso: {res['avg_power_w']:.2f} W (salvo em {path})")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="executa o experimento")
    r.add_argument("--scenarios", default="A,B",
                   help="A = base, B = otimizada; B1 e B2 são variantes opcionais (ex.: A,B,B1,B2)")
    r.add_argument("--loads", default="low:5,medium:15,high:30",
                   help="níveis de carga como nome:usuários, separados por vírgula (calibre para a sua máquina)")
    r.add_argument("--reps", type=int, default=30, help="repetições por configuração")
    r.add_argument("--duration", type=float, default=60, help="duração da janela medida, em s")
    r.add_argument("--warmup", type=float, default=15, help="aquecimento sem medição, em s")
    r.add_argument("--cooldown", type=float, default=10, help="pausa entre execuções, em s")
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--out-dir", default="results")
    r.add_argument("--resume", action="store_true", help="continua um experimento interrompido")
    r.add_argument("--work-iterations", type=int, default=2000, help="custo simulado por item (SHA-256)")
    r.add_argument("--cache-ttl", type=float, default=300)
    r.add_argument("--catalog-size", type=int, default=1000)
    r.add_argument("--items-per-op", type=int, default=10)
    r.add_argument("--zipf-s", type=float, default=1.1)
    r.add_argument("--think-time", type=float, default=0.05)
    r.add_argument("--rate-per-user", type=float, default=1.0,
                   help="operações/s por usuário (taxa fixa). 0 = ciclo fechado com --think-time")
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("calibrate", help="roda o cenário A em cargas crescentes para achar onde satura")
    c.add_argument("--users", default="5,10,20,40,80")
    c.add_argument("--duration", type=float, default=20)
    c.add_argument("--warmup", type=float, default=5)
    c.add_argument("--out-dir", default="results")
    c.add_argument("--work-iterations", type=int, default=2000)
    c.add_argument("--cache-ttl", type=float, default=300)
    c.add_argument("--catalog-size", type=int, default=1000)
    c.add_argument("--items-per-op", type=int, default=10)
    c.add_argument("--zipf-s", type=float, default=1.1)
    c.add_argument("--think-time", type=float, default=0.05)
    c.add_argument("--rate-per-user", type=float, default=1.0)
    c.add_argument("--seed", type=int, default=1)
    c.set_defaults(func=cmd_calibrate)

    i = sub.add_parser("idle", help="mede a potência do sistema em repouso")
    i.add_argument("--seconds", type=float, default=60)
    i.add_argument("--out-dir", default="results")
    i.set_defaults(func=cmd_idle)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
