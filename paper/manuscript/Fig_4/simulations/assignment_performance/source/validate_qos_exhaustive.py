#!/usr/bin/env python3
import hashlib
import itertools
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
XAPP = os.path.join(ROOT, "flexric", "xApp")
sys.path.insert(0, XAPP)

import dqna_qos as dqos

VALUES = (0.0, 1.0, 10.0)


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


N_DRB = 4


def oracle_score(a, util):
    return float(util[0][a[0]] + util[1][a[1]])


def oracle_optimum(util):
    best = None
    for d0 in range(N_DRB):
        for d1 in range(N_DRB):
            if d0 == d1:
                continue
            s = oracle_score((d0, d1), util)
            if best is None or s > best:
                best = s
    return best


def main():
    t0 = time.time()
    n = 0
    n_classical = 0
    n_quantum = 0
    opt_classical = 0
    opt_quantum = 0
    mismatches = []
    for combo in itertools.product(VALUES, repeat=8):
        util = np.array([combo[:4], combo[4:]], dtype=float)
        opt = oracle_optimum(util)
        q, qs, feas_mass, qc = dqos.quantum_solve(util, 0, 1)
        classical_path = qc is None
        n += 1
        if classical_path:
            n_classical += 1
        else:
            n_quantum += 1
        if q is None:
            mismatches.append({"i": n - 1, "kind": "no_candidate",
                               "util": util.tolist(), "oracle": opt})
            continue
        a = list(q)
        if len(a) != 2 or any(not (0 <= x < N_DRB) for x in a):
            mismatches.append({"i": n - 1, "kind": "bad_shape",
                               "assignment": a})
            continue
        if a[0] == a[1]:
            mismatches.append({"i": n - 1, "kind": "infeasible_same_drb",
                               "assignment": a, "util": util.tolist()})
            continue
        recomputed = oracle_score(a, util)
        if abs(recomputed - qs) > 1e-9:
            mismatches.append({"i": n - 1,
                               "kind": "reported_score_mismatch",
                               "assignment": a, "reported": qs,
                               "recomputed": recomputed})
            continue
        if abs(qs - opt) <= 1e-9:
            if classical_path:
                opt_classical += 1
            else:
                opt_quantum += 1
        else:
            mismatches.append({"i": n - 1, "kind": "score_mismatch",
                               "util": util.tolist(),
                               "solver": qs, "oracle": opt,
                               "path": "classical" if classical_path
                               else "quantum"})
        if n % 500 == 0:
            print("[%d/6561] quantum=%d classical=%d mismatch=%d"
                  % (n, n_quantum, n_classical, len(mismatches)), flush=True)

    assert n == 6561, n
    verdict = "PASS" if not mismatches else "FAIL"
    import qiskit
    report = {
        "suite": "qos_exhaustive_0_1_10_pow8",
        "n_total": n,
        "criterion": "solver score == independent-oracle optimum (<=1e-9) "
                     "on all 6,561 {0,1,10}^8 utility matrices; equal-score "
                     "assignment ties allowed; canonical reference backend",
        "oracle": "INDEPENDENT harness-local exhaustive enumerator over the "
                  "16 total (d0,d1) pairs, of which 12 are feasible under "
                  "the distinct-DRB rule d0 != d1, with the raw "
                  "utility-sum objective; the production helpers "
                  "dqos.brute_force_best/is_feasible/score are NOT called; "
                  "returned assignments are independently checked for "
                  "shape/domain/distinctness and their raw objective is "
                  "recomputed and required to equal the solver-reported "
                  "score",
        "backend": dqos.SV_BACKEND,
        "verdict": verdict,
        "classical_reduction_cases": n_classical,
        "quantum_path_cases": n_quantum,
        "optimal_score_classical": opt_classical,
        "optimal_score_quantum": opt_quantum,
        "mismatches": mismatches[:50],
        "n_mismatches": len(mismatches),
        "elapsed_s": round(time.time() - t0, 1),
        "environment": {"python": sys.version.split()[0],
                        "qiskit": qiskit.__version__,
                        "numpy": np.__version__},
        "solver_sha256": sha256_file(os.path.join(XAPP, "dqna_qos.py")),
        "harness_sha256": sha256_file(os.path.abspath(__file__)),
    }
    report_dir = os.environ.get("QXAPP_REPORT_DIR",
                                os.path.join(ROOT, "reports"))
    os.makedirs(report_dir, exist_ok=True)
    out = os.path.join(report_dir, "qos_exhaustive_report.json")
    with open(out, "w") as f:
        json.dump(report, f, indent=1)
    print("report: %s" % os.path.relpath(out, ROOT))
    print("QOS_EXHAUSTIVE=%s (%d/%d brute-optimal [%d classical + %d "
          "quantum], %d mismatch, %.1fs)"
          % (verdict, opt_classical + opt_quantum, n, opt_classical,
             opt_quantum, len(mismatches), report["elapsed_s"]))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
