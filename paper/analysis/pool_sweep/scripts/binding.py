#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gc
import statistics
import sys
import time

import numpy as np

import sweep_common as rc
import param_circuit as t8

from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Parameter, ParameterExpression, ParameterVector
from qiskit.converters import circuit_to_dag
from qiskit.quantum_info import Statevector
from qiskit.transpiler import generate_preset_pass_manager

RATE, CAP, LAMBDA, K_ITER = t8.RATE, t8.CAP, t8.LAMBDA, t8.K_ITER
WARM = 3
PRODUCT_TOL = 1e-12
I2 = np.eye(2, dtype=complex)


def bench(fn, reps, warm=WARM, setup=None, inspect=None, gc_off=False):
    for _ in range(warm):
        fn(setup() if setup else None)
    samples, seen = [], []
    for _ in range(reps):
        arg = setup() if setup else None
        if gc_off:
            gc.collect()
            gc.disable()
        t0 = time.perf_counter_ns()
        out = fn(arg)
        samples.append(time.perf_counter_ns() - t0)
        if gc_off:
            gc.enable()
        if inspect:
            seen.append(inspect(out))
    ms = [s / 1e6 for s in samples]
    res = {"median_ms": statistics.median(ms), "p95_ms": float(np.percentile(ms, 95)), "min_ms": min(ms),
           "max_ms": max(ms), "mean_ms": statistics.fmean(ms), "reps": reps, "warmups": warm, "samples_ms": ms}
    if inspect:
        res["per_rep_check"] = seen
    return res


def short(b):
    return {k: v for k, v in b.items() if k not in ("samples_ms", "per_rep_check")}


def n_param_gates(circ):
    return sum(1 for ins in circ.data if any(isinstance(p, ParameterExpression) for p in ins.operation.params))


def facts(circ, backend):
    ops = circ.count_ops()
    d = {"num_qubits": circ.num_qubits, "instructions": len(circ.data), "cz": int(ops.get("cz", 0)),
         "delay": int(ops.get("delay", 0)), "depth": circ.depth(), "parameters": len(circ.parameters),
         "parameterized_gates": n_param_gates(circ), "count_ops": {k: int(v) for k, v in ops.items()}}
    if circ.duration is not None:
        d["duration_dt"] = int(circ.duration)
        d["duration_ms"] = int(circ.duration) * backend.dt * 1000
    else:
        d["duration_dt"] = None
    return d


def same_instructions(a, b, tol=0.0):
    if len(a.data) != len(b.data):
        return {"equal": False, "reason": f"length {len(a.data)} vs {len(b.data)}"}
    fa, fb = a.find_bit, b.find_bit
    max_param_diff = 0.0
    for k, (x, y) in enumerate(zip(a.data, b.data)):
        if x.operation.name != y.operation.name \
                or [fa(q).index for q in x.qubits] != [fb(q).index for q in y.qubits] \
                or [fa(c).index for c in x.clbits] != [fb(c).index for c in y.clbits] \
                or len(x.operation.params) != len(y.operation.params):
            return {"equal": False, "reason": f"instruction {k}: {x.operation.name} vs {y.operation.name}"}
        for p, q in zip(x.operation.params, y.operation.params):
            if isinstance(p, ParameterExpression) or isinstance(q, ParameterExpression):
                if p != q:
                    return {"equal": False, "reason": f"instruction {k} param {p} vs {q}"}
                continue
            diff = abs(float(p) - float(q))
            max_param_diff = max(max_param_diff, diff)
            if diff > tol:
                return {"equal": False, "reason": f"instruction {k} param {p} vs {q}"}
    return {"equal": True, "instructions": len(a.data), "max_param_abs_diff": max_param_diff,
            "global_phase_equal": bool(a.global_phase == b.global_phase)
            if isinstance(a.global_phase, ParameterExpression) or isinstance(b.global_phase, ParameterExpression)
            else abs(float(a.global_phase) - float(b.global_phase)) < 1e-12}


