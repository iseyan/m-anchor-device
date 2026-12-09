"""Run the received E10 unchanged; preserve supplied output and compare bytes."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    bundle = args.bundle.resolve()
    out = args.out.resolve()
    if out.exists():
        raise SystemExit('Refusing to overwrite existing reproduction directory')
    manifest = json.loads((bundle / 'MANIFEST.json').read_text(encoding='utf-8'))
    for row in manifest['files']:
        path = bundle / row['path']
        if path.stat().st_size != row['bytes'] or sha256(path) != row['sha256']:
            raise SystemExit('Input checksum mismatch: ' + row['path'])
    out.mkdir(parents=True)
    command = [sys.executable, '-B', '-u', str(bundle / 'e10' / 'run10.py'),
               '--out', str(out / 'results')]
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    clock = time.perf_counter()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    with (out / 'stdout.txt').open('w', encoding='utf-8', newline='\n') as log:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding='utf-8', env=env)
        for line in process.stdout:
            log.write(line)
            log.flush()
            print(line, end='', flush=True)
        returncode = process.wait()
    comparison = []
    if returncode == 0:
        for name in ('summary.json', 'results.md'):
            source = bundle / 'e10' / 'results' / name
            result = out / 'results' / name
            comparison.append({'file': name, 'expected_sha256': sha256(source),
                               'actual_sha256': sha256(result),
                               'byte_identical': source.read_bytes() == result.read_bytes()})
    receipt = {
        'schema_version': '1.0', 'source_modified': False,
        'python': sys.version, 'platform': platform.platform(),
        'started_at_utc': started, 'finished_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'elapsed_seconds': time.perf_counter() - clock, 'exit_code': returncode,
        'command_template': 'python -B -u BUNDLE/e10/run10.py --out OUTPUT/results',
        'manifest_files_verified': len(manifest['files']), 'comparisons': comparison,
        'all_outputs_byte_identical': len(comparison) == 2 and all(r['byte_identical'] for r in comparison),
    }
    (out / 'reproduction.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    if returncode:
        raise SystemExit(returncode)
    if not receipt['all_outputs_byte_identical']:
        raise SystemExit('Reproduction differed; inspect results and receipt')


if __name__ == '__main__':
    main()
