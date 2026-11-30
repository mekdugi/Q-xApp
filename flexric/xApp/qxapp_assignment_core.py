#!/usr/bin/env python3
from dataclasses import dataclass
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

LAMBDA = 3.0
COPIES, SHOTS = 6, 22
SAMPLES = COPIES * SHOTS
POOL = 16
BASIS = ["cz", "rz", "sx", "x"]
METHOD = "quantum-template-v2-20q-caponly-AQk1-132x-pool16"

_SIGNS = np.array([[1, (-1) ** (x & 1), (-1) ** ((x & 1) + (x >> 1)), (-1) ** (x >> 1)] for x in range(4)],
                  dtype=float)
_TO_PHI = np.linalg.inv(_SIGNS)


@dataclass(frozen=True)
class Profile:
    name: str
    rows: int
    columns: int
    capacity: int
    strength: float
    row_weight_scale: float = 1.0

    @property
    def address_bits(self):
        return (self.columns - 1).bit_length()

    @property
    def labels(self):
        return 1 << self.address_bits

    @property
    def count_bits(self):
        return self.rows.bit_length()

    @property
    def bad_bits(self):
        return self.columns.bit_length()


TS = Profile("ts", 4, 3, 2, LAMBDA)
NES = Profile("nes", 4, 2, 2, 4.0)
# For two distinct DRBs, at most 12/16 labels are marked. A product
# scale of 1/3 bounds the initial marked mass by 1/4 for one reflection.
QOS = Profile("qos", 2, 4, 1, 4.0, row_weight_scale=1 / math.sqrt(3))
PROFILES = {p.name: p for p in (TS, NES, QOS)}


def phi(rate, qual_lambda=LAMBDA, row_weight_scale=1.0):
    import dqna_ts as d
    weights = row_weight_scale * d.v5_row_shift_weights(rate, qual_lambda)
    rows, columns = weights.shape
    if columns == 2:
        angles = 2.0 * np.arccos(np.sqrt(weights))
        return np.column_stack(((angles[:, 0] + angles[:, 1]) / 2,
                                (angles[:, 0] - angles[:, 1]) / 2))
    theta = np.zeros((rows, 4))
    theta[:, :columns] = 2.0 * np.arccos(np.sqrt(weights))
    return theta @ _TO_PHI.T


def _registers(profile):
    from qiskit import QuantumRegister
    return (QuantumRegister(profile.rows * profile.address_bits, "assign"),
            QuantumRegister(profile.count_bits + profile.bad_bits + 2, "aux"),
            QuantumRegister(profile.count_bits, "anc"))


def _layout(aux, profile):
    count = list(aux[:profile.count_bits])
    bad = list(aux[profile.count_bits:profile.count_bits + profile.bad_bits])
    spare, flag = aux[-2], aux[-1]
    # The count and match flag are clean when feasibility uncomputation ends.
    cost = (count + [flag])[:profile.rows]
    return count, bad, spare, flag, cost


def _address(assign, row, profile):
    start = row * profile.address_bits
    return list(assign[start:start + profile.address_bits])


def _increment(qc, control, register, ancillas):
    for top in reversed(range(len(register))):
        controls = [control] + list(register[:top])
        if len(controls) <= 2:
            qc.mcx(controls, register[top])
        else:
            qc.mcx(controls, register[top], ancilla_qubits=list(ancillas)[:len(controls) - 2], mode="v-chain")


def _count_block(qc, assign, cell, count, flag, profile):
    from qiskit.circuit.library import CXGate, QFT, RCCXGate
    n = len(count)
    qc.h(count)
    target = list(reversed(count))
    match = CXGate() if profile.address_bits == 1 else RCCXGate()
    for row in range(profile.rows):
        address = _address(assign, row, profile)
        negative = [q for bit, q in enumerate(address) if not (cell >> bit) & 1]
        for q in negative:
            qc.x(q)
        qc.append(match, address + [flag])
        for j in range(n):
            qc.cp(2 * math.pi * 2 ** j / 2 ** n, flag, target[j])
        qc.append(match.inverse(), address + [flag])
        for q in negative:
            qc.x(q)
    qc.append(QFT(n, do_swaps=False).inverse(), count)


