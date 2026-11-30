#!/usr/bin/env python3
import argparse
import json
import sys
import time
import numpy as np
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.quantum_info import Statevector

N_UE = 4
N_CELL = 3
N_BITS_PER_UE = 2
N_ASSIGN = N_UE * N_BITS_PER_UE
N_AUX = 6
N_SF = 1
N_TOTAL = N_ASSIGN + N_AUX + N_SF

MAX_PER_CELL = 2
QUAL_LAMBDA = 4.0

SV_BACKEND = "reference"
AER_OPT_LEVEL = 0


def sv_from_circuit(qc, backend=None):
    b = backend if backend is not None else SV_BACKEND
    if b == "reference":
        return Statevector.from_instruction(qc)
    if b != "aer":
        raise ValueError("unknown statevector backend: %r" % (b,))
    from qiskit import transpile
    from qiskit_aer import AerSimulator
    sim = AerSimulator(method="statevector")
    c = qc.copy()
    c.save_statevector()
    tqc = transpile(c, sim, optimization_level=AER_OPT_LEVEL)
    result = sim.run(tqc, shots=None).result()
    return Statevector(result.data(0)["statevector"])


def cell_pattern_wrap(qc, assign, u, c):
    lo = assign[2 * u]
    hi = assign[2 * u + 1]
    if c == 0:
        qc.x(lo); qc.x(hi)
    elif c == 1:
        qc.x(hi)
    elif c == 2:
        qc.x(lo)
    else:
        raise ValueError("invalid cell %d" % c)


def cell_pattern_unwrap(qc, assign, u, c):
    cell_pattern_wrap(qc, assign, u, c)


def ctrl_inc_mod8(qc, ctrls, lo, mid, hi):
    qc.mcx(ctrls + [lo, mid], hi)
    qc.mcx(ctrls + [lo], mid)
    qc.mcx(ctrls, lo)


def ctrl_dec_mod8(qc, ctrls, lo, mid, hi):
    qc.mcx(ctrls, lo)
    qc.mcx(ctrls + [lo], mid)
    qc.mcx(ctrls + [lo, mid], hi)


def compute_cell_count(qc, assign, cnt, c):
    for u in range(N_UE):
        cell_pattern_wrap(qc, assign, u, c)
        ctrl_inc_mod8(qc, [assign[2*u], assign[2*u + 1]], cnt[0], cnt[1], cnt[2])
        cell_pattern_unwrap(qc, assign, u, c)


def uncompute_cell_count(qc, assign, cnt, c):
    for u in reversed(range(N_UE)):
        cell_pattern_wrap(qc, assign, u, c)
        ctrl_dec_mod8(qc, [assign[2*u], assign[2*u + 1]], cnt[0], cnt[1], cnt[2])
        cell_pattern_unwrap(qc, assign, u, c)


def _for_each_overcap_value(qc, cnt, cap, fn):
    for v in range(cap + 1, N_UE + 1):
        pat = [(v >> i) & 1 for i in range(3)]
        for i, p in enumerate(pat):
            if not p:
                qc.x(cnt[i])
        fn()
        for i, p in enumerate(pat):
            if not p:
                qc.x(cnt[i])


def bad_if_count_over_cap(qc, cnt, bad, cap):
    _for_each_overcap_value(qc, cnt, cap,
        lambda: ctrl_inc_mod8(qc, list(cnt), bad[0], bad[1], bad[2]))


def un_bad_if_count_over_cap(qc, cnt, bad, cap):
    _for_each_overcap_value(qc, cnt, cap,
        lambda: ctrl_dec_mod8(qc, list(cnt), bad[0], bad[1], bad[2]))


def bad_if_ue_invalid(qc, assign, bad, u):
    ctrl_inc_mod8(qc, [assign[2*u], assign[2*u + 1]], bad[0], bad[1], bad[2])


def un_bad_if_ue_invalid(qc, assign, bad, u):
    ctrl_dec_mod8(qc, [assign[2*u], assign[2*u + 1]], bad[0], bad[1], bad[2])


def feasibility_oracle(qc, assign, aux, sf, cap=None):
    if cap is None:
        cap = MAX_PER_CELL
    cnt = [aux[0], aux[1], aux[2]]
    bad = [aux[3], aux[4], aux[5]]

    for u in range(N_UE):
        bad_if_ue_invalid(qc, assign, bad, u)
    for c in range(N_CELL):
        compute_cell_count(qc, assign, cnt, c)
        bad_if_count_over_cap(qc, cnt, bad, cap)
        uncompute_cell_count(qc, assign, cnt, c)

    for q in bad:
        qc.x(q)
    qc.mcx(bad, sf)
    for q in bad:
        qc.x(q)

    for c in reversed(range(N_CELL)):
        compute_cell_count(qc, assign, cnt, c)
        un_bad_if_count_over_cap(qc, cnt, bad, cap)
        uncompute_cell_count(qc, assign, cnt, c)
    for u in reversed(range(N_UE)):
        un_bad_if_ue_invalid(qc, assign, bad, u)


