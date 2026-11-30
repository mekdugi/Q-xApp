#!/usr/bin/env python3
import hashlib
import math
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

N, M = 4, 3
COUNT_BITS = math.ceil(math.log2(N + 1))
BAD_BITS = math.ceil(math.log2(M + 1))
MEASURED = 15
LAMBDA = 3.0
COPIES, SHOTS = 6, 22
SAMPLES = COPIES * SHOTS
POOL = 16
BASIS = ["cz", "rz", "sx", "x"]
METHOD = "quantum-template-v2-20q-caponly-AQk1-132x-pool16"

_SIGNS = np.array([[1, (-1) ** (x & 1), (-1) ** ((x & 1) + (x >> 1)), (-1) ** (x >> 1)] for x in range(4)],
                  dtype=float)
_TO_PHI = np.linalg.inv(_SIGNS)


def phi(rate, qual_lambda=LAMBDA):
    import dqna_ts as d
    w = d.v5_row_shift_weights(rate, qual_lambda)
    theta = np.zeros((N, 4))
    theta[:, :M] = 2.0 * np.arccos(np.sqrt(np.asarray(w, dtype=float)))
    return theta @ _TO_PHI.T


def _registers():
    from qiskit import QuantumRegister
    return QuantumRegister(8, "assign"), QuantumRegister(7, "aux"), QuantumRegister(3, "anc")


def _increment(qc, control, register, ancillas):
    for top in reversed(range(len(register))):
        controls = [control] + list(register[:top])
        if len(controls) <= 2:
            qc.mcx(controls, register[top])
        else:
            qc.mcx(controls, register[top], ancilla_qubits=list(ancillas)[:len(controls) - 2], mode="v-chain")


def _count_block(qc, assign, cell, count, flag):
    from qiskit.circuit.library import QFT, RCCXGate
    import dqna_ts as d
    n = len(count)
    qc.h(count)
    target = list(reversed(count))
    for u in range(N):
        d.cell_pattern_wrap(qc, assign, u, cell)
        qc.append(RCCXGate(), [assign[2 * u], assign[2 * u + 1], flag])
        for j in range(n):
            qc.cp(2 * math.pi * 2 ** j / 2 ** n, flag, target[j])
        qc.append(RCCXGate().inverse(), [assign[2 * u], assign[2 * u + 1], flag])
        d.cell_pattern_unwrap(qc, assign, u, cell)
    qc.append(QFT(n, do_swaps=False).inverse(), count)


def _feasibility(qc, assign, aux, anc, cap):
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import IntegerComparator
    count, bad, flag = [aux[0], aux[1], aux[2]], [aux[3], aux[4]][:BAD_BITS], aux[6]
    comparator = IntegerComparator(COUNT_BITS, cap + 1, geq=True)
    comparator_qubits = list(count) + [anc[0]] + list(anc[1:1 + comparator.num_qubits - COUNT_BITS - 1])
    for cell in range(M):
        block = QuantumCircuit(*qc.qregs)
        _count_block(block, assign, cell, count, flag)
        qc.compose(block, inplace=True)
        qc.compose(comparator, comparator_qubits, inplace=True)
        _increment(qc, anc[0], bad, [aux[5], flag])
        qc.compose(comparator.inverse(), comparator_qubits, inplace=True)
        qc.compose(block.inverse(), inplace=True)


def _gray_ucry(qc, target, x0, x1, angles):
    qc.ry(angles[0], target); qc.cx(x0, target)
    qc.ry(angles[1], target); qc.cx(x1, target)
    qc.ry(angles[2], target); qc.cx(x0, target)
    qc.ry(angles[3], target); qc.cx(x1, target)


def build_A(angles, cap=2):
    from qiskit import QuantumCircuit
    import dqna_ts as d
    assign, aux, anc = _registers()
    qc = QuantumCircuit(assign, aux, anc, name="A_template")
    for u in range(N):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    _feasibility(qc, assign, aux, anc, cap)
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(N):
        _gray_ucry(qc, cost[u], assign[2 * u], assign[2 * u + 1], angles[u])
    return qc


def _and_tree_mcx(qc, controls, target, spares):
    from qiskit.circuit.library import RC3XGate, RCCXGate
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


def _zero_flip(qc, controls, target, spares):
    for q in controls:
        qc.x(q)
    _and_tree_mcx(qc, list(controls), target, list(spares))
    for q in controls:
        qc.x(q)


def build_iteration(angles, k=1, cap=2):
    from qiskit import QuantumCircuit, QuantumRegister
    assign, aux, anc = _registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(angles, cap)
    a_qubits = list(assign) + list(aux) + list(anc)
    live = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]]
    spare = [aux[5], work[0]] + list(anc)
    qc.x(sf[0]); qc.h(sf[0])
    qc.compose(A, a_qubits, inplace=True)
    for _ in range(int(k)):
        _zero_flip(qc, live, sf[0], spare)
        qc.compose(A.inverse(), a_qubits, inplace=True)
        _zero_flip(qc, list(assign) + live, sf[0], spare)
        qc.compose(A, a_qubits, inplace=True)
    return qc


def _cache_path(k, cap):
    import qiskit
    root = Path(os.environ.get("QXAPP_TEMPLATE_CACHE") or (HERE / ".qxapp_template_cache"))
    src = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    return root / ("ts_template_k%d_cap%d_q%s_%s.qpy" % (k, cap, qiskit.__version__, src))


