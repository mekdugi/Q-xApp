#!/usr/bin/env python3
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parent


def compare_csv(actual, expected):
    with actual.open(newline='') as f:
        a = list(csv.DictReader(f))
    with expected.open(newline='') as f:
        b = list(csv.DictReader(f))
    assert len(a) == len(b), (actual, len(a), len(b))
    for i, (x, y) in enumerate(zip(a, b)):
        assert x.keys() == y.keys()
        for key in x:
            if x[key] == y[key]:
                continue
            try:
                close = abs(float(x[key]) - float(y[key])) < 1e-9
            except ValueError:
                close = False
            assert close, (actual, i, key, x[key], y[key])
    return len(a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=('plot', 'all'), default='plot')
    ap.add_argument('--out', type=Path, default=ROOT / 'reproduced')
    ap.add_argument('--workers', type=int, default=4)
    args = ap.parse_args()
    out = args.out.resolve()
    if out.exists():
        ap.error('--out must be a new directory; existing results are never overwritten')
    if args.workers < 1:
        ap.error('--workers must be at least 1')
    checks = 0
    for line in (ROOT / 'SHA256SUMS.txt').read_text().splitlines():
        digest, relative = line.split('  ', 1)
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest, relative
        checks += 1
    started = time.perf_counter()
    out.mkdir(parents=True)
    for name in ('plot_fig5.py', 'figure_style.py'):
        shutil.copy2(ROOT / name, out / name)
    for name in ('data', 'baselines', 'experiment/source_code', 'experiment/references'):
        shutil.copytree(ROOT / name, out / name, ignore=shutil.ignore_patterns('__pycache__', 'port_driver'))
    for name in ('run_comparison.py', 'verify_port.py'):
        shutil.copy2(ROOT / 'experiment' / name, out / 'experiment' / name)
    with zipfile.ZipFile(ROOT / 'experiment/saved_results.zip') as z:
        for member in z.namelist():
            target = (out / 'experiment' / member).resolve()
            assert target.is_relative_to(out / 'experiment'), member
        z.extractall(out / 'experiment')
    report = dict(mode=args.mode, input_files_verified=checks, python=sys.version,
                  platform=platform.platform(), workers=args.workers)

    def run(relative, *arguments):
        subprocess.run([sys.executable, str(out / relative), *map(str, arguments)],
                       cwd=out, check=True,
                       env={**os.environ, 'MPLBACKEND': 'Agg', 'OMP_NUM_THREADS': '1',
                            'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1'})

    if args.mode == 'all':
        saved = out / 'archived_experiment_output'
        (out / 'experiment/output').rename(saved)
        run('experiment/verify_port.py')
        run('experiment/run_comparison.py', '--networks', 100, '--orders', 20,
            '--workers', args.workers, '--out', out / 'experiment/output')
        report['experiment_rows_verified'] = {
            name: compare_csv(out / 'experiment/output' / name, saved / name)
            for name in ('raw.csv', 'local.csv', 'summary.csv', 'paired_differences.csv')}
        run('baselines/recompute.py', '--workers', args.workers, '--out', out / 'baseline_output')
        report['baseline_verification'] = json.loads((out / 'baseline_output/verification.json').read_text())
        report['port_verification'] = json.loads((out / 'experiment/port_verification.json').read_text())
    run('plot_fig5.py')
    figure_data = 'Fig5_coordination_data.csv'
    report['figure_coordinates_verified'] = compare_csv(out / 'output' / figure_data, ROOT / 'output' / figure_data)
    import numpy, scipy, matplotlib
    report['versions'] = dict(numpy=numpy.__version__, scipy=scipy.__version__, matplotlib=matplotlib.__version__)
    report['elapsed_seconds'] = time.perf_counter() - started
    report['all_checks_passed'] = True
    (out / 'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='baseline_verification'}, indent=2))


if __name__ == '__main__':
    main()
