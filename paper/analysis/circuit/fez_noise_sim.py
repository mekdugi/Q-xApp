#!/usr/bin/env python3
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

NAMES = {"A": 0, "AQ": 1, "AQ2": 2}
MAX_ACTIVE_QUBITS = 19
QUBITS, MEASURED = 17, 15
MODES = {"full": (True, True, True), "gate": (False, True, False), "thermal": (True, False, False), "readout": (False, False, True)}


def physical_circuit(scheduled, physical, clbits):
    from qiskit import QuantumCircuit

    index = {q: i for i, q in enumerate(scheduled.qubits)}
    used = {index[q] for item in scheduled.data if item.operation.name not in ("delay", "barrier") for q in item.qubits}
    mapped = QuantumCircuit(156, clbits)
    for item in scheduled.data:
        qubits = [index[q] for q in item.qubits]
        if item.operation.name == "barrier" or not set(qubits) <= used:
            continue
        mapped.append(item.operation, [physical[q] for q in qubits], [scheduled.find_bit(c).index for c in item.clbits])
    return mapped, sorted(physical[q] for q in used)


def prepare(folder):
    from qiskit import QuantumCircuit, qpy, transpile

    from common import HERE as FEZ, load_fez, verify_inputs
    from r_tradeoff_sweep import connected_target

    verify_inputs()
    with open(FEZ / "inputs/qxapp_reference_circuit.qpy", "rb") as stream:
        initial, iteration = qpy.load(stream)
    target, physical = connected_target(load_fez())
    record = {}
    for name, rounds in NAMES.items():
        body = initial
        for _ in range(rounds):
            body = body.compose(iteration)
        circuit = QuantumCircuit(QUBITS, MEASURED)
        circuit.compose(body, qubits=range(QUBITS), inplace=True)
        circuit.measure(range(MEASURED), range(MEASURED))
        for seed in range(32):
            scheduled = transpile(circuit, target=target, optimization_level=2, seed_transpiler=seed, scheduling_method="asap")
            mapped, used = physical_circuit(scheduled, physical, MEASURED)
            if len(used) <= MAX_ACTIVE_QUBITS:
                break
        else:
            raise RuntimeError("No compact mapping found for " + name)
        with open(folder / (name + ".qpy"), "wb") as stream:
            qpy.dump(mapped, stream)
        record[name] = {"seed": seed, "physical_qubits": used, "cz": int(mapped.count_ops().get("cz", 0)),
                        "duration_us": int(scheduled.duration) * 4e-3, "instructions": len(mapped.data)}
        print(name, record[name], flush=True)
    (folder / "prepared.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def load(folder, name):
    from qiskit import qpy

    with open(folder / (name + ".qpy"), "rb") as stream:
        return qpy.load(stream)[0]


def noise_model(mode):
    from qiskit_aer.noise import NoiseModel

    from common import load_fez

    thermal, gate, readout = MODES[mode]
    return NoiseModel.from_backend(load_fez(), thermal_relaxation=thermal, gate_error=gate, readout_error=readout)


def batch(job):
    from qiskit_aer import AerSimulator

    folder, name, seed, shots, mode = job
    circuit = load(folder, name)
    simulator = AerSimulator(method="statevector", noise_model=noise_model(mode), max_parallel_threads=1)
    started = time.monotonic()
    result = simulator.run(circuit, shots=shots, seed_simulator=seed).result()
    if not result.success:
        raise RuntimeError(str(result.status))
    return {"name": name, "seed": seed, "shots": shots, "seconds": time.monotonic() - started,
            "counts": result.get_counts()}


def run(folder, name, workers, batches, shots, mode="full"):
    suffix = "" if mode == "full" else "_" + mode
    output = folder / (name + suffix + "_rows.jsonl")
    done = set()
    if output.exists():
        done = {json.loads(line)["seed"] for line in output.open(encoding="utf-8")}
    seeds = [20261110 + NAMES[name] * 1000000 + list(MODES).index(mode) * 100000 + i * shots for i in range(batches)]
    jobs = [(folder, name, seed, shots, mode) for seed in seeds if seed not in done]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(batch, job) for job in jobs]):
            with output.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(future.result()) + "\n")


def ideal(folder, shots):
    from qiskit_aer import AerSimulator

    for name in NAMES:
        result = AerSimulator(method="statevector", max_parallel_threads=8).run(load(folder, name), shots=shots, seed_simulator=7).result()
        (folder / (name + "_ideal.json")).write_text(json.dumps(result.get_counts()) + "\n", encoding="utf-8")
        print(name, "ideal done", flush=True)


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    target_folder = Path(sys.argv[2])
    target_folder.mkdir(exist_ok=True)
    if sys.argv[1] == "prepare":
        prepare(target_folder)
    elif sys.argv[1] == "ideal":
        ideal(target_folder, int(sys.argv[3]))
    else:
        run(target_folder, sys.argv[3], *map(int, sys.argv[4:7]), *sys.argv[7:8])
