#!/usr/bin/env python3
import json
import math
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "flexric" / "xApp"))
sys.path.insert(0, str(HERE.parent / "pool_sweep" / "scripts"))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

COPIES, SHOTS, MEASURED = 6, 19, 15
DT_MS = 4e-6
DELAY_MS = 0.25
REPS, CHECKS = 200, 8
LAMBDA = 3.0
SIGNS = np.array([[1, (-1) ** (x & 1), (-1) ** ((x & 1) + (x >> 1)), (-1) ** (x >> 1)] for x in range(4)], dtype=float)
TO_PHI = np.linalg.inv(SIGNS)


def phi(rate):
    import dqna_ts as d
    w = d.v5_row_shift_weights(rate, LAMBDA)
    theta = np.zeros((4, 4))
    theta[:, :3] = 2.0 * np.arccos(np.sqrt(np.asarray(w, dtype=float)))
    return theta @ TO_PHI.T


def gray_ucry(qc, target, x0, x1, angles):
    qc.ry(angles[0], target); qc.cx(x0, target)
    qc.ry(angles[1], target); qc.cx(x1, target)
    qc.ry(angles[2], target); qc.cx(x0, target)
    qc.ry(angles[3], target); qc.cx(x1, target)


def build_A(angles):
    import dqna_ts as d
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from qiskit import QuantumCircuit

    assign, aux, anc = s.registers()
    qc = QuantumCircuit(assign, aux, anc, name="A_param")
    for u in range(v.N):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    v.feasibility(qc, assign, aux, anc, ("counter", "reflection"))
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(v.N):
        gray_ucry(qc, cost[u], assign[2 * u], assign[2 * u + 1], angles[u])
    return qc


def build_iteration(angles, k=1):
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from qiskit import QuantumCircuit, QuantumRegister

    assign, aux, anc = s.registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(angles)
    a_qubits = list(assign) + list(aux) + list(anc)
    live = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]]
    spare = [aux[5], work[0]] + list(anc)
    trims = ("counter", "reflection")
    qc.x(sf[0]); qc.h(sf[0])
    qc.compose(A, a_qubits, inplace=True)
    for _ in range(k):
        v.zero_flip(qc, live, sf[0], spare, trims)
        qc.compose(A.inverse(), a_qubits, inplace=True)
        v.zero_flip(qc, list(assign) + live, sf[0], spare, trims)
        qc.compose(A, a_qubits, inplace=True)
    return qc


def template(k=1):
    from qiskit import QuantumCircuit
    from qiskit.circuit import ParameterVector

    vector = ParameterVector("phi", 16)
    logical = build_iteration([[vector[4 * u + j] for j in range(4)] for u in range(4)], k)
    width = logical.num_qubits
    composite = QuantumCircuit(width * COPIES, MEASURED * COPIES)
    for i in range(COPIES):
        composite.compose(logical, qubits=range(i * width, (i + 1) * width), inplace=True)
        composite.measure(range(i * width, i * width + MEASURED), range(i * MEASURED, (i + 1) * MEASURED))
    return vector, composite


def check_equivalence(k=1):
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from circuit_optimized import inputs

    worst = 1.0
    for _, rate in inputs()[:4]:
        value = s.overlap(v.build_iteration(rate, LAMBDA, k), build_iteration(phi(rate).tolist(), k))
        worst = min(worst, value)
    return worst


