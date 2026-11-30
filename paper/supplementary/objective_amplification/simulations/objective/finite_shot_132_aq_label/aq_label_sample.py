#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import importlib.util
import json
import platform
import time
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TIMING_SCRIPT = HERE.parent / "circuit_timing" / "circuit_timing.py"
TIMING_SCRIPT_SHA256 = "711de28d622366d945cf7137160319fcaf8d30fb469f071b00c0733e9cd4034d"
SAMPLES = 132
COMPOSITE_SHOTS, COPIES = 22, 6
SEED = 20261110
K_ITER = {"constraint": 2, "objective": 1}
CIRCUITS = ("constraint", "objective")
OPTIMUM_INDEX = 144
AQ_AUX_ACCEPTED_MASS = 0.396987569097
AQ_AUX_OPT_PCT = 24.329349033211
CAP = 2


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_timing_module():
    if sha256(TIMING_SCRIPT) != TIMING_SCRIPT_SHA256:
        raise ValueError("circuit builder SHA-256 mismatch")
    spec = importlib.util.spec_from_file_location("circuit_timing", TIMING_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_aq(variant, rt, s):
    if variant == "constraint":
        return rt.build_constraint_only(s, k=K_ITER[variant])
    if variant == "objective":
        return s.v5_build_iteration_circuit(rt.RATE, rt.CAP, rt.LAMBDA, K_ITER[variant])
    raise ValueError(variant)


def reference_aq_objective(rt):
    from qiskit import qpy
    import sys
    sys.path.insert(0, str(rt.FEZ_DIR))
    import common
    common.verify_inputs()
    with (rt.FEZ_DIR / "inputs/qxapp_reference_circuit.qpy").open("rb") as stream:
        initial, iteration = qpy.load(stream)
    return initial.compose(iteration)


def label_pass(index):
    cells = [(index >> (2 * u)) & 3 for u in range(4)]
    if 3 in cells:
        return False, "invalid_label"
    if any(cells.count(c) > CAP for c in range(3)):
        return False, "capacity"
    return True, ""


def main():
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    out = args.out or HERE / f"seed_{args.seed}" / "results"
    import qiskit
    from qiskit.primitives import StatevectorSampler
    from qiskit.quantum_info import Statevector
    if qiskit.__version__ != "1.2.4":
        raise SystemExit("requires qiskit 1.2.4 (reproducibility/fez frozen environment)")
    t0 = time.time()
    rt = load_timing_module()
    s = rt.load_solver()
    rows, p_csv, q_csv = rt.read_archived_csv()
    util, feas = rt.utility_and_feasibility()
    rank = {i: int(r["position_by_descending_utility"]) for i, r in enumerate(rows)
            if r["position_by_descending_utility"]}
    if min(rank, key=rank.get) != OPTIMUM_INDEX or int(feas.sum()) != 54:
        raise SystemExit("archived utility ranking does not give 10010000 as the optimum")
    for x in range(256):
        if label_pass(x)[0] != bool(feas[x]):
            raise SystemExit("label filter disagrees with archived feasibility")

    unitary = {v: build_aq(v, rt, s) for v in CIRCUITS}
    ref = reference_aq_objective(rt)
    fid = float(abs(Statevector.from_instruction(unitary["objective"]).inner(
        Statevector.from_instruction(ref))) ** 2)
    print(f"[check] objective AQ vs reference qpy (A + one Q): fidelity={fid:.12f}", flush=True)
    if abs(fid - 1) > 1e-10:
        raise SystemExit("objective AQ circuit differs from the archived reference")
    measured = {v: rt.with_measurement(unitary[v], v) for v in CIRCUITS}
    ideal = {}
    for v in CIRCUITS:
        m = rt.n_measured(v)
        probs = Statevector.from_instruction(unitary[v]).probabilities(list(range(m)))
        probs = probs.reshape(2 ** (m - 8), 256)
        aux_joint = probs[0].copy()
        assign_marg = probs.sum(axis=0)
        label_joint = assign_marg * feas
        aux_acc, label_acc = float(aux_joint.sum()), float(label_joint.sum())
        aux_cond, label_cond = aux_joint / aux_acc, label_joint / label_acc
        csv_ref = p_csv if v == "constraint" else q_csv
        diff_aux = float(np.max(np.abs(aux_cond - csv_ref)))
        ideal[v] = {"aux_acceptance_probability": aux_acc, "aux_conditional_optimum_pct": 100 * float(aux_cond[OPTIMUM_INDEX]),
                    "aux_conditional_max_abs_diff_vs_csv": diff_aux,
                    "label_acceptance_probability": label_acc,
                    "label_conditional": label_cond,
                    "label_conditional_optimum_pct": 100 * float(label_cond[OPTIMUM_INDEX]),
                    "label_sample_optimum_pct": 100 * float(label_joint[OPTIMUM_INDEX]),
                    "label_conditional_max_abs_diff_vs_aux_conditional": float(np.max(np.abs(label_cond - aux_cond)))}
        print(f"[ideal] {v:10s} aux: P(acc)={aux_acc:.12f} P(opt|acc)={aux_cond[OPTIMUM_INDEX]:.12f} "
              f"max|diff| vs CSV={diff_aux:.2e} | label: P(acc)={label_acc:.12f} "
              f"P(opt|acc)={label_cond[OPTIMUM_INDEX]:.12f}", flush=True)
        if diff_aux > 1e-10:
            raise SystemExit("aux-conditional distribution not invariant vs archived CSV; not sampling")
    if abs(ideal["objective"]["aux_acceptance_probability"] - AQ_AUX_ACCEPTED_MASS) > 1e-9 \
            or abs(ideal["objective"]["aux_conditional_optimum_pct"] - AQ_AUX_OPT_PCT) > 1e-8:
        raise SystemExit("objective AQ aux-filter values differ from aq_round_comparison.md; not sampling")

    root = np.random.SeedSequence(args.seed)
    children = root.spawn(len(CIRCUITS))
    samples, results = {}, {}
    for v, child in zip(CIRCUITS, children):
        sampler = StatevectorSampler(seed=np.random.default_rng(child))
        res = sampler.run([measured[v]], shots=SAMPLES).result()[0]
        bits = res.data.m.get_bitstrings()
        if len(bits) != SAMPLES:
            raise SystemExit("unexpected sample count")
        m = rt.n_measured(v)
        per, reasons, seen, first16 = [], Counter(), set(), None
        for i, b in enumerate(bits):
            aux, assign = b[: m - 8], b[m - 8:]
            idx = int(assign, 2)
            ok, why = label_pass(idx)
            per.append({"circuit": v, "sample": i, "outcome_bits": b, "aux_bits": aux,
                        "assignment_q7_to_q0": assign, "basis_index": idx,
                        "label_kept": int(ok), "reject_reason": why,
                        "aux_accepted": int(set(aux) == {"0"})})
            if ok:
                seen.add(idx)
                if len(seen) == 16 and first16 is None:
                    first16 = i + 1
            else:
                reasons[why] += 1
        samples[v] = per
        kept = [r for r in per if r["label_kept"]]
        counts = Counter(r["basis_index"] for r in kept)
        n = len(kept)
        n_opt = counts.get(OPTIMUM_INDEX, 0)
        most = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))
        top = max(util[i] for i in seen)
        results[v] = {
            "measured_qubits": m,
            "measured_bits_order": f"outcome string = aux{m - 9}..aux0 then assign7..assign0 (clbit {m - 1} ... clbit 0)",
            "total_samples": SAMPLES, "label_kept": n,
            "rejected_invalid_label": reasons["invalid_label"], "rejected_capacity": reasons["capacity"],
            "kept_with_aux_nonzero": sum(1 for r in kept if not r["aux_accepted"]),
            "aux_filter_accepted": sum(r["aux_accepted"] for r in per),
            "distinct_feasible": len(seen), "duplicates": n - len(seen),
            "reached_16_distinct": first16 is not None, "sample_where_16th_distinct_appeared": first16,
            "optimum_count": n_opt,
            "optimum_pct_of_total_samples": 100 * n_opt / SAMPLES,
            "optimum_pct_of_kept": 100 * n_opt / n if n else None,
            "ideal_optimum_pct_of_kept": ideal[v]["label_conditional_optimum_pct"],
            "ideal_optimum_pct_of_total_samples": ideal[v]["label_sample_optimum_pct"],
            "ideal_label_acceptance_probability": ideal[v]["label_acceptance_probability"],
            "best_utility_observed": top, "best_utility_pct_of_optimum": 100 * top / util[OPTIMUM_INDEX],
            "most_frequent_kept": {"basis_index": most[0], "bitstring": f"{most[0]:08b}",
                                   "count": most[1], "utility_rank": rank.get(most[0])},
            "rng_stream": {"seed_sequence_entropy": args.seed, "spawn_key": list(child.spawn_key),
                           "bit_generator": "PCG64 via numpy.random.default_rng(child)"},
        }
        r = results[v]
        print(f"[sample] {v:10s} total={SAMPLES} kept={n} rejected={SAMPLES - n} "
              f"(aux-filter would keep {r['aux_filter_accepted']}) distinct={len(seen)} 16th@{first16} "
              f"optimum={n_opt} ({r['optimum_pct_of_kept']:.4f}% of kept) top={most[0]:08b} x{most[1]} "
              f"rank {rank.get(most[0])}", flush=True)

    out.mkdir(parents=True, exist_ok=True)
    fields = ["circuit", "sample", "outcome_bits", "aux_bits", "assignment_q7_to_q0", "basis_index",
              "label_kept", "reject_reason", "aux_accepted"]
    with (out / "samples.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for v in CIRCUITS:
            w.writerows(samples[v])
    with (out / "assignment_counts.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        head = ["basis_index", "bitstring_q7_to_q0", "feasibility", "sum_utility",
                "position_by_descending_utility"]
        for v in CIRCUITS:
            head += [f"{v}_kept_count", f"{v}_observed_pct_of_kept",
                     f"{v}_observed_cumulative_pct", f"{v}_ideal_pct_of_kept"]
        w.writerow(head)
        kc = {v: Counter(r["basis_index"] for r in samples[v] if r["label_kept"]) for v in CIRCUITS}
        cum = {v: 0 for v in CIRCUITS}
        for x in range(256):
            row = [x, f"{x:08b}", rows[x]["feasibility"], rows[x]["sum_utility"],
                   rows[x]["position_by_descending_utility"]]
            for v in CIRCUITS:
                n = results[v]["label_kept"]
                k = kc[v].get(x, 0)
                cum[v] += k
                row += [k, f"{100 * k / n:.12f}", f"{100 * cum[v] / n:.12f}",
                        f"{100 * ideal[v]['label_conditional'][x]:.12f}"]
            w.writerow(row)
    payload = {
        "kind": "one finite-sample run on a noise-free statevector sampler; not a hardware result",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "packages": {n: importlib.metadata.version(n) for n in ("qiskit", "numpy")}},
        "sources": {"circuit_builder": "../../circuit_timing/circuit_timing.py",
                    "circuit_builder_sha256": TIMING_SCRIPT_SHA256,
                    "solver_sha256": rt.SOLVER_SHA256, "archived_csv_sha256": rt.CSV_SHA256,
                    "this_script_sha256": sha256(__file__),
                    "objective_vs_reference_qpy_fidelity": fid},
        "settings": {"rate": rt.RATE.tolist(), "cap": rt.CAP, "lambda_objective": rt.LAMBDA,
                     "aa_rounds": K_ITER,
                     "samples_definition": f"{COMPOSITE_SHOTS} composite shots x {COPIES} copies = {SAMPLES} samples "
                                           "including rejected outcomes; no top-up",
                     "sampler": f"qiskit.primitives.StatevectorSampler, one pub of {SAMPLES} shots per circuit",
                     "seed": args.seed,
                     "rng_streams": f"numpy.random.SeedSequence({args.seed}).spawn(2); child 0 -> constraint, "
                                    "child 1 -> objective; each wrapped in numpy.random.default_rng and passed "
                                    "as StatevectorSampler(seed=...)",
                     "filter": "label filter: assignment bits only, no '11' label and at most 2 UEs per O-RU; "
                               "aux bits ignored",
                     "bit_order": "assignment printed q7..q0 = UE4, UE3, UE2, UE1; basis index bit i = assign qubit i",
                     "optimum": "index 144 = 10010000, rank 1 by archived sum utility",
                     "unmeasured": "sf and mcx_work"},
        "ideal_reference": {v: {k: ideal[v][k] for k in ideal[v] if k != "label_conditional"} for v in CIRCUITS},
        "results": results,
        "elapsed_seconds": time.time() - t0,
    }
    with (out / "summary.json").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2) + "\n")
    print(f"done ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
