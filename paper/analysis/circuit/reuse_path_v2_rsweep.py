#!/usr/bin/env python3
import csv
import json
import math
import statistics
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "flexric" / "xApp"))
sys.path.insert(0, str(HERE.parent / "pool_sweep" / "scripts"))
sys.path.insert(0, str(HERE.parent / "reproducibility" / "fez"))

SAMPLES, MEASURED = 132, 15
COPIES_RANGE = range(1, 8)


def shots_for(copies):
    return math.ceil(SAMPLES / copies)


DT_MS = 4e-6
DELAY_MS = 0.25
REPS, CHECKS = 200, 8
LAMBDA = 3.0
SIGNS = np.array([[1, (-1) ** (x & 1), (-1) ** ((x & 1) + (x >> 1)), (-1) ** (x >> 1)] for x in range(4)], dtype=float)
TO_PHI = np.linalg.inv(SIGNS)


def phi(rate):
    import dqna_ts as d
    w = d.v5_row_shift_weights(rate, LAMBDA)
    theta = np.zeros((4, 4))
    theta[:, :3] = 2.0 * np.arccos(np.sqrt(np.asarray(w, dtype=float)))
    return theta @ TO_PHI.T


def gray_ucry(qc, target, x0, x1, angles):
    qc.ry(angles[0], target); qc.cx(x0, target)
    qc.ry(angles[1], target); qc.cx(x1, target)
    qc.ry(angles[2], target); qc.cx(x0, target)
    qc.ry(angles[3], target); qc.cx(x1, target)


def build_A(angles):
    import dqna_ts as d
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from qiskit import QuantumCircuit

    assign, aux, anc = s.registers()
    qc = QuantumCircuit(assign, aux, anc, name="A_param")
    for u in range(v.N):
        d.v5_v3_prepare_ue(qc, assign[2 * u], assign[2 * u + 1])
    v.feasibility(qc, assign, aux, anc, ("counter", "reflection"))
    cost = [aux[0], aux[1], aux[2], aux[6]]
    for u in range(v.N):
        gray_ucry(qc, cost[u], assign[2 * u], assign[2 * u + 1], angles[u])
    return qc


def build_iteration(angles, k=1):
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from qiskit import QuantumCircuit, QuantumRegister

    assign, aux, anc = s.registers()
    sf, work = QuantumRegister(1, "sf"), QuantumRegister(1, "mcx_work")
    qc = QuantumCircuit(assign, aux, sf, work, anc)
    A = build_A(angles)
    a_qubits = list(assign) + list(aux) + list(anc)
    live = [aux[0], aux[1], aux[2], aux[3], aux[4], aux[6]]
    spare = [aux[5], work[0]] + list(anc)
    trims = ("counter", "reflection")
    qc.x(sf[0]); qc.h(sf[0])
    qc.compose(A, a_qubits, inplace=True)
    for _ in range(k):
        v.zero_flip(qc, live, sf[0], spare, trims)
        qc.compose(A.inverse(), a_qubits, inplace=True)
        v.zero_flip(qc, list(assign) + live, sf[0], spare, trims)
        qc.compose(A, a_qubits, inplace=True)
    return qc


def template(k=1, copies=6):
    from qiskit import QuantumCircuit
    from qiskit.circuit import ParameterVector

    vector = ParameterVector("phi", 16)
    logical = build_iteration([[vector[4 * u + j] for j in range(4)] for u in range(4)], k)
    width = logical.num_qubits
    composite = QuantumCircuit(width * copies, MEASURED * copies)
    for i in range(copies):
        composite.compose(logical, qubits=range(i * width, (i + 1) * width), inplace=True)
        composite.measure(range(i * width, i * width + MEASURED), range(i * MEASURED, (i + 1) * MEASURED))
    return vector, composite


def check_equivalence(k=1):
    import circuit_scalable as s
    import circuit_scalable_v2 as v
    from circuit_optimized import inputs

    worst = 1.0
    for _, rate in inputs()[:4]:
        value = s.overlap(v.build_iteration(rate, LAMBDA, k), build_iteration(phi(rate).tolist(), k))
        worst = min(worst, value)
    return worst


def percentile_95(values):
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def worker(job):
    seed, k, copies = job
    try:
        return compile_row(seed, k, copies)
    except BaseException as error:
        return {"copies": copies, "shots": shots_for(copies), "samples": shots_for(copies) * copies, "seed": seed,
                "k": k, "failed": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()}


