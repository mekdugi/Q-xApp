from __future__ import annotations

import csv
import hashlib
import importlib
import importlib.util
import json
import math
import os
import platform
import statistics
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SWEEP = HERE.parent
RESULTS = SWEEP / "results"
PROJECT = SWEEP.parent


REPRO = PROJECT / "reproducibility"
FIG5_RELEASE = PROJECT.parent / "manuscript" / "Fig_5" / "simulations" / "workload"
FROZEN_WORKLOAD = FIG5_RELEASE / "scenario" / "fig5_scenario.py"
FINAL_RUNNER = (FIG5_RELEASE / "runner"
                / "run_fig5.py")
BOOT_SEED = 20261030
BOOT_N = 2000


def cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except Exception:
            pass
    if sys.platform.startswith("linux"):
        try:
            for line in open("/proc/cpuinfo", encoding="utf-8"):
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or "unknown"


def environment(modules=("numpy", "scipy", "qiskit", "qiskit_ibm_runtime", "matplotlib")) -> dict:
    versions = {}
    for name in modules:
        try:
            versions[name] = importlib.import_module(name).__version__
        except Exception:
            versions[name] = None
    return {
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "cpu": cpu_name(),
        "cpu_count": os.cpu_count(),
        "packages": versions,
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def percentile(values, q):
    arr = np.asarray(list(values), dtype=float)
    return float(np.percentile(arr, q))


def summarize(values) -> dict:
    arr = np.asarray(list(values), dtype=float)
    if arr.size == 0:
        return {"n": 0}
    return {
        "n": int(arr.size),
        "mean": float(arr.mean()),
        "median": float(np.median(arr)),
        "p95": float(np.percentile(arr, 95)),
        "min": float(arr.min()),
        "max": float(arr.max()),
    }


def bootstrap_mean_ci(values, n_boot=BOOT_N, seed=BOOT_SEED, level=0.95):
    arr = np.asarray(list(values), dtype=float)
    if arr.size == 0:
        return (math.nan, math.nan)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(n_boot, arr.size))
    means = arr[idx].mean(axis=1)
    lo = (1 - level) / 2
    return (float(np.quantile(means, lo)), float(np.quantile(means, 1 - lo)))


def paired_bootstrap(a, b, n_boot=BOOT_N, seed=BOOT_SEED, level=0.95) -> dict:
    a = np.asarray(list(a), dtype=float)
    b = np.asarray(list(b), dtype=float)
    if a.shape != b.shape:
        raise ValueError("paired arrays differ in length")
    d = a - b
    lo, hi = bootstrap_mean_ci(d, n_boot=n_boot, seed=seed, level=level)
    return {
        "n": int(d.size),
        "mean_diff": float(d.mean()),
        "median_diff": float(np.median(d)),
        "ci95": [lo, hi],
        "wins": int(np.sum(d > 1e-9)),
        "losses": int(np.sum(d < -1e-9)),
        "ties": int(np.sum(np.abs(d) <= 1e-9)),
    }


def write_json(path: Path, payload) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default) + "\n",
                    encoding="utf-8")


def _json_default(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.ndarray,)):
        return value.tolist()
    if isinstance(value, (frozenset, set)):
        return sorted(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON serialisable: {type(value)!r}")


def write_csv(path: Path, rows, fields=None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    if fields is None:
        fields = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def fmean(values):
    values = list(values)
    return statistics.fmean(values) if values else math.nan