def _quality_theta(r, max_rate):
    w_norm = float(np.exp(QUAL_LAMBDA * (min(max(r, 0.0), max_rate) - max_rate) / max_rate))
    return 2.0 * np.arccos(np.sqrt(w_norm))


def quality_oracle(qc, assign, cost, sf, rate):
    max_rate = float(np.max(rate)) if np.max(rate) > 0 else 1.0

    for u in range(N_UE):
        for c in range(N_CELL):
            theta = _quality_theta(float(rate[u][c]), max_rate)
            if theta == 0.0:
                continue
            cell_pattern_wrap(qc, assign, u, c)
            qc.mcry(theta, [assign[2*u], assign[2*u + 1]], cost[u])
            cell_pattern_unwrap(qc, assign, u, c)
        qc.mcry(np.pi, [assign[2*u], assign[2*u + 1]], cost[u])

    for q in cost:
        qc.x(q)
    qc.mcx(cost, sf)
    for q in cost:
        qc.x(q)

    for u in reversed(range(N_UE)):
        qc.mcry(-np.pi, [assign[2*u], assign[2*u + 1]], cost[u])
        for c in reversed(range(N_CELL)):
            theta = _quality_theta(float(rate[u][c]), max_rate)
            if theta == 0.0:
                continue
            cell_pattern_wrap(qc, assign, u, c)
            qc.mcry(-theta, [assign[2*u], assign[2*u + 1]], cost[u])
            cell_pattern_unwrap(qc, assign, u, c)


def diffuser(qc, assign):
    for q in assign:
        qc.h(q)
        qc.x(q)
    qc.h(assign[-1])
    qc.mcx(assign[:-1], assign[-1])
    qc.h(assign[-1])
    for q in assign:
        qc.x(q)
        qc.h(q)


def build_circuit(rate, feas_iter=1, qual_iter=1):
    assign = QuantumRegister(N_ASSIGN, 'assign')
    aux = QuantumRegister(N_AUX, 'aux')
    sf = QuantumRegister(N_SF, 'sf')
    qc = QuantumCircuit(assign, aux, sf)

    for q in assign:
        qc.h(q)
    qc.x(sf[0])
    qc.h(sf[0])

    cost = [aux[i] for i in range(4)]

    for _ in range(feas_iter):
        feasibility_oracle(qc, assign, aux, sf[0])
        diffuser(qc, assign)

    for _ in range(qual_iter):
        quality_oracle(qc, assign, cost, sf[0], rate)
        diffuser(qc, assign)

    return qc


def decode_bits_to_assignment(bits):
    result = []
    for u in range(N_UE):
        lo = bits[2 * u]
        hi = bits[2 * u + 1]
        cell = lo + 2 * hi
        result.append(cell if cell < N_CELL else -1)
    return result


def is_feasible(assignment):
    if -1 in assignment:
        return False
    counts = [0] * N_CELL
    for c in assignment:
        counts[c] += 1
    return all(n <= MAX_PER_CELL for n in counts)


def score(assignment, rate):
    if -1 in assignment:
        return -1.0
    return float(sum(rate[u][assignment[u]] for u in range(N_UE)))


def brute_force_best(rate):
    best, best_s = None, -1.0
    for a0 in range(N_CELL):
        for a1 in range(N_CELL):
            for a2 in range(N_CELL):
                for a3 in range(N_CELL):
                    a = [a0, a1, a2, a3]
                    if not is_feasible(a):
                        continue
                    s = score(a, rate)
                    if s > best_s:
                        best_s = s
                        best = a
    return best, best_s


def quantum_solve(rate, feas_iter=1, qual_iter=1, verbose=False):
    qc = build_circuit(rate, feas_iter, qual_iter)
    sv = sv_from_circuit(qc)
    probs = sv.probabilities()

    n_states_assign = 1 << N_ASSIGN
    assign_probs = np.zeros(n_states_assign)
    mask = n_states_assign - 1
    for idx, p in enumerate(probs):
        assign_probs[idx & mask] += p

    ranked = np.argsort(assign_probs)[::-1]
    best, best_s = None, -1.0
    if verbose:
        print("Top 8 assignment states:")
    for rank, idx in enumerate(ranked[:20]):
        bits = [(idx >> i) & 1 for i in range(N_ASSIGN)]
        assignment = decode_bits_to_assignment(bits)
        feas = is_feasible(assignment)
        s = score(assignment, rate) if feas else -1.0
        if verbose and rank < 8:
            print("  rank %d: p=%.4f assign=%s feasible=%s score=%.3f"
                  % (rank, assign_probs[idx], assignment, feas, s))
        if feas and s > best_s:
            best_s = s
            best = assignment

    feasible_total = sum(assign_probs[i] for i in range(n_states_assign)
                         if is_feasible(decode_bits_to_assignment(
                             [(i >> k) & 1 for k in range(N_ASSIGN)])))
    return best, best_s, feasible_total, qc