def compile_row(seed, k, copies):
    from qiskit import transpile
    from qiskit.circuit import ParameterExpression

    import six_copy_binding as t14
    from common import load_fez
    from r_tradeoff_sweep import connected_target

    shots = shots_for(copies)
    vector, logical = template(k, copies)
    backend = load_fez()
    target, physical = connected_target(backend)
    started = time.monotonic()
    compiled = transpile(logical, target=target, optimization_level=2, seed_transpiler=seed, scheduling_method="asap")
    compile_seconds = time.monotonic() - started
    names, angle_index, slope, offset, positions = Counter(), [], [], [], []
    for position, item in enumerate(compiled.data):
        for parameter in item.operation.params:
            if isinstance(parameter, ParameterExpression) and parameter.parameters:
                if len(parameter.parameters) != 1:
                    raise ValueError("gate depends on more than one angle")
                symbol = next(iter(parameter.parameters))
                base = float(parameter.bind({symbol: 0.0}))
                gain = float(parameter.bind({symbol: 1.0})) - base
                if abs(float(parameter.bind({symbol: 0.7})) - base - 0.7 * gain) > 1e-12:
                    raise ValueError("phase is not linear in the angle")
                names[item.operation.name] += 1
                angle_index.append(symbol.index); slope.append(gain); offset.append(base); positions.append(position)
    angle_index, slope, offset = np.array(angle_index), np.array(slope), np.array(offset)
    rates = [matrix for _, matrix in t14.rate_matrices(REPS + 5)]

    def phases(rate):
        return offset + slope * phi(rate).ravel()[angle_index]

    update_ns = []
    for rate in rates[5:]:
        begin = time.perf_counter_ns()
        phases(rate)
        update_ns.append(time.perf_counter_ns() - begin)
    worst = 0.0
    for rate in rates[:CHECKS]:
        bound = compiled.assign_parameters({vector: [float(x) for x in phi(rate).ravel()]})
        actual = np.array([float(bound.data[p].operation.params[0]) for p in positions])
        worst = max(worst, float(np.abs(phases(rate) - actual).max()))
    props = backend.properties()
    index = {q: i for i, q in enumerate(compiled.qubits)}
    log_f = sum(math.log(1 - props.gate_error(it.operation.name, [physical[index[q]] for q in it.qubits]))
                for it in compiled.data if it.operation.name in ("cz", "sx", "x"))
    duration_dt = int(compiled.duration)
    cz = int(compiled.count_ops().get("cz", 0))
    return {"copies": copies, "shots": shots, "samples": shots * copies,
            "seed": seed, "k": k, "compile_seconds": compile_seconds, "duration_dt": duration_dt, "shot_ms": duration_dt * DT_MS,
            "active_ms": shots * duration_dt * DT_MS, "with_delay_ms": shots * (duration_dt * DT_MS + DELAY_MS),
            "cz": cz, "cz_per_copy": cz / copies, "log10_gate_fidelity_per_copy": log_f / copies / math.log(10),
            "input_dependent_gates": dict(names), "angles": len(vector), "binding_check_max_abs_diff": worst,
            "phase_update_us_median": statistics.median(update_ns) / 1e3, "phase_update_us_p95": percentile_95(update_ns) / 1e3}


REFERENCE_R6 = HERE / "reuse_path_v2.json"
SYNTHESIZED = HERE / "circuit_scalable_v2_fez_k1_rsweep.jsonl"
BUDGET_MS = 22 * (0.4576 + 0.252)
TIMES = ("shot_ms", "active_ms", "with_delay_ms")
CSV_FIELDS = ["copies", "shots", "samples", "seed", "k", "duration_dt", "shot_ms", "active_ms", "with_delay_ms", "cz",
              "cz_per_copy", "log10_gate_fidelity_per_copy", "input_dependent_rz", "binding_check_max_abs_diff",
              "phase_update_us_median", "phase_update_us_p95", "compile_seconds", "failed"]


def summarize_copies(rows):
    ok = [r for r in rows if "failed" not in r]
    out = {"shots": rows[0]["shots"], "samples": rows[0]["samples"], "configurations": len(rows), "succeeded": len(ok),
           "failed_seeds": sorted(r["seed"] for r in rows if "failed" in r)}
    if not ok:
        return out
    for key in TIMES:
        best = min(ok, key=lambda r: (r[key], r["seed"]))
        out[key] = {"min": best[key], "min_seed": best["seed"], "median": statistics.median(r[key] for r in ok),
                    "max": max(r[key] for r in ok)}
    out["cz_per_copy_median"] = statistics.median(r["cz_per_copy"] for r in ok)
    return out


