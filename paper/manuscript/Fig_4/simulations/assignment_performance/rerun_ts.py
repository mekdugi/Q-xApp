from pathlib import Path
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--quick', type=int, help='Run only the first N original holdout cases')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--output', type=Path, default=ROOT/'_reproduced'/'ts')
    args = p.parse_args()
    if args.quick is not None and args.quick < 1:
        p.error('--quick must be positive')
    out = args.output.resolve()
    if out == ROOT or out in ROOT.parents:
        p.error('--output must be separate from the source package')
    protocol = json.loads((ROOT/'source/adaptive_protocol.json').read_text())['config']
    mapping = [('snapshot_dqna_ts.py', 'flexric/xApp/dqna_ts.py', 'dqna_ts_sha256'),
               ('validate_dqna_ts.py', 'scripts/validate_dqna_ts.py', 'generator_sha256'),
               ('ts_holdout_run.py', 'scripts/ts_holdout_run.py', 'runner_sha256')]
    for source, destination, field in mapping:
        src, dst = ROOT/'source'/source, out/destination
        assert hashlib.sha256(src.read_bytes()).hexdigest() == protocol[field], source
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            assert dst.read_bytes() == src.read_bytes(), destination
        else:
            shutil.copyfile(src, dst)
    report_path = out/'holdout_report.json'
    cmd = [sys.executable, str(out/'scripts/ts_holdout_run.py'), '--suite', 'holdout',
           '--confirm-holdout', '--out', str(report_path)]
    if args.quick is not None:
        cmd += ['--quick', str(args.quick)]
    if args.resume:
        cmd += ['--resume']
    subprocess.run(cmd, env=dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1'), check=True)
    report = json.loads(report_path.read_text())
    assert report['config']['suite_content_sha256'] == protocol['suite_content_sha256']
    original = {r['key']: r for r in csv.DictReader((ROOT/'source/adaptive_refdefault.csv').open())}
    for row in report['results']:
        ref = original[row['key']]
        for field in ['no_candidate', 'score', 'optimum']:
            assert abs(float(row[field])-float(ref[field])) <= 1e-9, (row['key'], field)
    verification = {'evaluated_cases': report['evaluated_cases'],
                    'final_complete': report['final_complete'],
                    'scores_match_recorded_run': True,
                    'solver_runner_generator_hashes_match': True,
                    'full_suite_hash_matches': True,
                    'environment': report['config']['environment'],
                    'execution': 'original Qiskit reference-statevector circuit with seeded sampling'}
    (out/'verification.json').write_text(json.dumps(verification, indent=2)+'\n')
    print(json.dumps(verification, indent=2))


if __name__ == '__main__':
    main()