def template(k=1, cap=2):
    from qiskit import qpy, transpile
    from qiskit.circuit import ParameterVector
    path = _cache_path(k, cap)
    if path.exists():
        with path.open("rb") as f:
            circuit = qpy.load(f)[0]
        params = sorted(circuit.parameters, key=lambda p: p.index)
        return params, circuit
    vector = ParameterVector("phi", N * 4)
    logical = build_iteration([[vector[4 * u + j] for j in range(4)] for u in range(N)], k, cap)
    compiled = transpile(logical, basis_gates=BASIS, optimization_level=2, seed_transpiler=0)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp%d" % os.getpid())
        with tmp.open("wb") as f:
            qpy.dump(compiled, f)
        os.replace(tmp, path)
    except OSError:
        pass
    params = sorted(compiled.parameters, key=lambda p: p.index)
    return params, compiled


def template_stats(compiled):
    ops = compiled.count_ops()
    parameterized = sum(1 for it in compiled.data
                        if any(getattr(p, "parameters", None) for p in it.operation.params))
    return {"qubits": compiled.num_qubits, "cz": int(ops.get("cz", 0)), "depth": int(compiled.depth()),
            "input_dependent_gates": int(parameterized)}


def probabilities(circuit):
    try:
        from qiskit_aer import AerSimulator
        from qiskit import transpile
        run = circuit.copy()
        run.save_statevector()
        sim = AerSimulator(method="statevector", max_parallel_threads=int(os.environ.get("QXAPP_AER_THREADS", "8")))
        sv = np.asarray(sim.run(transpile(run, sim, optimization_level=0)).result().get_statevector())
        backend = "aer-statevector"
    except ImportError:
        from qiskit.quantum_info import Statevector
        sv = Statevector(circuit).data
        backend = "reference-statevector"
    p = np.abs(sv) ** 2
    return p / p.sum(), backend


def decode(label):
    a = [(label >> (2 * u)) & 3 for u in range(N)]
    return None if 3 in a else a


def feasible(assignment, cap):
    return assignment is not None and all(assignment.count(c) <= cap for c in range(M))


def solve(rate, cap=2, qual_lambda=LAMBDA, k=1, copies=COPIES, shots=SHOTS, pool_size=POOL, seed=None):
    rate = np.asarray(rate, dtype=float)
    t0 = time.perf_counter()
    params, compiled = template(k, cap)
    t1 = time.perf_counter()
    values = phi(rate, qual_lambda).ravel()
    bound = compiled.assign_parameters(dict(zip(params, [float(x) for x in values])))
    t2 = time.perf_counter()
    p, backend = probabilities(bound)
    label_p = np.bincount(np.arange(p.size) & 0xFF, weights=p, minlength=256)
    rng = np.random.default_rng(seed)
    samples = copies * shots
    outcomes = rng.choice(256, size=samples, p=label_p / label_p.sum())
    t3 = time.perf_counter()

    observed, accepted = [], 0
    for label in outcomes.tolist():
        a = decode(label)
        if not feasible(a, cap):
            continue
        accepted += 1
        if a not in observed:
            observed.append(a)
    if not observed:
        raise RuntimeError("no feasible outcome in %d samples" % samples)
    ranked = sorted((-float(sum(rate[u][a[u]] for u in range(N))), tuple(a)) for a in observed)
    pool = [list(a) for _, a in ranked[:pool_size]]
    best_score, best = -ranked[0][0], list(ranked[0][1])
    stats = template_stats(compiled)
    counters = {"samples": samples, "copies": copies, "shots_per_copy": shots, "accepted": accepted,
                "distinct_feasible": len(observed), "pool_filled": len(pool), "pool_size": pool_size, "amplification_rounds": k,
                "template_qubits": stats["qubits"], "template_cz": stats["cz"],
                "template_input_dependent_gates": stats["input_dependent_gates"],
                "template_load_ms": int(1000 * (t1 - t0)), "angle_update_ms": int(1000 * (t2 - t1)),
                "emulation_ms": int(1000 * (t3 - t2))}
    import dqna_capabilities as dcap
    caps = dcap.ts_qpu_template()
    result = {
        "assignment": [int(x) for x in best],
        "score": float(best_score),
        "feasible": True,
        "feasibility_prob": float(accepted / samples),
        "method": METHOD,
        "solver_family": caps["solver_family"],
        "oracle_type": caps["oracle_type"],
        "formal_aa": caps["formal_aa"],
        "constraint_mode": caps["constraint_mode"],
        "selection_mode": caps["selection_mode"],
        "backend": backend,
        "pool": [[int(x) for x in a] for a in pool],
        "counters": counters,
        "elapsed_ms": 0,
    }
    return result, counters


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-per-cell", type=int, default=2)
    parser.add_argument("--qual-lambda", type=float, default=LAMBDA)
    parser.add_argument("--copies", type=int, default=COPIES)
    parser.add_argument("--shots", type=int, default=SHOTS)
    parser.add_argument("--pool-size", type=int, default=POOL)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        rate = np.array(data["sinr"], dtype=float)
    except (ValueError, KeyError, TypeError) as error:
        sys.stderr.write("[qxapp_ts_template] invalid input: %s\n" % error)
        sys.exit(1)
    if rate.shape != (N, M) or not np.all(np.isfinite(rate)) or np.any(rate < 0):
        sys.stderr.write("[qxapp_ts_template] expected a nonnegative %dx%d matrix\n" % (N, M))
        sys.exit(1)
    if not 1 <= args.max_per_cell <= N or M * args.max_per_cell < N:
        sys.stderr.write("[qxapp_ts_template] invalid --max-per-cell\n")
        sys.exit(1)
    t0 = time.time()
    try:
        result, _ = solve(rate, args.max_per_cell, args.qual_lambda, 1, args.copies, args.shots, args.pool_size,
                          args.seed)
    except RuntimeError as error:
        sys.stderr.write("[qxapp_ts_template] no accepted candidate: %s\n" % error)
        sys.exit(1)
    result["elapsed_ms"] = int(1000 * (time.time() - t0))
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