def check_reference(rows):
    reference = {r["seed"]: r for r in json.loads(REFERENCE_R6.read_text(encoding="utf-8"))["rows"]}
    mine = {r["seed"]: r for r in rows if r["copies"] == 6 and "failed" not in r}
    differences = [{"seed": s, "key": key, "rsweep": mine[s][key], "reuse_path_v2": reference[s][key]}
                   for s in sorted(mine) if s in reference for key in ("duration_dt", "cz") if mine[s][key] != reference[s][key]]
    missing = sorted(set(reference) - set(mine))
    result = {"seeds_compared": len(set(mine) & set(reference)), "missing_seeds": missing, "differences": differences,
              "identical": not differences and not missing}
    if result["identical"]:
        seed9 = mine[9]
        result["seed9"] = {"shot_ms": seed9["shot_ms"], "shots": seed9["shots"], "with_delay_ms": seed9["with_delay_ms"],
                           "budget_22x(0.4576+0.252)_ms": BUDGET_MS,
                           "difference_ms": seed9["with_delay_ms"] - BUDGET_MS,
                           "same_at_0.1_ms": round(seed9["with_delay_ms"], 1) == round(BUDGET_MS, 1),
                           "delay_ms_used": DELAY_MS}
    return result


def synthesized(k):
    rows = [json.loads(line) for line in SYNTHESIZED.open(encoding="utf-8")]
    out = {}
    for copies in sorted({r["copies"] for r in rows if r["k"] == k}):
        group = [r for r in rows if r["k"] == k and r["copies"] == copies]
        shots = shots_for(copies)
        at_shots = [shots * (r["shot_ms"] + DELAY_MS) for r in group]
        best = min(group, key=lambda r: (r["shot_ms"], r["seed"]))
        out[copies] = {"seeds": len(group), "stored_shots": group[0]["shots"],
                       "stored_with_delay_ms_min": min(r["with_delay_ms"] for r in group),
                       "stored_with_delay_ms_median": statistics.median(r["with_delay_ms"] for r in group),
                       "shot_ms_min": best["shot_ms"], "shot_ms_min_seed": best["seed"],
                       "shots": shots, "with_delay_ms_min": min(at_shots), "with_delay_ms_median": statistics.median(at_shots)}
    return out


def write_table(path, per_copies, synth, seeds):
    lines = ["# Template copy-count sweep (AQ, Fez without failed links)", "",
             "| Copies | Shots | Time per shot (ms, best mapping) | QPU time (ms, best mapping, incl. initialization and repetition) | QPU time, median (ms) |",
             "|---:|---:|---:|---:|---:|"]
    for copies, s in per_copies.items():
        if "with_delay_ms" not in s:
            lines.append(f"| {copies} | {s['shots']} | failed | failed | failed |")
            continue
        best = s["with_delay_ms"]
        lines.append(f"| {copies} | {s['shots']} | {s['shot_ms']['min']:.3f} | {best['min']:.2f} | {best['median']:.2f} |")
    lines += ["",
              f"Best mapping = minimum `with_delay_ms` over {seeds} transpiler seeds (0–{seeds - 1}); the same seed gives the minimum time per shot.",
              f"Shots = ceil({SAMPLES} / copies). QPU time = shots × (time per shot + {DELAY_MS} ms).",
              "Template: `reuse_path_v2_rsweep.py` (parameters left unbound, compiled once per copies and seed).", "",
              "## Template vs synthesized compilation", "",
              "| Copies | Shots | Template, time per shot min (ms) | Template, QPU time min (ms) | Template, QPU time median (ms) "
              "| Synthesized, time per shot min (ms) | Synthesized, QPU time min (ms) | Synthesized, QPU time median (ms) "
              "| Synthesized as stored: shots, QPU time min (ms) |",
              "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for copies, s in per_copies.items():
        y = synth.get(copies)
        t = (f"{s['shot_ms']['min']:.3f} | {s['with_delay_ms']['min']:.2f} | {s['with_delay_ms']['median']:.2f}"
             if "with_delay_ms" in s else "failed | failed | failed")
        sy = (f"{y['shot_ms_min']:.3f} | {y['with_delay_ms_min']:.2f} | {y['with_delay_ms_median']:.2f} | "
              f"{y['stored_shots']}, {y['stored_with_delay_ms_min']:.2f}" if y else "– | – | – | –")
        lines.append(f"| {copies} | {s['shots']} | {t} | {sy} |")
    seeds_synth = sorted({y["seeds"] for y in synth.values()})
    lines += ["",
              f"Template: {seeds} seeds per copy count. Synthesized: `circuit_scalable_v2_fez_k1_rsweep.jsonl`, "
              f"{'/'.join(map(str, seeds_synth))} seeds per copy count; its QPU times are recomputed at the same shots "
              f"(ceil({SAMPLES} / copies)) as shots × (time per shot + {DELAY_MS} ms). "
              "The last column is the value stored in that file, at its own shot count.", ""]
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "input_dependent_rz": r.get("input_dependent_gates", {}).get("rz", ""),
                             "failed": r.get("failed", "")})


