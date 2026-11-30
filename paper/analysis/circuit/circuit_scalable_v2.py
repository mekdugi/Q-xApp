#!/usr/bin/env python3
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit.library import QFT, IntegerComparator, RC3XGate, RCCXGate

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "flexric" / "xApp"))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

import dqna_ts as d
import circuit_scalable as s
from circuit_optimized import inputs

N, M, CAP, ROUND7 = s.N, s.M, s.CAP, s.ROUND7


def count_block(qc, assign, cell, count, flag, trims):
    n = len(count)
    if "counter" in trims:
        qc.h(count)
        target = list(reversed(count))
    else:
        qc.append(QFT(n), count)
        target = list(count)
    for u in range(N):
        d.cell_pattern_wrap(qc, assign, u, cell)
        qc.append(RCCXGate(), [assign[2 * u], assign[2 * u + 1], flag])
        for j in range(n):
            qc.cp(2 * math.pi * 2 ** j / 2 ** n, flag, target[j])
        qc.append(RCCXGate().inverse(), [assign[2 * u], assign[2 * u + 1], flag])
        d.cell_pattern_unwrap(qc, assign, u, cell)
    qc.append(QFT(n, do_swaps="counter" not in trims).inverse(), count)


def feasibility(qc, assign, aux, anc, trims):
    count, bad, flag = [aux[0], aux[1], aux[2]], [aux[3], aux[4]][:s.BAD_BITS], aux[6]
    comparator = IntegerComparator(s.COUNT_BITS, CAP + 1, geq=True)
    comparator_qubits = list(count) + [anc[0]] + list(anc[1:1 + comparator.num_qubits - s.COUNT_BITS - 1])
    for cell in range(M):
        block = QuantumCircuit(*qc.qregs)
        count_block(block, assign, cell, count, flag, trims)
        qc.compose(block, inplace=True)
        qc.compose(comparator, comparator_qubits, inplace=True)
        s.increment(qc, anc[0], bad, [aux[5], flag])
        qc.compose(comparator.inverse(), comparator_qubits, inplace=True)
        qc.compose(block.inverse(), inplace=True)


def build_A(rate, sharpness, trims):
    assign, aux, anc = s.registers()
    qc = QuantumCircuit(assign, aux, anc, name="A_scalable_v2")
    for u in range(N):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    feasibility(qc, assign, aux, anc, trims)
    s.quality(qc, assign, aux, rate, sharpness)
    return qc


def and_tree_mcx(qc, controls, target, spares):
    terms, free, steps, used = list(controls), list(spares), [], []
    while len(terms) > 4 and free:
        group = terms[:3] if len(terms) >= 6 else terms[:2]
        terms = terms[len(group):]
        out = free.pop(0)
        gate = RC3XGate() if len(group) == 3 else RCCXGate()
        qc.append(gate, group + [out])
        steps.append((gate, group + [out]))
        used += [q for q in group if q in controls]
        terms.append(out)
    dirty = [q for q in used if q not in terms] + free
    if len(terms) <= 2:
        qc.mcx(terms, target)
    elif len(dirty) >= len(terms) - 2:
        qc.mcx(terms, target, ancilla_qubits=dirty[:len(terms) - 2], mode="v-chain-dirty")
    else:
        qc.mcx(terms, target, ancilla_qubits=dirty[:1], mode="recursion")
    for gate, qubits in reversed(steps):
        qc.append(gate.inverse(), qubits)


def zero_flip(qc, controls, target, spares, trims):
    if "reflection" not in trims:
        return s.zero_flip(qc, controls, target, spares)
    for q in controls:
        qc.x(q)
    and_tree_mcx(qc, list(controls), target, list(spares))
    for q in controls:
        qc.x(q)


