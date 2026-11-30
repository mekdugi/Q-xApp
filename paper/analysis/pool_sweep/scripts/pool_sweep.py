#!/usr/bin/env python3
from __future__ import annotations

import argparse
import heapq
import time
from collections import defaultdict
from typing import Dict, FrozenSet, List, Sequence

import numpy as np

import sweep_common as rc

TOP_K_VALUES = (1, 2, 4, 8, 16, 32)
GENERATORS = ("quantum_model", "kbest_exact", "gbls_neighborhood")
LOCAL_SEARCH_SWEEPS = 2
PREVIOUS_TOPK_PERCENT = {1: 88.158, 2: 91.451, 4: 94.002, 8: 96.594, 16: 98.233}


def _candidate(mod, problem, items: FrozenSet[int], count: int = 0):
    assignment = mod.pack_items(problem, items)
    if assignment is None:
        raise AssertionError("generator produced an infeasible subset")
    return mod.Candidate(items=frozenset(items), utility=problem.utility(items),
                         count=count, assignment=assignment)


def pool_quantum_model(mod, fin, problem, seed, enumerated, k):
    start = time.perf_counter()
    retained, meta = fin.utility_ranked_portfolio(mod, problem, seed, enumerated, k)
    meta = dict(meta)
    meta["generation_seconds_excluding_enumeration"] = time.perf_counter() - start
    return retained, meta


def pool_kbest_exact(mod, fin, problem, seed, enumerated, k):
    start = time.perf_counter()
    subsets, utilities, assignments = mod.enumerate_feasible(problem)
    order = sorted(
        (i for i in range(len(subsets)) if subsets[i]),
        key=lambda i: (-float(utilities[i]), i),
    )[:k]
    retained = [mod.Candidate(items=subsets[i], utility=float(utilities[i]), count=0,
                              assignment=assignments[i]) for i in order]
    elapsed = time.perf_counter() - start
    return retained, {
        "feasible_configurations_enumerated": len(subsets),
        "retained_candidates": len(retained),
        "generation_seconds": elapsed,
        "complexity": "2^n subset trials each with a packing check (frozen enumerate_feasible), then O(F log F) sort of the F feasible subsets",
    }


def _gbls_base_solution(mod, problem, ids: Sequence[int], sweeps: int):
    n = len(ids)
    weights = np.array([problem.weights[u] for u in ids], dtype=float)
    values = np.array([problem.values[u] for u in ids], dtype=float)

    def feasible(x):
        return mod.pack_items(problem, [ids[i] for i in range(n) if x[i]]) is not None

    def objective(x):
        return float(values @ x)

    def mask(x):
        return int(sum((1 << i) for i in range(n) if x[i]))

    x = np.zeros(n, dtype=np.int8)
    checks = 0
    score = values / np.maximum(weights, 1e-15)
    order = sorted(range(n), key=lambda i: (float(score[i]), float(values[i]), -i), reverse=True)
    for i in order:
        checks += 1
        if values[i] <= 0.0:
            continue
        trial = x.copy()
        trial[i] = 1
        if feasible(trial):
            x = trial
    moves = 0
    for _ in range(sweeps):
        best = None
        best_key = (objective(x), -mask(x))
        for left in range(n):
            checks += 1
            trial = x.copy(); trial[left] ^= 1
            if not feasible(trial):
                continue
            key = (objective(trial), -mask(trial))
            if key > best_key:
                best, best_key = trial, key
        for left in range(n):
            for right in range(left + 1, n):
                checks += 1
                trial = x.copy(); trial[left] ^= 1; trial[right] ^= 1
                if not feasible(trial):
                    continue
                key = (objective(trial), -mask(trial))
                if key > best_key:
                    best, best_key = trial, key
        if best is None:
            break
        x = best
        moves += 1
    return x, checks, moves, feasible, objective, mask


