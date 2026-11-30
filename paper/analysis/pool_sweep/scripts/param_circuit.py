#!/usr/bin/env python3
from __future__ import annotations

import statistics
import sys
import time

import numpy as np

import sweep_common as rc

sys.path.insert(0, str(rc.REPRO / "fez"))
import common as fez_common

from qiskit import QuantumCircuit, QuantumRegister, transpile
from qiskit.circuit import Parameter
from qiskit.quantum_info import Statevector

RATE = np.array([[17.01, 0.00, 1.19], [4.55, 0.00, 2.58], [0.00, 5.78, 1.80], [1.40, 0.00, 13.77]])
CAP, LAMBDA, K_ITER, REPS, WARM = 2, 3.0, 2, 100, 3
ARCHIVED_SOLVER = rc.REPRO / "solver_snapshot" / "flexric" / "xApp" / "dqna_ts.py"


def build_A_param(dq, params):
    assign = QuantumRegister(dq.N_ASSIGN, "assign")
    aux = QuantumRegister(dq.V5_N_AUX, "aux")
    qc = QuantumCircuit(assign, aux, name="A_v5_param")
    for u in range(dq.N_UE):
        dq.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    dq.v5_feasibility_compute(qc, list(assign), [aux[0], aux[1], aux[2]], [aux[3], aux[4], aux[5]], CAP)
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(dq.N_UE):
        for c in range(dq.N_CELL):
            dq.cell_pattern_wrap(qc, assign, u, c)
            qc.mcry(params[u][c], [assign[2 * u], assign[2 * u + 1]], cost[u])
            dq.cell_pattern_unwrap(qc, assign, u, c)
    return qc


def build_iteration_param(dq, A, k):
    assign = QuantumRegister(dq.N_ASSIGN, "assign")
    aux = QuantumRegister(dq.V5_N_AUX, "aux")
    sf = QuantumRegister(1, "sf")
    work = QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work)
    A_gate = A.to_instruction(label="A")
    Adg_gate = A.inverse().to_instruction(label="Adg")
    a_qubits = list(assign) + list(aux)
    qc.x(sf[0]); qc.h(sf[0])
    qc.append(A_gate, a_qubits)
    for _ in range(int(k)):
        dq.v5_append_S_G(qc, list(aux), sf[0], work[0])
        qc.append(Adg_gate, a_qubits)
        dq.v5_append_S_0(qc, list(assign), list(aux), sf[0], work[0])
        qc.append(A_gate, a_qubits)
    return qc


def angles(dq, rate):
    w = dq.v5_row_shift_weights(rate, LAMBDA)
    return 2.0 * np.arccos(np.sqrt(w))


def bench(fn, reps=REPS, warm=WARM):
    for _ in range(warm):
        fn()
    samples = []
    for _ in range(reps):
        t0 = time.perf_counter_ns()
        fn()
        samples.append(time.perf_counter_ns() - t0)
    return {"median_ms": statistics.median(samples) / 1e6, "p95_ms": float(np.percentile(samples, 95)) / 1e6,
            "min_ms": min(samples) / 1e6, "reps": reps}


def sv_compare(sv_a, sv_b):
    a, b = np.asarray(sv_a.data), np.asarray(sv_b.data)
    overlap = np.vdot(a, b)
    fidelity = float(abs(overlap) ** 2)
    phase = overlap / abs(overlap) if abs(overlap) > 0 else 1.0
    return {"fidelity": fidelity, "max_abs_diff_raw": float(np.max(np.abs(a - b))),
            "max_abs_diff_phase_aligned": float(np.max(np.abs(a - b * np.conj(phase)))),
            "max_abs_prob_diff": float(np.max(np.abs(np.abs(a) ** 2 - np.abs(b) ** 2)))}


