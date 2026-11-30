#!/usr/bin/env python3
import json
import math
import sys
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister, transpile
from qiskit.circuit.library import IntegerComparator, QFTGate, RCCXGate, UCRYGate

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "flexric" / "xApp"))

import dqna_ts as d
from circuit_optimized import inputs

BASIS = ["cz", "rz", "sx", "x"]
ROUND7 = [[17.01, 0, 1.19], [4.55, 0, 2.58], [0, 5.78, 1.8], [1.4, 0, 13.77]]
N, M, CAP = 4, 3, 2
COUNT_BITS = math.ceil(math.log2(N + 1))
BAD_BITS = math.ceil(math.log2(M + 1))
EXTRA = 3


def cz(circuit):
    return transpile(circuit, basis_gates=BASIS, optimization_level=2, seed_transpiler=0).count_ops().get("cz", 0)


def registers():
    return QuantumRegister(8, "assign"), QuantumRegister(7, "aux"), QuantumRegister(EXTRA, "anc")


def increment(qc, control, register, ancillas):
    for top in reversed(range(len(register))):
        controls = [control] + list(register[:top])
        if len(controls) <= 2:
            qc.mcx(controls, register[top])
        else:
            qc.mcx(controls, register[top], ancilla_qubits=list(ancillas)[:len(controls) - 2], mode="v-chain")


def count_block(qc, assign, cell, count, flag, ancillas, adder):
    if adder == "qft":
        qc.append(QFTGate(len(count)), count)
    for u in range(N):
        d.cell_pattern_wrap(qc, assign, u, cell)
        qc.append(RCCXGate(), [assign[2 * u], assign[2 * u + 1], flag])
        if adder == "qft":
            for j in range(len(count)):
                qc.cp(2 * math.pi * 2 ** j / 2 ** len(count), flag, count[j])
        else:
            increment(qc, flag, count, ancillas)
        qc.append(RCCXGate().inverse(), [assign[2 * u], assign[2 * u + 1], flag])
        d.cell_pattern_unwrap(qc, assign, u, cell)
    if adder == "qft":
        qc.append(QFTGate(len(count)).inverse(), count)


def feasibility(qc, assign, aux, anc, adder):
    count, bad, flag = [aux[0], aux[1], aux[2]], [aux[3], aux[4]][:BAD_BITS], aux[6]
    comparator = IntegerComparator(COUNT_BITS, CAP + 1, geq=True)
    comparator_qubits = list(count) + [anc[0]] + list(anc[1:1 + comparator.num_qubits - COUNT_BITS - 1])
    for cell in range(M):
        block = QuantumCircuit(*qc.qregs)
        count_block(block, assign, cell, count, flag, anc[1:], adder)
        qc.compose(block, inplace=True)
        qc.compose(comparator, comparator_qubits, inplace=True)
        increment(qc, anc[0], bad, [aux[5], flag])
        qc.compose(comparator.inverse(), comparator_qubits, inplace=True)
        qc.compose(block.inverse(), inplace=True)


def quality(qc, assign, aux, rate, sharpness):
    weight = d.v5_row_shift_weights(rate, sharpness)
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(N):
        angles = [2.0 * float(np.arccos(np.sqrt(float(weight[u][c])))) for c in range(M)] + [0.0]
        if any(angles):
            qc.append(UCRYGate(angles), [cost[u], assign[2 * u], assign[2 * u + 1]])


def build_A(rate, sharpness, adder):
    assign, aux, anc = registers()
    qc = QuantumCircuit(assign, aux, anc, name="A_scalable")
    for u in range(N):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    feasibility(qc, assign, aux, anc, adder)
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


def build_iteration(rate, sharpness=3.0, k=2, adder="ripple"):
    assign, aux, anc = registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(rate, sharpness, adder)
    a_gate, a_dagger = A.to_instruction(label="A"), A.inverse().to_instruction(label="Adg")
    a_qubits = list(assign) + list(aux) + list(anc)
    live = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]][:3 + BAD_BITS] + [aux[6]]
    spare = [aux[5], work[0]] + list(anc)
    qc.x(sf[0])
    qc.h(sf[0])
    qc.append(a_gate, a_qubits)
    for _ in range(int(k)):
        zero_flip(qc, live, sf[0], spare)
        qc.append(a_dagger, a_qubits)
        zero_flip(qc, list(assign) + live, sf[0], spare)
        qc.append(a_gate, a_qubits)
    return qc


def statevector(circuit):
    from qiskit_aer import AerSimulator
    simulator = AerSimulator(method="statevector")
    run = circuit.copy()
    run.save_statevector()
    return np.asarray(simulator.run(transpile(run, simulator, optimization_level=0)).result().get_statevector())


def overlap(old, new):
    a, b = statevector(old), statevector(new)
    padded = np.zeros_like(b)
    padded[:a.size] = a
    return abs(np.vdot(padded, b)) ** 2


def main(report):
    result = {"components": {}, "verification": [], "totals": {}}
    for adder in ("ripple", "qft"):
        assign, aux, anc = registers()
        qc = QuantumCircuit(assign, aux, anc)
        feasibility(qc, assign, aux, anc, adder)
        result["components"]["feasibility_" + adder] = cz(qc)
    print(result["components"], flush=True)
    adder = min(("ripple", "qft"), key=lambda a: result["components"]["feasibility_" + a])
    result["adder"] = adder
    for name, rate in inputs():
        for sharpness in (1.0, 3.0, 4.0):
            for k in (0, 1, 2):
                value = overlap(d.v5_build_iteration_circuit(rate, 2, sharpness, k), build_iteration(rate, sharpness, k, adder))
                result["verification"].append({"input": name, "lambda": sharpness, "k": k, "overlap": value})
    result["worst_overlap"] = min(row["overlap"] for row in result["verification"])
    print("cases", len(result["verification"]), "worst %.15f" % result["worst_overlap"], flush=True)
    for k in (0, 1, 2):
        result["totals"]["k%d" % k] = {"old": cz(d.v5_build_iteration_circuit(ROUND7, 2, 3.0, k)),
                                       "new": cz(build_iteration(ROUND7, 3.0, k, adder))}
    print(result["totals"], flush=True)
    Path(report).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
