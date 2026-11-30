import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time

for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(key, '1')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiment/source_code'))
import workload as mod
import runner as fin


def one_network(seed):
    network = mod.generate_network(seed)
    enumerated = {x: mod.enumerate_feasible(network.xapps[x]) for x in network.priority}
    options, bit = mod.central_local_options(network, enumerated)
    optimum, optimal_plan, _ = mod.centralized_optimum(network, options, bit)
    milp, milp_plan = mod.centralized_optimum_configuration_milp(network, options, bit)
    assert abs(optimum - milp) <= mod.EXACT_TOLERANCE
    mod.validate_plan(network, optimal_plan)
    mod.validate_plan(network, milp_plan)
    rows = []

    def record(key, stage, plan):
        mod.validate_plan(network, plan)
        value = mod.plan_utility(network, plan)
        assert value <= optimum + mod.EXACT_TOLERANCE
        rows.append(dict(seed=seed, method_key=key, L_position=stage,
                         centralized_utility=optimum, utility=value,
                         normalized_utility=100.0 * value / optimum))

    for key, size in [('qxapp_p8', 8), ('qxapp_p16', 16), ('qxapp_p32', 32),
                      ('exact_topp_p16', 16)]:
        pools = {}
        for x in network.priority:
            problem = network.xapps[x]
            if key.startswith('qxapp'):
                pools[x], _ = fin.utility_ranked_portfolio(mod, problem, seed, enumerated[x], size)
            else:
                subsets, utility, assignments = enumerated[x]
                indices = sorted((i for i in range(len(subsets)) if subsets[i]),
                                 key=lambda i: (-float(utility[i]), i))[:size]
                pools[x] = [mod.Candidate(subsets[i], float(utility[i]), 0, assignments[i])
                            for i in indices]
            assert 1 <= len(pools[x]) <= size
        safe, _, _ = mod.safe_core_and_priority(network, pools)
        coordinated, metadata = fin.gap_coordination(mod, network, pools, feasibility_completion=True)
        assert metadata['resolved']
        record(key, 1.0, safe)
        record(key, 1.5, coordinated)

    pools = {}
    for x in network.priority:
        action, _ = fin.bounded_hungarian_action(mod, network.xapps[x])
        fin.validate_action(network.xapps[x], action)
        pools[x] = [mod.candidate_from_action(network.xapps[x], action)]
    safe, priority, _ = mod.safe_core_and_priority(network, pools)
    record('fixed_priority_conmit', 1.0, safe)
    record('fixed_priority_conmit', 1.5, priority)
    trace, _ = fin.negotiation_trace(mod, network, pools, safe)
    for stage in range(1, 10):
        plan, _ = fin.plan_at_stage(trace, stage)
        record('negotiation_conmit', float(stage), plan)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, result in enumerate(pool.map(one_network, range(100)), 1):
            rows.extend(result)
            if i % 10 == 0:
                print(f'Frozen baselines: {i}/100 networks; {time.perf_counter()-started:.1f}s', flush=True)
    with (args.out / 'raw.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    with (ROOT / 'data/figure_data.csv').open(newline='') as f:
        expected = list(csv.DictReader(f))
    comparisons = []
    for row in expected:
        if row['method_key'] == 'ue_order_nbhd_p16':
            continue
        values = [r['normalized_utility'] for r in rows
                  if r['method_key'] == row['method_key'] and r['L_position'] == float(row['L_position'])]
        assert len(values) == 100
        mean = statistics.fmean(values)
        half = 1.984217 * statistics.stdev(values) / math.sqrt(100)
        diffs = {}
        for field, value in [('mean_percent', mean), ('ci95_lower', mean-half), ('ci95_upper', mean+half)]:
            diffs[field] = value - float(row[field])
            assert abs(diffs[field]) < 1e-9, (row['method_key'], row['L_position'], field, diffs[field])
            row[field] = value
        comparisons.append(dict(method=row['method_key'], stage=row['L_position'], differences=diffs))
    with (ROOT / 'data/figure_data.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(expected[0]))
        writer.writeheader(); writer.writerows(expected)
    report = dict(networks=100, raw_rows=len(rows),
                  centralized_DP_matches_configuration_MILP=True,
                  all_means_and_CIs_match_archived_figure=True,
                  maximum_absolute_difference=max(abs(v) for r in comparisons for v in r['differences'].values()),
                  comparisons=comparisons, elapsed_seconds=time.perf_counter()-started)
    (args.out / 'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'comparisons'}, indent=2))


if __name__ == '__main__':
    main()