V5_N_AUX = 7
V5_THETA3 = 2.0 * np.arcsin(1.0 / np.sqrt(3.0))
V5_METHOD = "quantum-fullA-17q-valid3-caponly-weightedAA-v5"


def v5_v3_prepare_ue(qc, lo, hi):
    qc.ry(V5_THETA3, hi)
    qc.x(hi)
    qc.ch(hi, lo)
    qc.x(hi)


def v5_build_V3():
    qc = QuantumCircuit(2, name='V3')
    v5_v3_prepare_ue(qc, 0, 1)
    return qc


def v5_row_shift_weights(rate, qual_lambda):
    r = np.asarray(rate, dtype=float)
    R = float(r.max()) if r.max() > 0 else 1.0
    m = r.max(axis=1)
    return np.exp(float(qual_lambda) * (r - m[:, None]) / R)


def v5_feasibility_compute(qc, assign, cnt, bad, cap):
    for u in range(N_UE):
        bad_if_ue_invalid(qc, assign, bad, u)
    for c in range(N_CELL):
        compute_cell_count(qc, assign, cnt, c)
        bad_if_count_over_cap(qc, cnt, bad, cap)
        uncompute_cell_count(qc, assign, cnt, c)


def v5_build_feasibility_block(cap=2):
    assign = QuantumRegister(N_ASSIGN, 'assign')
    aux = QuantumRegister(V5_N_AUX, 'aux')
    qc = QuantumCircuit(assign, aux, name='F_v5')
    v5_feasibility_compute(qc, list(assign), [aux[0], aux[1], aux[2]],
                           [aux[3], aux[4], aux[5]], cap)
    return qc


def v5_build_A(rate, cap=2, qual_lambda=3.0):
    assign = QuantumRegister(N_ASSIGN, 'assign')
    aux = QuantumRegister(V5_N_AUX, 'aux')
    qc = QuantumCircuit(assign, aux, name='A_v5')
    for u in range(N_UE):
        v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    v5_feasibility_compute(qc, list(assign), [aux[0], aux[1], aux[2]],
                           [aux[3], aux[4], aux[5]], cap)
    cost = [aux[0], aux[1], aux[2], aux[6]]
    w = v5_row_shift_weights(rate, qual_lambda)
    for u in range(N_UE):
        for c in range(N_CELL):
            theta = 2.0 * float(np.arccos(np.sqrt(float(w[u][c]))))
            if theta == 0.0:
                continue
            cell_pattern_wrap(qc, assign, u, c)
            qc.mcry(theta, [assign[2 * u], assign[2 * u + 1]], cost[u])
            cell_pattern_unwrap(qc, assign, u, c)
    return qc


def v5_zero_controlled_flip(qc, controls, target, work):
    for q in controls:
        qc.x(q)
    qc.mcx(list(controls), target, ancilla_qubits=[work], mode='recursion')
    for q in controls:
        qc.x(q)


def v5_append_S_G(qc, aux, sf, work):
    v5_zero_controlled_flip(qc, list(aux), sf, work)


def v5_append_S_0(qc, assign, aux, sf, work):
    v5_zero_controlled_flip(qc, list(assign) + list(aux), sf, work)


def v5_build_iteration_circuit(rate, cap=2, qual_lambda=3.0, k=0):
    assign = QuantumRegister(N_ASSIGN, 'assign')
    aux = QuantumRegister(V5_N_AUX, 'aux')
    sf = QuantumRegister(1, 'sf')
    work = QuantumRegister(1, 'mcx_work')
    qc = QuantumCircuit(assign, aux, sf, work)
    A = v5_build_A(rate, cap, qual_lambda)
    A_gate = A.to_instruction(label='A')
    Adg_gate = A.inverse().to_instruction(label='Adg')
    a_qubits = list(assign) + list(aux)
    qc.x(sf[0])
    qc.h(sf[0])
    qc.append(A_gate, a_qubits)
    for _ in range(int(k)):
        v5_append_S_G(qc, list(aux), sf[0], work[0])
        qc.append(Adg_gate, a_qubits)
        v5_append_S_0(qc, list(assign), list(aux), sf[0], work[0])
        qc.append(A_gate, a_qubits)
    return qc