class DynSim:
    def __init__(self):
        self.state = np.ones((), dtype=complex)
        self.live = []
        self.pending = {}
        self.max_live = 0
        self.discarded = 0.0
        self.discarded_max = 0.0
        self.projections = 0

    def _add(self, q):
        new = np.zeros((2,) + self.state.shape, dtype=complex)
        new[0] = self.state
        self.state = new
        self.live.insert(0, q)
        self.max_live = max(self.max_live, len(self.live))

    def _apply1(self, q, u):
        ax = self.live.index(q)
        self.state = np.tensordot(u, self.state, axes=([1], [ax]))
        self.live.pop(ax)
        self.live.insert(0, q)

    def _flush(self, q):
        if q not in self.live:
            self._add(q)
        u = self.pending.pop(q, None)
        if u is not None:
            self._apply1(q, u)

    def gate1(self, q, u):
        self.pending[q] = u @ self.pending.get(q, I2)

    def cz(self, a, b):
        self._flush(a)
        self._flush(b)
        idx = [slice(None)] * len(self.live)
        idx[self.live.index(a)] = 1
        idx[self.live.index(b)] = 1
        self.state[tuple(idx)] *= -1
        for q in (a, b):
            self._try_drop(q)

    def _try_drop(self, q):
        ax = self.live.index(q)
        moved = np.moveaxis(self.state, ax, 0)
        m = moved.reshape(2, -1)
        w, v = np.linalg.eigh(m @ m.conj().T)
        if w[0] > PRODUCT_TOL:
            return
        phi = v[:, 1]
        rest = (phi.conj() @ m).reshape(moved.shape[1:])
        self.state = rest / np.linalg.norm(rest)
        self.live.pop(ax)
        lost = float(max(w[0], 0.0))
        self.discarded += lost
        self.discarded_max = max(self.discarded_max, lost)
        self.projections += 1
        self.pending[q] = np.array([[phi[0], -np.conj(phi[1])], [phi[1], np.conj(phi[0])]], dtype=complex)

    def marginal(self, qubits):
        for q in qubits:
            self._flush(q)
        p = np.abs(self.state) ** 2
        keep = [self.live.index(q) for q in qubits]
        others = tuple(i for i in range(len(self.live)) if i not in keep)
        if others:
            p = p.sum(axis=others)
        remaining = [i for i in range(len(self.live)) if i in keep]
        order = [remaining.index(self.live.index(q)) for q in reversed(qubits)]
        return np.transpose(p, order).reshape(-1)


def measured_distribution(circ):
    sim = DynSim()
    measured = {}
    find = circ.find_bit
    for ins in circ.data:
        name = ins.operation.name
        if name in ("delay", "barrier"):
            continue
        qs = [find(q).index for q in ins.qubits]
        if any(q in measured.values() for q in qs):
            raise RuntimeError("operation after measurement on a measured qubit")
        if name == "measure":
            measured[find(ins.clbits[0]).index] = qs[0]
        elif name == "cz":
            sim.cz(*qs)
        elif len(qs) == 1:
            sim.gate1(qs[0], np.asarray(ins.operation.to_matrix(), dtype=complex))
        else:
            raise RuntimeError("unsupported operation " + name)
    qubits = [measured[j] for j in range(len(measured))]
    dist = sim.marginal(qubits)
    return dist, {"measured_physical_qubits": qubits, "max_qubits_in_state": sim.max_live,
                  "product_projections": sim.projections, "discarded_weight_total": sim.discarded,
                  "discarded_weight_max": sim.discarded_max}


def tvd(p, q):
    return float(0.5 * np.abs(np.asarray(p) - np.asarray(q)).sum())