def _feasibility(qc, assign, aux, anc, cap, profile):
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import IntegerComparator
    count, bad, spare, flag, _ = _layout(aux, profile)
    comparator = IntegerComparator(len(count), cap + 1, geq=True)
    comparator_qubits = count + list(anc[:comparator.num_qubits - len(count)])
    for cell in range(profile.columns):
        block = QuantumCircuit(*qc.qregs)
        _count_block(block, assign, cell, count, flag, profile)
        qc.compose(block, inplace=True)
        qc.compose(comparator, comparator_qubits, inplace=True)
        _increment(qc, anc[0], bad, [spare, flag])
        qc.compose(comparator.inverse(), comparator_qubits, inplace=True)
        qc.compose(block.inverse(), inplace=True)


def _gray_ucry(qc, target, address, angles):
    # The cycle closes on its starting address, including for one address bit.
    controls = [address[0]] * 2 if len(address) == 1 else address * 2
    for angle, control in zip(angles, controls):
        qc.ry(angle, target)
        qc.cx(control, target)


def build_A(angles, cap=None, profile=TS):
    from qiskit import QuantumCircuit
    import dqna_ts as d
    assign, aux, anc = _registers(profile)
    qc = QuantumCircuit(assign, aux, anc, name="A_template")
    for row in range(profile.rows):
        address = _address(assign, row, profile)
        if profile.columns == 3:
            d.v5_v3_prepare_ue(qc, *address)
        else:
            qc.h(address)
    cap = profile.capacity if cap is None else cap
    _feasibility(qc, assign, aux, anc, cap, profile)
    _, _, _, _, cost = _layout(aux, profile)
    for row, target in enumerate(cost):
        _gray_ucry(qc, target, _address(assign, row, profile), angles[row])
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


def build_iteration(angles, k=1, cap=None, profile=TS):
    from qiskit import QuantumCircuit, QuantumRegister
    assign, aux, anc = _registers(profile)
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(angles, cap, profile)
    a_qubits = list(assign) + list(aux) + list(anc)
    _, bad, scratch, _, cost = _layout(aux, profile)
    live = [q for q in aux if q in cost or q in bad]
    spare = [scratch, work[0]] + list(anc)
    qc.x(sf[0]); qc.h(sf[0])
    qc.compose(A, a_qubits, inplace=True)
    for _ in range(int(k)):
        _zero_flip(qc, live, sf[0], spare)
        qc.compose(A.inverse(), a_qubits, inplace=True)
        _zero_flip(qc, list(assign) + live, sf[0], spare)
        qc.compose(A, a_qubits, inplace=True)
    return qc


def _cache_path(k, cap, profile):
    import qiskit
    root = Path(os.environ.get("QXAPP_TEMPLATE_CACHE") or (HERE / ".qxapp_template_cache"))
    src = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    return root / f"{profile.name}_template_k{k}_cap{cap}_q{qiskit.__version__}_{src}.qpy"


def template(k=1, cap=None, profile=TS):
    from qiskit import qpy, transpile
    from qiskit.circuit import ParameterVector
    cap = profile.capacity if cap is None else cap
    path = _cache_path(k, cap, profile)
    if path.exists():
        with path.open("rb") as f:
            circuit = qpy.load(f)[0]
        params = sorted(circuit.parameters, key=lambda p: p.index)
        return params, circuit
    vector = ParameterVector("phi", profile.rows * profile.labels)
    angles = [list(vector[u * profile.labels:(u + 1) * profile.labels]) for u in range(profile.rows)]
    logical = build_iteration(angles, k, cap, profile)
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


def decode(label, profile=TS):
    mask = profile.labels - 1
    assignment = [(label >> (profile.address_bits * u)) & mask for u in range(profile.rows)]
    return assignment if max(assignment) < profile.columns else None


def feasible(assignment, cap, profile=TS):
    return assignment is not None and all(assignment.count(c) <= cap for c in range(profile.columns))


def assignment_probabilities(circuit, profile):
    p, backend = probabilities(circuit)
    labels = profile.labels ** profile.rows
    marginal = p.reshape(-1, labels).sum(axis=0)
    return marginal / marginal.sum(), backend


