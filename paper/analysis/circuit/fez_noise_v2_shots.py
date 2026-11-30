#!/usr/bin/env python3
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

import numpy as np
from qiskit import qpy

from common import load_fez
from fez_noise_analyze import FEASIBLE, UTILITY
from fez_noise_breakdown import budget, classify, read_counts

ROWS = HERE / "fez_noise_rows_v2"
LOGICAL_CZ = 1402
R, POOL, TARGET, TRIALS = 6, 16, 0.95, 20000
SHOT_MS, REP_MS = 0.457568, 0.251584
FIDELITIES = [1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.0105, 0.0]
MEDIAN_CZ_ERROR = 3.9e-3


def label_probabilities(ideal, fidelity):
    total = sum(ideal.values())
    label, aux = np.zeros(256), np.zeros(256)
    for key, value in ideal.items():
        word = int(key, 2)
        label[word & 0xFF] += value / total
        if word >> 8 == 0:
            aux[word & 0xFF] += value / total
    label = fidelity * label + (1 - fidelity) / 256
    aux = fidelity * aux + (1 - fidelity) / (1 << 15)
    return label * FEASIBLE, aux * FEASIBLE


def samples_for_pool(p, rng, limit=20000):
    support = np.flatnonzero(p > 0)
    q = p[support]
    rest = 1 - q.sum()
    probabilities = np.append(q, rest)
    hits = []
    for _ in range(TRIALS):
        seen, n = set(), 0
        while len(seen) < POOL and n < limit:
            block = rng.choice(len(probabilities), size=256, p=probabilities)
            for k, j in enumerate(block):
                if j < len(q):
                    seen.add(j)
                    if len(seen) == POOL:
                        n += k + 1
                        break
            else:
                n += 256
                continue
            break
        hits.append(n if len(seen) == POOL else math.inf)
    return float(np.quantile(hits, TARGET)), float(np.median(hits))


def main(out):
    rng = np.random.default_rng(9)
    backend = load_fez()
    with open(ROWS / "AQ.qpy", "rb") as stream:
        circuit = qpy.load(stream)[0]
    prepared = json.loads((ROWS / "prepared.json").read_text(encoding="utf-8"))["AQ"]
    b = budget(circuit, backend)
    ideal = json.loads((ROWS / "AQ_ideal.json").read_text(encoding="utf-8"))
    noisy = read_counts(ROWS / "AQ_rows.jsonl")
    best = int(UTILITY.argmax())
    model = []
    for f in FIDELITIES:
        label, aux = label_probabilities(ideal, f)
        need, median = samples_for_pool(label, rng)
        need_aux = samples_for_pool(aux, rng, limit=60000)[0] if aux.sum() > 0.01 else None
        shots = math.ceil(need / R)
        p_opt = label[best]
        model.append({"F": f, "label_yield_pct": 100 * label.sum(), "aux_yield_pct": 100 * aux.sum(),
                      "samples_16_at_95": need, "samples_16_median": median, "samples_16_aux_at_95": need_aux,
                      "composite_shots": shots, "qpu_ms": shots * (SHOT_MS + REP_MS),
                      "optimum_per_sample_pct": 100 * p_opt,
                      "optimum_in_132_pct": 100 * (1 - (1 - p_opt) ** 132),
                      "samples_optimum_at_95": math.ceil(math.log(1 - TARGET) / math.log(1 - p_opt))})
    out_data = {
        "circuit": {"cz_mapped": prepared["cz"], "cz_logical": LOGICAL_CZ,
                    "cz_added_by_routing": prepared["cz"] - LOGICAL_CZ, "shot_us": prepared["duration_us"]},
        "budget": b,
        "shot_classes": {"ideal": classify(Counter(ideal)), "full_noise": classify(noisy)},
        "required_cz_error_for_F_0.1": math.log(10) / prepared["cz"],
        "required_vs_median": MEDIAN_CZ_ERROR / (math.log(10) / prepared["cz"]),
        "no_routing_expected_cz_errors": -LOGICAL_CZ * math.log(1 - MEDIAN_CZ_ERROR),
        "model": model,
    }
    Path(out).write_text(json.dumps(out_data, indent=1), encoding="utf-8")
    print(json.dumps(out_data, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
