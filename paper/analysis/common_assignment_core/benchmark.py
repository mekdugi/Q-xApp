#!/usr/bin/env python3
"""Replay the frozen Fig. 4 inputs with an ideal one-round circuit and 132 samples."""
import argparse
import csv
import hashlib
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "flexric/xApp"))
import qxapp_assignment_core as core

DATA = ROOT / "paper/manuscript/Fig_4/simulations/assignment_performance/results"
BUDGET = core.COPIES * core.SHOTS


class AssignmentSpace:
    def __init__(self, profile):
        self.profile = profile
        self.assignments = np.array(list(itertools.product(range(profile.columns), repeat=profile.rows)))
        self.valid = np.array([max(np.bincount(a)) <= profile.capacity for a in self.assignments])
        self.labels = self.assignments @ (profile.labels ** np.arange(profile.rows))
        self.rows = np.arange(profile.rows)

    def distribution(self, matrix, row_weight_scale=None):
        # Marginalize the auxiliary registers after one Grover reflection.
        # Conditional marked mass is the product of row weights for a feasible assignment.
        divisor = matrix.max() or 1.0
        w = np.exp(self.profile.strength * (matrix - matrix.max(axis=1, keepdims=True)) / divisor)
        scale = self.profile.row_weight_scale if row_weight_scale is None else row_weight_scale
        good = self.valid * (scale * w[self.rows, self.assignments]).prod(axis=1)
        marked = np.mean(good)
        probs = ((3 - 4 * marked) ** 2 * good + (1 - 4 * marked) ** 2 * (1 - good)) / len(good)
        np.testing.assert_allclose(probs.sum(), 1, rtol=0, atol=1e-12)
        padded = np.zeros(self.profile.labels ** self.profile.rows)
        padded[self.labels] = probs
        return padded

    def evaluate(self, record, seed, row_weight_scale=None):
        matrix = np.asarray(record["matrix"])
        p = self.distribution(matrix, row_weight_scale)
        utilities = matrix[self.rows, self.assignments].sum(axis=1)
        best = utilities[self.valid].max()
        hit = self.valid & (np.abs(utilities - best) <= 1e-9)
        optimal_mass = p[self.labels[hit]].sum()
        feasible_mass = p[self.labels[self.valid]].sum()
        # Group equal utility before taking the distribution of the best of BUDGET.
        values, group = np.unique(utilities[self.valid], return_inverse=True)
        mass = np.bincount(group, weights=p[self.labels[self.valid]])
        no_return = np.clip(1 - feasible_mass, 0, 1) ** BUDGET
        cdf = np.clip(1 - feasible_mass + np.cumsum(mass), 0, 1) ** BUDGET
        best_score_mass = np.diff(cdf, prepend=no_return)
        normalized = 100 * values / best if best > 0 else np.full_like(values, 100, dtype=float)
        expected_utility = normalized @ best_score_mass
        expected_hit = 1.0 if optimal_mass >= 1 else -math.expm1(BUDGET * math.log1p(-optimal_mass))
        rng = np.random.default_rng([seed, int(record["input_sha256"][:8], 16)])
        outcomes = rng.choice(len(p), p=p / p.sum(), size=BUDGET)
        try:
            _, score, _, _ = core.rank_pool(matrix, outcomes, self.profile.capacity, core.POOL, self.profile)
        except RuntimeError:
            return (0., 0., 1., expected_utility, expected_hit, no_return)
        return (100 * score / best if best else 100., float(abs(score - best) <= 1e-9), 0.,
                expected_utility, expected_hit, no_return)


