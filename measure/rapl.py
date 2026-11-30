"""Leitura dos contadores de energia Intel RAPL via /sys/class/powercap.

Soma o domínio "package" (CPU) e, se existir, o domínio "dram" (memória) de todos os
soquetes. Os contadores são cumulativos em microjoules e dão a volta ao atingir
max_energy_range_uj; a amostragem periódica trata esse caso.

Requisitos: Linux, CPU com RAPL (Intel; AMD recente também expõe o mesmo caminho) e,
em kernels recentes, permissão de leitura (normalmente root: rode com sudo).
Em máquinas virtuais e no WSL o RAPL costuma não estar disponível.
"""
import glob
import os
import threading
import time

BASE = "/sys/class/powercap"


def _read(path: str):
    try:
        with open(path) as f:
            return f.read().strip()
    except (FileNotFoundError, OSError):
        return None


def _read_int(path: str) -> int:
    with open(path) as f:
        return int(f.read().strip())


class RaplMeter:
    def __init__(self, interval: float = 0.5):
        self.interval = interval
        self.error = None
        self._mutex = threading.Lock()
        self.domains = self._discover()
        self.available = bool(self.domains)

    def _discover(self) -> list:
        domains = []
        if not os.path.isdir(BASE):
            self.error = f"{BASE} não existe (sem RAPL neste sistema)"
            return domains
        for path in sorted(glob.glob(os.path.join(BASE, "intel-rapl:*"))):
            parts = os.path.basename(path).split(":")
            name = _read(os.path.join(path, "name"))
            if name is None:
                continue
            if len(parts) == 2 and name.startswith("package"):
                kind = "package"
            elif len(parts) == 3 and name == "dram":
                kind = "dram"
            else:
                continue  # core/uncore já estão dentro do package (evita contar duas vezes)
            energy = os.path.join(path, "energy_uj")
            try:
                _read_int(energy)
                max_range = _read_int(os.path.join(path, "max_energy_range_uj"))
            except PermissionError:
                self.error = "sem permissão para ler energy_uj (tente com sudo)"
                continue
            except (FileNotFoundError, ValueError, OSError):
                continue
            domains.append({"kind": kind, "energy": energy, "max_range": max_range})
        if not domains and self.error is None:
            self.error = "nenhum domínio RAPL legível encontrado"
        return domains

    # ---- medição ----

    def start(self) -> None:
        if not self.available:
            return
        self._acc = {"package": 0.0, "dram": 0.0}
        self._last = {d["energy"]: _read_int(d["energy"]) for d in self.domains}
        self._stop = threading.Event()
        self._t0 = time.monotonic()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            self._sample()

    def _sample(self) -> None:
        with self._mutex:
            for d in self.domains:
                cur = _read_int(d["energy"])
                delta = cur - self._last[d["energy"]]
                if delta < 0:  # o contador deu a volta
                    delta += d["max_range"]
                self._acc[d["kind"]] += delta / 1e6
                self._last[d["energy"]] = cur

    def snapshot(self):
        """Energia acumulada desde start(), em J, sem parar a medição (ou None se indisponível)."""
        if not self.available or not hasattr(self, "_acc"):
            return None
        self._sample()
        with self._mutex:
            return dict(self._acc)

    def stop(self):
        """Devolve {package_j, dram_j, total_j, duration_s, avg_power_w} ou None se indisponível."""
        if not self.available:
            return None
        self._stop.set()
        self._thread.join()
        self._sample()
        duration = time.monotonic() - self._t0
        total = self._acc["package"] + self._acc["dram"]
        return {
            "package_j": self._acc["package"],
            "dram_j": self._acc["dram"],
            "total_j": total,
            "duration_s": duration,
            "avg_power_w": total / duration if duration > 0 else float("nan"),
        }
