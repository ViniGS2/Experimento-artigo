#!/usr/bin/env python3
"""Exportador Prometheus para o RAPL: telemetria de energia no nível de hardware.

Expõe em http://127.0.0.1:9101/metrics a energia acumulada (J) dos domínios package (CPU) e dram,
desde que o exportador foi iniciado. No Prometheus, a potência (W) é rate() do contador.
Precisa de permissão de leitura do RAPL (normalmente root).

  sudo .venv/bin/python -m measure.rapl_exporter --port 9101
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer

from measure.rapl import RaplMeter


def format_metrics(snapshot) -> str:
    """Texto no formato de exposição do Prometheus. `snapshot` = {package, dram} em J, ou None."""
    lines = [
        "# HELP rapl_available 1 se a leitura do RAPL está disponível",
        "# TYPE rapl_available gauge",
        f"rapl_available {0 if snapshot is None else 1}",
    ]
    if snapshot is not None:
        lines += [
            "# HELP rapl_energy_joules_total Energia acumulada desde o início do exportador",
            "# TYPE rapl_energy_joules_total counter",
        ]
        for domain in ("package", "dram"):
            lines.append(f'rapl_energy_joules_total{{domain="{domain}"}} {snapshot[domain]:.6f}')
    return "\n".join(lines) + "\n"


def make_handler(meter: RaplMeter):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/metrics":
                self.send_error(404)
                return
            body = format_metrics(meter.snapshot()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # silencia o log de cada requisição
            pass

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=9101)
    args = ap.parse_args()
    meter = RaplMeter()
    if meter.available:
        meter.start()
        print(f"RAPL ativo. Métricas em http://127.0.0.1:{args.port}/metrics")
    else:
        print(f"AVISO: RAPL indisponível ({meter.error}); o exportador responderá rapl_available 0.")
    HTTPServer(("127.0.0.1", args.port), make_handler(meter)).serve_forever()


if __name__ == "__main__":
    main()