def main(output, workers=16, seeds=16, copies=None, k=1):
    k, seeds = int(k), int(seeds)
    copies_list = list(COPIES_RANGE) if copies in (None, "", "all") else [int(c) for c in str(copies).split(",")]
    output = Path(output)
    equivalence = check_equivalence(k)
    print("template vs circuit_scalable_v2 worst overlap", equivalence, flush=True)
    if equivalence < 1 - 1e-9:
        raise SystemExit("parameterized template differs")
    jobs = [(seed, k, c) for c in sorted(copies_list, reverse=True) for seed in range(seeds)]
    print(f"{len(jobs)} configurations: copies {copies_list} x seeds 0-{seeds - 1}, k = {k}, {workers} workers", flush=True)
    rows, started = [], time.monotonic()
    with ProcessPoolExecutor(max_workers=int(workers)) as pool:
        futures = {pool.submit(worker, job): job for job in jobs}
        for future in as_completed(futures):
            seed, _, c = futures[future]
            try:
                row = future.result()
            except BaseException as error:
                row = {"copies": c, "shots": shots_for(c), "samples": shots_for(c) * c, "seed": seed, "k": k,
                       "failed": f"{type(error).__name__}: {error}"}
            rows.append(row)
            if "failed" in row:
                print(f"[{len(rows)}/{len(jobs)} {time.monotonic() - started:.0f}s] copies {c} seed {seed} FAILED {row['failed']}", flush=True)
            else:
                print(f"[{len(rows)}/{len(jobs)} {time.monotonic() - started:.0f}s] copies {c} seed {seed} "
                      f"duration_dt {row['duration_dt']} shot {row['shot_ms']:.4f} ms with_delay {row['with_delay_ms']:.3f} ms "
                      f"cz/copy {row['cz_per_copy']:.1f} rz {row['input_dependent_gates']} bind {row['binding_check_max_abs_diff']} "
                      f"compile {row['compile_seconds']:.0f}s", flush=True)
    rows.sort(key=lambda r: (r["copies"], r["seed"]))
    per_copies = {c: summarize_copies([r for r in rows if r["copies"] == c]) for c in sorted(copies_list)}
    done = {c: s for c, s in per_copies.items() if "with_delay_ms" in s}
    summary = {"samples": SAMPLES, "shots_rule": f"ceil({SAMPLES} / copies)", "delay_ms": DELAY_MS, "k": k, "seeds": seeds,
               "template_overlap_worst": equivalence, "configurations": len(rows),
               "failed": [{"copies": r["copies"], "seed": r["seed"], "failed": r["failed"]} for r in rows if "failed" in r],
               "per_copies": per_copies,
               "best_copies_by_min_with_delay_ms": min(done, key=lambda c: done[c]["with_delay_ms"]["min"]) if done else None,
               "best_copies_by_median_with_delay_ms": min(done, key=lambda c: done[c]["with_delay_ms"]["median"]) if done else None,
               "r6_vs_reuse_path_v2": check_reference(rows) if 6 in copies_list else None,
               "synthesized_compile_rsweep": synthesized(k), "wall_seconds": time.monotonic() - started}
    with output.with_suffix(".json").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n")
    write_csv(output.with_suffix(".csv"), rows)
    write_table(output.with_name(output.stem + "_table.md"), per_copies, summary["synthesized_compile_rsweep"], seeds)
    print(json.dumps({key: value for key, value in summary.items() if key != "synthesized_compile_rsweep"}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:6])
