#!/usr/bin/env python3
"""Análise dos resultados do experimento (results/raw.csv).

Para cada nível de carga compara o Cenário A (baseline) com B1 e B2:
  - média e desvio-padrão de cada métrica por cenário;
  - economia percentual em relação ao baseline (savings_pct, positivo = gastou menos) e variação (change_pct);
  - teste t de Welch (e Mann-Whitney como conferência, se os dados não forem normais);
  - p-valor ajustado por Holm (controla o erro ao fazer várias comparações);
  - tamanho de efeito (d de Cohen).

Se houver results/idle.json (python run_experiment.py idle), calcula também a energia líquida
(energia total menos a potência em repouso x duração da janela).

Uso:  python analyze.py [--raw results/raw.csv] [--out-dir results] [--exclude-saturated]
"""
import argparse
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

METRICS = [
    "energy_total_j", "energy_net_j", "avg_power_w", "j_per_op", "j_per_op_net",
    "rps", "avg_ms", "p95_ms", "cpu_time_s", "cpu_util_pct", "rss_mb",
    "downstream_per_op", "cache_hit_ratio", "cpu_ms_per_op",
]
KEY_METRICS = ["energy_total_j", "j_per_op", "cpu_time_s", "rps", "avg_ms"]
NON_NUMERIC = {"run_id", "timestamp", "scenario", "load"}


def load_data(raw_path: str, idle_path: str) -> pd.DataFrame:
    df = pd.read_csv(raw_path)
    for c in df.columns:
        if c not in NON_NUMERIC:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    ok_ops = (df["requests"] - df["failures"]).replace(0, np.nan)
    if os.path.exists(idle_path):
        with open(idle_path) as f:
            idle_w = json.load(f)["avg_power_w"]
        df["energy_net_j"] = df["energy_total_j"] - idle_w * df["window_s"]
        df["j_per_op_net"] = df["energy_net_j"] / ok_ops
        print(f"Potência em repouso usada para a energia líquida: {idle_w:.2f} W")
    # Tempo de CPU dos serviços por operação concluída (indicador substituto quando não há RAPL)
    df["cpu_ms_per_op"] = df["cpu_time_s"] * 1000 / ok_ops
    df["reached_ratio"] = df["rps"] / df["target_rps"]
    df["saturated"] = df["reached_ratio"] < 0.95
    return df


