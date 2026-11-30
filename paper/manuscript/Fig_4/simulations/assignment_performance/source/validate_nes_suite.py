#!/usr/bin/env python3
import hashlib
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
XAPP = os.path.join(ROOT, "flexric", "xApp")
sys.path.insert(0, XAPP)

import dqna_42 as d42

SEED = 20260721
N_GEN = 300


def gen_cases():
    rng = np.random.default_rng(SEED)
    cases = []

    def add(cat, m):
        cases.append((cat, np.asarray(m, dtype=float)))

    for _ in range(100):
        add("uniform", rng.uniform(0.0, 20.0, (4, 2)))
    for _ in range(60):
        add("lognormal", rng.lognormal(1.0, 1.0, (4, 2)))
    for _ in range(50):
        m = rng.uniform(0.0, 20.0, (4, 2))
        m[rng.random((4, 2)) < 0.4] = 0.0
        add("sparse", m)
    for _ in range(30):
        add("near_equal", 5.0 + rng.uniform(-1e-3, 1e-3, (4, 2)))
    for _ in range(30):
        m = rng.uniform(0.0, 2.0, (4, 2))
        m[:, int(rng.integers(2))] += 15.0
        add("dominant_col", m)
    for _ in range(30):
        mags = rng.choice([1e-3, 1.0, 1e2], size=(4, 2))
        add("scale_skew", mags * rng.uniform(0.5, 1.5, (4, 2)))

    add("builtin_nes_pack", [[10.0, 2.0], [8.0, 3.0], [1.0, 9.0], [2.0, 7.0]])
    add("builtin_uniform_ones", [[1.0, 1.0]] * 4)
    add("builtin_dead_col", [[5.0, 0.0], [4.0, 0.0], [3.0, 0.0], [2.0, 0.0]])
    add("builtin_all_zero", [[0.0, 0.0]] * 4)
    add("builtin_one_hot", [[50.0, 0.0], [0.0, 0.0], [0.0, 0.0], [0.0, 50.0]])
    add("builtin_tie_pairs", [[5.0, 5.0], [5.0, 5.0], [3.0, 3.0], [3.0, 3.0]])
    return cases


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


CAP = 2
N_UE = 4


def oracle_feasible(a):
    ones = sum(1 for x in a if x == 1)
    return ones <= CAP and (N_UE - ones) <= CAP


def oracle_score(a, rate):
    return float(sum(rate[u][a[u]] for u in range(N_UE)))


def oracle_optimum(rate):
    best = None
    for idx in range(1 << N_UE):
        a = [(idx >> u) & 1 for u in range(N_UE)]
        if not oracle_feasible(a):
            continue
        s = oracle_score(a, rate)
        if best is None or s > best:
            best = s
    return best


def main():
    t0 = time.time()
    cases = gen_cases()
    assert len(cases) == N_GEN + 6, len(cases)
    cats = {}
    mismatches = []
    for i, (cat, rate) in enumerate(cases):
        opt = oracle_optimum(rate)
        q, qs, feas_mass, _ = d42.quantum_solve(rate, 0, 1)
        row = cats.setdefault(cat, {"n": 0, "optimal_score": 0,
                                    "no_candidate": 0})
        row["n"] += 1
        if q is None:
            row["no_candidate"] += 1
            mismatches.append({"i": i, "cat": cat, "kind": "no_candidate",
                               "rate": rate.tolist(), "oracle": opt})
            continue
        a = list(q)
        if len(a) != N_UE or any(x not in (0, 1) for x in a):
            mismatches.append({"i": i, "cat": cat, "kind": "bad_shape",
                               "assignment": a})
            continue
        if not oracle_feasible(a):
            mismatches.append({"i": i, "cat": cat, "kind": "infeasible",
                               "assignment": a, "rate": rate.tolist()})
            continue
        recomputed = oracle_score(a, rate)
        if abs(recomputed - qs) > 1e-9:
            mismatches.append({"i": i, "cat": cat,
                               "kind": "reported_score_mismatch",
                               "assignment": a, "reported": qs,
                               "recomputed": recomputed})
            continue
        if abs(qs - opt) <= 1e-9:
            row["optimal_score"] += 1
        else:
            mismatches.append({"i": i, "cat": cat, "kind": "score_mismatch",
                               "rate": rate.tolist(),
                               "solver": qs, "oracle": opt})
        if (i + 1) % 50 == 0:
            print("[%d/%d]" % (i + 1, len(cases)), flush=True)

    total = len(cases)
    n_opt = sum(r["optimal_score"] for r in cats.values())
    verdict = "PASS" if not mismatches else "FAIL"
    import qiskit
    report = {
        "suite": "nes_deterministic_306",
        "seed": SEED,
        "n_generated": N_GEN, "n_builtin": 6, "n_total": total,
        "criterion": "solver score == independent-oracle optimum (<=1e-9); "
                     "equal-score assignment ties allowed; deterministic "
                     "statevector + top-%d post-selection, canonical "
                     "reference backend" % d42.TOP_K,
        "oracle": "INDEPENDENT harness-local exhaustive enumerator over all "
                  "16 assignments (cap<=2 per cell, raw sum objective); the "
                  "production helpers d42.brute_force_best/is_feasible/score "
                  "are NOT called; returned assignments are independently "
                  "checked for shape/domain/feasibility and their raw "
                  "objective is recomputed and required to equal the "
                  "solver-reported score",
        "backend": d42.SV_BACKEND,
        "verdict": verdict,
        "optimal_score_cases": n_opt,
        "mismatches": mismatches,
        "by_category": cats,
        "elapsed_s": round(time.time() - t0, 1),
        "environment": {"python": sys.version.split()[0],
                        "qiskit": qiskit.__version__,
                        "numpy": np.__version__},
        "solver_sha256": sha256_file(os.path.join(XAPP, "dqna_42.py")),
        "harness_sha256": sha256_file(os.path.abspath(__file__)),
    }
    report_dir = os.environ.get("QXAPP_REPORT_DIR",
                                os.path.join(ROOT, "reports"))
    os.makedirs(report_dir, exist_ok=True)
    out = os.path.join(report_dir, "nes_suite_report.json")
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print("report: %s" % os.path.relpath(out, ROOT))
    print("NES_SUITE=%s (%d/%d brute-optimal, %d mismatch, %.1fs)"
          % (verdict, n_opt, total, len(mismatches), report["elapsed_s"]))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