def check_statevectors(space, records, reference=None):
    profile = space.profile
    params, circuit = core.template(1, profile.capacity, profile)
    errors = []
    reference_errors = []
    if reference is not None:
        ref_params, ref_circuit = reference.template(1, profile.capacity)
        if circuit.assign_parameters(dict(zip(params, ref_params))) != ref_circuit:
            raise AssertionError("TS transpiled template differs from the reference")
        for record in records:
            matrix = record["matrix"]
            np.testing.assert_array_equal(core.phi(matrix, profile.strength, profile.row_weight_scale),
                                          reference.phi(matrix, profile.strength))
    for matrix in (records[0]["matrix"], np.ones((profile.rows, profile.columns)), records[-1]["matrix"]):
        matrix = np.asarray(matrix)
        angles = core.phi(matrix, profile.strength, profile.row_weight_scale).ravel()
        bound = circuit.assign_parameters(dict(zip(params, angles)))
        measured, _ = core.assignment_probabilities(bound, profile)
        errors.append(float(max(abs(space.distribution(matrix) - measured))))
        if reference is not None:
            ref_angles = reference.phi(matrix, profile.strength).ravel()
            old = ref_circuit.assign_parameters(dict(zip(ref_params, ref_angles)))
            joint, _ = reference.probabilities(old)
            ref_marginal = np.bincount(np.arange(joint.size) & 255, weights=joint, minlength=256)
            reference_errors.append(float(max(abs(measured - ref_marginal))))
    if max(errors + reference_errors) > 1e-10:
        raise AssertionError((profile.name, errors, reference_errors))
    result = {"inputs": len(errors), "max_model_error": max(errors), **core.template_stats(circuit)}
    if reference_errors:
        result["max_original_ts_error"] = max(reference_errors)
        result["transpiled_template_equals_original"] = True
        result["angle_vectors_equal_original"] = len(records)
    return result


def summarize(results):
    utility, hit, misses, expected, expected_hit, expected_misses = np.asarray(results).T
    return {"sample_utility_pct_zero_for_no_return": utility.mean(),
            "sample_optimum_hits": int(hit.sum()), "sample_no_return": int(misses.sum()),
            "expected_utility_pct_zero_for_no_return": expected.mean(),
            "expected_optimum_hit_pct": 100 * expected_hit.mean(),
            "expected_no_return_count": expected_misses.sum()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261201)
    parser.add_argument("--original-ts", type=Path, help="path to the original qxapp_ts_template.py")
    parser.add_argument("--check-circuits", action="store_true")
    args = parser.parse_args()
    reference = None
    if args.original_ts:
        import importlib.util
        spec = importlib.util.spec_from_file_location("original_ts", args.original_ts)
        reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reference)
    path = DATA / "benchmark_inputs.json"
    raw = path.read_bytes()
    records = json.loads(raw)
    with (DATA / "assignment_performance_summary.csv").open() as file:
        historical = {row["use_case"].lower(): row for row in csv.DictReader(file) if row["method"] == "Q-xApp"}
    output = {"input_file_sha256": hashlib.sha256(raw).hexdigest(), "seed": args.seed, "samples": BUDGET,
              "profiles": {}}
    for name, profile in core.PROFILES.items():
        selected = [r for r in records if r["use_case"].lower() == name]
        space = AssignmentSpace(profile)
        if not all(r["capacity"] == [profile.capacity] * profile.columns for r in selected):
            raise ValueError(f"{name}: unexpected capacity in source data")
        results = [space.evaluate(r, args.seed) for r in selected]
        data = {"inputs": len(selected), "feasible_assignments": int(space.valid.sum()),
                "strength": profile.strength,
                "historical_utility_pct": float(historical[name]["mean_percent"]),
                "historical_optimum_hit_pct": float(historical[name]["optimum_hit_percent"]),
                "row_weight_scale": profile.row_weight_scale,
                "common_core": summarize(results)}
        if profile == core.QOS:
            comparison = [space.evaluate(r, args.seed, row_weight_scale=1.0) for r in selected]
            data["unit_scale_comparison"] = summarize(comparison)
        if args.check_circuits or args.original_ts:
            data["statevector"] = check_statevectors(space, selected, reference if profile == core.TS else None)
            if profile == core.QOS:
                flat_count = 0
                for record in selected:
                    matrix = np.asarray(record["matrix"])
                    if not np.all(matrix == matrix[:, :1]):
                        continue
                    result, counters = core.solve(matrix, seed=args.seed, profile=profile)
                    if (counters["amplification_rounds"] != 1 or counters["accepted"] != BUDGET or
                            result["score"] != sum(matrix[:, 0])):
                        raise AssertionError(record["case"])
                    flat_count += 1
                data["statevector"]["both_rows_flat_verified"] = flat_count
        output["profiles"][name] = data
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