def rank_pool(rate, outcomes, cap, pool_size, profile):
    observed = set()
    accepted = 0
    for label in outcomes:
        assignment = decode(int(label), profile)
        if feasible(assignment, cap, profile):
            observed.add(tuple(assignment))
            accepted += 1
    if not observed:
        raise RuntimeError("no feasible outcome in %d samples" % len(outcomes))
    ranked = sorted((-sum(float(rate[u, a]) for u, a in enumerate(assignment)), assignment)
                    for assignment in observed)
    return [list(a) for _, a in ranked[:pool_size]], -ranked[0][0], accepted, len(observed)


def solve(rate, cap=None, qual_lambda=None, k=1, copies=COPIES, shots=SHOTS, pool_size=POOL, seed=None, profile=TS):
    cap = profile.capacity if cap is None else cap
    qual_lambda = profile.strength if qual_lambda is None else qual_lambda
    rate = np.asarray(rate, dtype=float)
    if rate.shape != (profile.rows, profile.columns) or not np.isfinite(rate).all() or (rate < 0).any():
        raise ValueError(f"expected a nonnegative finite {profile.rows}x{profile.columns} matrix")
    if not 1 <= cap <= profile.rows or cap * profile.columns < profile.rows or (profile == QOS and cap != 1):
        raise ValueError("invalid --max-per-cell")
    if not math.isfinite(qual_lambda) or qual_lambda < 0 or min(copies, shots, pool_size) < 1 or k < 0:
        raise ValueError("invalid solver parameters")
    t0 = time.perf_counter()
    params, compiled = template(k, cap, profile)
    t1 = time.perf_counter()
    values = phi(rate, qual_lambda, profile.row_weight_scale).ravel()
    bound = compiled.assign_parameters(dict(zip(params, values)))
    t2 = time.perf_counter()
    label_p, backend = assignment_probabilities(bound, profile)
    samples = copies * shots
    outcomes = np.random.default_rng(seed).choice(len(label_p), size=samples, p=label_p)
    t3 = time.perf_counter()
    pool, best_score, accepted, distinct = rank_pool(rate, outcomes, cap, pool_size, profile)
    best = pool[0]
    stats = template_stats(compiled)
    counters = {"samples": samples, "copies": copies, "shots_per_copy": shots, "accepted": accepted,
                "distinct_feasible": distinct, "pool_filled": len(pool), "pool_size": pool_size, "amplification_rounds": k,
                "template_qubits": stats["qubits"], "template_cz": stats["cz"],
                "template_input_dependent_gates": stats["input_dependent_gates"],
                "template_load_ms": int(1000 * (t1 - t0)), "angle_update_ms": int(1000 * (t2 - t1)),
                "emulation_ms": int(1000 * (t3 - t2))}
    import dqna_capabilities as dcap
    caps = dcap.make_capabilities("weighted-aa", "soft-cost", True,
                                  "distinct-drb" if profile == QOS else "cap-only",
                                  "classical-best-of-candidates")
    method = f"quantum-template-{profile.name}-AQk{k}-{samples}x-pool{pool_size}"
    if profile == TS and (k, samples, pool_size) == (1, SAMPLES, POOL):
        method = METHOD
    result = {
        "assignment": [int(x) for x in best],
        "score": float(best_score),
        "feasible": True,
        "feasibility_prob": float(accepted / samples),
        "method": method,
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


def main(default_profile="auto"):
    import argparse
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=["auto", *PROFILES], default=default_profile)
    parser.add_argument("--max-per-cell", type=int)
    parser.add_argument("--qual-lambda", type=float)
    parser.add_argument("--copies", type=int, default=COPIES)
    parser.add_argument("--shots", type=int, default=SHOTS)
    parser.add_argument("--pool-size", type=int, default=POOL)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        if args.profile == "auto":
            if "utility" in data:
                profile = QOS
            else:
                profile = NES if np.shape(data["sinr"]) == (NES.rows, NES.columns) else TS
        else:
            profile = PROFILES[args.profile]
        rate = data["utility" if profile == QOS else "sinr"]
        t0 = time.time()
        result, _ = solve(rate, args.max_per_cell, args.qual_lambda, 1, args.copies, args.shots,
                          args.pool_size, args.seed, profile)
    except (ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"[qxapp_template] invalid input: {error}\n")
    except RuntimeError as error:
        parser.exit(1, f"[qxapp_template] no accepted candidate: {error}\n")
    result["elapsed_ms"] = int(1000 * (time.time() - t0))
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