def pool_gbls_neighborhood(mod, fin, problem, seed, enumerated, k):
    start = time.perf_counter()
    ids = list(problem.item_ids)
    n = len(ids)
    base_x, checks, moves, feasible, objective, mask = _gbls_base_solution(
        mod, problem, ids, LOCAL_SEARCH_SWEEPS)
    seen = set()
    heap: List[tuple] = []

    def consider(trial):
        nonlocal checks
        checks += 1
        m = mask(trial)
        if m == 0 or m in seen:
            return
        seen.add(m)
        if not feasible(trial):
            return
        entry = (objective(trial), -m, m, trial.copy())
        if len(heap) < k:
            heapq.heappush(heap, entry)
        elif (entry[0], entry[1]) > (heap[0][0], heap[0][1]):
            heapq.heapreplace(heap, entry)

    consider(base_x)
    for left in range(n):
        trial = base_x.copy(); trial[left] ^= 1
        consider(trial)
    for left in range(n):
        for right in range(left + 1, n):
            trial = base_x.copy(); trial[left] ^= 1; trial[right] ^= 1
            consider(trial)
    ordered = sorted(heap, key=lambda e: (e[0], e[1]), reverse=True)
    retained = [_candidate(mod, problem, frozenset(ids[i] for i in range(n) if e[3][i]))
                for e in ordered]
    elapsed = time.perf_counter() - start
    return retained, {
        "retained_candidates": len(retained),
        "gbls_accepted_moves": moves,
        "feasibility_checks": checks,
        "generation_seconds": elapsed,
        "complexity": "O(n^2) packer calls for fixed sweeps and fixed k (v36: O(m n^2 + n^2 log K))",
    }


POOLS = {
    "quantum_model": pool_quantum_model,
    "kbest_exact": pool_kbest_exact,
    "gbls_neighborhood": pool_gbls_neighborhood,
}