def percentile_95(values):
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def worker(job):
    from qiskit import transpile
    from qiskit.circuit import ParameterExpression

    import six_copy_binding as t14
    from common import load_fez
    from r_tradeoff_sweep import connected_target

    seed, k = job
    vector, logical = template(k)
    backend = load_fez()
    target, physical = connected_target(backend)
    started = time.monotonic()
    compiled = transpile(logical, target=target, optimization_level=2, seed_transpiler=seed, scheduling_method="asap")
    compile_seconds = time.monotonic() - started
    names, angle_index, slope, offset, positions = Counter(), [], [], [], []
    for position, item in enumerate(compiled.data):
        for parameter in item.operation.params:
            if isinstance(parameter, ParameterExpression) and parameter.parameters:
                if len(parameter.parameters) != 1:
                    raise ValueError("gate depends on more than one angle")
                symbol = next(iter(parameter.parameters))
                base = float(parameter.bind({symbol: 0.0}))
                gain = float(parameter.bind({symbol: 1.0})) - base
                if abs(float(parameter.bind({symbol: 0.7})) - base - 0.7 * gain) > 1e-12:
                    raise ValueError("phase is not linear in the angle")
                names[item.operation.name] += 1
                angle_index.append(symbol.index); slope.append(gain); offset.append(base); positions.append(position)
    angle_index, slope, offset = np.array(angle_index), np.array(slope), np.array(offset)
    rates = [matrix for _, matrix in t14.rate_matrices(REPS + 5)]

    def phases(rate):
        return offset + slope * phi(rate).ravel()[angle_index]

    update_ns = []
    for rate in rates[5:]:
        begin = time.perf_counter_ns()
        phases(rate)
        update_ns.append(time.perf_counter_ns() - begin)
    worst = 0.0
    for rate in rates[:CHECKS]:
        bound = compiled.assign_parameters({vector: [float(x) for x in phi(rate).ravel()]})
        actual = np.array([float(bound.data[p].operation.params[0]) for p in positions])
        worst = max(worst, float(np.abs(phases(rate) - actual).max()))
    props = backend.properties()
    index = {q: i for i, q in enumerate(compiled.qubits)}
    log_f = sum(math.log(1 - props.gate_error(it.operation.name, [physical[index[q]] for q in it.qubits]))
                for it in compiled.data if it.operation.name in ("cz", "sx", "x"))
    duration_dt = int(compiled.duration)
    cz = int(compiled.count_ops().get("cz", 0))
    return {"seed": seed, "k": k, "compile_seconds": compile_seconds, "duration_dt": duration_dt, "shot_ms": duration_dt * DT_MS,
            "active_ms": SHOTS * duration_dt * DT_MS, "with_delay_ms": SHOTS * (duration_dt * DT_MS + DELAY_MS),
            "cz": cz, "cz_per_copy": cz / COPIES, "log10_gate_fidelity_per_copy": log_f / COPIES / math.log(10),
            "input_dependent_gates": dict(names), "angles": len(vector), "binding_check_max_abs_diff": worst,
            "phase_update_us_median": statistics.median(update_ns) / 1e3, "phase_update_us_p95": percentile_95(update_ns) / 1e3}


def main(output, workers=16, seeds=16, k=1):
    k = int(k)
    equivalence = check_equivalence(k)
    print("template vs circuit_scalable_v2 worst overlap", equivalence, flush=True)
    if equivalence < 1 - 1e-9:
        raise SystemExit("parameterized template differs")
    with ProcessPoolExecutor(max_workers=int(workers)) as pool:
        rows = list(pool.map(worker, [(seed, k) for seed in range(int(seeds))]))
    active = [r["active_ms"] for r in rows]
    best = min(rows, key=lambda r: r["active_ms"])
    summary = {"template_overlap_worst": equivalence, "active_ms_min": min(active), "active_ms_median": statistics.median(active),
               "active_ms_max": max(active), "best_seed": best["seed"], "best_with_delay_ms": best["with_delay_ms"],
               "cz_per_copy_min": min(r["cz_per_copy"] for r in rows), "cz_per_copy_median": statistics.median(r["cz_per_copy"] for r in rows),
               "cz_per_copy_max": max(r["cz_per_copy"] for r in rows),
               "phase_update_us_median": statistics.median(r["phase_update_us_median"] for r in rows),
               "input_dependent_gates": best["input_dependent_gates"]}
    Path(output).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for r in rows:
        print(r["seed"], round(r["active_ms"], 2), r["cz_per_copy"], r["input_dependent_gates"], r["binding_check_max_abs_diff"])


if __name__ == "__main__":
    main(*sys.argv[1:5])
