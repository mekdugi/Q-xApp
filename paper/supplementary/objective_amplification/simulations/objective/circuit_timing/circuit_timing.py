#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
FEZ_DIR = BASE / "reproducibility" / "fez"
SOLVER_PATH = BASE / "reproducibility" / "solver_snapshot" / "flexric" / "xApp" / "dqna_ts.py"
SOLVER_SHA256 = "f494a86ea5965841bfd59c221d62e44feb1dc8571c36413164006f5980a98cbf"
CSV_PATH = HERE.parent / "assignment_probabilities.csv"
CSV_SHA256 = "958abe71a97ec307f2aa71530b28ef0825d71302ddf4c7f666b6522baba379ae"
sys.path.insert(0, str(FEZ_DIR))

RATE = np.array([[17.01, 0.00, 1.19], [4.55, 0.00, 2.58], [0.00, 5.78, 1.80], [1.40, 0.00, 13.77]])
CAP, LAMBDA, K_ITER = 2, 3.0, 2
LEVEL, SEED, SCHEDULING = 2, 2, "asap"
SENSITIVITY_SEEDS = tuple(range(10))
VARIANTS = ("constraint", "lambda0", "objective")
OPTIMUM_INDEX = 144
HIST_OBJECTIVE = {"duration_dt": 702408, "depth": 70909, "size": 154034, "cz": 33090}
TARGET_PROB = 0.95


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_solver():
    if sha256(SOLVER_PATH) != SOLVER_SHA256:
        raise ValueError("archived solver SHA-256 mismatch")
    spec = importlib.util.spec_from_file_location("dqna_ts_archived", SOLVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_constraint_only(s, cap=CAP, k=K_ITER):
    from qiskit import QuantumCircuit, QuantumRegister
    assign = QuantumRegister(8, "assign")
    aux = QuantumRegister(6, "aux")
    sf = QuantumRegister(1, "sf")
    work = QuantumRegister(1, "mcx_work")
    A = QuantumCircuit(assign, aux, name="A_constraint")
    for u in range(s.N_UE):
        s.v5_v3_prepare_ue(A, assign[2 * u], assign[2 * u + 1])
    s.v5_feasibility_compute(A, list(assign), list(aux[0:3]), list(aux[3:6]), cap)
    qc = QuantumCircuit(assign, aux, sf, work)
    a_gate, adg_gate = A.to_instruction(), A.inverse().to_instruction()
    a_qubits = list(assign) + list(aux)
    bad = list(aux[3:6])
    qc.x(sf[0])
    qc.h(sf[0])
    qc.append(a_gate, a_qubits)
    for _ in range(k):
        s.v5_zero_controlled_flip(qc, bad, sf[0], work[0])
        qc.append(adg_gate, a_qubits)
        s.v5_zero_controlled_flip(qc, list(assign) + bad, sf[0], work[0])
        qc.append(a_gate, a_qubits)
    return qc


def build_unitary(variant, s):
    if variant == "objective":
        from common import load_aq2
        return load_aq2()
    if variant == "lambda0":
        return s.v5_build_iteration_circuit(RATE, CAP, 0.0, K_ITER)
    if variant == "constraint":
        return build_constraint_only(s)
    raise ValueError(variant)


def n_measured(variant):
    return 14 if variant == "constraint" else 15


def with_measurement(qc, variant):
    from qiskit import ClassicalRegister
    out = qc.copy()
    m = n_measured(variant)
    out.add_register(ClassicalRegister(m, "m"))
    out.measure(list(range(m)), list(range(m)))
    return out


def block_circuits(s):
    from qiskit import QuantumCircuit
    blocks = {}
    v3 = QuantumCircuit(2)
    s.v5_v3_prepare_ue(v3, 0, 1)
    blocks["V3 (one UE)"] = v3
    feas = QuantumCircuit(14)
    s.v5_feasibility_compute(feas, list(range(8)), [8, 9, 10], [11, 12, 13], CAP)
    blocks["feasibility compute"] = feas
    rot = QuantumCircuit(15)
    cost = [8, 9, 10, 14]
    w = s.v5_row_shift_weights(RATE, LAMBDA)
    n_rot = 0
    for u in range(s.N_UE):
        for c in range(s.N_CELL):
            theta = 2.0 * float(np.arccos(np.sqrt(float(w[u][c]))))
            if theta == 0.0:
                continue
            s.cell_pattern_wrap(rot, list(range(8)), u, c)
            rot.mcry(theta, [2 * u, 2 * u + 1], cost[u])
            s.cell_pattern_unwrap(rot, list(range(8)), u, c)
            n_rot += 1
    blocks["utility rotations (8 MCRY + X wraps)"] = rot
    for name, nctrl in (("S_G objective (7 controls)", 7), ("S_0 objective (15 controls)", 15),
                        ("S_G constraint (3 controls)", 3), ("S_0 constraint (11 controls)", 11)):
        qc = QuantumCircuit(nctrl + 2)
        s.v5_zero_controlled_flip(qc, list(range(nctrl)), nctrl, nctrl + 1)
        blocks[name] = qc
    return blocks, n_rot


def ideal_distribution(qc, variant):
    from qiskit.quantum_info import Statevector
    probs = Statevector.from_instruction(qc).probabilities(list(range(n_measured(variant))))
    m_aux = n_measured(variant) - 8
    probs = probs.reshape(2 ** m_aux, 256)
    joint_accepted = probs[0].copy()
    return joint_accepted, float(probs.sum())


def read_archived_csv():
    if sha256(CSV_PATH) != CSV_SHA256:
        raise ValueError("assignment-probability CSV SHA-256 mismatch")
    with CSV_PATH.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    p = np.array([float(r["constraints_only_pct_of_accepted"]) for r in rows]) / 100
    q = np.array([float(r["constraints_and_objective_pct_of_accepted"]) for r in rows]) / 100
    return rows, p, q


def utility_and_feasibility():
    util, feas = np.full(256, np.nan), np.zeros(256, bool)
    for x in range(256):
        cells = [(x >> (2 * u)) & 3 for u in range(4)]
        if 3 in cells:
            continue
        util[x] = sum(RATE[u, cells[u]] for u in range(4))
        feas[x] = all(cells.count(c) <= CAP for c in range(3))
    return util, feas


def gate_duration_table(backend, scheduled):
    target, dt = backend.target, backend.dt
    table = {}
    for inst in scheduled.data:
        name = inst.operation.name
        if name in ("delay", "barrier"):
            continue
        qargs = tuple(scheduled.find_bit(q).index for q in inst.qubits)
        props = target[name].get(qargs)
        d = None if props is None or props.duration is None else props.duration
        table.setdefault(name, []).append(d)
    out = {}
    for name, vals in sorted(table.items()):
        known = [v for v in vals if v is not None]
        out[name] = {"count": len(vals),
                     "duration_ns_min": min(known) * 1e9 if known else None,
                     "duration_ns_median": float(np.median(known)) * 1e9 if known else None,
                     "duration_ns_max": max(known) * 1e9 if known else None,
                     "serial_sum_us": sum(known) * 1e6 if known else 0.0}
    return out


def schedule_analysis(scheduled, dt):
    starts = scheduled.op_start_times
    wires_last = {}
    ends, preds = [], []
    unitary_end = 0
    first_measure = None
    for i, inst in enumerate(scheduled.data):
        s0 = starts[i]
        dur = int(inst.operation.duration or 0)
        e = s0 + dur
        ends.append(e)
        name = inst.operation.name
        wires = [("q", scheduled.find_bit(q).index) for q in inst.qubits] + \
                [("c", scheduled.find_bit(c).index) for c in inst.clbits]
        best = None
        if name != "delay":
            for w in wires:
                j = wires_last.get(w)
                if j is not None and ends[j] == s0 and (best is None or j > best):
                    best = j
            for w in wires:
                wires_last[w] = i
            if name == "measure":
                first_measure = s0 if first_measure is None else min(first_measure, s0)
            elif name != "barrier":
                unitary_end = max(unitary_end, e)
        preds.append(best)
    real = [i for i, inst in enumerate(scheduled.data) if inst.operation.name != "delay"]
    last = max(real, key=lambda i: ends[i])
    path, i = [], last
    while i is not None:
        path.append(i)
        i = preds[i]
    path.reverse()
    by_type = {}
    for i in path:
        name = scheduled.data[i].operation.name
        rec = by_type.setdefault(name, {"count": 0, "time_dt": 0})
        rec["count"] += 1
        rec["time_dt"] += int(scheduled.data[i].operation.duration or 0)
    path_time = sum(v["time_dt"] for v in by_type.values())
    gap = ends[last] - path_time - starts[path[0]]
    return {"makespan_dt": int(ends[last]), "unitary_end_dt": int(unitary_end),
            "unitary_end_us": unitary_end * dt * 1e6,
            "first_measure_start_dt": int(first_measure) if first_measure is not None else None,
            "critical_path_ops": len(path),
            "critical_path_by_type": {k: {"count": v["count"], "time_us": v["time_dt"] * dt * 1e6}
                                      for k, v in sorted(by_type.items())},
            "critical_path_unaccounted_dt": int(gap)}


def transpiled_summary(scheduled, backend):
    ops = dict(scheduled.count_ops())
    two_q = sum(1 for inst in scheduled.data if inst.operation.num_qubits == 2
                and inst.operation.name not in ("barrier",))
    active = sorted({scheduled.find_bit(q).index for inst in scheduled.data
                     if inst.operation.name not in ("delay", "barrier") for q in inst.qubits})
    layout_phys = sorted(scheduled.layout.final_index_layout()) if scheduled.layout else None
    return {"count_ops": {k: int(v) for k, v in sorted(ops.items())},
            "size_including_delays": scheduled.size(),
            "size_excluding_delays": scheduled.size(lambda i: i.operation.name != "delay"),
            "two_qubit_gates": two_q,
            "cz": int(ops.get("cz", 0)),
            "depth_including_delays": scheduled.depth(),
            "depth_excluding_delays": scheduled.depth(lambda i: i.operation.name != "delay"),
            "two_qubit_depth": scheduled.depth(lambda i: i.operation.num_qubits == 2
                                               and i.operation.name != "barrier"),
            "physical_qubits_touched": len(active),
            "logical_to_physical_final": layout_phys,
            "duration_dt": int(scheduled.duration),
            "duration_us": int(scheduled.duration) * backend.dt * 1e6}


def logical_summary(qc):
    flat = qc.decompose(gates_to_decompose=["A_v5", "A_v5_dg", "A_constraint", "A_constraint_dg"])
    ops = {k: int(v) for k, v in sorted(flat.count_ops().items())}
    return {"count_ops": ops, "size": flat.size(), "depth": flat.depth()}


def unrouted_summary(qc, level):
    from qiskit import transpile
    out = transpile(qc, basis_gates=["cz", "rz", "sx", "x"], optimization_level=level,
                    seed_transpiler=SEED)
    ops = {k: int(v) for k, v in sorted(out.count_ops().items())}
    return {"optimization_level": level, "count_ops": ops, "size": out.size(), "depth": out.depth(),
            "cz": ops.get("cz", 0),
            "two_qubit_depth": out.depth(lambda i: i.operation.num_qubits == 2)}


def run_one(task):
    variant, seed = task
    from qiskit import transpile
    from common import load_fez
    s = load_solver()
    backend = load_fez()
    circuit = with_measurement(build_unitary(variant, s), variant)
    t0 = time.perf_counter()
    scheduled = transpile(circuit, backend, optimization_level=LEVEL, seed_transpiler=seed,
                          scheduling_method=SCHEDULING)
    elapsed = time.perf_counter() - t0
    if scheduled.unit != "dt":
        raise ValueError("unexpected duration unit")
    row = {"variant": variant, "seed": seed, "compile_seconds": elapsed}
    row.update(transpiled_summary(scheduled, backend))
    row["schedule"] = schedule_analysis(scheduled, backend.dt)
    if seed == SEED:
        row["gate_durations"] = gate_duration_table(backend, scheduled)
    return row


def main():
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--workers", type=int, default=6,
                        help="parallel transpile workers (affects compile_seconds only)")
    parser.add_argument("--seeds", type=int, nargs="+", default=list(SENSITIVITY_SEEDS))
    args = parser.parse_args()
    import qiskit
    if qiskit.__version__ != "1.2.4":
        raise SystemExit("requires qiskit 1.2.4 (reproducibility/fez frozen environment)")
    from common import load_fez, verify_inputs
    from qiskit.quantum_info import Statevector
    t_start = time.time()
    s = load_solver()
    backend = load_fez()
    dt = backend.dt
    circuits = {v: build_unitary(v, s) for v in VARIANTS}

    csv_rows, p_csv, q_csv = read_archived_csv()
    util, feas = utility_and_feasibility()
    csv_util = np.array([float(r["sum_utility"]) if r["sum_utility"] else np.nan for r in csv_rows])
    util_ok = bool(np.allclose(np.nan_to_num(util, nan=-1), np.nan_to_num(csv_util, nan=-1), atol=5e-3))
    feas_ok = all((r["feasibility"] == "feasible") == bool(feas[i]) for i, r in enumerate(csv_rows))
    builder_obj = s.v5_build_iteration_circuit(RATE, CAP, LAMBDA, K_ITER)
    fid_ref = float(abs(np.vdot(Statevector.from_instruction(circuits["objective"]).data,
                                Statevector.from_instruction(builder_obj).data)) ** 2)
    dist = {}
    for v in VARIANTS:
        joint, total = ideal_distribution(circuits[v], v)
        acc = float(joint.sum())
        cond = joint / acc
        ref = q_csv if v == "objective" else p_csv
        dist[v] = {
            "measured_qubits": n_measured(v),
            "total_probability": total,
            "acceptance_probability": acc,
            "conditional_optimum_probability": float(cond[OPTIMUM_INDEX]),
            "shot_optimum_probability": float(joint[OPTIMUM_INDEX]),
            "accepted_infeasible_mass": float(joint[~feas].sum()),
            "accepted_support_size": int((joint > 1e-15).sum()),
            "max_abs_diff_vs_archived_csv": float(np.max(np.abs(cond - ref))),
            "argmax_conditional": int(np.argmax(cond)),
            "_joint": joint, "_cond": cond,
        }
    a_constraint = 54 / 81
    analytic = {"constraint_acceptance": math.sin(5 * math.asin(math.sqrt(a_constraint))) ** 2,
                "objective_acceptance": math.sin(5 * math.asin(math.sqrt(
                    s.v5_analytic_reference(RATE, CAP, LAMBDA)["a"]))) ** 2,
                "objective_conditional_optimum": s.v5_analytic_reference(RATE, CAP, LAMBDA)["p_opt_given_success"]}
    equiv = float(np.max(np.abs(dist["constraint"]["_joint"] - dist["lambda0"]["_joint"])))
    reproduction = {
        "objective_reference_vs_builder_statevector_fidelity": fid_ref,
        "csv_utility_matches_rate": util_ok, "csv_feasibility_matches": feas_ok,
        "feasible_count": int(feas.sum()),
        "constraint_vs_lambda0_joint_accepted_max_abs_diff": equiv,
        "analytic": analytic,
    }
    for v in VARIANTS:
        d = dist[v]
        print(f"[dist] {v:10s} P(acc)={d['acceptance_probability']:.12f} P(opt|acc)={d['conditional_optimum_probability']:.12f} "
              f"P(opt)={d['shot_optimum_probability']:.12f} max|diff| vs CSV={d['max_abs_diff_vs_archived_csv']:.2e} "
              f"accepted infeasible={d['accepted_infeasible_mass']:.1e}", flush=True)
    print(f"[dist] reference vs builder fidelity {fid_ref:.15f}; constraint vs lambda0 max|diff| {equiv:.1e}", flush=True)
    if not (fid_ref > 1 - 1e-10 and util_ok and feas_ok and equiv < 1e-12
            and all(dist[v]["max_abs_diff_vs_archived_csv"] < 1e-10 for v in VARIANTS)
            and all(dist[v]["accepted_infeasible_mass"] < 1e-12 for v in VARIANTS)):
        raise SystemExit("assignment distributions not reproduced; stopping before timing")

    structure = {}
    for v in VARIANTS:
        structure[v] = {"logical_qubits": circuits[v].num_qubits,
                        "logical_flattened": logical_summary(circuits[v]),
                        "unrouted_basis_o0": unrouted_summary(circuits[v], 0),
                        "unrouted_basis_o2": unrouted_summary(circuits[v], 2)}
        print(f"[struct] {v:10s} logical {structure[v]['logical_flattened']['count_ops']} "
              f"unrouted o0 cz={structure[v]['unrouted_basis_o0']['cz']} o2 cz={structure[v]['unrouted_basis_o2']['cz']}",
              flush=True)
    blocks, n_rot = block_circuits(s)
    block_rows = []
    for name, qc in blocks.items():
        b = unrouted_summary(qc, 0)
        block_rows.append({"block": name, "qubits": qc.num_qubits, "cz_unrouted_o0": b["cz"],
                           "size_unrouted_o0": b["size"], "depth_unrouted_o0": b["depth"],
                           "two_qubit_depth_unrouted_o0": b["two_qubit_depth"]})
    applications = {
        "objective": {"V3 (one UE)": 4 * 5, "feasibility compute": 5,
                      "utility rotations (8 MCRY + X wraps)": 5,
                      "S_G objective (7 controls)": 2, "S_0 objective (15 controls)": 2},
        "lambda0": {"V3 (one UE)": 4 * 5, "feasibility compute": 5,
                    "S_G objective (7 controls)": 2, "S_0 objective (15 controls)": 2},
        "constraint": {"V3 (one UE)": 4 * 5, "feasibility compute": 5,
                       "S_G constraint (3 controls)": 2, "S_0 constraint (11 controls)": 2},
    }

    tasks = [(v, seed) for v in VARIANTS for seed in args.seeds]
    if SEED not in args.seeds:
        tasks += [(v, SEED) for v in VARIANTS]
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(run_one, tasks):
            rows.append(row)
            print(f"[fez] {row['variant']:10s} seed={row['seed']} cz={row['cz']} depth={row['depth_including_delays']} "
                  f"dur={row['duration_us']:.3f}us unitary_end={row['schedule']['unitary_end_us']:.3f}us "
                  f"({row['compile_seconds']:.0f}s)", flush=True)
    main_rows = {r["variant"]: r for r in rows if r["seed"] == SEED}
    hist = main_rows["objective"]
    hist_match = (hist["duration_dt"] == HIST_OBJECTIVE["duration_dt"] and hist["depth_including_delays"] == HIST_OBJECTIVE["depth"]
                  and hist["size_including_delays"] == HIST_OBJECTIVE["size"] and hist["cz"] == HIST_OBJECTIVE["cz"])
    print(f"[fez] objective seed {SEED} matches historical single-copy record: {hist_match}", flush=True)

    shots = {}
    for v in VARIANTS:
        p = dist[v]["shot_optimum_probability"]
        n95 = math.ceil(math.log(1 - TARGET_PROB) / math.log(1 - p))
        r = main_rows[v]
        shots[v] = {"acceptance_probability": dist[v]["acceptance_probability"],
                    "conditional_optimum_probability": dist[v]["conditional_optimum_probability"],
                    "shot_optimum_probability": p,
                    "shots_for_95pct": n95,
                    "achieved_probability": 1 - (1 - p) ** n95,
                    "expected_shots_to_first_optimum": 1 / p,
                    "per_shot_duration_us": r["duration_us"],
                    "total_circuit_time_us": n95 * r["duration_us"],
                    "total_unitary_only_time_us": n95 * r["schedule"]["unitary_end_us"],
                    "total_circuit_time_us_at_seed_median_duration":
                        n95 * float(np.median([x["duration_us"] for x in rows if x["variant"] == v]))}

    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "ideal_distributions.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["basis_index", "bitstring_q7_to_q0", "feasible", "sum_utility"] +
                   [f"{v}_{k}" for v in VARIANTS for k in ("joint_accepted", "conditional")])
        for x in range(256):
            w.writerow([x, f"{x:08b}", int(feas[x]), "" if np.isnan(util[x]) else f"{util[x]:.2f}"] +
                       [f"{dist[v][k][x]:.15e}" for v in VARIANTS for k in ("_joint", "_cond")])
    for v in VARIANTS:
        del dist[v]["_joint"], dist[v]["_cond"]
    with (args.out / "fez_seed_sweep.csv").open("w", newline="", encoding="utf-8") as fh:
        fields = ["variant", "seed", "cz", "two_qubit_gates", "size_excluding_delays", "depth_including_delays",
                  "depth_excluding_delays", "two_qubit_depth", "physical_qubits_touched", "duration_dt",
                  "duration_us", "unitary_end_us", "critical_path_cz", "critical_path_sx_x",
                  "critical_path_cz_time_us", "critical_path_1q_time_us", "compile_seconds"]
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in sorted(rows, key=lambda r: (VARIANTS.index(r["variant"]), r["seed"])):
            cp = r["schedule"]["critical_path_by_type"]
            one_q = [cp[g] for g in ("sx", "x") if g in cp]
            w.writerow({**{k: r[k] for k in fields if k in r},
                        "unitary_end_us": r["schedule"]["unitary_end_us"],
                        "critical_path_cz": cp.get("cz", {}).get("count", 0),
                        "critical_path_sx_x": sum(g["count"] for g in one_q),
                        "critical_path_cz_time_us": cp.get("cz", {}).get("time_us", 0.0),
                        "critical_path_1q_time_us": sum(g["time_us"] for g in one_q)})
    sweep = {}
    for v in VARIANTS:
        d = [r["duration_us"] for r in rows if r["variant"] == v]
        c = [r["cz"] for r in rows if r["variant"] == v]
        sweep[v] = {"seeds": sorted(r["seed"] for r in rows if r["variant"] == v),
                    "duration_us_min": min(d), "duration_us_median": float(np.median(d)), "duration_us_max": max(d),
                    "best_seed": min((r for r in rows if r["variant"] == v), key=lambda r: r["duration_us"])["seed"],
                    "cz_min": min(c), "cz_median": float(np.median(c)), "cz_max": max(c)}
    by_key = {(r["variant"], r["seed"]): r for r in rows}
    paired = {}
    for a, b in (("constraint", "lambda0"), ("lambda0", "objective"), ("constraint", "objective")):
        common_seeds = sorted(set(sweep[a]["seeds"]) & set(sweep[b]["seeds"]))
        diff = [by_key[(b, s_)]["duration_us"] - by_key[(a, s_)]["duration_us"] for s_ in common_seeds]
        rel = [by_key[(b, s_)]["duration_us"] / by_key[(a, s_)]["duration_us"] - 1 for s_ in common_seeds]
        paired[f"{b}_minus_{a}"] = {"same_seed_diff_us": dict(zip(common_seeds, diff)),
                                    "diff_us_min": min(diff), "diff_us_median": float(np.median(diff)),
                                    "diff_us_max": max(diff), "rel_median": float(np.median(rel)),
                                    "seeds_with_positive_diff": int(sum(d > 0 for d in diff))}
    sweep["paired_differences"] = paired
    payload = {
        "kind": "ideal scheduled-circuit estimate on a frozen backend snapshot; not a hardware measurement",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "packages": {n: importlib.metadata.version(n) for n in
                                     ("qiskit", "qiskit-ibm-runtime", "numpy", "rustworkx")}},
        "sources": {"solver": str(SOLVER_PATH.relative_to(BASE)), "solver_sha256": SOLVER_SHA256,
                    "archived_csv": str(CSV_PATH.relative_to(BASE)), "archived_csv_sha256": CSV_SHA256,
                    "fez_inputs": verify_inputs(), "this_script_sha256": sha256(__file__)},
        "settings": {"rate": RATE.tolist(), "cap": CAP, "lambda_objective": LAMBDA, "aa_rounds": K_ITER,
                     "backend": f"{backend.name} snapshot (FakeBackendV2, conf/props in reproducibility/fez/snapshot)",
                     "backend_qubits": backend.num_qubits, "dt_seconds": dt,
                     "optimization_level": LEVEL, "seed_transpiler": SEED, "scheduling_method": SCHEDULING,
                     "sensitivity_seeds": args.seeds, "copies_per_shot": 1,
                     "measurement": "included: assign[0:8] + all aux, at the end of the circuit",
                     "reset_and_repetition_delay": "excluded",
                     "excluded": "classical input processing, upload, compilation, queueing, network, readout transfer",
                     "acceptance": "every measured aux bit = 0",
                     "bit_order": "basis index bit i = assign qubit i; bitstring printed q7..q0 = UE4, UE3, UE2, UE1",
                     "optimum": f"index {OPTIMUM_INDEX} = {OPTIMUM_INDEX:08b}"},
        "variants": {
            "objective": "archived reference circuit (qpy) = v5_build_iteration_circuit(RATE, 2, 3.0, 2); 17 qubits",
            "lambda0": "v5_build_iteration_circuit(RATE, 2, 0.0, 2): rotations skipped, aux6 and 7/15-control reflections kept; 17 qubits",
            "constraint": "rotations and aux6 removed; S_G on bad[0:3], S_0 on assign[0:8] + bad[0:3]; 16 qubits"},
        "reproduction": reproduction,
        "distributions": dist,
        "structure": structure,
        "blocks_unrouted_o0": block_rows,
        "block_applications_per_circuit": applications,
        "utility_rotations_per_A": n_rot,
        "historical_objective_single_copy": {**HIST_OBJECTIVE, "matches": hist_match},
        "fez_main_seed": main_rows,
        "fez_seed_sweep_summary": sweep,
        "optimum_observation": shots,
        "elapsed_seconds": time.time() - t_start,
    }
    (args.out / "circuit_timing.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"done ({time.time() - t_start:.0f}s)", flush=True)
    return 0 if hist_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