def v5_is_cap_feasible(assignment, cap):
    if -1 in assignment:
        return False
    counts = [0] * N_CELL
    for c in assignment:
        counts[c] += 1
    return all(n <= cap for n in counts)


def v5_analytic_reference(rate, cap=2, qual_lambda=3.0):
    w = v5_row_shift_weights(rate, qual_lambda)
    r = np.asarray(rate, dtype=float)
    total = 0.0
    F = 0
    dist = {}
    best, best_s = None, -1.0
    for a0 in range(N_CELL):
        for a1 in range(N_CELL):
            for a2 in range(N_CELL):
                for a3 in range(N_CELL):
                    a = (a0, a1, a2, a3)
                    if not v5_is_cap_feasible(list(a), cap):
                        continue
                    F += 1
                    W = float(w[0][a0] * w[1][a1] * w[2][a2] * w[3][a3])
                    total += W
                    dist[a] = W
                    s = float(sum(r[u][a[u]] for u in range(N_UE)))
                    if s > best_s + 1e-15:
                        best, best_s = a, s
    target = {a: W / total for a, W in dist.items()} if total > 0 else {}
    p_opt = target.get(best, 0.0)
    return {"a": total / 81.0, "sum_feasible_W": total, "F": F,
            "target_dist": target, "optimum": best, "optimum_score": best_s,
            "p_opt_given_success": p_opt}


V5_GAMMA = 6.0 / 5.0
V5_DEFAULTS = {"aa_mode": "adaptive", "qual_lambda": 3.0, "max_aa_iter": 8,
               "candidate_count": 20, "max_circuit_runs": 500,
               "max_oracle_calls": 4000, "max_per_cell": 2}


def v5_outcome_to_int(bitstring):
    return int(bitstring, 2)


class _V5Sampler:
    def __init__(self, rate, cap, qual_lambda, rng):
        self.rate, self.cap, self.lam, self.rng = rate, cap, qual_lambda, rng
        self._cache = {}
        self._q_circ = None

    def _one_q(self):
        if self._q_circ is None:
            A = v5_build_A(self.rate, self.cap, self.lam)
            assign = QuantumRegister(N_ASSIGN, 'assign')
            aux = QuantumRegister(V5_N_AUX, 'aux')
            sf = QuantumRegister(1, 'sf')
            work = QuantumRegister(1, 'mcx_work')
            qc = QuantumCircuit(assign, aux, sf, work)
            a_qubits = list(assign) + list(aux)
            v5_append_S_G(qc, list(aux), sf[0], work[0])
            qc.append(A.inverse().to_instruction(label='Adg'), a_qubits)
            v5_append_S_0(qc, list(assign), list(aux), sf[0], work[0])
            qc.append(A.to_instruction(label='A'), a_qubits)
            self._q_circ = qc
        return self._q_circ

    def _state(self, j):
        if j in self._cache:
            return self._cache[j]
        if 0 not in self._cache:
            self._cache[0] = sv_from_circuit(
                v5_build_iteration_circuit(self.rate, self.cap, self.lam, 0))
        jmax = max(self._cache)
        sv = self._cache[jmax]
        for jj in range(jmax + 1, j + 1):
            sv = sv.evolve(self._one_q())
            self._cache[jj] = sv
        return self._cache[j]

    _POOL = 64

    def one_shot(self, j):
        pool = getattr(self, "_pool", None)
        if pool is None:
            pool = self._pool = {}
        if not pool.get(j):
            sv = self._state(j)
            sv.seed(int(self.rng.integers(0, 2 ** 63 - 1)))
            pool[j] = list(sv.sample_memory(
                self._POOL, qargs=list(range(N_ASSIGN + V5_N_AUX))))
        return v5_outcome_to_int(pool[j].pop(0))


