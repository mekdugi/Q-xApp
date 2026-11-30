import argparse
import hashlib
import io
import json
import tarfile
from pathlib import Path
from check_ue4 import inspect_matrix_log, imsi4_rows, summary, compare_saved

HERE = Path(__file__).resolve().parent


class JoinedParts(io.RawIOBase):
    def __init__(self, paths):
        super().__init__()
        self.paths = iter(paths)
        self.current = None

    def readable(self):
        return True

    def readinto(self, buffer):
        while True:
            if self.current is None:
                path = next(self.paths, None)
                if path is None:
                    return 0
                self.current = path.open('rb')
            count = self.current.readinto(buffer)
            if count:
                return count
            self.current.close()
            self.current = None

    def close(self):
        if self.current is not None:
            self.current.close()
        super().close()


def verify_dataset(manifest, destination=None):
    expected = {row['path']: row for row in manifest['files']}
    filenames = [part['path'] for part in manifest.get('parts', [])] or [manifest['archive']]
    paths = [HERE / name for name in filenames]
    combined = hashlib.sha256()
    for path in paths:
        with path.open('rb') as source:
            while chunk := source.read(1024 * 1024):
                combined.update(chunk)
    assert combined.hexdigest() == manifest['archive_sha256'], 'Combined compressed archive differs'
    dataset = Path(manifest['source_directory']).name
    seen, rows = set(), {}
    mode = 'r|xz' if manifest['archive'].endswith('.xz') else 'r|gz'
    with io.BufferedReader(JoinedParts(paths)) as source, tarfile.open(fileobj=source, mode=mode) as archive:
        for member in archive:
            assert member.isfile() and member.name.startswith(dataset + '/')
            relative = member.name[len(dataset) + 1:]
            assert relative in expected and relative not in seen
            assert member.size == expected[relative]['bytes']
            seen.add(relative)
            sink = None
            if destination:
                output = destination / member.name
                assert output.resolve().is_relative_to(destination.resolve())
                output.parent.mkdir(parents=True, exist_ok=True)
                sink = output.open('wb')
            capture = relative.startswith('run_') and (relative.endswith('/xapp.txt') or '/cu-cp-cell-' in relative)
            text_chunks, digest = [], hashlib.sha256()
            try:
                with archive.extractfile(member) as content:
                    while chunk := content.read(1024 * 1024):
                        digest.update(chunk)
                        if capture:
                            text_chunks.append(chunk)
                        if sink:
                            sink.write(chunk)
            finally:
                if sink:
                    sink.close()
            assert digest.hexdigest() == expected[relative]['sha256'], relative
            if capture:
                run = relative.split('/')[0]
                row = rows.setdefault(run, {'run': run, 'rate_matrix_count': 0,
                                           'imsi4_measurement_rows': 0, 'matrix_checks': []})
                text = b''.join(text_chunks).decode('utf-8', errors='replace')
                if relative.endswith('/xapp.txt'):
                    row['matrix_checks'] = inspect_matrix_log(text)
                    row['rate_matrix_count'] = len(row['matrix_checks'])
                else:
                    row['imsi4_measurement_rows'] += imsi4_rows(text)
    assert seen == expected.keys()
    if 'historical_run_tree_digest' in manifest:
        listing = ''.join(f"{expected[name]['sha256']}  {name}\n" for name in sorted(expected) if name.startswith('run_'))
        assert hashlib.sha256(listing.encode()).hexdigest() == manifest['historical_run_tree_digest']
        actual = [rows[key] for key in sorted(rows)]
        reference = json.loads((HERE / 'checks/ue4_matrix_checks.json').read_text())
        print('DERIVED_FLOAT_MAX_DIFFERENCE=' + str(compare_saved(actual, reference)), flush=True)
        print('UE4_RECOMPUTED=' + json.dumps(summary(actual)), flush=True)
    print(f'RAW_BYTES=PASS {dataset} files={len(seen)} bytes={manifest["total_bytes"]}', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--extract-to', type=Path, help='Optional output folder; omit to verify without writing 1.7 GiB')
    args = parser.parse_args()
    for path in sorted(HERE.glob('*_manifest.json')):
        verify_dataset(json.loads(path.read_text()), args.extract_to)


if __name__ == '__main__':
    main()
