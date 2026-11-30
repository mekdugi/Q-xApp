#!/usr/bin/env python3
import itertools
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

import numpy as np
from qiskit.quantum_info import Statevector

from common import load_aq2

RATE = np.array([[17.01, 0.00, 1.19], [4.55, 0.00, 2.58], [0.00, 5.78, 1.80], [1.40, 0.00, 13.77]])
FIDELITIES = [1.0, 0.9, 0.5, 0.2, 0.1, 0.05, 0.01, 0.0]
TRIALS = 20000
SHOTS = 114
POOL = 16


def decode(index):
    cells = [(index >> (2 * u)) & 3 for u in range(4)]
    if 3 in cells or any(cells.count(c) > 2 for c in range(3)):
        return None
    return tuple(cells)


def class_probabilities(p15):
    assignments = [a for a in range(256) if decode(a) is not None]
    position = {a: i for i, a in enumerate(assignments)}
    flag = np.zeros(len(assignments))
    label = np.zeros(len(assignments))
    for x in range(1 << 15):
        a = x & 0xFF
        if a in position:
            label[position[a]] += p15[x]
            if (x >> 8) == 0:
                flag[position[a]] += p15[x]
    return assignments, flag, label


def utilities(assignments):
    return np.array([sum(RATE[u, c] for u, c in enumerate(decode(a))) for a in assignments])


def stats(rng, per_class, utility, shots):
    probabilities = np.append(per_class, max(0.0, 1 - per_class.sum()))
    draws = rng.multinomial(shots, probabilities, size=TRIALS)[:, :-1] > 0
    distinct = draws.sum(axis=1)
    best = np.where(draws, utility, -np.inf).max(axis=1)
    best = np.where(distinct > 0, best, 0.0)
    order = np.argsort(-utility)
    ranked = draws[:, order]
    pool_mean = []
    for row in ranked[:4000]:
        chosen = utility[order][row][:POOL]
        pool_mean.append(chosen.mean() if chosen.size else 0.0)
    return {"yield": float(per_class.sum()), "mean_distinct": float(distinct.mean()),
            "p_16_distinct": float((distinct >= POOL).mean()),
            "p_optimum_sampled": float(draws[:, order[0]].mean()),
            "mean_best_utility_ratio": float(best.mean() / utility.max()),
            "mean_pool_utility_ratio": float(np.mean(pool_mean) / utility.max())}


def shots_for_95(rng, per_class, limit=40000):
    probabilities = np.append(per_class, max(0.0, 1 - per_class.sum()))
    low, high = POOL, limit
    check = lambda s: ((rng.multinomial(s, probabilities, size=4000)[:, :-1] > 0).sum(axis=1) >= POOL).mean() >= 0.95
    if not check(high):
        return None
    while high - low > 1:
        middle = (low + high) // 2
        if check(middle):
            high = middle
        else:
            low = middle
    return high


def main():
    state = Statevector.from_instruction(load_aq2())
    p15 = (np.abs(np.asarray(state.data)) ** 2).reshape(-1, 1 << 15).sum(axis=0)
    uniform = np.full(1 << 15, 1 / (1 << 15))
    rng = np.random.default_rng(20261109)
    assignments, _, _ = class_probabilities(p15)
    utility = utilities(assignments)
    record = {"model": "global depolarizing on the 15 measured bits", "shots": SHOTS, "trials": TRIALS,
              "feasible_assignments": len(assignments), "rows": []}
    for fidelity in FIDELITIES:
        mixed = fidelity * p15 + (1 - fidelity) * uniform
        _, flag, label = class_probabilities(mixed)
        row = {"F": fidelity}
        for name, per_class in (("flag", flag), ("label", label)):
            row[name] = stats(rng, per_class, utility, SHOTS)
            needed = shots_for_95(rng, per_class)
            row[name]["shots_95pct_16_distinct"] = needed
            row[name]["composite_ms_for_needed"] = (None if needed is None else math.ceil(needed / 6) * 3.073008)
        record["rows"].append(row)
        print(json.dumps(row), flush=True)
    Path(sys.argv[1]).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
