#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

import fez_noise_sim as base

NAME, SEEDS = "AQ", range(32)


def prepare(folder):
    from qiskit import QuantumCircuit, qpy, transpile

    from common import load_fez
    from r_tradeoff_sweep import connected_target
    from circuit_scalable_v2 import ROUND7, build_iteration

    target, physical = connected_target(load_fez())
    logical = build_iteration(ROUND7, 3.0, 1)
    circuit = QuantumCircuit(logical.num_qubits, base.MEASURED)
    circuit.compose(logical, inplace=True)
    circuit.measure(range(base.MEASURED), range(base.MEASURED))
    best = None
    for seed in SEEDS:
        scheduled = transpile(circuit, target=target, optimization_level=2, seed_transpiler=seed, scheduling_method="asap")
        mapped, used = base.physical_circuit(scheduled, physical, base.MEASURED)
        key = (len(used), int(mapped.count_ops().get("cz", 0)))
        print(seed, key, flush=True)
        if best is None or key < best[0]:
            best = (key, seed, scheduled, mapped, used)
    _, seed, scheduled, mapped, used = best
    with open(folder / (NAME + ".qpy"), "wb") as stream:
        qpy.dump(mapped, stream)
    record = {NAME: {"circuit": "circuit_scalable_v2 AQ, Round7, lambda 3", "seed": seed, "physical_qubits": used,
                     "cz": int(mapped.count_ops().get("cz", 0)), "duration_us": int(scheduled.duration) * 4e-3,
                     "instructions": len(mapped.data), "count_ops": dict(mapped.count_ops())}}
    print(record, flush=True)
    (folder / "prepared.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def ideal(folder, shots):
    from qiskit_aer import AerSimulator

    result = AerSimulator(method="statevector", max_parallel_threads=8).run(base.load(folder, NAME), shots=shots, seed_simulator=7).result()
    (folder / (NAME + "_ideal.json")).write_text(json.dumps(result.get_counts()) + "\n", encoding="utf-8")


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    folder = Path(sys.argv[2])
    folder.mkdir(exist_ok=True)
    if sys.argv[1] == "prepare":
        prepare(folder)
    elif sys.argv[1] == "ideal":
        ideal(folder, int(sys.argv[3]))
    else:
        base.run(folder, NAME, *map(int, sys.argv[3:6]), *sys.argv[6:7])
