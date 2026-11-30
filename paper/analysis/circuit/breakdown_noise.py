#!/usr/bin/env python3
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

import numpy as np
from qiskit import QuantumCircuit, qpy, transpile
from qiskit.transpiler import Target

from common import load_aq2, load_fez

MEASURED = 15
LOGICAL = 17


def build(copies, aq2):
    circuit = QuantumCircuit(LOGICAL * copies, MEASURED * copies)
    for index in range(copies):
        circuit.compose(aq2, qubits=range(index * LOGICAL, (index + 1) * LOGICAL), inplace=True)
        circuit.measure(range(index * LOGICAL, index * LOGICAL + MEASURED),
                        range(index * MEASURED, (index + 1) * MEASURED))
    return circuit


def without_faulty_links(backend):
    source = backend.target
    target = Target(num_qubits=source.num_qubits, dt=source.dt)
    faulty = set()
    for name in source.operation_names:
        props = source[name]
        keep = {}
        for qargs, value in props.items():
            if qargs is not None and len(qargs) == 2 and value is not None and value.error is not None and value.error >= 1:
                faulty.add(tuple(sorted(qargs)))
                continue
            keep[qargs] = value
        if set(keep) == {None}:
            target.add_instruction(source.operation_from_name(name), name=name)
        else:
            target.add_instruction(source.operation_from_name(name), keep, name=name)
    return target, sorted(faulty)


def main():
    arguments = [a for a in sys.argv[1:] if a != "--drop-faulty"]
    drop_faulty = len(arguments) != len(sys.argv) - 1
    copies, level, seed, output = int(arguments[0]), int(arguments[1]), int(arguments[2]), Path(arguments[3])
    backend, aq2 = load_fez(), load_aq2()
    target, faulty = without_faulty_links(backend)
    scheduled = transpile(build(copies, aq2), target=target if drop_faulty else backend.target,
                          optimization_level=level, seed_transpiler=seed, scheduling_method="asap")
    if len(arguments) > 4:
        scheduled._layout = None
        with open(arguments[4], "wb") as stream:
            qpy.dump(scheduled, stream)
    dt = backend.dt
    props = backend.properties()
    starts = scheduled.op_start_times
    index_of = {qubit: i for i, qubit in enumerate(scheduled.qubits)}
    used = set()
    for item in scheduled.data:
        if item.operation.name not in ("delay", "barrier"):
            used.update(index_of[q] for q in item.qubits)
    busy = {}
    delay = {}
    measures = []
    log_gate_fidelity = 0.0
    faulty_links_used = {}
    zero_fidelity_gates = 0
    counts = {}
    gate_end = {}
    for item, start in zip(scheduled.data, starts):
        op = item.operation
        qubits = [index_of[q] for q in item.qubits]
        length = int(op.duration or 0)
        if op.name == "delay":
            if qubits[0] in used:
                delay[qubits[0]] = delay.get(qubits[0], 0) + length
            continue
        if op.name == "barrier":
            continue
        counts[op.name] = counts.get(op.name, 0) + 1
        if op.name == "measure":
            measures.append((qubits[0], int(start), length, int(item.clbits[0]._index if hasattr(item.clbits[0], "_index") else scheduled.find_bit(item.clbits[0]).index)))
            continue
        for q in qubits:
            busy[q] = busy.get(q, 0) + length
            gate_end[q] = max(gate_end.get(q, 0), int(start) + length)
        if op.name in ("cz", "sx", "x"):
            error = props.gate_error(op.name, qubits)
            if error >= 1:
                zero_fidelity_gates += 1
                edge = str(tuple(sorted(qubits)))
                faulty_links_used[edge] = faulty_links_used.get(edge, 0) + 1
            else:
                log_gate_fidelity += math.log(1 - error)
    total = int(scheduled.duration)
    per_copy = []
    for copy_index in range(copies):
        rows = [m for m in measures if m[3] // MEASURED == copy_index]
        per_copy.append({"copy": copy_index,
                         "first_measure_start_us": min(m[1] for m in rows) * dt * 1e6,
                         "last_measure_end_us": max(m[1] + m[2] for m in rows) * dt * 1e6})
    readout = [props.readout_error(m[0]) for m in measures]
    t1 = {q: props.t1(q) for q in used}
    t2 = {q: props.t2(q) for q in used}
    duration_s = total * dt
    first_measure = min(m[1] for m in measures)
    last_end = max(m[1] + m[2] for m in measures)
    intervals = sorted((m[1], m[1] + m[2]) for m in measures)
    union = 0
    current_start, current_end = intervals[0]
    for start, end in intervals[1:]:
        if start > current_end:
            union += current_end - current_start
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    union += current_end - current_start
    shots = math.ceil(114 / copies)
    record = {
        "drop_faulty_links": drop_faulty, "faulty_links_in_snapshot": [list(e) for e in faulty],
        "faulty_links_used_gate_counts": faulty_links_used,
        "last_gate_end_us": max(gate_end.values()) * dt * 1e6,
        "copies": copies, "level": level, "seed": seed, "dt_s": dt, "duration_dt": total,
        "duration_ms": duration_s * 1e3, "shots": shots, "active_ms": shots * duration_s * 1e3,
        "counts": counts, "cz_per_copy": counts.get("cz", 0) / copies,
        "measure": {"count": len(measures), "each_ns": measures[0][2] * dt * 1e9,
                    "first_start_us": first_measure * dt * 1e6, "last_end_us": last_end * dt * 1e6,
                    "window_us": (last_end - first_measure) * dt * 1e6,
                    "union_active_us": union * dt * 1e6, "per_copy": per_copy,
                    "all_measure_time_sum_us": sum(m[2] for m in measures) * dt * 1e6},
        "used_qubits": len(used),
        "qubit_time_fraction": {"gate": sum(busy.values()) / (len(used) * total),
                                "delay": sum(delay.values()) / (len(used) * total)},
        "repetition_delay": {"default_us": backend.configuration().default_rep_delay if hasattr(backend.configuration(), "default_rep_delay") else None,
                             "range_us": getattr(backend.configuration(), "rep_delay_range", None)},
        "errors": {"zero_fidelity_gates": zero_fidelity_gates,
                   "log10_gate_fidelity_total": log_gate_fidelity / math.log(10),
                   "log10_gate_fidelity_per_copy": log_gate_fidelity / copies / math.log(10),
                   "median_readout_error": float(np.median(readout)),
                   "mean_readout_error": float(np.mean(readout)),
                   "all_15_bits_correct_per_copy": float(np.exp(np.log1p(-np.array(readout)).sum() / copies)),
                   "median_t1_us": float(np.median(list(t1.values()))) * 1e6,
                   "median_t2_us": float(np.median(list(t2.values()))) * 1e6,
                   "duration_over_median_t1": duration_s / float(np.median(list(t1.values()))),
                   "duration_over_median_t2": duration_s / float(np.median(list(t2.values())))},
    }
    output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
