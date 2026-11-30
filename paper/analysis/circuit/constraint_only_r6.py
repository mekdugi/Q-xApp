#!/usr/bin/env python3
import csv
import json
import math
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reuse_path_v2_rsweep as t17

DT_MS, INIT_REP_MS = 4e-6, 0.251584


def build_iteration(variant, k=1):
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    import dqna_ts as d
    from qiskit import QuantumCircuit, QuantumRegister

    assign, aux, anc = s.registers()
    A = QuantumCircuit(assign, aux, anc, name="A_constraint")
    for u in range(v.N):
        d.v5_v3_prepare_ue(A, assign[2 * u], assign[2 * u + 1])
    v.feasibility(A, assign, aux, anc, ("counter", "reflection"))
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    a_qubits = list(assign) + list(aux) + list(anc)
    if variant == "constraint":
        live, spare = [aux[3], aux[4]], [aux[0], aux[1], aux[2], aux[5], aux[6], work[0]] + list(anc)
    else:
        live, spare = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]], [aux[5], work[0]] + list(anc)
    trims = ("counter", "reflection")
    qc.x(sf[0]); qc.h(sf[0])
    qc.compose(A, a_qubits, inplace=True)
    for _ in range(k):
        v.zero_flip(qc, live, sf[0], spare, trims)
        qc.compose(A.inverse(), a_qubits, inplace=True)
        v.zero_flip(qc, list(assign) + live, sf[0], spare, trims)
        qc.compose(A, a_qubits, inplace=True)
    return qc


def composite(variant, copies):
    from qiskit import QuantumCircuit
    logical = build_iteration(variant)
    width = logical.num_qubits
    qc = QuantumCircuit(width * copies, t17.MEASURED * copies)
    for i in range(copies):
        qc.compose(logical, qubits=range(i * width, (i + 1) * width), inplace=True)
        qc.measure(range(i * width, i * width + t17.MEASURED), range(i * t17.MEASURED, (i + 1) * t17.MEASURED))
    return qc


def accepted_feasible_check(variant):
    from qiskit.quantum_info import Statevector
    import circuit_scalable as s
    qc = build_iteration(variant)
    probs = Statevector(qc).probabilities_dict()
    acc = {}
    for key, p in probs.items():
        bits = key[::-1]
        if p > 1e-12 and set(bits[8:15]) <= {"0"}:
            acc[bits[:8]] = acc.get(bits[:8], 0.0) + p
    total = sum(acc.values())
    values = [p / total for p in acc.values()]
    return {"accepted_states": len(acc), "accepted_probability": total,
            "max_rel_spread": (max(values) - min(values)) / statistics.mean(values)}


def compile_row(job):
    from qiskit import transpile
    from common import load_fez
    from r_tradeoff_sweep import connected_target
    variant, seed, copies = job
    backend = load_fez()
    target, _ = connected_target(backend)
    begin = time.monotonic()
    compiled = transpile(composite(variant, copies), target=target, optimization_level=2, seed_transpiler=seed,
                         scheduling_method="asap")
    shots = math.ceil(t17.SAMPLES / copies)
    shot_ms = int(compiled.duration) * DT_MS
    return {"variant": variant, "copies": copies, "shots": shots, "seed": seed, "duration_dt": int(compiled.duration),
            "shot_ms": shot_ms, "circuit_ms": shots * shot_ms, "with_init_rep_ms": shots * (shot_ms + INIT_REP_MS),
            "cz_per_copy": compiled.count_ops().get("cz", 0) / copies, "compile_seconds": time.monotonic() - begin}


def main():
    copies = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    seeds = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 16
    jobs = [(v, s, copies) for v in ("constraint", "lambda0") for s in range(seeds)]
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(compile_row, jobs))
    summary = {}
    for v in ("constraint", "lambda0"):
        rr = [r for r in rows if r["variant"] == v]
        best = min(rr, key=lambda r: (r["shot_ms"], r["seed"]))
        summary[v] = {"best_seed": best["seed"], "shot_ms_min": best["shot_ms"],
                      "shot_ms_median": statistics.median(r["shot_ms"] for r in rr),
                      "cz_per_copy_best": best["cz_per_copy"], "circuit_ms_best": best["circuit_ms"],
                      "with_init_rep_ms_best": best["with_init_rep_ms"], "check": accepted_feasible_check(v)}
    t17_rows = [r for r in csv.DictReader(open(HERE / "reuse_path_v2_rsweep.csv")) if not r["failed"]
                and int(r["copies"]) == copies]
    obj = min(t17_rows, key=lambda r: float(r["shot_ms"]))
    summary["objective_T17"] = {"best_seed": int(obj["seed"]), "shot_ms_min": float(obj["shot_ms"]),
                                "cz_per_copy_best": float(obj["cz_per_copy"])}
    out = {"copies": copies, "seeds": seeds, "init_rep_ms": INIT_REP_MS, "summary": summary, "rows": rows}
    (HERE / "constraint_only_r6.json").write_text(json.dumps(out, indent=1))
    with open(HERE / "constraint_only_r6.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
