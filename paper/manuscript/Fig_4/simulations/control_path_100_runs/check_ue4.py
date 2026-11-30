import argparse
import csv
import io
import json
import re
from pathlib import Path


def inspect_matrix_log(text):
    matrices = []
    pattern = r'Rate matrix \(bps/Hz\):\s*\n[^\n]*\n((?:[^\n]*UE [0-3]:[^\n]*\n){4})'
    for match in re.finditer(pattern, text):
        rows, labels = [], []
        for expected, line in enumerate(match.group(1).splitlines()):
            row = re.search(r'UE (\d):\s*([-+\d.eE]+)\s+([-+\d.eE]+)\s+([-+\d.eE]+)', line)
            assert row and int(row[1]) == expected
            rows.append([float(row[i]) for i in (2, 3, 4)])
            labels.append(line)
        means = []
        for cell in range(3):
            positive = [rows[u][cell] for u in range(3) if rows[u][cell] > .01]
            means.append(sum(positive) / len(positive) if positive else rows[3][cell])
        delta = max(abs(rows[3][c] - means[c]) for c in range(3))
        matrices.append({
            'index': len(matrices) + 1, 'ue4': rows[3], 'mean_other_positive': means,
            'max_delta': delta, 'matches_mean_with_rounding': delta <= .00011,
            'stale': '[stale]' in labels[3],
            'threshold_boundary': any(abs(x - .01) <= .000051 for row in rows[:3] for x in row),
        })
    return matrices


def imsi4_rows(text):
    rows = csv.reader(io.StringIO(text))
    next(rows, None)
    return sum(len(row) > 7 and row[6] == '4' for row in rows)


def summary(rows):
    return {
        'runs': len(rows), 'matrices': sum(x['rate_matrix_count'] for x in rows),
        'imsi4_measurement_rows': sum(x['imsi4_measurement_rows'] for x in rows),
        'matches_mean': sum(m['matches_mean_with_rounding'] for r in rows for m in r['matrix_checks']),
        'stale': sum(m['stale'] for r in rows for m in r['matrix_checks']),
        'threshold_boundary': sum(m['threshold_boundary'] for r in rows for m in r['matrix_checks']),
    }


def compare_saved(actual, reference):
    assert len(actual) == len(reference)
    maximum = 0.0
    for row, saved in zip(actual, reference):
        assert row.keys() == saved.keys()
        for key in ('run', 'rate_matrix_count', 'imsi4_measurement_rows'):
            assert row[key] == saved[key], key
        assert len(row['matrix_checks']) == len(saved['matrix_checks'])
        for a, b in zip(row['matrix_checks'], saved['matrix_checks']):
            assert a.keys() == b.keys()
            for key in a:
                if key not in ('mean_other_positive', 'max_delta'):
                    assert a[key] == b[key], (row['run'], a['index'], key)
            assert len(a['mean_other_positive']) == len(b['mean_other_positive']) == 3
            pairs = list(zip(a['mean_other_positive'], b['mean_other_positive']))
            pairs.append((a['max_delta'], b['max_delta']))
            for x, y in pairs:
                difference = abs(x - y)
                assert difference <= 1e-12, (row['run'], a['index'], difference)
                maximum = max(maximum, difference)
    assert summary(actual) == summary(reference)
    return maximum


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('batch', type=Path)
    args = parser.parse_args()
    rows = []
    for run in sorted(args.batch.glob('run_*')):
        matrices = inspect_matrix_log((run / 'xapp.txt').read_text(errors='replace'))
        rows.append({'run': run.name, 'rate_matrix_count': len(matrices),
                     'imsi4_measurement_rows': sum(imsi4_rows(p.read_text()) for p in run.glob('cu-cp-cell-*.txt')),
                     'matrix_checks': matrices})
    assert len(rows) == 100 and all(r['rate_matrix_count'] == 15 for r in rows)
    expected = json.loads((Path(__file__).parent / 'checks/ue4_matrix_checks.json').read_text())
    print('DERIVED_FLOAT_MAX_DIFFERENCE=' + str(compare_saved(rows, expected)))
    print(json.dumps(summary(rows), indent=2))


if __name__ == '__main__':
    main()
