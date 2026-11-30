#!/usr/bin/env python3
from __future__ import annotations

import argparse
import io
import math
import time

import numpy as np

import sweep_common as rc
import param_circuit as t8
import binding as t12

from qiskit import QuantumCircuit, qpy, transpile
from qiskit.circuit import ParameterExpression, ParameterVector
from qiskit.quantum_info import Statevector

COPIES = 6
SHOTS_REQUIRED = 114
COMPOSITE_SHOTS = math.ceil(SHOTS_REQUIRED / COPIES)
CAP, LAMBDA, K_ITER = t8.CAP, t8.LAMBDA, t8.K_ITER


def rate_matrices(n, seed=20261030):
    rng = np.random.default_rng(seed)
    out = [("round7", np.array(t8.RATE, dtype=float))]
    kinds = ("uniform", "sparse", "dominant_cell", "scale_skew")
    i = 0
    while len(out) < n:
        kind = kinds[i % len(kinds)]
        if kind == "uniform":
            m = rng.uniform(0.0, 20.0, (4, 3))
        elif kind == "sparse":
            m = rng.uniform(0.0, 20.0, (4, 3))
            m[rng.random((4, 3)) < 0.4] = 0.0
            if m.max() <= 0:
                m[0, 0] = 1.0
        elif kind == "dominant_cell":
            m = rng.uniform(0.0, 2.0, (4, 3))
            m[:, int(rng.integers(3))] += 15.0
        else:
            m = rng.choice([1e-3, 1.0, 1e2], size=(4, 3)) * rng.uniform(0.5, 1.5, (4, 3))
        out.append((f"{kind}_{i}", m))
        i += 1
    return out


def six_copy(block, copies=COPIES):
    c = QuantumCircuit(17 * copies, 15 * copies)
    for k in range(copies):
        c.compose(block, qubits=range(17 * k, 17 * (k + 1)), inplace=True)
        c.measure(range(17 * k, 17 * k + 15), range(15 * k, 15 * (k + 1)))
    return c


def substitution_check(template, bound, pv, vals):
    if len(template.data) != len(bound.data):
        return {"ok": False, "reason": "length differs"}
    binding = {pv[i]: vals[i] for i in range(len(vals))}
    fa, fb = template.find_bit, bound.find_bit
    n_param, max_diff = 0, 0.0
    for k, (a, b) in enumerate(zip(template.data, bound.data)):
        if a.operation.name != b.operation.name or [fa(q).index for q in a.qubits] != [fb(q).index for q in b.qubits]:
            return {"ok": False, "reason": f"instruction {k} differs"}
        for p, q in zip(a.operation.params, b.operation.params):
            if isinstance(q, ParameterExpression) and q.parameters:
                return {"ok": False, "reason": f"instruction {k} still parameterized"}
            if isinstance(p, ParameterExpression) and p.parameters:
                n_param += 1
                expected = float(p.bind({x: binding[x] for x in p.parameters}))
                max_diff = max(max_diff, abs(expected - float(q)))
            elif not isinstance(p, ParameterExpression):
                try:
                    if float(p) != float(q):
                        return {"ok": False, "reason": f"instruction {k} numeric param changed"}
                except (TypeError, ValueError):
                    if p != q:
                        return {"ok": False, "reason": f"instruction {k} param changed"}
    return {"ok": max_diff <= 1e-12, "parameterized_instructions_checked": n_param, "max_abs_diff": max_diff}


def copy_components(tq, copies=COPIES):
    find = tq.find_bit
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    measured = {}
    for ins in tq.data:
        qs = [find(q).index for q in ins.qubits]
        if ins.operation.name == "measure":
            measured[find(ins.clbits[0]).index] = qs[0]
        for q in qs:
            root(q)
        if len(qs) == 2 and ins.operation.name not in ("barrier", "delay"):
            ra, rb = root(qs[0]), root(qs[1])
            if ra != rb:
                parent[ra] = rb
    comp_of_copy = []
    for k in range(copies):
        roots = {root(measured[j]) for j in range(15 * k, 15 * (k + 1))}
        comp_of_copy.append(roots)
    flat = [r for s in comp_of_copy for r in s]
    disjoint = all(len(s) == 1 for s in comp_of_copy) and len(set(flat)) == copies
    groups = {}
    for q in parent:
        groups.setdefault(root(q), set()).add(q)
    qubit_sets = [groups[next(iter(s))] for s in comp_of_copy] if disjoint else None
    return disjoint, qubit_sets, measured


