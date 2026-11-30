#!/usr/bin/env python3
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

SAMPLES = 114
REPETITION_DELAY_MS = 0.25
SEEDS = range(8)


def connected_target(backend):
    from qiskit.transpiler import Target

    source = backend.target
    faulty = set()
    for name in source.operation_names:
        for qargs, value in source[name].items():
            if qargs and len(qargs) == 2 and value is not None and value.error is not None and value.error >= 1:
                faulty.add(tuple(sorted(qargs)))
    degree = {q: 0 for q in range(source.num_qubits)}
    for name in ("cz",):
        for qargs in source[name]:
            if tuple(sorted(qargs)) not in faulty:
                degree[qargs[0]] += 1
                degree[qargs[1]] += 1
    kept = [q for q in range(source.num_qubits) if degree[q] > 0]
    new_index = {q: i for i, q in enumerate(kept)}
    target = Target(num_qubits=len(kept), dt=source.dt)
    for name in source.operation_names:
        operation = source.operation_from_name(name)
        props = source[name]
        if set(props) == {None}:
            target.add_instruction(operation, name=name)
            continue
        mapped = {tuple(new_index[q] for q in qargs): value for qargs, value in props.items()
                  if tuple(sorted(qargs)) not in faulty and all(q in new_index for q in qargs)}
        target.add_instruction(operation, mapped, name=name)
    return target, kept


def run(job):
    from qiskit import transpile

    from breakdown_noise import build
    from common import load_aq2, load_fez

    copies, level, seed, drop_faulty = job
    backend, aq2 = load_fez(), load_aq2()
    target, physical = connected_target(backend) if drop_faulty else (backend.target, list(range(156)))
    started = time.monotonic()
    scheduled = transpile(build(copies, aq2), target=target, optimization_level=level,
                          seed_transpiler=seed, scheduling_method="asap")
    props = backend.properties()
    index = {q: i for i, q in enumerate(scheduled.qubits)}
    used, log_fidelity, faulty, readout = set(), 0.0, 0, []
    for item in scheduled.data:
        op = item.operation
        if op.name in ("delay", "barrier"):
            continue
        qubits = [physical[index[q]] for q in item.qubits]
        used.update(qubits)
        if op.name == "measure":
            readout.append(props.readout_error(qubits[0]))
        elif op.name in ("cz", "sx", "x"):
            error = props.gate_error(op.name, qubits)
            if error >= 1:
                faulty += 1
            else:
                log_fidelity += math.log(1 - error)
    t1 = sorted(props.t1(q) for q in used)
    duration_ms = int(scheduled.duration) * backend.dt * 1e3
    shots = math.ceil(SAMPLES / copies)
    return {"copies": copies, "level": level, "seed": seed, "drop_faulty": drop_faulty,
            "physical_qubits": len(used), "cz": int(scheduled.count_ops().get("cz", 0)),
            "cz_per_copy": scheduled.count_ops().get("cz", 0) / copies, "depth": scheduled.depth(),
            "duration_dt": int(scheduled.duration), "duration_ms": duration_ms, "shots": shots,
            "samples": shots * copies, "active_ms": shots * duration_ms,
            "active_with_rep_delay_ms": shots * (duration_ms + REPETITION_DELAY_MS),
            "log10_gate_fidelity_per_copy": log_fidelity / copies / math.log(10),
            "faulty_gates": faulty, "mean_readout_error": sum(readout) / len(readout),
            "duration_over_median_t1": duration_ms * 1e-3 / t1[len(t1) // 2],
            "transpile_s": time.monotonic() - started}


def main():
    output, workers = Path(sys.argv[1]), int(sys.argv[2])
    jobs = [(6, 2, 2, False)] + [(r, 2, s, True) for s in SEEDS for r in range(1, 10)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run, job): job for job in jobs}
        for future in as_completed(futures):
            job = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = {"copies": job[0], "level": job[1], "seed": job[2], "drop_faulty": job[3],
                       "error": type(exc).__name__ + ": " + str(exc)}
            with output.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
            print(json.dumps(row)[:140], flush=True)


if __name__ == "__main__":
    os.environ.setdefault("RAYON_NUM_THREADS", "3")
    main()