def coordinate(mod, fin, network, portfolios, optimum):
    safe_plan, _, initial_conflicts = mod.safe_core_and_priority(network, portfolios)
    plan, meta = fin.gap_coordination(mod, network, portfolios, feasibility_completion=True)
    _, strict = fin.gap_coordination(mod, network, portfolios, feasibility_completion=False)
    mod.validate_plan(network, plan)
    utility = mod.plan_utility(network, plan)
    if utility > optimum + mod.EXACT_TOLERANCE:
        raise AssertionError("coordinated plan exceeds the centralized optimum")
    return {
        "util_L1_percent": 100.0 * mod.plan_utility(network, safe_plan) / optimum,
        "util_coord_percent": 100.0 * utility / optimum,
        "initial_conflicts": len(initial_conflicts),
        "selected_ues": sum(len(a.items) for a in plan.values()),
        "completion_resolved": bool(meta["resolved"]),
        "completion_switches": meta["completion_switches"],
        "measured_switches": meta["measured_switches"],
        "cumulative_masked_assignments": meta["cumulative_masked_assignments"],
        "gap_decisions": meta["gap_decisions"],
        "strict_resolved": bool(strict["resolved"]),
        "strict_unresolved_boundary_ues": strict["unresolved_conflicts"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--out", type=rc.Path, default=rc.RESULTS)
    args = parser.parse_args()

    mod = rc.load_module("fig5_frozen_workload", rc.FROZEN_WORKLOAD)
    fin = rc.load_module("fig5_final_runner", rc.FINAL_RUNNER)
    assert mod.PORTFOLIO_SIZE == 16 and mod.AMPLIFICATION_ROUNDS == 22 and mod.SHOTS == 1024
    assert fin.PORTFOLIO_SIZE == 16

    t3_rows, t4_rows, t4_domain_rows = [], [], []
    retained_short = defaultdict(int)
    started = time.time()
    for seed in range(args.seeds):
        network = mod.generate_network(seed)
        enumerated = {xid: mod.enumerate_feasible(network.xapps[xid]) for xid in network.priority}
        options, boundary_bit = mod.central_local_options(network, enumerated)
        optimum, optimum_plan, _ = mod.centralized_optimum(network, options, boundary_bit)
        milp_utility, _ = mod.centralized_optimum_configuration_milp(network, options, boundary_bit)
        if abs(optimum - milp_utility) > mod.EXACT_TOLERANCE:
            raise AssertionError(f"seed {seed}: frontier DP and MILP disagree")

        for k in TOP_K_VALUES:
            portfolios, short = {}, 0
            for xid in network.priority:
                pool, meta = pool_quantum_model(mod, fin, network.xapps[xid], seed, enumerated[xid], k)
                portfolios[xid] = pool
                short += int(len(pool) < k)
            retained_short[k] += short
            row = {"seed": seed, "top_k": k, "centralized_utility": optimum,
                   "domains_with_fewer_than_k_candidates": short}
            row.update(coordinate(mod, fin, network, portfolios, optimum))
            t3_rows.append(row)

        for name in GENERATORS:
            portfolios, gen_seconds, pool_top1_ratio, pool_sizes, enum_sizes = {}, [], [], [], []
            for xid in network.priority:
                problem = network.xapps[xid]
                pool, meta = POOLS[name](mod, fin, problem, seed, enumerated[xid], 16)
                portfolios[xid] = pool
                secs = meta.get("generation_seconds", meta.get("generation_seconds_excluding_enumeration"))
                gen_seconds.append(secs)
                pool_sizes.append(len(pool))
                umax = float(np.max(enumerated[xid][1]))
                pool_top1_ratio.append(100.0 * pool[0].utility / umax)
                if name == "kbest_exact":
                    enum_sizes.append(meta["feasible_configurations_enumerated"])
                t4_domain_rows.append({"seed": seed, "generator": name, "domain": xid,
                                       "pool_size": len(pool), "generation_ms": 1000.0 * secs,
                                       "top1_percent_of_local_optimum": pool_top1_ratio[-1],
                                       "feasible_configurations": len(enumerated[xid][0])})
            row = {"seed": seed, "generator": name, "centralized_utility": optimum,
                   "mean_pool_size": float(np.mean(pool_sizes)),
                   "min_pool_size": int(min(pool_sizes)),
                   "mean_top1_percent_of_local_optimum": float(np.mean(pool_top1_ratio)),
                   "generation_ms_median_per_domain": 1000.0 * float(np.median(gen_seconds)),
                   "generation_ms_total": 1000.0 * float(np.sum(gen_seconds))}
            row.update(coordinate(mod, fin, network, portfolios, optimum))
            t4_rows.append(row)
        if (seed + 1) % 10 == 0:
            print(f"seed {seed + 1}/{args.seeds} done ({time.time() - started:.0f}s)", flush=True)

    t3_summary = []
    for k in TOP_K_VALUES:
        sel = [r for r in t3_rows if r["top_k"] == k]
        util = [r["util_coord_percent"] for r in sel]
        lo, hi = rc.bootstrap_mean_ci(util)
        t3_summary.append({
            "top_k": k,
            "seeds": len(sel),
            "normalized_utility_mean": float(np.mean(util)),
            "normalized_utility_median": float(np.median(util)),
            "normalized_utility_ci95": [lo, hi],
            "normalized_utility_L1_mean": float(np.mean([r["util_L1_percent"] for r in sel])),
            "conflict_resolution_success_rate_measured_only_percent":
                100.0 * np.mean([r["strict_resolved"] for r in sel]),
            "conflict_resolution_success_rate_with_completion_percent":
                100.0 * np.mean([r["completion_resolved"] for r in sel]),
            "strict_unresolved_boundary_ues_mean": float(np.mean([r["strict_unresolved_boundary_ues"] for r in sel])),
            "completion_switches_mean": float(np.mean([r["completion_switches"] for r in sel])),
            "seeds_using_completion": int(sum(r["completion_switches"] > 0 for r in sel)),
            "domains_with_fewer_than_k_candidates_total": int(retained_short[k]),
            "previous_frozen_workload_hybrid_coordination_percent": PREVIOUS_TOPK_PERCENT.get(k),
        })

    by_gen = {g: sorted([r for r in t4_rows if r["generator"] == g], key=lambda r: r["seed"]) for g in GENERATORS}
    base = [r["util_coord_percent"] for r in by_gen["quantum_model"]]
    t4_summary = []
    for g in GENERATORS:
        util = [r["util_coord_percent"] for r in by_gen[g]]
        lo, hi = rc.bootstrap_mean_ci(util)
        dom = [r for r in t4_domain_rows if r["generator"] == g]
        entry = {
            "generator": g,
            "seeds": len(util),
            "normalized_utility_mean": float(np.mean(util)),
            "normalized_utility_median": float(np.median(util)),
            "normalized_utility_ci95": [lo, hi],
            "normalized_utility_L1_mean": float(np.mean([r["util_L1_percent"] for r in by_gen[g]])),
            "conflict_resolution_success_rate_measured_only_percent":
                100.0 * np.mean([r["strict_resolved"] for r in by_gen[g]]),
            "completion_switches_mean": float(np.mean([r["completion_switches"] for r in by_gen[g]])),
            "seeds_using_completion": int(sum(r["completion_switches"] > 0 for r in by_gen[g])),
            "mean_pool_size": float(np.mean([r["pool_size"] for r in dom])),
            "domains_with_fewer_than_16": int(sum(r["pool_size"] < 16 for r in dom)),
            "pool_top1_percent_of_local_optimum_mean": float(np.mean([r["top1_percent_of_local_optimum"] for r in dom])),
            "generation_ms_per_domain_median": float(np.median([r["generation_ms"] for r in dom])),
            "generation_ms_per_domain_p95": float(np.percentile([r["generation_ms"] for r in dom], 95)),
            "paired_vs_quantum_model": rc.paired_bootstrap(util, base),
        }
        if g == "kbest_exact":
            sizes = [r["feasible_configurations"] for r in dom]
            entry["feasible_enumeration_size"] = {"min": int(min(sizes)), "median": float(np.median(sizes)),
                                                  "max": int(max(sizes))}
        t4_summary.append(entry)

    complexity = {
        "quantum_model": "one amplified-sampling execution per domain; 1,024 shots; pool = utility-ranked distinct observed subsets (model, not circuit)",
        "kbest_exact": "2^n subset trials with packing checks (frozen enumerate_feasible), then O(F log F) sort; F = feasible subsets returned",
        "gbls_neighborhood": "v36: deterministic construction + 2 best-improvement Hamming-1/2 sweeps, O(n^2) packer calls; neighbourhood heap O(n^2 log k)",
    }
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": rc.environment(),
        "sources": {
            "frozen_workload": str(rc.FROZEN_WORKLOAD), "frozen_workload_sha256": rc.sha256_file(rc.FROZEN_WORKLOAD),
            "final_runner": str(rc.FINAL_RUNNER), "final_runner_sha256": rc.sha256_file(rc.FINAL_RUNNER),
            "this_script_sha256": rc.sha256_file(__file__),
        },
        "fixed_settings": {"PORTFOLIO_SIZE": mod.PORTFOLIO_SIZE, "AMPLIFICATION_ROUNDS": mod.AMPLIFICATION_ROUNDS,
                           "SHOTS": mod.SHOTS, "seeds": [0, args.seeds - 1], "RU_CAPACITIES": list(mod.RU_CAPACITIES),
                           "coordination": "run_fig5.gap_coordination (feasibility_completion=True for utility; False for measured-only success rate)",
                           "pool_ranking": "utility_desc_count_desc_canonical_index_asc (final runner)"},
        "bootstrap": {"resamples": rc.BOOT_N, "seed": rc.BOOT_SEED, "type": "percentile; paired on seed for differences"},
        "t3_topk_summary": t3_summary,
        "t4_pool_summary": t4_summary,
        "t4_generator_complexity": complexity,
        "elapsed_seconds": time.time() - started,
    }
    rc.write_csv(args.out / "topk_raw.csv", t3_rows)
    rc.write_csv(args.out / "pool_raw.csv", t4_rows)
    rc.write_csv(args.out / "pool_domain_raw.csv", t4_domain_rows)
    rc.write_json(args.out / "pool_summary.json", payload)
    print("T3 summary:")
    for s in t3_summary:
        print(f"  K={s['top_k']:>2}: util {s['normalized_utility_mean']:.3f} "
              f"[{s['normalized_utility_ci95'][0]:.3f},{s['normalized_utility_ci95'][1]:.3f}] "
              f"strict-success {s['conflict_resolution_success_rate_measured_only_percent']:.0f}% "
              f"completion seeds {s['seeds_using_completion']}")
    print("T4 summary:")
    for s in t4_summary:
        p = s["paired_vs_quantum_model"]
        print(f"  {s['generator']:>18}: util {s['normalized_utility_mean']:.3f} "
              f"[{s['normalized_utility_ci95'][0]:.3f},{s['normalized_utility_ci95'][1]:.3f}] "
              f"diff {p['mean_diff']:+.3f} [{p['ci95'][0]:+.3f},{p['ci95'][1]:+.3f}] "
              f"W/L/T {p['wins']}/{p['losses']}/{p['ties']} gen {s['generation_ms_per_domain_median']:.2f} ms")


if __name__ == "__main__":
    main()
