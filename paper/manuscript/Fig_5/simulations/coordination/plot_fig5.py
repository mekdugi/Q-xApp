#!/usr/bin/env python3
import csv
import hashlib
import json
import math
import statistics
from pathlib import Path
import figure_style as style

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
NAME = 'Fig5_coordination'
style.OUT, style.NAME = OUT, NAME


def main():
    rows = style.read_csv(ROOT / 'data/figure_data.csv')
    for row in rows:
        for key in ('L_position', 'mean_percent', 'ci95_lower', 'ci95_upper'):
            row[key] = float(row[key])
    original = [dict(row) for row in rows]
    raw = style.read_csv(ROOT / 'experiment/output/raw.csv')
    summary = style.read_csv(ROOT / 'experiment/output/summary.csv')
    template = dict(next(row for row in rows if row['method_key'] == style.HEUR))
    rows = [row for row in rows if row['method_key'] != style.HEUR]
    for plotted, measured in ((style.HEUR, 'ue_order_id'), (style.LS, 'pairswap_local_search')):
        selected = [r for r in raw if r['condition'] == 'uniform_global_permutation' and r['method'] == measured]
        assert len(selected) == 2000
        published = next(r for r in summary if r['condition'] == 'uniform_global_permutation' and r['method'] == measured)
        for stage, field in ((1., 'initial_percent'), (1.5, 'coordinated_percent')):
            means = []
            for seed in range(100):
                subset = [r for r in selected if int(r['seed']) == seed]
                assert sorted(int(r['permutation_index']) for r in subset) == list(range(20))
                assert all(int(r['pool_cap']) == 16 for r in subset)
                means.append(statistics.fmean(float(r[field]) for r in subset))
            mean = statistics.fmean(means)
            assert abs(mean - float(published[field])) < 1e-10
            half = 1.984217 * statistics.stdev(means) / math.sqrt(100)
            row = dict(template)
            row.update(method_key=plotted, method=style.LABELS[plotted], pool_size='16',
                       L_position=stage, mean_percent=mean, seeds='100',
                       ci95_lower=mean-half, ci95_upper=mean+half,
                       source='experiment/output/raw.csv:' + measured,
                       order_repetitions_per_network=20)
            rows.append(row)
    rows.sort(key=lambda r: (style.ORDER.index(r['method_key']), r['L_position']))
    for old in original:
        if old['method_key'] != style.HEUR:
            new = next(r for r in rows if r['method_key'] == old['method_key'] and r['L_position'] == old['L_position'])
            assert new == old
    assert len(set(r['method_key'] for r in rows)) == 8
    OUT.mkdir(exist_ok=True)
    with (OUT / (NAME + '_data.csv')).open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    style.plot(rows, ymin=50.)
    verification = {
        'number_of_methods': 8,
        'ue_order': 'Fig.4 original UE ID order, without utility or utility/PRB sorting',
        'local_search': 'source-defined utility link-order start plus up to three strict-improvement move/swap passes',
        'common_neighborhood_and_pool_cap': 'unchanged one/two-UE neighborhood, P=16',
        'raw_data_sha256': hashlib.sha256((ROOT/'experiment/output/raw.csv').read_bytes()).hexdigest(),
        'networks': 100, 'random_orders_per_network': 20,
        'original_ID_cases_excluded_from_plotted_average': True,
        'all_other_curve_coordinates_unchanged': True,
        'simulation_rerun_for_plot': False,
        'ue_order_color': style.COLORS[style.HEUR],
        'local_search_color': style.COLORS[style.LS],
        'coordination_arrow_y': 60.0, 'coordination_text_y': 60.7,
        'legend': 'compact centered frame, three groups',
        'curves': {m: {'initial': style.value(rows,m,1.),
                       'final': style.value(rows,m,9. if m==style.NEG else 1.5)} for m in style.ORDER},
    }
    (OUT/'plot_verification.json').write_text(json.dumps(verification,indent=2)+'\n')
    print(json.dumps(verification,indent=2))


if __name__ == '__main__':
    main()
