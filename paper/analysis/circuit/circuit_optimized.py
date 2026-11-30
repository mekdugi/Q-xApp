#!/usr/bin/env python3
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister, transpile
from qiskit.circuit.library import RCCXGate, UCRYGate
from qiskit.quantum_info import Statevector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "flexric" / "xApp"))

import dqna_ts as d

BASIS = ["cz", "rz", "sx", "x"]
ROUND7 = [[17.01, 0, 1.19], [4.55, 0, 2.58], [0, 5.78, 1.8], [1.4, 0, 13.77]]


def cz(circuit):
    return transpile(circuit, basis_gates=BASIS, optimization_level=2, seed_transpiler=0).count_ops().get("cz", 0)


def registers():
    assign, aux = QuantumRegister(8, "assign"), QuantumRegister(7, "aux")
    return assign, aux


def threshold(qc, flags, target, ancilla, variant):
    if variant == "mcx":
        for triple in itertools.combinations(flags, 3):
            qc.mcx(list(triple), target)
        qc.mcx(list(flags), target)
    elif variant == "pairs":
        m0, m1, m2, m3 = flags
        qc.append(RCCXGate(), [m0, m1, ancilla])
        qc.cx(m3, m2)
        qc.ccx(ancilla, m2, target)
        qc.cx(m3, m2)
        qc.mcx([ancilla, m2, m3], target)
        qc.append(RCCXGate().inverse(), [m0, m1, ancilla])
        qc.append(RCCXGate(), [m2, m3, ancilla])
        qc.cx(m1, m0)
        qc.ccx(ancilla, m0, target)
        qc.cx(m1, m0)
        qc.append(RCCXGate().inverse(), [m2, m3, ancilla])
    else:
        raise ValueError(variant)


def feasibility(qc, assign, aux, variant):
    flags, target, ancilla = [aux[0], aux[1], aux[2], aux[4]], aux[3], aux[5]
    for c in range(3):
        for u in range(4):
            d.cell_pattern_wrap(qc, assign, u, c)
            qc.append(RCCXGate(), [assign[2 * u], assign[2 * u + 1], flags[u]])
            d.cell_pattern_unwrap(qc, assign, u, c)
        threshold(qc, flags, target, ancilla, variant)
        for u in reversed(range(4)):
            d.cell_pattern_wrap(qc, assign, u, c)
            qc.append(RCCXGate().inverse(), [assign[2 * u], assign[2 * u + 1], flags[u]])
            d.cell_pattern_unwrap(qc, assign, u, c)


def quality(qc, assign, aux, rate, sharpness):
    weight = d.v5_row_shift_weights(rate, sharpness)
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(4):
        angles = [2.0 * float(np.arccos(np.sqrt(float(weight[u][c])))) for c in range(3)] + [0.0]
        if any(angles):
            qc.append(UCRYGate(angles), [cost[u], assign[2 * u], assign[2 * u + 1]])


def build_A(rate, sharpness=3.0, variant="pairs"):
    assign, aux = registers()
    qc = QuantumCircuit(assign, aux, name="A_opt")
    for u in range(4):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    feasibility(qc, assign, aux, variant)
    quality(qc, assign, aux, rate, sharpness)
    return qc


def zero_flip(qc, controls, target, ancillas):
    for q in controls:
        qc.x(q)
    if len(controls) - 2 <= len(ancillas):
        qc.mcx(list(controls), target, ancilla_qubits=list(ancillas)[:len(controls) - 2], mode="v-chain")
    else:
        qc.mcx(list(controls), target, ancilla_qubits=[ancillas[0]], mode="recursion")
    for q in controls:
        qc.x(q)


def build_iteration(rate, sharpness=3.0, k=2, variant="pairs"):
    assign, aux = registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work)
    A = build_A(rate, sharpness, variant)
    a_gate, a_dagger = A.to_instruction(label="A"), A.inverse().to_instruction(label="Adg")
    a_qubits = list(assign) + list(aux)
    live_aux = [aux[0], aux[1], aux[2], aux[3], aux[6]]
    spare = [aux[4], aux[5], work[0]]
    qc.x(sf[0])
    qc.h(sf[0])
    qc.append(a_gate, a_qubits)
    for _ in range(int(k)):
        zero_flip(qc, live_aux, sf[0], spare)
        qc.append(a_dagger, a_qubits)
        zero_flip(qc, list(assign) + live_aux, sf[0], spare)
        qc.append(a_gate, a_qubits)
    return qc


def overlap(a, b):
    return abs(np.vdot(Statevector(a).data, Statevector(b).data)) ** 2


def bad_counter_values():
    seen = set()
    for labels in itertools.product(range(3), repeat=4):
        assign, aux = registers()
        qc = QuantumCircuit(assign, aux)
        for u, c in enumerate(labels):
            if c == 1:
                qc.x(assign[2 * u])
            if c == 2:
                qc.x(assign[2 * u + 1])
        d.v5_feasibility_compute(qc, list(assign), [aux[0], aux[1], aux[2]], [aux[3], aux[4], aux[5]], 2)
        probabilities = Statevector(qc).probabilities_dict()
        seen.add((int(max(probabilities, key=probabilities.get), 2) >> 11) & 7)
    return sorted(seen)


def inputs():
    rng = np.random.default_rng(20261110)
    out = [("round7", ROUND7)]
    for i in range(6):
        m = rng.uniform(0, 20, (4, 3))
        if i % 2:
            m[rng.random((4, 3)) < 0.35] = 0.0
        out.append(("random%d" % i, m.round(3).tolist()))
    out.append(("ties", [[5, 5, 5], [1, 2, 3], [3, 3, 0], [0, 0, 7]]))
    return out


def main(report):
    result = {"bad_counter_values": bad_counter_values(), "components": {}, "verification": [], "totals": {}}
    print("old bad counter values", result["bad_counter_values"], flush=True)

    assign, aux = registers()
    old = QuantumCircuit(assign, aux)
    d.v5_feasibility_compute(old, list(assign), [aux[0], aux[1], aux[2]], [aux[3], aux[4], aux[5]], 2)
    result["components"]["feasibility_old"] = cz(old)
    for variant in ("mcx", "pairs"):
        assign, aux = registers()
        new = QuantumCircuit(assign, aux)
        feasibility(new, assign, aux, variant)
        result["components"]["feasibility_" + variant] = cz(new)
    assign, aux = registers()
    q_new = QuantumCircuit(assign, aux)
    quality(q_new, assign, aux, ROUND7, 3.0)
    result["components"]["quality_ucry"] = cz(q_new)
    print(result["components"], flush=True)

    best = min(("mcx", "pairs"), key=lambda v: result["components"]["feasibility_" + v])
    result["variant"] = best
    for name, rate in inputs():
        for sharpness in (1.0, 3.0, 4.0):
            for k in (0, 1, 2):
                value = overlap(d.v5_build_iteration_circuit(rate, 2, sharpness, k), build_iteration(rate, sharpness, k, best))
                result["verification"].append({"input": name, "lambda": sharpness, "k": k, "overlap": value})
    worst = min(row["overlap"] for row in result["verification"])
    result["worst_overlap"] = worst
    print("cases", len(result["verification"]), "worst |<old|new>|^2 = %.15f" % worst, flush=True)

    for k in (0, 1, 2):
        result["totals"]["k%d" % k] = {"old": cz(d.v5_build_iteration_circuit(ROUND7, 2, 3.0, k)),
                                       "new": cz(build_iteration(ROUND7, 3.0, k, best))}
    print(result["totals"], flush=True)
    Path(report).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
