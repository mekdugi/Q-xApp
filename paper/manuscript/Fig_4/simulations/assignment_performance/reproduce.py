from pathlib import Path
import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def read_rows(path, keys):
    rows = list(csv.DictReader(path.open()))
    result = {tuple(row[k] for k in keys): row for row in rows}
    assert len(rows) == len(result), f'Duplicate keys in {path}'
    return result


def compare_csv(expected, actual, keys, numeric):
    old, new = read_rows(expected, keys), read_rows(actual, keys)
    assert old.keys() == new.keys(), f'Row keys differ: {actual}'
    for key, row in old.items():
        for name in numeric:
            assert abs(float(row[name])-float(new[key][name])) <= 1e-9, (key, name)
        if 'input_sha256' in row:
            assert row['input_sha256'] == new[key]['input_sha256'], key
    return len(old)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--mode', choices=['plot', 'classical', 'quantum'], default='classical')
    p.add_argument('--variant', choices=['both', 'labeled', 'unlabeled'], default='both')
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    if args.workers < 1:
        p.error('--workers must be positive')
    out = (args.output or ROOT/'_reproduced'/args.mode).resolve()
    if out == ROOT or out in ROOT.parents or out.exists():
        p.error('--output must be a new directory, separate from the source package')
    shutil.copytree(ROOT, out, ignore=shutil.ignore_patterns('_reproduced', '__pycache__', '*.pyc'))
    env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MPLBACKEND='Agg')
    commands = []
    if args.mode == 'quantum':
        commands.append([sys.executable, 'run_benchmarks.py', '--workers', str(args.workers)])
    if args.mode != 'plot':
        commands.append([sys.executable, 'update_four_methods.py'])
    commands.append([sys.executable, 'plot_fig4.py', '--variant', args.variant])
    with (out/'reproduce.log').open('w') as log:
        for cmd in commands:
            print('Running:', ' '.join(cmd[1:]), flush=True)
            log.write('COMMAND: '+' '.join(cmd)+'\n'); log.flush()
            subprocess.run(cmd, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    cases = compare_csv(ROOT/'results/assignment_performance_per_input.csv',
                        out/'results/assignment_performance_per_input.csv',
                        ['use_case', 'case', 'method'],
                        ['utility', 'local_optimum', 'normalized_percent', 'optimum_hit'])
    means = compare_csv(ROOT/'results/assignment_performance_summary.csv',
                        out/'results/assignment_performance_summary.csv',
                        ['use_case', 'method'], ['n_inputs', 'mean_percent'])
    from PIL import Image, ImageChops
    variants = ['', '_labeled'] if args.variant == 'both' else ['_labeled' if args.variant == 'labeled' else '']
    images = []
    for suffix in variants:
        for prefix in ['fig4_local_utility', 'fig4_with_local_utility']:
            name = prefix+suffix+'.png'
            expected = Image.open(ROOT/'figures'/name).convert('RGB')
            actual = Image.open(out/'figures'/name).convert('RGB')
            assert expected.size == actual.size and ImageChops.difference(expected, actual).getbbox() is None, name
            images.append(name)
    report = {
        'mode': args.mode, 'variant': args.variant, 'per_input_rows_matched': cases,
        'summary_rows_matched': means, 'png_pixel_matches': images,
        'numeric_tolerance': 1e-9,
        'input_sha256': hashlib.sha256((ROOT/'results/benchmark_inputs.json').read_bytes()).hexdigest(),
        'environment': {'python': platform.python_version(), **{name: importlib.metadata.version(name)
            for name in ['numpy', 'scipy', 'matplotlib', 'qiskit', 'pillow']}},
        'quantum_execution': ('QoS/NES solvers rerun; TS retained from recorded adaptive run'
                              if args.mode == 'quantum' else 'No new quantum execution'),
        'passed': True,
    }
    (out/'verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    print('Outputs:', out)


if __name__ == '__main__':
    main()