def v5_generate_candidates(rate, cap=2, qual_lambda=3.0, aa_mode="adaptive",
                           aa_iter=None, max_aa_iter=8, candidate_count=20,
                           max_circuit_runs=500, max_oracle_calls=4000,
                           seed=None, _sampler=None):
    rng = np.random.default_rng(seed)
    if _sampler is not None:
        sampler = _sampler
        sampler.rng = rng
        sampler._pool = {}
    else:
        sampler = _V5Sampler(np.asarray(rate, dtype=float), cap,
                             qual_lambda, rng)
    c = {"circuit_runs": 0, "measurements": 0, "q_iterations": 0,
         "oracle_calls": 0, "s0_calls": 0, "a_dagger_calls": 0,
         "a_forward_calls": 0, "accepted_shots": 0, "feasible_decoded": 0,
         "attempts": 0, "duplicate_accepted": 0}
    cand = {}

    def budget_ok(j):
        return (c["circuit_runs"] + 1 <= max_circuit_runs
                and c["oracle_calls"] + j <= max_oracle_calls)

    def run_once(j):
        c["circuit_runs"] += 1
        c["measurements"] += 1
        c["q_iterations"] += j
        c["oracle_calls"] += j
        c["s0_calls"] += j
        c["a_dagger_calls"] += j
        c["a_forward_calls"] += 1 + j
        x15 = sampler.one_shot(j)
        assign_idx = x15 & ((1 << N_ASSIGN) - 1)
        aux_v = x15 >> N_ASSIGN
        a = decode_bits_to_assignment(
            [(assign_idx >> i) & 1 for i in range(N_ASSIGN)])
        if v5_is_cap_feasible(a, cap):
            c["feasible_decoded"] += 1
        if aux_v != 0:
            return False
        c["accepted_shots"] += 1
        if not v5_is_cap_feasible(a, cap):
            raise RuntimeError(
                "accepted shot failed classical feasibility: %s" % a)
        if assign_idx in cand:
            c["duplicate_accepted"] += 1
        else:
            cand[assign_idx] = a
        return True

    while len(cand) < candidate_count:
        if aa_mode == "fixed":
            j = int(aa_iter)
            if not budget_ok(j):
                break
            c["attempts"] += 1
            run_once(j)
        else:
            m = 1.0
            started = False
            stop = False
            while True:
                j = int(rng.integers(0, max(1, int(np.ceil(m)))))
                if not budget_ok(j):
                    stop = True
                    break
                if not started:
                    c["attempts"] += 1
                    started = True
                if run_once(j):
                    break
                m = min(V5_GAMMA * m, float(max_aa_iter))
            if stop:
                break
    return cand, c


def v5_select_best(cand, rate):
    r = np.asarray(rate, dtype=float)
    ranked = sorted(
        ((-float(sum(r[u][a[u]] for u in range(N_UE))), tuple(a))
         for a in cand.values()))
    s, a = ranked[0]
    return list(a), -s


def v5_solve(rate, cap=2, qual_lambda=3.0, aa_mode="adaptive", aa_iter=None,
             max_aa_iter=8, candidate_count=20, max_circuit_runs=500,
             max_oracle_calls=4000, seed=None):
    cand, c = v5_generate_candidates(
        rate, cap, qual_lambda, aa_mode, aa_iter, max_aa_iter,
        candidate_count, max_circuit_runs, max_oracle_calls, seed)
    if not cand:
        raise RuntimeError(
            "no accepted candidate within budgets (runs=%d, oracle=%d)"
            % (c["circuit_runs"], c["oracle_calls"]))
    best, best_s = v5_select_best(cand, rate)
    fp = (c["feasible_decoded"] / c["measurements"]
          if c["measurements"] else 0.0)
    import dqna_capabilities as dcap
    caps = dcap.ts_weighted_aa_v5()
    result = {
        "assignment": [int(x) for x in best],
        "score": float(best_s),
        "feasible": True,
        "feasibility_prob": float(fp),
        "method": V5_METHOD,
        "solver_family": caps["solver_family"],
        "oracle_type": caps["oracle_type"],
        "formal_aa": caps["formal_aa"],
        "constraint_mode": caps["constraint_mode"],
        "selection_mode": caps["selection_mode"],
        "backend": dcap.backend_label(SV_BACKEND),
        "counters": {k: int(v) for k, v in c.items()},
        "elapsed_ms": 0,
    }
    return result, c


