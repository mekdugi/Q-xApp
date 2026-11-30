from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import itertools
import json
import platform
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'source'
OUT = ROOT / 'results'
METHODS = ['UE-order', 'Link-order', 'Hungarian', 'Proposed']
sys.path.insert(0, str(SOURCE))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract_function(path, name, namespace):
    nodes = ast.parse(path.read_text()).body
    node = next(n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace[name]


def feasible_assignments(n, m, capacity):
    return np.array([a for a in itertools.product(range(m), repeat=n)
                     if all(a.count(c) <= capacity[c] for c in range(m))], dtype=int)


def classical(matrix, capacity):
    n, m = matrix.shape
    remaining = list(capacity)
    ue = []
    for u in range(n):
        c = max((c for c in range(m) if remaining[c] > 0), key=lambda c: matrix[u, c])
        ue.append(c)
        remaining[c] -= 1
    remaining = list(capacity)
    link = [-1] * n
    for index in np.argsort(-matrix.ravel(), kind='stable'):
        u, c = divmod(int(index), m)
        if link[u] < 0 and remaining[c] > 0:
            link[u] = c
            remaining[c] -= 1
    slots = np.repeat(np.arange(m), capacity)
    rows, col = linear_sum_assignment(matrix[:, slots], maximize=True)
    hung = np.zeros(n, dtype=int)
    hung[rows] = slots[col]
    return {'UE-order': ue, 'Link-order': link, 'Hungarian': hung.tolist()}


def checked_score(matrix, assignment, capacity):
    n, m = matrix.shape
    a = np.asarray(assignment, dtype=int)
    assert a.shape == (n,) and np.all((a >= 0) & (a < m))
    assert np.all(np.bincount(a, minlength=m) <= capacity)
    return float(matrix[np.arange(n), a].sum())


def evaluate_classical(case):
    usecase, key, family, matrix, capacity = case
    matrix = np.asarray(matrix, dtype=float)
    all_a = feasible_assignments(*matrix.shape, capacity)
    values = matrix[np.arange(matrix.shape[0]), all_a].sum(axis=1)
    optimum = float(values.max())
    assignments = classical(matrix, capacity)
    rows = []
    digest = hashlib.sha256(matrix.astype('<f8').tobytes()).hexdigest()
    for method, a in assignments.items():
        score = checked_score(matrix, a, capacity)
        rows.append(make_row(usecase, key, family, method, score, optimum,
                             a, digest, 'new_classical_execution'))
    assert abs(rows[2]['utility'] - optimum) < 1e-9
    return matrix, values, optimum, digest, rows


def make_row(usecase, key, family, method, score, optimum, assignment, digest, origin):
    assert -1e-9 <= score <= optimum + 1e-9
    return {'use_case': usecase, 'case': key, 'family': family, 'method': method,
            'utility': score, 'local_optimum': optimum,
            'normalized_percent': 100. * score / optimum if optimum > 0 else 100.,
            'optimum_hit': int(abs(score - optimum) <= 1e-9),
            'assignment': '' if assignment is None else '-'.join(str(int(x)) for x in assignment),
            'input_sha256': digest, 'provenance': origin}


def circuit_worker(case):
    usecase, key, family, _, capacity = case
    matrix, values, optimum, digest, rows = evaluate_classical(case)
    if usecase == 'QoS':
        import dqna_qos as solver
    else:
        import dqna_42 as solver
    a, score, feasible_mass, circuit = solver.quantum_solve(matrix, 0, 1)
    assert a is not None
    actual = checked_score(matrix, a, capacity)
    assert abs(score - actual) < 1e-9
    route = ('released_flat_row_classical_branch' if circuit is None
             else 'new_qiskit_reference_statevector_execution')
    rows.append(make_row(usecase, key, family, 'Proposed', actual, optimum, a, digest, route))
    return rows


def write_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    begin = time.time()
    generate_ts = extract_function(SOURCE/'validate_dqna_ts.py', 'gen_cases', {'np': np})
    ts = generate_ts(np.random.default_rng(20260702), quick=False)
    protocol = json.loads((SOURCE/'adaptive_protocol.json').read_text())
    records = {r['key']: r for r in csv.DictReader((SOURCE/'adaptive_refdefault.csv').open())}
    reference = {r['key']: r for r in csv.DictReader((SOURCE/'ts_reference_per_input.csv').open())}
    keyed, seen = [], Counter()
    for family, matrix in ts:
        key = f'{family}_{seen[family]}'
        seen[family] += 1
        keyed.append([key, family, matrix.tolist()])
    suite_hash = hashlib.sha256(json.dumps(keyed, separators=(',', ':')).encode()).hexdigest()
    assert suite_hash == protocol['config']['suite_content_sha256']
    assert sha(SOURCE/'snapshot_dqna_ts.py') == protocol['config']['dqna_ts_sha256']
    assert sha(SOURCE/'validate_dqna_ts.py') == protocol['config']['generator_sha256']
    assert len(keyed) == len(records) == len(reference) == 1060
    all_rows = []
    input_records = []
    for key, family, matrix in keyed:
        case = ('TS', key, family, matrix, [2, 2, 2])
        mat, values, optimum, digest, rows = evaluate_classical(case)
        rec, ref = records[key], reference[key]
        assert rec['no_candidate'] == '0'
        assert digest == ref['input_sha256']
        assert abs(float(rec['optimum']) - optimum) < 1e-9
        assert abs(rows[0]['utility'] - float(ref['ue_utility'])) < 1e-9
        assert abs(rows[1]['utility'] - float(ref['link_utility'])) < 1e-9
        score = float(rec['score'])
        assert np.min(np.abs(values-score)) < 1e-9
        rows.append(make_row('TS', key, family, 'Proposed', score, optimum, None, digest,
                             'recorded_adaptive_reference_statevector_execution'))
        all_rows.extend(rows)
        input_records.append({'use_case':'TS', 'case':key, 'family':family, 'matrix':matrix,
                              'capacity':[2,2,2], 'input_sha256':digest})
    print('TS: 1,060 byte-identical inputs verified; classical methods recomputed.', flush=True)

    generate_nes = extract_function(SOURCE/'validate_nes_suite.py', 'gen_cases',
                                    {'np':np, 'SEED':20260721})
    nes = [('NES', f'nes_{i:03d}', family, matrix.tolist(), [2,2])
           for i,(family,matrix) in enumerate(generate_nes())]
    qos = [('QoS', f'qos_{i:04d}', 'exhaustive_0_1_10',
            [list(combo[:4]),list(combo[4:])], [1,1,1,1])
           for i,combo in enumerate(itertools.product((0.,1.,10.),repeat=8))]
    assert len(nes) == 306 and len(qos) == 6561
    tasks = nes + qos
    for usecase,key,family,matrix,capacity in tasks:
        digest = hashlib.sha256(np.asarray(matrix,dtype='<f8').tobytes()).hexdigest()
        input_records.append({'use_case':usecase,'case':key,'family':family,'matrix':matrix,
                              'capacity':capacity, 'input_sha256':digest})
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, rows in enumerate(pool.map(circuit_worker, tasks, chunksize=16),1):
            all_rows.extend(rows)
            if i % 500 == 0 or i == 306 or i == len(tasks):
                print(f'Circuit cases {i}/{len(tasks)}; elapsed {time.time()-begin:.1f} s',flush=True)
    summary = []
    for usecase in ['TS','QoS','NES']:
        for method in METHODS:
            selected = [r for r in all_rows if r['use_case']==usecase and r['method']==method]
            x = np.array([r['normalized_percent'] for r in selected])
            summary.append({'use_case':usecase,'method':method,'n_inputs':len(selected),
                            'mean_percent':float(x.mean()),'min_percent':float(x.min()),
                            'std_percent':float(x.std(ddof=1)),
                            'optimum_hit_percent':100.*np.mean([r['optimum_hit'] for r in selected]),
                            'mean_raw_utility':float(np.mean([r['utility'] for r in selected]))})
    write_csv(OUT/'local_utility_per_input.csv',all_rows)
    write_csv(OUT/'local_utility_summary.csv',summary)
    (OUT/'benchmark_inputs.json').write_text(json.dumps(input_records, separators=(',',':'))+'\n')
    import qiskit, scipy
    metadata = {
        'source_repo':'Q-xApp development repository',
        'source_commit':'53d76c981ec89f6a24865c22656e806cf21533e2',
        'python':platform.python_version(), 'numpy':np.__version__,
        'qiskit':qiskit.__version__, 'scipy':scipy.__version__,
        'ts_input_suite_sha256':suite_hash,
        'ts_proposed_source':'recorded adaptive reference-statevector run; not rerun here',
        'ts_proposed_protocol':protocol['config'],
        'qos_nes_proposed':'unmodified main-branch quantum_solve(matrix,0,1); reference backend, top-K probability ranking, no finite-shot sampling',
        'qos_top_k':8,'nes_top_k':4,
        'qos_flat_row_classical_branch_count':sum(r['use_case']=='QoS' and r['provenance']=='released_flat_row_classical_branch' for r in all_rows),
        'normalization':'arithmetic mean of 100 * returned local utility / exhaustive local optimum; zero/zero=100',
        'source_sha256':{p.name:sha(p) for p in sorted(SOURCE.iterdir()) if p.is_file()},
        'validations':{'ts_exact_input_hash':True,'all_returned_new_assignments_feasible':True,
                       'hungarian_equals_independent_exhaustive_optimum':True,
                       'ts_recorded_score_has_feasible_witness':True},
        'boundary':'offline local solver benchmarks; distinct from original Fig.4 100-run closed-loop trajectories; no QPU/no noise; suites differ across use cases',
        'elapsed_seconds':time.time()-begin}
    (OUT/'metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')
    for row in summary: print(json.dumps(row),flush=True)


if __name__ == '__main__':
    main()
