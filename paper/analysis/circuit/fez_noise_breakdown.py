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
from qiskit import QuantumCircuit, qpy, transpile

from common import HERE as FEZ, load_fez
from noise_yield import decode

NAMES = {"A": 0, "AQ": 1, "AQ2": 2}
DT_NS = 4.0
MODES = ("readout", "gate", "thermal", "full")
ASSIGN_BITS, AUX_BITS = 8, 7


def logical_cz():
    with open(FEZ / "inputs/qxapp_reference_circuit.qpy", "rb") as stream:
        initial, iteration = qpy.load(stream)
    result = {}
    for name, rounds in NAMES.items():
        body = initial
        for _ in range(rounds):
            body = body.compose(iteration)
        circuit = QuantumCircuit(17)
        circuit.compose(body, inplace=True)
        compiled = transpile(circuit, basis_gates=["cz", "rz", "sx", "x"], optimization_level=2, seed_transpiler=0)
        result[name] = int(compiled.count_ops().get("cz", 0))
    return result


def budget(circuit, backend):
    index = {q: i for i, q in enumerate(circuit.qubits)}
    target = backend.target
    properties = target.qubit_properties
    events = Counter()
    count = Counter()
    busy, idle, last = Counter(), Counter(), {}
    readout = {}
    for item in circuit.data:
        name = item.operation.name
        qubits = tuple(index[q] for q in item.qubits)
        if name == "delay":
            idle[qubits[0]] += float(item.operation.duration) * DT_NS
            continue
        if name == "rz":
            continue
        properties_of_gate = target[name][qubits]
        error = properties_of_gate.error or 0.0
        count[name] += 1
        events[name] += -math.log(max(1 - error, 1e-15))
        for qubit in qubits:
            busy[qubit] += properties_of_gate.duration * 1e9
        if name == "measure":
            readout[item.clbits[0]] = (qubits[0], error)
            last[qubits[0]] = busy[qubits[0]] + idle[qubits[0]]
    used = sorted(busy)
    relax, dephase, idle_relax, idle_dephase = 0.0, 0.0, 0.0, 0.0
    for qubit in used:
        total_us = (busy[qubit] + idle[qubit]) * 1e-3
        t1, t2 = properties[qubit].t1 * 1e6, properties[qubit].t2 * 1e6
        relax += total_us / t1
        dephase += total_us / t2
        idle_relax += idle[qubit] * 1e-3 / t1
        idle_dephase += idle[qubit] * 1e-3 / t2
    total_busy, total_idle = sum(busy[q] for q in used), sum(idle[q] for q in used)
    return {"gate_counts": dict(count), "expected_errors": {k: float(v) for k, v in events.items()},
            "expected_relaxation_events": relax, "expected_dephasing_events": dephase,
            "idle_share_of_relaxation": idle_relax / relax, "idle_share_of_dephasing": idle_dephase / dephase,
            "busy_ms_all_qubits": total_busy * 1e-6, "idle_ms_all_qubits": total_idle * 1e-6,
            "idle_share_of_qubit_time": total_idle / (total_busy + total_idle), "active_qubits": len(used),
            "median_t1_us": float(np.median([properties[q].t1 * 1e6 for q in used])),
            "median_t2_us": float(np.median([properties[q].t2 * 1e6 for q in used]))}


def read_counts(path):
    merged = Counter()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            merged.update(json.loads(line)["counts"])
    return merged


def classify(counts):
    total = sum(counts.values())
    groups = Counter()
    ones = np.zeros(15)
    for key, value in counts.items():
        word = int(key.replace(" ", ""), 2)
        assignment, aux = word & 0xFF, word >> 8
        for bit in range(15):
            ones[bit] += value * ((word >> bit) & 1)
        labels = [(assignment >> (2 * u)) & 3 for u in range(4)]
        if decode(assignment) is not None:
            groups["feasible_aux_zero" if aux == 0 else "feasible_aux_nonzero"] += value
        elif 3 in labels:
            groups["invalid_label_11_aux_zero" if aux == 0 else "invalid_label_11_aux_nonzero"] += value
        else:
            groups["over_capacity_aux_zero" if aux == 0 else "over_capacity_aux_nonzero"] += value
    ones /= total
    return {"shots": total, "classes_pct": {k: 100 * v / total for k, v in sorted(groups.items())},
            "mean_p1_assign": float(ones[:ASSIGN_BITS].mean()), "mean_p1_aux": float(ones[ASSIGN_BITS:].mean()),
            "all_zero_pct": 100 * counts.get("0" * 15, 0) / total, "distinct_strings": len(counts)}


def main(folder, report):
    folder = Path(folder)
    backend = load_fez()
    logical = logical_cz()
    prepared = json.loads((folder / "prepared.json").read_text(encoding="utf-8"))
    summary = {}
    for name in NAMES:
        with open(folder / (name + ".qpy"), "rb") as stream:
            circuit = qpy.load(stream)[0]
        row = {"budget": budget(circuit, backend), "cz_mapped": prepared[name]["cz"], "cz_logical": logical[name],
               "cz_added_by_routing": prepared[name]["cz"] - logical[name], "shot_us": prepared[name]["duration_us"],
               "classes": {"ideal": classify(json.loads((folder / (name + "_ideal.json")).read_text(encoding="utf-8")))}}
        for mode in MODES:
            path = folder / (name + ("" if mode == "full" else "_" + mode) + "_rows.jsonl")
            if path.exists():
                row["classes"][mode] = classify(read_counts(path))
        summary[name] = row
    Path(report).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