def copy_subcircuit(tq, qubits, k):
    find = tq.find_bit
    sub = QuantumCircuit(tq.num_qubits, 15)
    for ins in tq.data:
        qs = [find(q).index for q in ins.qubits]
        if not qs or not set(qs) <= qubits:
            continue
        if ins.operation.name == "measure":
            j = find(ins.clbits[0]).index - 15 * k
            sub.append(ins.operation, [sub.qubits[qs[0]]], [sub.clbits[j]])
        elif ins.operation.name in ("delay", "barrier"):
            continue
        else:
            sub.append(ins.operation, [sub.qubits[q] for q in qs])
    return sub


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=100)
    ap.add_argument("--warmups", type=int, default=5)
    ap.add_argument("--n-check", type=int, default=8, help="rate matrices with full distribution check")
    ap.add_argument("--out", default=str(rc.RESULTS / "six_copy_binding.json"))
    args = ap.parse_args()
    t_start = time.time()
    log = lambda s: print(f"[{time.time() - t_start:7.1f}s] {s}", flush=True)

    dq = rc.load_module("dqna_ts_archived", t8.ARCHIVED_SOLVER)
    backend = t8.fez_common.load_fez()
    pv = ParameterVector("theta", dq.N_UE * dq.N_CELL)
    rows = [[pv[u * dq.N_CELL + c] for c in range(dq.N_CELL)] for u in range(dq.N_UE)]

    t0 = time.perf_counter_ns()
    block = t8.build_iteration_param(dq, t8.build_A_param(dq, rows), K_ITER)
    logical6 = six_copy(block)
    build_ms = (time.perf_counter_ns() - t0) / 1e6
    t0 = time.perf_counter_ns()
    tq6 = transpile(logical6, backend, optimization_level=2, seed_transpiler=2, scheduling_method="asap")
    transpile_ms = (time.perf_counter_ns() - t0) / 1e6
    tf = t12.facts(tq6, backend)
    duration_ms = tf["duration_ms"]
    log(f"template: build {build_ms:.0f} ms, Fez transpile {transpile_ms / 1000:.1f} s; qubits {logical6.num_qubits}, "
        f"cz {tf['cz']}, depth {tf['depth']}, duration {tf['duration_dt']} dt = {duration_ms:.6f} ms, "
        f"parameters {tf['parameters']}, parameterized gates {tf['parameterized_gates']}, instructions {tf['instructions']}")

    mats = rate_matrices(max(args.reps + args.warmups, args.n_check))
    thetas = [[float(x) for x in t8.angles(dq, m).flat] for _, m in mats]
    log(f"{len(mats)} rate matrices prepared")

    state = {"i": 0}

    def next_rate():
        r = mats[state["i"] % len(mats)][1]
        state["i"] += 1
        return r

    def update_inplace(rate):
        th = t8.angles(dq, rate)
        c = tq6.copy()
        c.assign_parameters({pv: [float(x) for x in th.flat]}, inplace=True)
        return c

    def update_copy_return(rate):
        th = t8.angles(dq, rate)
        return tq6.assign_parameters({pv: [float(x) for x in th.flat]})

    inspect = lambda c: int(c.duration)
    state["i"] = 0
    main_b = t12.bench(update_inplace, args.reps, warm=args.warmups, setup=next_rate, inspect=inspect)
    log(f"angle + copy + inplace bind: median {main_b['median_ms']:.2f} ms, p95 {main_b['p95_ms']:.2f} ms")
    state["i"] = 0
    alt_b = t12.bench(update_copy_return, args.reps, warm=args.warmups, setup=next_rate, inspect=inspect)
    log(f"angle + copy-returning bind: median {alt_b['median_ms']:.2f} ms, p95 {alt_b['p95_ms']:.2f} ms")
    state["i"] = 0
    comp_angle = t12.bench(lambda r: t8.angles(dq, r), args.reps, warm=args.warmups, setup=next_rate)
    comp_copy = t12.bench(lambda _: tq6.copy(), args.reps, warm=args.warmups)
    vals0 = thetas[0]
    comp_bind = t12.bench(lambda c: c.assign_parameters({pv: vals0}, inplace=True), args.reps,
                          warm=args.warmups, setup=lambda: tq6.copy())
    log(f"components: angle {comp_angle['median_ms'] * 1000:.1f} us, copy {comp_copy['median_ms']:.2f} ms, "
        f"inplace bind {comp_bind['median_ms']:.2f} ms")
    durations = set(main_b["per_rep_check"]) | set(alt_b["per_rep_check"])

    bound0 = update_inplace(mats[0][1])
    buf_len = {}

    def serialise(_):
        b = io.BytesIO()
        qpy.dump(bound0, b)
        buf_len["bytes"] = b.tell()
        return None
    qpy_b = t12.bench(serialise, 30, warm=3)
    log(f"QPY serialise bound 6-copy circuit: median {qpy_b['median_ms']:.1f} ms, {buf_len['bytes'] / 1e6:.2f} MB")

    disjoint, qsets, _ = copy_components(tq6)
    log(f"routed circuit splits into {COPIES} qubit-disjoint copies: {disjoint}"
        + (f" (physical qubits per copy {[len(s) for s in qsets]})" if disjoint else ""))
    checks = []
    for idx in range(args.n_check):
        name, rate = mats[idx]
        bound = update_inplace(rate)
        sub = substitution_check(tq6, bound, pv, thetas[idx])
        ref = Statevector.from_instruction(dq.v5_build_iteration_circuit(rate, CAP, LAMBDA, K_ITER)).probabilities(qargs=range(15))
        entry = {"input": name, "rate": rate.tolist(), "substitution": sub,
                 "bound_duration_dt": int(bound.duration), "bound_cz": int(bound.count_ops().get("cz", 0))}
        if disjoint:
            tv = []
            stats = []
            for k in range(COPIES):
                dist, st = t12.measured_distribution(copy_subcircuit(bound, qsets[k], k))
                tv.append(t12.tvd(dist, ref))
                stats.append({"max_qubits_in_state": st["max_qubits_in_state"], "discarded": st["discarded_weight_total"]})
            entry["per_copy_tvd_vs_logical"] = tv
            entry["per_copy_sim"] = stats
        checks.append(entry)
        log(f"check {name}: substitution ok={sub['ok']} (max diff {sub.get('max_abs_diff', float('nan')):.1e}), "
            + (f"max per-copy TVD {max(entry['per_copy_tvd_vs_logical']):.2e}" if disjoint else "distribution check n/a"))
    neg = None
    if disjoint:
        ref1 = Statevector.from_instruction(dq.v5_build_iteration_circuit(mats[1][1], CAP, LAMBDA, K_ITER)).probabilities(qargs=range(15))
        dist0, _ = t12.measured_distribution(copy_subcircuit(update_inplace(mats[0][1]), qsets[0], 0))
        neg = {"bound_input": mats[0][0], "reference_input": mats[1][0], "tvd": t12.tvd(dist0, ref1)}
        log(f"negative control TVD {neg['tvd']:.3e}")

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": rc.environment(),
        "solver": {"path": str(t8.ARCHIVED_SOLVER), "sha256": rc.sha256_file(t8.ARCHIVED_SOLVER), "modified": False},
        "configuration": {"copies": COPIES, "logical_qubits": logical6.num_qubits, "measured_bits": 15 * COPIES,
                          "instance_family": "4 UE x 3 O-RU, cap 2, lambda 3, AQ^2 (k=2)",
                          "parameters": "one ParameterVector theta[12] shared by all six copies",
                          "backend": "ibm_fez snapshot (fez/common.py load_fez)", "optimization_level": 2,
                          "seed_transpiler": 2, "scheduling_method": "asap",
                          "composite_shots": COMPOSITE_SHOTS, "shots_required": SHOTS_REQUIRED},
        "one_time_preparation_ms": {"template_build": build_ms, "fez_transpile_and_schedule": transpile_ms},
        "template": tf,
        "qpu_active_projection": {
            "parameterized_template": {"duration_dt": tf["duration_dt"], "composite_shot_ms": duration_ms,
                                       "active_ms_19_shots": COMPOSITE_SHOTS * duration_ms, "cz": tf["cz"], "depth": tf["depth"]},
            "bound_duration_identical_for_all_timed_inputs": len(durations) == 1 and tf["duration_dt"] in durations,
            "distinct_bound_durations_dt": sorted(durations),
        },
        "per_input_host_update": {
            "angle_copy_inplace_bind": t12.short(main_b),
            "angle_copy_returning_bind": t12.short(alt_b),
            "components": {"angle_arithmetic": t12.short(comp_angle), "template_copy": t12.short(comp_copy),
                           "inplace_bind": t12.short(comp_bind)},
            "inputs": f"{len(mats)} rate matrices cycled, a different matrix every rep (Round7 first; rng 20261030 uniform/sparse/dominant_cell/scale_skew)",
            "gc": "default (enabled)",
        },
        "reference_not_in_interval": {"qpy_serialisation_of_bound_circuit": t12.short(qpy_b),
                                      "qpy_bytes": buf_len["bytes"]},
        "correctness": {"routed_copies_qubit_disjoint": disjoint,
                        "physical_qubits_per_copy": [len(s) for s in qsets] if disjoint else None,
                        "method": ("instruction-by-instruction substitution check of every parameterized gate; per-copy exact "
                                   "simulation (T12 DynSim) of the bound routed circuit restricted to that copy's qubit-disjoint "
                                   "component, 15-bit measured distribution vs the logical numeric v5 circuit (TVD)"),
                        "inputs": checks, "negative_control": neg},
        "excluded": ["QPU job submission, network transfer and queueing", "qubit reset and shot repetition delay",
                     "readout post-processing of the 114 samples (decode, feasibility, dedup, rank)"],
        "elapsed_seconds": time.time() - t_start,
    }
    rc.write_json(args.out, payload)
    log(f"wrote {args.out}")


if __name__ == "__main__":
    main()