def holm(pvals: list) -> list:
    """Ajuste de Holm-Bonferroni; devolve os p-valores ajustados na ordem original."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [None] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    n1, n2 = len(a), len(b)
    if n1 + n2 < 3:
        return float("nan")
    sp = math.sqrt(((n1 - 1) * a.var(ddof=1) + (n2 - 1) * b.var(ddof=1)) / (n1 + n2 - 2))
    return (b.mean() - a.mean()) / sp if sp > 0 else float("nan")


def summarize(df: pd.DataFrame, metrics: list) -> pd.DataFrame:
    rows = []
    for (load, scen), g in df.groupby(["load", "scenario"]):
        row = {"load": load, "scenario": scen, "users": int(g["users"].iloc[0]), "n": len(g)}
        for m in metrics:
            vals = g[m].dropna()
            row[f"{m}_mean"] = vals.mean() if len(vals) else np.nan
            row[f"{m}_sd"] = vals.std(ddof=1) if len(vals) > 1 else np.nan
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["users", "scenario"]).reset_index(drop=True)


def compare(df: pd.DataFrame, metrics: list, baseline: str = "A") -> pd.DataFrame:
    rows = []
    loads = df.groupby("load")["users"].first().sort_values().index.tolist()
    others = sorted(s for s in df["scenario"].unique() if s != baseline)
    for m in metrics:
        block = []
        for load in loads:
            a = df[(df["load"] == load) & (df["scenario"] == baseline)][m].dropna().to_numpy()
            for scen in others:
                b = df[(df["load"] == load) & (df["scenario"] == scen)][m].dropna().to_numpy()
                if len(a) < 2 or len(b) < 2:
                    continue
                if a.std(ddof=1) == 0 and b.std(ddof=1) == 0:
                    # Diferença determinística (ex.: nº de chamadas por operação): teste não se aplica.
                    p_w = p_u = np.nan
                else:
                    _, p_w = stats.ttest_ind(b, a, equal_var=False)
                    try:
                        _, p_u = stats.mannwhitneyu(b, a, alternative="two-sided")
                    except ValueError:
                        p_u = np.nan
                block.append({
                    "metric": m, "load": load, "comparison": f"{scen} vs {baseline}",
                    "n_base": len(a), "n_scen": len(b),
                    "mean_base": a.mean(), "mean_scen": b.mean(),
                    "change_pct": (b.mean() - a.mean()) / a.mean() * 100 if a.mean() else np.nan,
                    # economia = redução em relação ao baseline (positivo = o refatorado gastou menos)
                    "savings_pct": (a.mean() - b.mean()) / a.mean() * 100 if a.mean() else np.nan,
                    "p_welch": p_w, "p_mannwhitney": p_u, "cohens_d": cohens_d(a, b),
                    "p_welch_holm": np.nan, "significant_5pct": None,
                })
        idx = [i for i, r in enumerate(block) if not np.isnan(r["p_welch"])]
        if idx:
            adj = holm([block[i]["p_welch"] for i in idx])
            for i, p in zip(idx, adj):
                block[i]["p_welch_holm"] = p
                block[i]["significant_5pct"] = bool(p < 0.05)
        rows.extend(block)
    cols = ["metric", "load", "comparison", "n_base", "n_scen", "mean_base", "mean_scen", "change_pct", "savings_pct",
            "p_welch", "p_mannwhitney", "cohens_d", "p_welch_holm", "significant_5pct"]
    return pd.DataFrame(rows, columns=cols)


def check_normality(df: pd.DataFrame, metric: str) -> None:
    bad, total = 0, 0
    for _, g in df.groupby(["load", "scenario"]):
        v = g[metric].dropna()
        if len(v) >= 3:
            total += 1
            if stats.shapiro(v)[1] < 0.05:
                bad += 1
    if total:
        print(f"Normalidade ({metric}): {bad} de {total} grupos rejeitam normalidade (Shapiro-Wilk, 5%). "
              + ("Prefira a coluna p_mannwhitney." if bad > total / 3 else "Welch é adequado."))


def plot_metric(summary: pd.DataFrame, metric: str, ylabel: str, path: str) -> None:
    mcol, scol = f"{metric}_mean", f"{metric}_sd"
    if summary[mcol].isna().all():
        return
    loads = summary.sort_values("users")["load"].unique().tolist()
    scens = sorted(summary["scenario"].unique())
    width = 0.8 / len(scens)
    fig, ax = plt.subplots(figsize=(7, 4))
    for i, scen in enumerate(scens):
        sub = summary[summary["scenario"] == scen].set_index("load").reindex(loads)
        ax.bar(np.arange(len(loads)) + i * width, sub[mcol], width, yerr=sub[scol], capsize=3, label=scen)
    ax.set_xticks(np.arange(len(loads)) + width * (len(scens) - 1) / 2)
    ax.set_xticklabels(loads)
    ax.set_xlabel("Nível de carga")
    ax.set_ylabel(ylabel)
    ax.legend(title="Cenário")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default="results/raw.csv")
    ap.add_argument("--out-dir", default="results")
    ap.add_argument("--exclude-saturated", action="store_true",
                    help="descarta execuções que não atingiram 95%% da taxa-alvo de operações")
    args = ap.parse_args()

    df = load_data(args.raw, os.path.join(os.path.dirname(args.raw) or ".", "idle.json"))
    n_sat = int(df["saturated"].sum())
    if n_sat:
        print(f"AVISO: {n_sat} de {len(df)} execuções não atingiram 95% da taxa-alvo (sistema saturado).")
        if args.exclude_saturated:
            df = df[~df["saturated"]]
            print("       Elas foram excluídas (--exclude-saturated).")
        else:
            print("       Recalibre as cargas (run_experiment.py calibrate) ou use --exclude-saturated.")

    metrics = [m for m in METRICS if m in df.columns and df[m].notna().any()]
    has_energy = "energy_total_j" in metrics
    if not has_energy:
        print("AVISO: não há medições de energia (RAPL). A análise usa tempo de CPU (cpu_time_s) "
              "como indicador; ele NÃO substitui a energia no artigo.")

    primary = "energy_total_j" if has_energy else "cpu_time_s"
    summary = summarize(df, metrics)
    comparison = compare(df, metrics)
    check_normality(df, primary)

    os.makedirs(args.out_dir, exist_ok=True)
    summary.to_csv(os.path.join(args.out_dir, "summary.csv"), index=False)
    comparison.to_csv(os.path.join(args.out_dir, "comparison.csv"), index=False)

    if comparison.empty:
        print("\nAVISO: não há repetições suficientes (mínimo 2 por grupo) para os testes estatísticos.")
    pd.set_option("display.width", 220)
    pd.set_option("display.float_format", lambda v: f"{v:,.4g}")
    show = [m for m in KEY_METRICS if m in metrics]
    for m in show:
        sub = comparison[comparison["metric"] == m]
        if sub.empty:
            continue
        print(f"\n=== {m}: B vs baseline A ===")
        print(sub[["load", "comparison", "mean_base", "mean_scen", "savings_pct",
                   "p_welch", "p_welch_holm", "p_mannwhitney", "cohens_d", "significant_5pct"]]
              .to_string(index=False))

    plot_metric(summary, primary, "Energia por janela (J)" if has_energy else "Tempo de CPU (s)",
                os.path.join(args.out_dir, f"{primary}.png"))
    if "j_per_op" in metrics:
        plot_metric(summary, "j_per_op", "Energia por operação (J/op)", os.path.join(args.out_dir, "j_per_op.png"))
    print(f"\nTabelas e gráficos salvos em {args.out_dir}/")


if __name__ == "__main__":
    main()
