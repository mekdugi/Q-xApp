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
from scipy.stats import beta

from common import load_fez
from noise_yield import RATE, decode

NAMES = ("A", "AQ", "AQ2")
PERMUTATIONS = 2000
POOL, SHOTS = 16, 114
FEASIBLE = np.array([decode(a) is not None for a in range(256)])
UTILITY = np.array([sum(RATE[u, c] for u, c in enumerate(decode(a))) if decode(a) is not None else 0.0 for a in range(256)])
OPTIMUM = UTILITY.max()
BEST_LABEL = int(UTILITY.argmax())


def interval(hits, total):
    low = 0.0 if hits == 0 else float(beta.ppf(0.025, hits, total - hits + 1))
    high = 1.0 if hits == total else float(beta.ppf(0.975, hits + 1, total - hits))
    return low, high


def expand(counts):
    values = [int(key.replace(" ", ""), 2) for key in counts]
    return np.repeat(np.array(values, dtype=np.int64), np.array(list(counts.values()), dtype=np.int64))


def merge(path):
    counter, shots, seconds, seeds = Counter(), 0, 0.0, set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["seed"] in seeds:
                raise ValueError("duplicate seed")
            seeds.add(row["seed"])
            counter.update(row["counts"])
            shots += row["shots"]
            seconds += row["seconds"]
    if sum(counter.values()) != shots:
        raise ValueError("shot count mismatch")
    return dict(counter), seconds


def replay(labels, rng):
    needed, distinct_114, best_114 = [], [], []
    for _ in range(PERMUTATIONS):
        order = labels[rng.permutation(labels.size)]
        seen = set()
        reached = None
        for position, label in enumerate(order, 1):
            if label >= 0:
                seen.add(int(label))
            if len(seen) == POOL:
                reached = position
                break
        needed.append(reached)
        head = order[:SHOTS]
        head = head[head >= 0]
        distinct_114.append(len(set(head.tolist())))
        best_114.append(UTILITY[head].max() / OPTIMUM if head.size else 0.0)
    reached = sorted(value for value in needed if value is not None)
    rank_95 = math.ceil(0.95 * PERMUTATIONS)
    return {"reach_16_share": len(reached) / PERMUTATIONS, "median_shots_for_16": float(np.median(reached)) if len(reached) == PERMUTATIONS else None,
            "shots_for_16_at_95pct": reached[rank_95 - 1] if len(reached) >= rank_95 else None,
            "mean_distinct_114": float(np.mean(distinct_114)), "mean_best_quality_114_pct": 100 * float(np.mean(best_114))}


def describe(values, rng):
    total = values.size
    assignment = values & 0xFF
    valid = FEASIBLE[assignment]
    aux_zero = (values >> 8) == 0
    result = {"shots": int(total), "mean_hamming_of_15": float(np.mean([bin(int(v)).count("1") for v in values])),
              "aux_zero": float(aux_zero.mean()), "aux_zero_but_infeasible": int((aux_zero & ~valid).sum())}
    for filter_name, mask in (("aux", aux_zero & valid), ("label", valid)):
        hits = int(mask.sum())
        accepted = assignment[mask]
        optimum = int((accepted == BEST_LABEL).sum())
        labels = np.where(mask, assignment, -1)
        result[filter_name] = {
            "hits": hits, "yield_pct": 100 * hits / total, "yield_ci_pct": [100 * v for v in interval(hits, total)],
            "distinct_all": len(set(accepted.tolist())), "optimal_shots": optimum,
            "optimal_per_shot_pct": 100 * optimum / total, "optimal_per_shot_ci_pct": [100 * v for v in interval(optimum, total)],
            "mean_quality_of_accepted_pct": 100 * float(UTILITY[accepted].mean() / OPTIMUM) if hits else None, **replay(labels, rng)}
    return result


def error_free_probability(circuit, backend):
    index = {q: i for i, q in enumerate(circuit.qubits)}
    target = backend.target
    log_product = 0.0
    for item in circuit.data:
        if item.operation.name in ("delay", "barrier", "rz"):
            continue
        qubits = tuple(index[q] for q in item.qubits)
        error = target[item.operation.name][qubits].error or 0.0
        log_product += math.log1p(-min(error, 1 - 1e-15))
    return log_product / math.log(10)


def main(folder, counts_path, report_path):
    folder = Path(folder)
    rng = np.random.default_rng(20261110)
    backend = load_fez()
    summary = {"optimum_utility": float(OPTIMUM), "feasible_labels": int(FEASIBLE.sum())}
    merged = {}
    prepared = json.loads((folder / "prepared.json").read_text(encoding="utf-8"))
    lines = []
    for name in NAMES:
        path = folder / (name + "_rows.jsonl")
        if not path.exists():
            continue
        counts, seconds = merge(path)
        merged[name] = counts
        with open(folder / (name + ".qpy"), "rb") as stream:
            circuit = qpy.load(stream)[0]
        ideal = json.loads((folder / (name + "_ideal.json")).read_text(encoding="utf-8"))
        summary[name] = {"circuit": prepared[name], "log10_error_free_gates_and_readout": error_free_probability(circuit, backend),
                         "simulated_core_seconds": seconds, "noisy": describe(expand(counts), rng), "ideal": describe(expand(ideal), rng)}
        lines.append(name + " " + json.dumps(summary[name]["circuit"]))
        lines.append("log10 P(no gate or readout error) {:.1f}; core seconds {:.0f}".format(summary[name]["log10_error_free_gates_and_readout"], seconds))
        for case in ("noisy", "ideal"):
            row = summary[name][case]
            lines.append("  {} shots {} aux_zero {:.4f} aux_zero_infeasible {} mean_hamming {:.3f}".format(
                case, row["shots"], row["aux_zero"], row["aux_zero_but_infeasible"], row["mean_hamming_of_15"]))
            for filter_name in ("aux", "label"):
                item = row[filter_name]
                quality = item["mean_quality_of_accepted_pct"]
                lines.append("    {}: hits {} yield {:.3f}% [{:.3f},{:.3f}] distinct {} optimal/shot {:.3f}% [{:.3f},{:.3f}] mean_quality {} reach16 {:.3f} median_shots16 {} shots16@95% {} distinct@114 {:.2f} best@114 {:.2f}%".format(
                    filter_name, item["hits"], item["yield_pct"], *item["yield_ci_pct"], item["distinct_all"], item["optimal_per_shot_pct"],
                    *item["optimal_per_shot_ci_pct"], "n/a" if quality is None else round(quality, 2), item["reach_16_share"], item["median_shots_for_16"], item["shots_for_16_at_95pct"],
                    item["mean_distinct_114"], item["mean_best_quality_114_pct"]))
    Path(counts_path).write_text(json.dumps(merged) + "\n", encoding="utf-8")
    Path(report_path).write_text("\n".join(lines) + "\n\n" + json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:4])
