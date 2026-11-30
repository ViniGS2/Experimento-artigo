#!/usr/bin/env python3
"""Gera as seções "Resultados e Discussão", "Limitações" e "Considerações Finais" do artigo
a partir dos DADOS REAIS do experimento (results/raw.csv).

Todo número do texto vem da análise estatística (analyze.py); as hipóteses H1 a H4 de
docs/DECISOES_ARQUITETURAIS.md são avaliadas automaticamente. Nada é escrito de memória.

Modos:
  padrão          exige medições de energia (RAPL) em raw.csv. Sem elas, recusa-se a gerar o texto.
  --proxy-cpu     usa o tempo de CPU dos serviços como INDICADOR SUBSTITUTO da energia, para coletas
                  feitas sem RAPL. O texto declara essa limitação e não afirma economia de energia.
  --allow-no-energy  só para testar o pipeline: gera um rascunho marcado "NÃO USAR NO ARTIGO".

Uso:  python make_report.py [--raw results/raw.csv] [--out results/resultados_e_conclusao.md]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

from analyze import compare, load_data, summarize, METRICS

BASE, MAIN = "A", "B"
LABEL = {"A": "Cenário A (Baseline)", "B": "Cenário B (Refatorado)",
         "B1": "B1 (só cache)", "B2": "B2 (só lote)"}
RANGE_19 = (2.6, 4.4)  # economia de energia por prática (P2 e P3) em [19], carga média/alta
RPS_TOL = 5.0          # %: com taxa fixa de operações, queda de throughput menor que isso é variação da janela

TERMS = {
    "energy": dict(
        metric="energy_total_j", eff="j_per_op", eff_dec=4, unit_dec=1, unit_txt="J",
        sec="Consumo energético", col_main="Energia (J)", has_power=True,
        t2="Energia total por janela de medição (J) e potência média (W): média ± desvio-padrão",
        verb="consumiu", pos="economia", neg="aumento de consumo",
        eff_name="a energia por operação", eff_col="J/Op", quant="energia",
        save_ev="economia de energia", save_cap="Economia de energia",
        h1="B consome menos energia que A em carga média e alta",
        h3="B reduz a energia por operação (J/Op) sem reduzir a vazão"),
    "cpu": dict(
        metric="cpu_time_s", eff="cpu_ms_per_op", eff_dec=2, unit_dec=2, unit_txt="s de CPU",
        sec="Uso de CPU (indicador substituto da energia)", col_main="Tempo de CPU (s)", has_power=False,
        t2="Tempo de CPU dos serviços por janela de medição (s): média ± desvio-padrão",
        verb="usou", pos="economia de tempo de CPU", neg="aumento do tempo de CPU",
        eff_name="o tempo de CPU por operação", eff_col="CPU por operação (ms)", quant="tempo de CPU",
        save_ev="economia de CPU", save_cap="Economia de tempo de CPU",
        h1="B usa menos CPU que A em carga média e alta (indicador substituto da energia)",
        h3="B reduz o tempo de CPU por operação sem reduzir a vazão"),
}


# ---------- formatação (padrão brasileiro) ----------

def n(x, d: int = 1) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/d"
    s = f"{x:,.{d}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def pv(p) -> str:
    if p is None or (isinstance(p, float) and np.isnan(p)):
        return "p n/d"
    return "p < 0,001" if p < 0.001 else f"p = {n(p, 3)}"


def d_label(d: float) -> str:
    a = abs(d)
    return "desprezível" if a < 0.2 else "pequeno" if a < 0.5 else "moderado" if a < 0.8 else "grande"


def md_table(headers: list, rows: list) -> list:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


# ---------- acesso aos resultados ----------

class Results:
    def __init__(self, df: pd.DataFrame, primary_metric: str):
        self.df = df
        self.E = primary_metric
        self.proxy = primary_metric != "energy_total_j"
        self.t = TERMS["cpu" if self.proxy else "energy"]
        self.EFF = self.t["eff"]
        self.metrics = [m for m in METRICS if m in df.columns and df[m].notna().any()]
        self.summary = summarize(df, self.metrics)
        self.comp = compare(df, self.metrics)
        loads = df.groupby("load")["users"].first().sort_values()
        self.loads = loads.index.tolist()
        self.users = loads.to_dict()
        self.roles = {}
        for i, load in enumerate(self.loads):
            if len(self.loads) == 1:
                self.roles[load] = "única"
            elif i == 0:
                self.roles[load] = "baixa"
            elif i == len(self.loads) - 1:
                self.roles[load] = "alta"
            else:
                self.roles[load] = "média"
        self.scenarios = sorted(df["scenario"].unique())

    def ms(self, load, scen, metric):
        r = self.summary[(self.summary["load"] == load) & (self.summary["scenario"] == scen)]
        if r.empty or f"{metric}_mean" not in r:
            return np.nan, np.nan
        return r.iloc[0][f"{metric}_mean"], r.iloc[0][f"{metric}_sd"]

    def cmp(self, metric, load, scen):
        r = self.comp[(self.comp["metric"] == metric) & (self.comp["load"] == load)
                      & (self.comp["comparison"] == f"{scen} vs {BASE}")]
        return None if r.empty else r.iloc[0]

    def desc(self, load):
        return f"carga {self.roles[load]} ({self.users[load]} usuários)"

    def mid_high(self):
        return [l for l in self.loads if self.roles[l] in ("média", "alta")]

    def low(self):
        return [l for l in self.loads if self.roles[l] == "baixa"]


def verd(v: str) -> str:
    return {"Confirmada": "foi confirmada", "Não confirmada": "não foi confirmada",
            "Parcialmente confirmada": "foi parcialmente confirmada"}.get(v, "não pôde ser avaliada")


def significant(row) -> bool:
    return row is not None and not pd.isna(row["p_welch_holm"]) and row["p_welch_holm"] < 0.05


# ---------- seções ----------

def sec_verificacao() -> list:
    return [
        "### 4.1 Verificação funcional dos cenários", "",
        "Antes das medições, uma suíte de testes automatizados (`python -m unittest discover -s tests -t .`) "
        "verificou que os cenários são funcionalmente equivalentes: para as mesmas requisições, o Cenário A "
        "(Baseline) e o Cenário B (Refatorado) devolveram respostas idênticas, na mesma ordem. Os testes "
        "também confirmaram o comportamento esperado das práticas: o baseline faz 2N chamadas de rede por "
        "operação (N itens); o refatorado faz 2 chamadas (uma em lote por serviço) com o cache frio, nenhuma "
        "com o cache quente e apenas as chamadas em lote necessárias quando o cache está parcialmente quente. "
        "Assim, qualquer diferença medida a seguir decorre de **como** os dados são buscados, "
        "e não de uma diferença de funcionalidade.", "",
    ]


def sec_execucoes(res: Results, env: dict, n_excluded: int) -> list:
    counts = res.df.groupby(["load", "scenario"]).size()
    same = counts.nunique() == 1
    n_text = (f"{int(counts.iloc[0])} execuções por configuração" if same
              else "número variável de execuções por configuração")
    txt = (f"Foram analisadas {len(res.df)} execuções válidas ({n_text}), "
           f"em {len(res.loads)} {'níveis' if len(res.loads) > 1 else 'nível'} de carga e "
           f"{len(res.scenarios)} {'cenários' if len(res.scenarios) > 1 else 'cenário'}.")
    if n_excluded:
        txt += f" {n_excluded} execuções foram excluídas por não atingirem 95% da taxa-alvo de operações (saturação)."
    lines = ["### 4.2 Execuções e ambiente", "", txt]
    if env:
        gov = env.get("cpu_governors")
        gov_txt = f"governador de frequência {', '.join(gov)}" if gov else "governador de frequência não identificado"
        lines += ["", f"As execuções ocorreram em {env.get('cpu_model')} ({env.get('cpu_cores_logical')} "
                      f"{'núcleos lógicos' if (env.get('cpu_cores_logical') or 1) > 1 else 'núcleo lógico'}, "
                      f"{n(env.get('ram_gb') or 0)} GB de RAM), sistema {env.get('os')}, {gov_txt}."]
        if res.proxy:
            lines += ["", "O ambiente de coleta não dispunha de acesso ao RAPL "
                          f"({(env.get('rapl_error') or 'indisponível').split(' (')[0]}), de modo que **a energia não foi medida**. "
                          "Neste estudo, o indicador substituto é o tempo de CPU consumido pelos processos dos serviços "
                          "durante a janela de medição, que acompanha o trabalho computacional realizado."]
        else:
            rapl = ", ".join(env.get("rapl_domains") or []) or "indisponível"
            lines += ["", f"Domínios RAPL lidos: {rapl}."]
    return lines + [""]


def sec_energia(res: Results) -> list:
    t, E = res.t, res.E
    lines = [f"### 4.3 {t['sec']}", ""]
    if res.proxy:
        lines += ["O tempo de CPU não equivale à energia: não inclui a CPU do gerador de carga, a memória, a rede nem "
                  "o restante do equipamento. Ele é usado aqui apenas como indicador do trabalho computacional "
                  "dos serviços, e as conclusões sobre energia exigem medição com RAPL.", ""]
    rows = []
    for load in res.loads:
        for scen in res.scenarios:
            m, s = res.ms(load, scen, E)
            row = [res.desc(load), LABEL.get(scen, scen), f"{n(m, t['unit_dec'])} ± {n(s, t['unit_dec'])}"]
            if t["has_power"]:
                w, ws = res.ms(load, scen, "avg_power_w")
                row.append(f"{n(w, 2)} ± {n(ws, 2)}")
            rows.append(row)
    headers = ["Carga", "Cenário", t["col_main"]] + (["Potência (W)"] if t["has_power"] else [])
    lines += [f"**Tabela 2** - {t['t2']}", ""] + md_table(headers, rows) + [""]
    rows = []
    for load in res.loads:
        for scen in [s for s in res.scenarios if s != BASE]:
            r = res.cmp(E, load, scen)
            if r is None:
                continue
            rows.append([res.desc(load), f"{scen} vs {BASE}", f"{n(r['savings_pct'])}%", pv(r["p_welch_holm"]),
                         f"{n(r['cohens_d'], 2)} ({d_label(r['cohens_d'])})", "sim" if significant(r) else "não"])
    lines += [f"**Tabela 3** - {t['save_cap']} em relação ao baseline (positivo = gastou menos), com p-valor "
              "ajustado por Holm e tamanho de efeito (d de Cohen; negativo = o cenário usou menos que o baseline)", ""]
    lines += md_table(["Carga", "Comparação", "Economia", "p (Holm)", "d de Cohen", "Significativo (5%)"], rows) + [""]
    for load in res.loads:
        r = res.cmp(E, load, MAIN)
        if r is None:
            continue
        mb, sb = res.ms(load, BASE, E)
        mm, sm = res.ms(load, MAIN, E)
        noun = t["pos"] if r["savings_pct"] >= 0 else t["neg"]
        d = t["unit_dec"]
        lines.append(
            f"Sob {res.desc(load)}, o {LABEL[MAIN]} {t['verb']} em média {n(mm, d)} {t['unit_txt']} (±{n(sm, d)}), "
            f"contra {n(mb, d)} {t['unit_txt']} (±{n(sb, d)}) do {LABEL[BASE]}, {noun} de {n(abs(r['savings_pct']))}% "
            f"({pv(r['p_welch_holm'])}; d = {n(r['cohens_d'], 2)}, efeito {d_label(r['cohens_d'])}); a diferença "
            f"{'é' if significant(r) else 'não é'} estatisticamente significativa.")
        lines.append("")
    if "energy_net_j" in res.metrics and not res.proxy:
        lines += ["Como a potência do sistema em repouso foi medida, a energia líquida (energia total menos a potência "
                  "em repouso vezes a duração da janela) está disponível em `results/comparison.csv`.", ""]
    return lines


def sec_eficiencia(res: Results) -> list:
    t = res.t
    lines = ["### 4.4 Eficiência por operação e desempenho", ""]
    cols = [(res.EFF, t["eff_col"], t["eff_dec"]), ("rps", "Throughput (op/s)", 1),
            ("avg_ms", "Tempo médio (ms)", 1), ("p95_ms", "p95 (ms)", 0),
            ("cpu_util_pct", "CPU (%)", 1), ("rss_mb", "RAM (MB)", 0)]
    cols = [c for c in cols if c[0] in res.metrics]
    rows = []
    for load in res.loads:
        for scen in res.scenarios:
            rows.append([res.desc(load), LABEL.get(scen, scen)] +
                        [n(res.ms(load, scen, m)[0], d) for m, _, d in cols])
    lines += ["**Tabela 4** - Eficiência por operação e métricas de desempenho (médias)", ""]
    lines += md_table(["Carga", "Cenário"] + [c[1] for c in cols], rows) + [""]
    for load in res.loads:
        parts = []
        for metric, name in ((res.EFF, t["eff_name"]), ("avg_ms", "o tempo médio de resposta"), ("rps", "o throughput")):
            r = res.cmp(metric, load, MAIN)
            if r is None:
                continue
            ch = r["change_pct"]
            direction = "aumentou" if ch > 0 else "diminuiu"
            sig = "diferença significativa" if significant(r) else "sem diferença significativa"
            parts.append(f"{name} {direction} {n(abs(ch))}% ({sig}, {pv(r['p_welch_holm'])})")
        if parts:
            lines.append(f"Sob {res.desc(load)}, no {LABEL[MAIN]} em relação ao baseline, " + "; ".join(parts) + ".")
            lines.append("")
    return lines


def sec_mecanismo(res: Results) -> list:
    if "downstream_per_op" not in res.metrics:
        return []
    lines = ["### 4.5 Mecanismo: chamadas de rede e cache", ""]
    rows = []
    for load in res.loads:
        for scen in res.scenarios:
            c, _ = res.ms(load, scen, "downstream_per_op")
            h, _ = res.ms(load, scen, "cache_hit_ratio")
            rows.append([res.desc(load), LABEL.get(scen, scen), n(c, 2), "—" if np.isnan(h) else f"{n(h * 100)}%"])
    lines += ["**Tabela 5** - Chamadas de rede por operação e taxa de acerto do cache (médias)", ""]
    lines += md_table(["Carga", "Cenário", "Chamadas por operação", "Acerto do cache"], rows) + [""]
    a = np.nanmean([res.ms(l, BASE, "downstream_per_op")[0] for l in res.loads])
    b = np.nanmean([res.ms(l, MAIN, "downstream_per_op")[0] for l in res.loads])
    lines += [f"Em média, o {LABEL[BASE]} fez {n(a, 1)} chamadas de rede por operação, contra {n(b, 1)} do "
              f"{LABEL[MAIN]}. Essa redução é o mecanismo esperado pelo qual a refatoração pode economizar recursos: "
              "menos chamadas significam menos serialização, processamento de requisições e tráfego entre os serviços.", ""]
    return lines


def evaluate_hypotheses(res: Results) -> list:
    t, E, EFF = res.t, res.E, res.EFF
    mh, low = res.mid_high(), res.low()
    out = []

    rows = [res.cmp(E, l, MAIN) for l in mh]
    good = [r is not None and r["savings_pct"] > 0 and significant(r) for r in rows]
    v = "Confirmada" if mh and all(good) else "Parcialmente confirmada" if any(good) else "Não confirmada"
    ev = "; ".join(f"{t['save_ev']}, carga {res.roles[l]}: {n(r['savings_pct'])}% ({pv(r['p_welch_holm'])})"
                   for l, r in zip(mh, rows) if r is not None)
    out.append(("H1", t["h1"], v, ev or "sem dados"))

    rows = [res.cmp(E, l, MAIN) for l in low]
    if rows and all(r is not None for r in rows):
        v = "Confirmada" if not any(significant(r) for r in rows) else "Não confirmada"
        ev = "; ".join(f"{t['save_ev']}, carga baixa: {n(r['savings_pct'])}% ({pv(r['p_welch_holm'])})" for r in rows)
    else:
        v, ev = "Não avaliável", "sem nível de carga baixa"
    out.append(("H2", "Em carga baixa a diferença não é significativa", v, ev))

    loads = mh or res.loads
    j_ok = [(r := res.cmp(EFF, l, MAIN)) is not None and r["savings_pct"] > 0 and significant(r) for l in loads]
    rps_bad = [(r := res.cmp("rps", l, MAIN)) is not None and significant(r) and r["change_pct"] < -RPS_TOL
               for l in loads]
    v = "Confirmada" if all(j_ok) and not any(rps_bad) else "Parcialmente confirmada" if any(j_ok) else "Não confirmada"
    ev = "; ".join(f"economia por operação, carga {res.roles[l]}: {n(r['savings_pct'])}%" if r is not None else ""
                   for l in loads for r in [res.cmp(EFF, l, MAIN)])
    out.append(("H3", t["h3"], v, ev))

    worse = [(r := res.cmp("avg_ms", l, MAIN)) is not None and significant(r) and r["change_pct"] > 0 for l in mh]
    v = "Confirmada" if mh and not any(worse) else "Não confirmada" if any(worse) else "Não avaliável"
    ev = "; ".join(f"variação do tempo de resposta, carga {res.roles[l]}: {n(r['change_pct'])}%"
                   for l, r in zip(mh, [res.cmp('avg_ms', l, MAIN) for l in mh]) if r is not None)
    out.append(("H4", "B não piora o tempo de resposta em carga média e alta", v, ev))
    return out


def sec_hipoteses(res: Results) -> list:
    hyp = evaluate_hypotheses(res)
    lines = ["### 4.6 Avaliação das hipóteses", ""]
    lines += ["**Tabela 6** - Resultado das hipóteses e evidência numérica em relação ao baseline", ""]
    lines += md_table(["Hipótese", "Enunciado", "Resultado", "Evidência"], [list(h) for h in hyp]) + [""]
    notes = []
    for l in res.loads:
        r = res.cmp("rps", l, MAIN)
        if r is not None and significant(r) and abs(r["change_pct"]) <= RPS_TOL:
            notes.append(f"{res.desc(l)} ({'queda' if r['change_pct'] < 0 else 'aumento'} de {n(abs(r['change_pct']))}%)")
    lines += [f"Na avaliação de H3, uma redução de throughput só foi considerada relevante se superasse {n(RPS_TOL, 0)}%, "
              "pois, com taxa fixa de operações por usuário, o throughput é limitado pela carga oferecida e "
              "diferenças pequenas refletem a variação da janela de medição."
              + (" Houve diferença estatisticamente significativa, porém abaixo dessa tolerância, em: "
                 + "; ".join(notes) + "." if notes else ""), ""]
    return lines


def sec_discussao(res: Results) -> list:
    t, E, mh = res.t, res.E, res.mid_high()
    lines = ["### 4.7 Discussão", ""]
    vals = [r["savings_pct"] for l in mh if (r := res.cmp(E, l, MAIN)) is not None]
    if vals:
        lo, hi = min(vals), max(vals)
        if res.proxy:
            lines += [f"Nas cargas média e alta, a economia de tempo de CPU do {LABEL[MAIN]} variou de {n(lo)}% a "
                      f"{n(hi)}%. Em [19], a economia de energia por prática foi de {n(RANGE_19[0])}% a "
                      f"{n(RANGE_19[1])}%; como o indicador aqui é outro (tempo de CPU, e não energia medida por RAPL), "
                      "a comparação é apenas qualitativa, e [19] não avaliou a combinação das duas práticas.", ""]
        else:
            pos = ("abaixo da" if hi < RANGE_19[0] else "acima da" if lo > RANGE_19[1] else "compatível com a")
            lines += [f"Nas cargas média e alta, a economia do {LABEL[MAIN]} variou de {n(lo)}% a {n(hi)}%, "
                      f"faixa {pos} faixa de {n(RANGE_19[0])}% a {n(RANGE_19[1])}% por prática reportada por [19]. "
                      "Essa comparação é apenas de ordem de grandeza: o sistema, a implementação e a "
                      "carga são diferentes, e [19] não avaliou a combinação das duas práticas.", ""]
    hyp = {h[0]: h[2] for h in evaluate_hypotheses(res)}
    low_rows = [res.cmp(E, l, MAIN) for l in res.low()]
    if hyp.get("H2") == "Não confirmada" and low_rows and low_rows[0] is not None:
        lines += [f"Ao contrário do esperado a partir de [19], em que nenhum dos dois padrões teve efeito significativo "
                  f"na energia sob carga baixa, aqui houve economia de {t['quant']} de {n(low_rows[0]['savings_pct'])}% "
                  "já sob carga baixa. Isso é coerente com o fato de que o cache evita o trabalho de consulta "
                  "independentemente do nível de carga, e a diferença em relação a [19] reforça a dependência do "
                  "resultado em relação ao sistema e à carga usados.", ""]
    if vals and max(vals) > 2 * RANGE_19[1]:
        hit = np.nanmean([res.ms(l, MAIN, "cache_hit_ratio")[0] for l in res.loads]) * 100 \
            if "cache_hit_ratio" in res.metrics else np.nan
        hit_txt = f", cuja taxa média de acertos no {LABEL[MAIN]} foi de {n(hit)}%," if not np.isnan(hit) else ""
        lines += ["A economia observada é muito superior à relatada em [19]. Isso decorre, em grande parte, do desenho "
                  "do sistema sintético: o custo de consulta simulado é igual nos dois cenários e é integralmente "
                  f"evitado quando o item está no cache{hit_txt} de modo que o resultado depende diretamente da taxa "
                  "de acertos, do custo de consulta, do tamanho do catálogo e da concentração de popularidade "
                  "definidos pelos autores. Por isso, a magnitude não deve ser tomada como estimativa do ganho em "
                  "sistemas reais, e sim como evidência de que, nas condições estudadas, as práticas reduziram "
                  "fortemente o trabalho computacional dos serviços.", ""]
    if all(s in res.scenarios for s in ("B1", "B2")):
        diffs = []
        for l in mh:
            rb, r1, r2 = (res.cmp(E, l, s) for s in ("B", "B1", "B2"))
            if rb is None or r1 is None or r2 is None:
                continue
            exp = (1 - (1 - r1["savings_pct"] / 100) * (1 - r2["savings_pct"] / 100)) * 100
            diffs.append((l, rb["savings_pct"], r1["savings_pct"], r2["savings_pct"], exp))
        if diffs:
            rows = [[res.desc(l), f"{n(b)}%", f"{n(c1)}%", f"{n(c2)}%", f"{n(e)}%"] for l, b, c1, c2, e in diffs]
            lines += [f"**Tabela 7** - Efeito da combinação em relação às práticas isoladas ({t['save_ev']}). "
                      "O valor esperado supõe que as duas práticas atuam de forma independente: "
                      "1 − (1 − B1) × (1 − B2)", ""]
            lines += md_table(["Carga", "B (combinado)", "B1 (só cache)", "B2 (só lote)", "Esperado se independentes"],
                              rows) + [""]
            gap = np.mean([b - e for _, b, _, _, e in diffs])
            kind = ("próximo ao esperado para efeitos independentes" if abs(gap) <= 2
                    else "maior que o esperado para efeitos independentes" if gap > 2
                    else "menor que o esperado para efeitos independentes")
            best = np.mean([b - max(c1, c2) for _, b, c1, c2, _ in diffs])
            lines += [f"Em média, a economia da combinação foi {n(abs(gap))} pontos percentuais "
                      f"{'acima' if gap > 0 else 'abaixo'} do valor esperado para efeitos independentes, ou seja, "
                      f"um efeito {kind}. Em relação à melhor prática isolada, a combinação foi "
                      f"{n(abs(best))} pontos percentuais {'melhor' if best > 0 else 'pior'}.", ""]
    lines += ["Os resultados valem para o sistema sintético, o ambiente e os níveis de carga deste estudo, e não "
              "devem ser extrapolados para sistemas reais sem novos experimentos.", ""]
    return lines


def sec_limitacoes(res: Results, env: dict = None) -> list:
    cores = (env or {}).get("cpu_cores_logical")
    cores_txt = ("um único núcleo lógico" if cores == 1 else
                 f"{cores} núcleos lógicos" if cores else "recursos de CPU limitados")
    if res.proxy:
        first = ("A principal limitação é que **a energia não foi medida**: o ambiente de coleta não tinha acesso ao "
                 "RAPL, e o tempo de CPU dos serviços foi usado como indicador substituto, que não inclui a CPU do "
                 "gerador de carga, a memória, a rede nem o restante do equipamento. A coleta ocorreu em ambiente "
                 "virtualizado, sem controle verificável da frequência da CPU e com " + cores_txt + " "
                 "para os serviços e o gerador de carga juntos, o que aumenta o ruído e os tempos de resposta. ")
    else:
        first = ("O RAPL mede a energia da CPU e da memória, e não do equipamento inteiro, de modo que os valores são "
                 "aproximações [19]. O gerador de carga executa na mesma máquina e entra na energia medida. ")
    return [
        "## 5 Limitações", "",
        first + "A comunicação entre os serviços ocorre por *loopback*, sem rede física. O estudo usa um sistema "
        "sintético, em um único ambiente e com níveis de carga definidos pelos autores, então os resultados "
        "valem para esse cenário e não para sistemas reais. As práticas foram adaptadas de [19] e a "
        "combinação delas não foi avaliada naquele estudo. Além disso, avalia desempenho e consumo, mas não a "
        "manutenibilidade, que a literatura aponta como possível custo dessas práticas [19]. Por fim, a seleção "
        "das práticas apoia-se em uma revisão rápida ainda em pré-publicação [18] e em um único estudo "
        "experimental [19], o que limita a abrangência do catálogo considerado.", "",
    ]


def sec_conclusao(res: Results) -> list:
    t, E, mh = res.t, res.E, res.mid_high()
    hyp = {h[0]: h[2] for h in evaluate_hypotheses(res)}
    rows = [(l, res.cmp(E, l, MAIN)) for l in mh]
    rows = [(l, r) for l, r in rows if r is not None]
    sig_rows = [(l, r) for l, r in rows if r["savings_pct"] > 0 and significant(r)]
    lines = ["## 6 Considerações Finais", ""]
    goal = ("em que medida decisões arquiteturais sustentáveis, aplicadas a um conjunto de microsserviços, reduzem "
            + ("seu consumo energético" if not res.proxy else "o uso de recursos computacionais")
            + " em comparação a uma implementação convencional. ")
    intro = "Este trabalho investigou " + goal
    if res.proxy:
        intro += ("Como o ambiente de coleta não permitiu medir a energia (sem acesso ao RAPL), usou-se o tempo de "
                  "CPU dos serviços como indicador substituto. ")
    what = "energia" if not res.proxy else "tempo de CPU"
    if hyp["H1"] == "Confirmada" and sig_rows:
        sv = [r["savings_pct"] for _, r in sig_rows]
        ds = max(abs(r["cohens_d"]) for _, r in sig_rows)
        intro += (f"Nas condições do experimento, a versão refatorada, que combina cache de leituras e agrupamento "
                  f"de requisições, usou de {n(min(sv))}% a {n(max(sv))}% menos {what} que o baseline nas cargas "
                  f"média e alta, com diferenças estatisticamente significativas (tamanho de efeito estatístico, "
                  f"d de Cohen, {d_label(ds)} no melhor caso).")
    elif hyp["H1"] == "Parcialmente confirmada":
        ok = ", ".join(res.roles[l] for l, _ in sig_rows)
        intro += (f"Nas condições do experimento, a redução de {what} foi estatisticamente significativa apenas "
                  f"sob carga {ok}, sem efeito significativo nos demais níveis em que se esperava.")
    else:
        intro += (f"Nas condições do experimento, não houve redução estatisticamente significativa de {what} nas "
                  "cargas média e alta, o que indica que, nesse cenário, a refatoração não se traduziu em economia "
                  "mensurável.")
    if res.proxy:
        intro += (" Esses resultados indicam uma redução do trabalho computacional dos serviços, mas não demonstram "
                  "economia de energia, o que exige medição com RAPL, não realizada neste estudo.")
    lines += [intro, ""]
    has_calls = "downstream_per_op" in res.metrics
    a = np.nanmean([res.ms(l, BASE, "downstream_per_op")[0] for l in res.loads]) if has_calls else np.nan
    b = np.nanmean([res.ms(l, MAIN, "downstream_per_op")[0] for l in res.loads]) if has_calls else np.nan
    p2 = []
    if not np.isnan(a):
        coda = (f"o que é coerente com a redução de {what} observada." if hyp["H1"] != "Não confirmada"
                else "mas isso não se traduziu em economia significativa nas condições avaliadas.")
        p2.append(f"A refatoração reduziu as chamadas de rede por operação de {n(a, 1)} para {n(b, 1)}, {coda}")
    p2.append(f"A hipótese de menor {what} por operação sem perda de vazão (H3) {verd(hyp['H3'])}; "
              f"a de que o tempo de resposta não piora em carga média e alta (H4) {verd(hyp['H4'])}.")
    if hyp["H2"] != "Não avaliável":
        extra = (", pois houve economia significativa também sob carga baixa" if hyp["H2"] == "Não confirmada" else "")
        p2.append(f"A hipótese de que, sob carga baixa, a diferença não é significativa (H2) {verd(hyp['H2'])}{extra}.")
    lines += [" ".join(p2), ""]
    lines += ["A relevância prática da economia depende do contexto: um ganho percentual pequeno por operação pode "
              "ser expressivo em sistemas de grande escala, mas deve ser ponderado frente ao esforço de "
              "refatoração e a possíveis custos de manutenção das práticas adotadas [19]. Os resultados são "
              "restritos ao sistema sintético e ao ambiente descritos nas limitações.", ""]
    lines += ["Como trabalhos futuros, indicam-se a repetição do experimento em máquina com RAPL, para medir a "
              "energia diretamente, o estudo de outras práticas, incluindo táticas de implantação, a análise de "
              "sistemas reais e de outras linguagens, a inclusão de métricas de manutenibilidade e a extensão da "
              "análise para as emissões de carbono, que ainda estão em estágio inicial na literatura [18].", ""]
    return lines


# ---------- montagem ----------

def build_report(raw_path: str, allow_no_energy: bool = False, exclude_saturated: bool = False,
                 proxy_cpu: bool = False) -> str:
    base_dir = os.path.dirname(raw_path) or "."
    df = load_data(raw_path, os.path.join(base_dir, "idle.json"))
    n_excluded = 0
    if exclude_saturated:
        n_excluded = int(df["saturated"].sum())
        df = df[~df["saturated"]]
    env = {}
    env_path = os.path.join(base_dir, "environment.json")
    if os.path.exists(env_path):
        with open(env_path) as f:
            env = json.load(f)

    has_energy = "energy_total_j" in df.columns and df["energy_total_j"].notna().any()
    if not has_energy and not (allow_no_energy or proxy_cpu):
        raise SystemExit(
            "Sem medições de energia em raw.csv (RAPL indisponível na coleta). Os resultados do estudo dependem "
            "da energia, então o texto não foi gerado. Rode o experimento em uma máquina com RAPL "
            "(veja o README). Use --proxy-cpu para um texto com o tempo de CPU como indicador substituto "
            "(declarando essa limitação) ou --allow-no-energy só para testar o pipeline.")
    if MAIN not in set(df["scenario"]) or BASE not in set(df["scenario"]):
        raise SystemExit(f"raw.csv precisa conter os cenários {BASE} e {MAIN}.")

    if not has_energy and not proxy_cpu:
        res = Results(df, "cpu_time_s")
        banner = [
            "> **RASCUNHO DE TESTE: NÃO USAR NO ARTIGO.** Não há medições de energia (RAPL) nestes dados. As tabelas "
            "abaixo usam o tempo de CPU como indicador substituto e NÃO representam consumo de energia.", ""]
        return "\n".join(banner + ["## 4 Resultados e Discussão (TESTE)", ""] + sec_verificacao() +
                         sec_execucoes(res, env, n_excluded) + sec_mecanismo(res))

    res = Results(df, "cpu_time_s" if (proxy_cpu and not has_energy) else "energy_total_j")
    head = ["## 4 Resultados e Discussão", ""]
    if res.proxy:
        head += ["> Nota para os autores: este texto foi gerado no modo de indicador substituto (tempo de CPU), "
                 "porque a coleta ocorreu sem acesso ao RAPL. Remova esta nota e mantenha as declarações de limitação.", ""]
    parts = (head + sec_verificacao() + sec_execucoes(res, env, n_excluded) +
             sec_energia(res) + sec_eficiencia(res) + sec_mecanismo(res) + sec_hipoteses(res) +
             sec_discussao(res) + sec_limitacoes(res, env) + sec_conclusao(res))
    return "\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default="results/raw.csv")
    ap.add_argument("--out", default="results/resultados_e_conclusao.md")
    ap.add_argument("--exclude-saturated", action="store_true")
    ap.add_argument("--proxy-cpu", action="store_true",
                    help="sem RAPL: usa o tempo de CPU como indicador substituto (declarando a limitação)")
    ap.add_argument("--allow-no-energy", action="store_true", help="gera só um rascunho de TESTE sem energia")
    args = ap.parse_args()
    text = build_report(args.raw, args.allow_no_energy, args.exclude_saturated, args.proxy_cpu)
    out = args.out
    if args.allow_no_energy and not args.proxy_cpu:
        out = os.path.join(os.path.dirname(out) or ".", "TESTE_sem_energia_NAO_USAR.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"Texto gerado em {out}")


if __name__ == "__main__":
    main()