def main():
    t_start = time.time()
    dq = rc.load_module("dqna_ts_archived", ARCHIVED_SOLVER)
    params = [[Parameter(f"theta_{u}_{c}") for c in range(dq.N_CELL)] for u in range(dq.N_UE)]
    flat_params = [p for row in params for p in row]

    a_time = bench(lambda: dq.v5_build_iteration_circuit(RATE, CAP, LAMBDA, K_ITER))
    original = dq.v5_build_iteration_circuit(RATE, CAP, LAMBDA, K_ITER)

    t0 = time.perf_counter_ns()
    param_circuit = build_iteration_param(dq, build_A_param(dq, params), K_ITER)
    param_build_ms = (time.perf_counter_ns() - t0) / 1e6

    def bind():
        th = angles(dq, RATE)
        return param_circuit.assign_parameters({flat_params[i]: float(th.flat[i]) for i in range(len(flat_params))})
    b_time = bench(bind)
    angle_time = bench(lambda: angles(dq, RATE), reps=1000)
    bound = bind()

    sv_orig = Statevector.from_instruction(original)
    sv_bound = Statevector.from_instruction(bound)
    agreement = sv_compare(sv_orig, sv_bound)

    basis = ["rz", "sx", "x", "cz"]
    t0 = time.perf_counter_ns()
    t_logical = transpile(param_circuit, basis_gates=basis, optimization_level=2, seed_transpiler=2)
    logical_transpile_ms = (time.perf_counter_ns() - t0) / 1e6
    logical_bind = bench(lambda: t_logical.assign_parameters({flat_params[i]: float(angles(dq, RATE).flat[i]) for i in range(12)}), reps=30, warm=2)
    t_logical_bound = t_logical.assign_parameters({flat_params[i]: float(angles(dq, RATE).flat[i]) for i in range(12)})
    agreement_transpiled = sv_compare(sv_orig, Statevector.from_instruction(t_logical_bound))

    backend = fez_common.load_fez()
    fez = {}
    for label, circ in (("parameterised", param_circuit), ("numeric_original", original)):
        c = QuantumCircuit(17, 15)
        c.compose(circ, qubits=range(17), inplace=True)
        c.measure(range(15), range(15))
        t0 = time.perf_counter_ns()
        tq = transpile(c, backend, optimization_level=2, seed_transpiler=2, scheduling_method="asap")
        fez[label] = {"transpile_ms": (time.perf_counter_ns() - t0) / 1e6,
                      "parameters_surviving": len(tq.parameters),
                      "cz": int(tq.count_ops().get("cz", 0)), "depth": tq.depth(),
                      "duration_dt": int(tq.duration), "duration_ms": int(tq.duration) * backend.dt * 1000}
        if label == "parameterised":
            th = angles(dq, RATE)
            fez[label]["bind_after_fez_transpile"] = bench(
                lambda: tq.assign_parameters({flat_params[i]: float(th.flat[i]) for i in range(12)}), reps=30, warm=2)

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": rc.environment(),
        "solver": {"path": str(ARCHIVED_SOLVER), "sha256": rc.sha256_file(ARCHIVED_SOLVER), "modified": False},
        "instance": "Round7 actual", "lambda": LAMBDA, "cap": CAP, "aa_iterations": K_ITER,
        "parameters": 12, "structure": "fixed for (N,K)=(4,3); rate enters only through theta[u,c]",
        "original_numeric_construction": a_time,
        "parameterised": {"one_time_build_ms": param_build_ms, "angle_arithmetic_plus_bind": b_time,
                          "angle_arithmetic_only_us": {k: v * 1000 for k, v in angle_time.items() if k.endswith("_ms")},
                          "gate_count_original": dict(original.count_ops()),
                          "gate_count_parameterised": dict(param_circuit.count_ops())},
        "statevector_agreement_original_vs_bound": agreement,
        "transpile_once_logical_basis": {"basis": basis, "transpile_ms": logical_transpile_ms,
                                          "parameters_surviving": len(t_logical.parameters),
                                          "bind_after_transpile": logical_bind,
                                          "agreement_vs_original": agreement_transpiled},
        "transpile_once_ibm_fez_snapshot": {"settings": "optimization_level=2, seed_transpiler=2, scheduling_method=asap, single copy (17 qubits)",
                                            **fez},
        "elapsed_seconds": time.time() - t_start,
    }
    rc.write_json(rc.RESULTS / "param_circuit.json", payload)
    print(f"(a) numeric build median {a_time['median_ms']:.2f} ms; (b) bind median {b_time['median_ms']:.2f} ms "
          f"(param build once {param_build_ms:.1f} ms; angles {angle_time['median_ms']*1000:.1f} us)")
    print(f"(c) fidelity {agreement['fidelity']:.12f}, max|diff| phase-aligned {agreement['max_abs_diff_phase_aligned']:.2e}, "
          f"raw {agreement['max_abs_diff_raw']:.2e}")
    print(f"(d) logical transpile {logical_transpile_ms:.0f} ms, params {len(t_logical.parameters)}, bind {logical_bind['median_ms']:.2f} ms, "
          f"fidelity {agreement_transpiled['fidelity']:.12f}")
    for k, v in fez.items():
        print(f"    fez {k}: transpile {v['transpile_ms']/1000:.1f} s, params {v['parameters_surviving']}, cz {v['cz']}, duration {v['duration_ms']:.6f} ms")


if __name__ == "__main__":
    main()