def main():
    global MAX_PER_CELL, QUAL_LAMBDA, SV_BACKEND
    parser = argparse.ArgumentParser()
    parser.add_argument('--brute', action='store_true',
                        help='Also run brute-force optimum and compare.')
    parser.add_argument('--verbose', action='store_true')
    parser.add_argument('--feas-iter', type=int, default=None)
    parser.add_argument('--qual-iter', type=int, default=None)
    parser.add_argument('--max-per-cell', type=int, default=None,
                        help='Per-cell UE cap (mirror of the xApp A1 policy).')
    parser.add_argument('--qual-lambda', type=float, default=None,
                        help='Exponential quality-encoding contrast.')
    parser.add_argument('--test', action='store_true',
                        help='Use builtin test cases instead of stdin.')
    parser.add_argument('--solver-mode', default=None,
                        choices=['legacy-two-stage', 'gated-heuristic',
                                 'weighted-aa', 'threshold-aa'])
    parser.add_argument('--constraint-mode', default=None,
                        choices=['unit-count', 'cap-only', 'weighted-prb'])
    parser.add_argument('--prb-demand', default=None,
                        help='JSON 4x3 integer matrix of PRB demands.')
    parser.add_argument('--cell-prb-budget', default=None,
                        help='JSON length-3 integer vector of PRB budgets.')
    parser.add_argument('--utility-threshold', type=float, default=None,
                        help='threshold-aa: external utility target tau '
                             '(SLA/policy value).')
    parser.add_argument('--utility-fractional-bits', type=int, default=None,
                        help='threshold-aa: fixed-point fractional bits for the '
                             'quantised utility/threshold (default 3).')
    parser.add_argument('--amplification-rounds', type=int, default=None)
    parser.add_argument('--max-amplification-rounds', type=int, default=None)
    parser.add_argument('--aa-mode', default=None,
                        choices=['adaptive', 'fixed',
                                 'calibrated', 'explicit'])
    parser.add_argument('--aa-iter', type=int, default=None,
                        help='v5 fixed mode: number of Q iterations.')
    parser.add_argument('--max-aa-iter', type=int, default=None)
    parser.add_argument('--candidate-count', type=int, default=None)
    parser.add_argument('--max-circuit-runs', type=int, default=None)
    parser.add_argument('--max-oracle-calls', type=int, default=None)
    parser.add_argument('--seed', type=int, default=None,
                        help='v5 sampling seed (reproducible candidates).')
    parser.add_argument('--legacy-two-stage', action='store_true',
                        help='run the preserved legacy v4.1 two-stage '
                             'solver instead of the v5 default.')
    parser.add_argument('--gated-iterations', type=int, default=None)
    parser.add_argument('--shots', type=int, default=None)
    parser.add_argument('--sampling-seed', type=int, default=None)
    parser.add_argument('--sv-backend', default=None,
                        choices=['aer', 'reference'],
                        help='Statevector execution engine (default: '
                             'reference = Statevector.from_instruction, '
                             'the canonical backend). "aer" is an opt-in '
                             'EXPERIMENTAL AerSimulator backend: equivalent '
                             'within 1e-12 but not bit-identical (exact-tie '
                             'order/tie-break picks may differ). Neutral '
                             'flag: usable with either argument family and '
                             'forwarded to the section-16 solver-mode path '
                             '(dqna_modes) as well.')
    parser.add_argument('--backend-mode', default=None,
                        choices=['statevector', 'shots'])
    args = parser.parse_args()

    try:
        prb_demand = json.loads(args.prb_demand) if args.prb_demand else None
        cell_prb_budget = (json.loads(args.cell_prb_budget)
                           if args.cell_prb_budget else None)
    except ValueError:
        sys.stderr.write("[dqna_ts] --prb-demand/--cell-prb-budget must be "
                         "valid JSON\n")
        sys.exit(1)
    s16_aa_mode = (args.aa_mode
                   if args.aa_mode in ('calibrated', 'explicit') else None)
    v5_aa_mode = (args.aa_mode
                  if args.aa_mode in ('adaptive', 'fixed') else None)
    new_cli = {
        "solver_mode": args.solver_mode,
        "constraint_mode": args.constraint_mode,
        "prb_demand": prb_demand,
        "cell_prb_budget": cell_prb_budget,
        "amplification_rounds": args.amplification_rounds,
        "max_amplification_rounds": args.max_amplification_rounds,
        "aa_mode": s16_aa_mode,
        "gated_iterations": args.gated_iterations,
        "shots": args.shots,
        "sampling_seed": args.sampling_seed,
        "backend_mode": args.backend_mode,
        "seed": None,
        "utility_threshold": args.utility_threshold,
        "utility_fractional_bits": args.utility_fractional_bits,
        "qual_lambda": args.qual_lambda,
        "max_per_cell": args.max_per_cell,
        "feas_iter": args.feas_iter,
        "qual_iter": args.qual_iter,
    }
    cli_has_new = any(new_cli[k] is not None for k in new_cli
                      if k not in ("qual_lambda", "max_per_cell",
                                   "feas_iter", "qual_iter"))
    cli_has_v5 = (args.legacy_two_stage or v5_aa_mode is not None
                  or any(v is not None for v in (
                      args.aa_iter, args.max_aa_iter, args.candidate_count,
                      args.max_circuit_runs, args.max_oracle_calls,
                      args.seed)))

    if args.max_per_cell is not None and not 1 <= args.max_per_cell <= N_UE:
        sys.stderr.write("[dqna_ts] --max-per-cell must be in [1, %d]\n" % N_UE)
        sys.exit(1)
    if args.qual_lambda is not None and (
            not np.isfinite(args.qual_lambda) or args.qual_lambda < 0.0):
        sys.stderr.write("[dqna_ts] --qual-lambda must be a finite "
                         "nonnegative value\n")
        sys.exit(1)
    MAX_PER_CELL = args.max_per_cell if args.max_per_cell is not None else 2
    QUAL_LAMBDA = args.qual_lambda if args.qual_lambda is not None else 4.0
    if args.sv_backend is not None:
        SV_BACKEND = args.sv_backend
    feas_iter = args.feas_iter if args.feas_iter is not None else 1
    qual_iter = args.qual_iter if args.qual_iter is not None else 1
    if args.test and (cli_has_new or cli_has_v5):
        sys.stderr.write("[dqna_ts] --test only runs the legacy builtin "
                         "cases; solver-mode/v5 flags are not accepted\n")
        sys.exit(1)

    if args.test:
        test_cases = [
            ('Round7 actual', [
                [17.01, 0.00, 1.19],
                [4.55,  0.00, 2.58],
                [0.00,  5.78, 1.80],
                [1.40,  0.00, 13.77]]),
            ('Uniform', [
                [1.0, 1.0, 1.0],
                [1.0, 1.0, 1.0],
                [1.0, 1.0, 1.0],
                [1.0, 1.0, 1.0]]),
            ('Strong preference', [
                [10.0, 1.0, 1.0],
                [10.0, 1.0, 1.0],
                [1.0, 10.0, 1.0],
                [1.0, 1.0, 10.0]]),
        ]
        for name, rate_list in test_cases:
            rate = np.array(rate_list)
            print("\n=== %s ===" % name)
            print("Rate matrix:")
            for u, row in enumerate(rate):
                print("  UE%d: %s" % (u, row.tolist()))

            t0 = time.time()
            best_q, score_q, feas_total, qc = quantum_solve(
                rate, feas_iter, qual_iter, args.verbose)
            t1 = time.time()
            print("\nQuantum result: assign=%s, score=%.3f, elapsed=%.0fms"
                  % (best_q, score_q, 1000 * (t1 - t0)))
            print("Feasibility probability mass: %.1f%%" % (100 * feas_total))
            print("Circuit depth: %d, #gates: %d"
                  % (qc.depth(), sum(qc.count_ops().values())))

            if args.brute:
                bf, bfs = brute_force_best(rate)
                print("Brute optimal:  assign=%s, score=%.3f" % (bf, bfs))
                ratio = (score_q / bfs * 100) if bfs > 0 else 0.0
                print("Ratio q/bf:     %.1f%%" % ratio)
        return

    try:
        data = json.load(sys.stdin)
    except ValueError as e:
        sys.stderr.write("[dqna_ts] stdin is not valid JSON: %s\n" % e)
        sys.exit(1)
    if not isinstance(data, dict):
        sys.stderr.write("[dqna_ts] stdin JSON must be an object\n")
        sys.exit(1)
    if "sinr" not in data:
        sys.stderr.write("[dqna_ts] stdin JSON is missing the 'sinr' key\n")
        sys.exit(1)
    try:
        rate = np.array(data['sinr'], dtype=float)
    except (TypeError, ValueError) as e:
        sys.stderr.write("[dqna_ts] 'sinr' is not a numeric matrix: %s\n" % e)
        sys.exit(1)
    if rate.shape != (N_UE, N_CELL):
        sys.stderr.write("[dqna_ts] expected a %dx%d matrix, got shape %s\n"
                         % (N_UE, N_CELL, rate.shape))
        sys.exit(1)
    if not np.all(np.isfinite(rate)) or np.any(rate < 0):
        sys.stderr.write("[dqna_ts] rate matrix has non-finite or negative entries\n")
        sys.exit(1)

    stdin_has_s16 = any(k in data for k in (
        "solver_mode", "constraint_mode", "prb_demand", "cell_prb_budget",
        "amplification_rounds", "max_amplification_rounds", "aa_mode",
        "gated_iterations", "shots", "sampling_seed", "backend_mode",
        "seed", "utility_threshold", "utility_fractional_bits"))
    if (cli_has_new or stdin_has_s16) and cli_has_v5:
        sys.stderr.write("[dqna_ts] section-16 solver-mode arguments and v5 "
                         "execution-mode arguments cannot be mixed\n")
        sys.exit(1)

    if cli_has_new or stdin_has_s16:
        import dqna_modes as dmod
        dmod.SV_BACKEND = SV_BACKEND
        dmod.AER_OPT_LEVEL = AER_OPT_LEVEL
        try:
            cfg = dmod.resolve_config(new_cli, data)
        except dmod.ConfigError as e:
            sys.stderr.write("[dqna_ts] %s\n" % e)
            sys.exit(1)
        if cfg["solver_mode"] == "legacy-two-stage":
            if cfg["feas_iter"] is not None:
                feas_iter = cfg["feas_iter"]
            if cfg["qual_iter"] is not None:
                qual_iter = cfg["qual_iter"]
            MAX_PER_CELL = cfg["params"]["cap"]
            QUAL_LAMBDA = cfg["qual_lambda"]
        else:
            t0 = time.time()
            try:
                result = dmod.run_from_config(cfg, rate)
            except dmod.ConfigError as e:
                sys.stderr.write("[dqna_ts] %s\n" % e)
                sys.exit(1)
            except (ValueError, RuntimeError) as e:
                sys.stderr.write("[dqna_ts] %s\n" % e)
                sys.exit(1)
            result["elapsed_ms"] = int(1000 * (time.time() - t0))
            json.dump(result, sys.stdout)
            sys.stdout.write("\n")
            return
    elif not args.legacy_two_stage:
        def _die(msg):
            sys.stderr.write("[dqna_ts] %s\n" % msg)
            sys.exit(1)

        if args.feas_iter not in (None, 0):
            _die("--feas-iter is a legacy-two-stage argument (nonzero "
                 "values are not accepted by the v5 solver)")
        aa_mode = v5_aa_mode or "adaptive"
        aa_iter = args.aa_iter
        if args.qual_iter is not None:
            if aa_mode != "fixed":
                _die("--qual-iter is only accepted as a deprecated alias "
                     "of --aa-iter in --aa-mode fixed")
            if aa_iter is not None and aa_iter != args.qual_iter:
                _die("conflicting --aa-iter=%d and deprecated --qual-iter"
                     "=%d" % (aa_iter, args.qual_iter))
            aa_iter = args.qual_iter
        if aa_mode == "fixed":
            if aa_iter is None or aa_iter < 0:
                _die("--aa-mode fixed requires --aa-iter K with K >= 0")
        elif aa_iter is not None:
            _die("--aa-iter requires --aa-mode fixed")
        v5_lambda = (args.qual_lambda if args.qual_lambda is not None
                     else V5_DEFAULTS["qual_lambda"])

        def _pos(name, val, default, minimum=1):
            if val is None:
                return default
            if val < minimum:
                _die("%s must be >= %d" % (name, minimum))
            return val

        max_aa_iter = _pos("--max-aa-iter", args.max_aa_iter,
                           V5_DEFAULTS["max_aa_iter"])
        candidate_count = _pos("--candidate-count", args.candidate_count,
                               V5_DEFAULTS["candidate_count"])
        max_circuit_runs = _pos("--max-circuit-runs", args.max_circuit_runs,
                                V5_DEFAULTS["max_circuit_runs"])
        max_oracle_calls = _pos("--max-oracle-calls", args.max_oracle_calls,
                                V5_DEFAULTS["max_oracle_calls"])
        if args.seed is not None and args.seed < 0:
            _die("--seed must be a nonnegative integer")
        if N_CELL * MAX_PER_CELL < N_UE:
            _die("structurally infeasible: N_CELL*cap = %d < N_UE = %d"
                 % (N_CELL * MAX_PER_CELL, N_UE))

        t0 = time.time()
        try:
            result, counters = v5_solve(
                rate, MAX_PER_CELL, v5_lambda, aa_mode, aa_iter,
                max_aa_iter, candidate_count, max_circuit_runs,
                max_oracle_calls, args.seed)
        except RuntimeError as e:
            sys.stderr.write("[dqna_ts] %s\n" % e)
            sys.exit(1)
        result["elapsed_ms"] = int(1000 * (time.time() - t0))
        if args.verbose:
            sys.stderr.write("[dqna_ts v5] counters: %s\n"
                             % json.dumps(counters, sort_keys=True))
        json.dump(result, sys.stdout)
        sys.stdout.write("\n")
        return

    if args.legacy_two_stage and (v5_aa_mode is not None or any(
            v is not None for v in (args.aa_iter, args.max_aa_iter,
                                    args.candidate_count,
                                    args.max_circuit_runs,
                                    args.max_oracle_calls, args.seed))):
        sys.stderr.write("[dqna_ts] --legacy-two-stage does not accept v5 "
                         "execution-mode arguments\n")
        sys.exit(1)

    t0 = time.time()
    best_q, score_q, feas_total, _ = quantum_solve(
        rate, feas_iter, qual_iter, False)
    elapsed_ms = int(1000 * (time.time() - t0))

    if best_q is None:
        sys.stderr.write("[dqna_ts] no feasible assignment found\n")
        sys.exit(1)

    result = {
        "assignment": [int(c) for c in best_q],
        "score": float(score_q),
        "feasible": True,
        "feasibility_prob": float(feas_total),
        "method": "quantum-2stage-15q-caponly-expenc-v41",
        "elapsed_ms": elapsed_ms,
    }
    json.dump(result, sys.stdout)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