def build_iteration(rate, sharpness=3.0, k=1, trims=("counter", "reflection")):
    assign, aux, anc = s.registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(rate, sharpness, trims)
    a_gate, a_dagger = A.to_instruction(label="A"), A.inverse().to_instruction(label="Adg")
    a_qubits = list(assign) + list(aux) + list(anc)
    live = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]]
    spare = [aux[5], work[0]] + list(anc)
    qc.x(sf[0])
    qc.h(sf[0])
    qc.append(a_gate, a_qubits)
    for _ in range(int(k)):
        zero_flip(qc, live, sf[0], spare, trims)
        qc.append(a_dagger, a_qubits)
        zero_flip(qc, list(assign) + live, sf[0], spare, trims)
        qc.append(a_gate, a_qubits)
    return qc


VARIANTS = {"scalable": (), "+counter": ("counter",), "+reflection": ("reflection",), "+both": ("counter", "reflection")}


def check(report):
    result = {"logical_cz": {}, "verification": []}
    for name, trims in VARIANTS.items():
        result["logical_cz"][name] = {"k%d" % k: s.cz(build_iteration(ROUND7, 3.0, k, trims)) for k in (0, 1, 2)}
        print(name, result["logical_cz"][name], flush=True)
    for name, rate in inputs():
        for sharpness in (1.0, 3.0, 4.0):
            for k in (0, 1, 2):
                value = s.overlap(d.v5_build_iteration_circuit(rate, 2, sharpness, k), build_iteration(rate, sharpness, k))
                result["verification"].append({"input": name, "lambda": sharpness, "k": k, "overlap": value})
    result["worst_overlap"] = min(r["overlap"] for r in result["verification"])
    print("cases", len(result["verification"]), "worst %.15f" % result["worst_overlap"], flush=True)
    Path(report).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


def run(job):
    from qiskit import transpile
    from common import load_fez
    from r_tradeoff_sweep import connected_target

    copies, seed, k = job
    backend = load_fez()
    target, physical = connected_target(backend)
    logical = transpile(build_iteration(ROUND7, 3.0, k), basis_gates=s.BASIS, optimization_level=2, seed_transpiler=0)
    width, measured = logical.num_qubits, 15
    composite = QuantumCircuit(width * copies, measured * copies)
    for i in range(copies):
        composite.compose(logical, qubits=range(i * width, (i + 1) * width), inplace=True)
        composite.measure(range(i * width, i * width + measured), range(i * measured, (i + 1) * measured))
    scheduled = transpile(composite, target=target, optimization_level=2, seed_transpiler=seed, scheduling_method="asap")
    props = backend.properties()
    index = {q: i for i, q in enumerate(scheduled.qubits)}
    log_f = sum(math.log(1 - props.gate_error(it.operation.name, [physical[index[q]] for q in it.qubits]))
                for it in scheduled.data if it.operation.name in ("cz", "sx", "x"))
    cz = int(scheduled.count_ops().get("cz", 0))
    shot_ms = int(scheduled.duration) * backend.dt * 1e3
    shots = math.ceil(114 / copies)
    return {"k": k, "copies": copies, "seed": seed, "logical_cz": int(logical.count_ops().get("cz", 0)), "cz": cz,
            "cz_per_copy": cz / copies, "shot_ms": shot_ms, "shots": shots, "active_ms": shots * shot_ms,
            "with_delay_ms": shots * (shot_ms + 0.25), "gate_fidelity_per_copy": math.exp(log_f / copies)}


def mapping(rows, workers=16, k=1, copies="1,6", seeds=16):
    jobs = [(int(c), sd, int(k)) for c in copies.split(",") for sd in range(int(seeds))]
    with ProcessPoolExecutor(max_workers=int(workers)) as pool, Path(rows).open("w", encoding="utf-8") as out:
        for row in pool.map(run, jobs):
            out.write(json.dumps(row) + "\n")
            print(row, flush=True)


if __name__ == "__main__":
    {"check": check, "map": mapping}[sys.argv[1]](*sys.argv[2:])