def simulator_selftest():
    rng = np.random.default_rng(20261030)
    qc = QuantumCircuit(12, 5)
    for _ in range(600):
        kind = rng.integers(4)
        a, b = (int(x) for x in rng.choice(12, 2, replace=False))
        if kind == 0:
            qc.rz(float(rng.normal()), a)
        elif kind == 1:
            qc.sx(a)
        elif kind == 2:
            qc.x(a)
        else:
            qc.cz(a, b)
    mq = [7, 2, 11, 0, 5]
    ref = Statevector(qc).probabilities(qargs=mq)
    qc.measure(mq, range(5))
    dist, st = measured_distribution(qc)
    return {"circuit": "random 12-qubit rz/sx/x/cz, 600 gates, 5 measured (rng 20261030)",
            "tvd_vs_qiskit_statevector": tvd(dist, ref), **st}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=50, help="timed reps for paths (i)-(iii) and the scaling probe")
    ap.add_argument("--reps-transpile", type=int, default=30, help="timed reps for path (iv)")
    ap.add_argument("--out", default=str(rc.RESULTS / "binding.json"))
    args = ap.parse_args()
    t_start = time.time()
    log = lambda s: print(f"[{time.time() - t_start:7.1f}s] {s}", flush=True)

    dq = rc.load_module("dqna_ts_archived", t8.ARCHIVED_SOLVER)
    backend = t8.fez_common.load_fez()
    th = t8.angles(dq, RATE)
    vals = [float(x) for x in th.flat]

    params = [[Parameter(f"theta_{u}_{c}") for c in range(dq.N_CELL)] for u in range(dq.N_UE)]
    flat = [p for row in params for p in row]
    pv = ParameterVector("theta", dq.N_UE * dq.N_CELL)
    pv_rows = [[pv[u * dq.N_CELL + c] for c in range(dq.N_CELL)] for u in range(dq.N_UE)]

    def with_measure(circ):
        c = QuantumCircuit(17, 15)
        c.compose(circ, qubits=range(17), inplace=True)
        c.measure(range(15), range(15))
        return c

    param_circuit = t8.build_iteration_param(dq, t8.build_A_param(dq, params), K_ITER)
    pv_circuit = t8.build_iteration_param(dq, t8.build_A_param(dq, pv_rows), K_ITER)
    c_param, c_pv = with_measure(param_circuit), with_measure(pv_circuit)

    def dict_i():
        return {flat[i]: vals[i] for i in range(12)}

    original = dq.v5_build_iteration_circuit(RATE, CAP, LAMBDA, K_ITER)
    ref = Statevector.from_instruction(original).probabilities(qargs=range(15))
    ref_bound = Statevector.from_instruction(param_circuit.assign_parameters(dict_i())).probabilities(qargs=range(15))
    log(f"logical reference ready; TVD(original numeric, bound parameterised) = {tvd(ref, ref_bound):.2e}")
    selftest = simulator_selftest()
    log(f"simulator self-test TVD {selftest['tvd_vs_qiskit_statevector']:.2e}")

    one_time = {}

    def timed_transpile(label, fn):
        t0 = time.perf_counter_ns()
        out = fn()
        one_time[label] = (time.perf_counter_ns() - t0) / 1e6
        log(f"one-time {label}: {one_time[label] / 1000:.1f} s")
        return out

    tq_i = timed_transpile("i_fez_transpile_asap_parameter", lambda: transpile(
        c_param, backend, optimization_level=2, seed_transpiler=2, scheduling_method="asap"))
    tq_ii = timed_transpile("ii_fez_transpile_asap_parametervector", lambda: transpile(
        c_pv, backend, optimization_level=2, seed_transpiler=2, scheduling_method="asap"))
    tu_iii = timed_transpile("iii_fez_transpile_no_scheduling", lambda: transpile(
        c_param, backend, optimization_level=2, seed_transpiler=2))
    sched_pm = generate_preset_pass_manager(optimization_level=2, backend=backend, seed_transpiler=2,
                                            scheduling_method="asap").scheduling
    sched_passes = [type(t).__name__ for t in sched_pm.to_flow_controller().tasks]
    basis = ["rz", "sx", "x", "cz"]
    t_logical = timed_transpile("probe_logical_basis_transpile", lambda: transpile(
        param_circuit, basis_gates=basis, optimization_level=2, seed_transpiler=2))
    fact = {"i_template": facts(tq_i, backend), "ii_template": facts(tq_ii, backend),
            "iii_template_unscheduled": facts(tu_iii, backend), "probe_logical_basis": facts(t_logical, backend)}
    log(f"templates: i cz {fact['i_template']['cz']} dur {fact['i_template']['duration_dt']} pgates "
        f"{fact['i_template']['parameterized_gates']}; ii cz {fact['ii_template']['cz']} dur "
        f"{fact['ii_template']['duration_dt']}; iii cz {fact['iii_template_unscheduled']['cz']} pgates "
        f"{fact['iii_template_unscheduled']['parameterized_gates']}")

    path_i = bench(lambda _: tq_i.assign_parameters({flat[i]: vals[i] for i in range(12)}), args.reps)
    path_i_gc = bench(lambda _: tq_i.assign_parameters({flat[i]: vals[i] for i in range(12)}), args.reps, gc_off=True)
    bound_i = tq_i.assign_parameters(dict_i())
    log(f"(i) median {path_i['median_ms']:.2f} ms p95 {path_i['p95_ms']:.2f}; "
        f"gc collected+disabled per rep: median {path_i_gc['median_ms']:.2f} "
        f"p95 {path_i_gc['p95_ms']:.2f}")

    copy_ii = bench(lambda _: tq_ii.copy(), args.reps)
    path_ii = bench(lambda t: t.assign_parameters({pv: vals}, inplace=True), args.reps, setup=tq_ii.copy)
    path_ii_elem = bench(lambda t: t.assign_parameters({pv[i]: vals[i] for i in range(12)}, inplace=True),
                         args.reps, setup=tq_ii.copy)
    path_ii_on_i = bench(lambda t: t.assign_parameters({flat[i]: vals[i] for i in range(12)}, inplace=True),
                         args.reps, setup=tq_i.copy)
    bound_ii = tq_ii.copy()
    bound_ii.assign_parameters({pv: vals}, inplace=True)
    log(f"(ii) inplace {{pv: list}} median {path_ii['median_ms']:.3f} ms p95 {path_ii['p95_ms']:.3f}; "
        f"elementwise {path_ii_elem['median_ms']:.3f}; inplace on (i) template {path_ii_on_i['median_ms']:.3f}; "
        f"template copy {copy_ii['median_ms']:.2f} ms")

    def schedule(bound):
        out = sched_pm.run(bound)
        out._layout = tu_iii.layout
        return out

    path_iii = bench(lambda _: schedule(tu_iii.assign_parameters({flat[i]: vals[i] for i in range(12)})), args.reps)
    iii_bind = bench(lambda _: tu_iii.assign_parameters({flat[i]: vals[i] for i in range(12)}), args.reps)
    iii_bind_inplace = bench(lambda t: t.assign_parameters({flat[i]: vals[i] for i in range(12)}, inplace=True),
                             args.reps, setup=tu_iii.copy)
    pre_bound = tu_iii.assign_parameters(dict_i())
    iii_sched = bench(lambda _: schedule(pre_bound), args.reps)
    bound_iii = schedule(tu_iii.assign_parameters(dict_i()))
    iii_vs_i = same_instructions(bound_iii, bound_i)
    if not iii_vs_i["equal"]:
        iii_vs_i["dag_equal_fallback"] = bool(circuit_to_dag(bound_iii) == circuit_to_dag(bound_i))
    no_delay_i = tq_i.copy_empty_like()
    for ins in tq_i.data:
        if ins.operation.name != "delay":
            no_delay_i.append(ins)
    iii_unsched_vs_i_nodelay = same_instructions(tu_iii, no_delay_i)
    log(f"(iii) bind+schedule median {path_iii['median_ms']:.1f} ms (bind {iii_bind['median_ms']:.1f}, inplace bind "
        f"{iii_bind_inplace['median_ms']:.3f}, schedule {iii_sched['median_ms']:.1f}); equal to (i) bound: {iii_vs_i}")

    probe = {}
    for label, circ in (("logical_basis_transpile", t_logical), ("fez_unscheduled_iii", tu_iii),
                        ("fez_scheduled_i", tq_i)):
        cp = bench(lambda _, c=circ: c.copy(), args.reps)
        bc = bench(lambda _, c=circ: c.assign_parameters({flat[i]: vals[i] for i in range(12)}), args.reps)
        bi = bench(lambda t: t.assign_parameters({flat[i]: vals[i] for i in range(12)}, inplace=True),
                   args.reps, setup=circ.copy)
        f = facts(circ, backend)
        probe[label] = {"instructions": f["instructions"], "num_qubits": f["num_qubits"],
                        "parameterized_gates": f["parameterized_gates"], "copy": short(cp),
                        "assign_copy": short(bc), "assign_inplace": short(bi),
                        "assign_copy_us_per_parameterized_gate": bc["median_ms"] * 1000 / f["parameterized_gates"],
                        "assign_inplace_us_per_parameterized_gate": bi["median_ms"] * 1000 / f["parameterized_gates"],
                        "assign_copy_us_per_instruction": bc["median_ms"] * 1000 / f["instructions"],
                        "copy_us_per_instruction": cp["median_ms"] * 1000 / f["instructions"]}
        log(f"probe {label}: instr {f['instructions']} pgates {f['parameterized_gates']} copy {cp['median_ms']:.2f} "
            f"assign(copy) {bc['median_ms']:.2f} assign(inplace) {bi['median_ms']:.3f} ms")

    concat = {}
    for n in (1, 2, 4, 8):
        circ = t_logical.copy_empty_like()
        for _ in range(n):
            circ.compose(t_logical, inplace=True)
        bc = bench(lambda _, c=circ: c.assign_parameters({flat[i]: vals[i] for i in range(12)}), args.reps)
        bi = bench(lambda t: t.assign_parameters({flat[i]: vals[i] for i in range(12)}, inplace=True),
                   args.reps, setup=circ.copy)
        pg = n_param_gates(circ)
        concat[str(n)] = {"instructions": len(circ.data), "parameterized_gates": pg, "assign_copy": short(bc),
                          "assign_inplace": short(bi),
                          "assign_inplace_us_per_parameterized_gate": bi["median_ms"] * 1000 / pg,
                          "assign_copy_us_per_parameterized_gate": bc["median_ms"] * 1000 / pg}
        log(f"concat x{n}: instr {len(circ.data)} pgates {pg} assign(copy) {bc['median_ms']:.2f} "
            f"assign(inplace) {bi['median_ms']:.3f} ms")
        del circ
    probe["logical_basis_concatenated_n_times"] = {
        "construction": "logical-basis transpiled circuit composed n times on the same 17 qubits (parameterized gates = 120 n)",
        **concat}

    def check_iv(out):
        return {"cz": int(out.count_ops().get("cz", 0)), "duration_dt": int(out.duration), "depth": out.depth()}

    def run_iv(_):
        return transpile(c_param.assign_parameters({flat[i]: vals[i] for i in range(12)}), backend,
                         optimization_level=2, seed_transpiler=2, scheduling_method="asap")

    log(f"(iv) starting {WARM} warm-ups + {args.reps_transpile} reps of full Fez transpile")
    path_iv = bench(run_iv, args.reps_transpile, inspect=check_iv)
    distinct_iv = sorted({tuple(sorted(d.items())) for d in path_iv["per_rep_check"]})
    bound_iv = run_iv(None)
    log(f"(iv) median {path_iv['median_ms'] / 1000:.2f} s p95 {path_iv['p95_ms'] / 1000:.2f} s; distinct results "
        f"{distinct_iv}")

    correctness = {"method": ("dynamic-support exact statevector of the bound physical circuit (delays/barriers "
                              "skipped; a qubit joins the state at its first CZ and is projected out when its "
                              f"reduced-state minimum eigenvalue <= {PRODUCT_TOL:g}); 15-bit measured distribution "
                              "in clbit order vs the logical AQ^2 distribution (original numeric circuit, "
                              "Statevector, qubits 0-14); total variation distance"),
                   "simulator_selftest": selftest,
                   "logical_reference_tvd_original_vs_bound_parameterised": tvd(ref, ref_bound)}
    perturbed = dict_i()
    perturbed[flat[1]] = vals[1] + 0.1
    for label, circ in (("i", bound_i), ("ii", bound_ii), ("iii", bound_iii), ("iv", bound_iv),
                        ("negative_control_i_theta_0_1_plus_0.1", tq_i.assign_parameters(perturbed))):
        if circ.parameters:
            raise RuntimeError(f"path {label}: unbound parameters remain")
        dist, st = measured_distribution(circ)
        correctness[label] = {"tvd_vs_logical": tvd(dist, ref), "tvd_vs_path_i": None, **st}
        correctness[label]["_dist"] = dist
        log(f"correctness {label}: TVD {correctness[label]['tvd_vs_logical']:.3e}, max qubits "
            f"{st['max_qubits_in_state']}, discarded {st['discarded_weight_total']:.1e}")
    for label in ("i", "ii", "iii", "iv", "negative_control_i_theta_0_1_plus_0.1"):
        correctness[label]["tvd_vs_path_i"] = tvd(correctness[label]["_dist"], correctness["i"]["_dist"])
    for label in ("i", "ii", "iii", "iv", "negative_control_i_theta_0_1_plus_0.1"):
        correctness[label].pop("_dist")

    bound_facts = {"i": facts(bound_i, backend), "ii": facts(bound_ii, backend), "iii": facts(bound_iii, backend),
                   "iv": facts(bound_iv, backend)}
    pg_i = fact["i_template"]["parameterized_gates"]
    pg_iii = fact["iii_template_unscheduled"]["parameterized_gates"]

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": rc.environment(),
        "solver": {"path": str(t8.ARCHIVED_SOLVER), "sha256": rc.sha256_file(t8.ARCHIVED_SOLVER), "modified": False},
        "base_script": "scripts/param_circuit.py (imported unchanged: builders, angles, Fez snapshot loader)",
        "instance": "Round7 actual", "lambda": LAMBDA, "cap": CAP, "aa_iterations": K_ITER, "parameters": 12,
        "backend": "ibm_fez snapshot (fez/snapshot, FakeBackendV2), optimization_level=2, seed_transpiler=2, 1 copy (17 qubits, 15 measured)",
        "timing": {"clock": "time.perf_counter_ns", "warmups": WARM, "reps_paths_i_to_iii": args.reps,
                   "reps_path_iv": args.reps_transpile, "gc": "default (not disabled), as T8",
                   "angle_arithmetic": "excluded in (i)-(iii) as in T8 (d); T8 angle arithmetic median 9.4 us",
                   "machine_state": "run alone (no other Python jobs)"},
        "one_time_ms": one_time,
        "scheduling_stage_passes_iii": sched_passes,
        "templates": fact,
        "paths": {
            "i_t8_as_is": {"description": "Fez transpile (level 2, seed 2, ASAP) once; assign_parameters({Parameter: float}) returns a bound copy",
                           "bind": path_i, "bind_gc_collected_and_disabled_per_rep": short(path_i_gc),
                           "parameterized_gates_after_transpile": pg_i},
            "ii_parametervector_inplace": {"description": "ParameterVector('theta', 12); Fez transpile (level 2, seed 2, ASAP) once; template.copy() outside the timer; assign_parameters({pv: list}, inplace=True)",
                                           "bind": path_ii, "bind_elementwise_dict": short(path_ii_elem),
                                           "inplace_on_path_i_template_individual_parameters": short(path_ii_on_i),
                                           "template_copy_outside_timer": short(copy_ii),
                                           "parameterized_gates_after_transpile": fact["ii_template"]["parameterized_gates"],
                                           "template_vs_i": {k: (fact["ii_template"][k], fact["i_template"][k])
                                                             for k in ("cz", "duration_dt", "depth", "instructions")}},
            "iii_bind_then_asap_schedule": {"description": "Fez transpile (level 2, seed 2, no scheduling) once; per instance assign_parameters (copy) then the preset ASAP scheduling stage (layout re-attached)",
                                            "bind_plus_schedule": path_iii, "bind_only": short(iii_bind),
                                            "bind_inplace_only": short(iii_bind_inplace),
                                            "schedule_only": short(iii_sched),
                                            "parameterized_gates_after_transpile": pg_iii,
                                            "bound_scheduled_equals_path_i_bound": iii_vs_i,
                                            "unscheduled_template_equals_path_i_template_without_delays": iii_unsched_vs_i_nodelay,
                                            "duration_dt_iii_vs_i": (bound_facts["iii"]["duration_dt"], bound_facts["i"]["duration_dt"]),
                                            "cz_iii_vs_i": (bound_facts["iii"]["cz"], bound_facts["i"]["cz"])},
            "iv_bind_then_full_transpile": {"description": "assign_parameters on the logical circuit, then transpile(level 2, seed 2, ASAP) per instance",
                                            "bind_plus_transpile": short(path_iv), "samples_ms": path_iv["samples_ms"],
                                            "distinct_results_over_reps": [dict(d) for d in distinct_iv]},
        },
        "bound_circuits": bound_facts,
        "scaling_probe": probe,
        "binding_cost_per_parameterized_gate_us": {
            "i_assign_copy": path_i["median_ms"] * 1000 / pg_i,
            "ii_assign_inplace": path_ii["median_ms"] * 1000 / fact["ii_template"]["parameterized_gates"],
            "iii_assign_copy_unscheduled": iii_bind["median_ms"] * 1000 / pg_iii,
            "iii_assign_inplace_unscheduled": iii_bind_inplace["median_ms"] * 1000 / pg_iii},
        "correctness": correctness,
        "elapsed_seconds": time.time() - t_start,
    }
    rc.write_json(args.out, payload)
    log(f"wrote {args.out}")


if __name__ == "__main__":
    main()
