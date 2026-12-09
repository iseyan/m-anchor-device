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


def compare_output_bytes(expected: bytes, actual: bytes, allow_newline_differences: bool) -> dict:
    """Only CRLF/LF translation may be accepted; preserve both raw hashes."""
    expected_lf = expected.replace(b'\r\n', b'\n')
    actual_lf = actual.replace(b'\r\n', b'\n')
    raw_equal = expected == actual
    normalized_equal = expected_lf == actual_lf
    return {
        'expected_sha256': hashlib.sha256(expected).hexdigest(),
        'actual_sha256': hashlib.sha256(actual).hexdigest(),
        'byte_identical': raw_equal,
        'newline_normalized_identical': normalized_equal,
        'expected_lf_sha256': hashlib.sha256(expected_lf).hexdigest(),
        'actual_lf_sha256': hashlib.sha256(actual_lf).hexdigest(),
        'difference_kind': 'none' if raw_equal else ('crlf_lf_only' if normalized_equal else 'content'),
        'match': raw_equal or (allow_newline_differences and normalized_equal),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--newline-policy', choices=('strict', 'crlf_lf'),
                    default='crlf_lf' if os.name == 'nt' else 'strict',
                    help='Windows defaults to accepting CRLF/LF translation only; raw hashes remain recorded')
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
            comparison.append({'file': name, **compare_output_bytes(
                source.read_bytes(), result.read_bytes(), args.newline_policy == 'crlf_lf')})
    receipt = {
        'schema_version': '1.0', 'source_modified': False,
        'python': sys.version, 'platform': platform.platform(),
        'started_at_utc': started, 'finished_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'elapsed_seconds': time.perf_counter() - clock, 'exit_code': returncode,
        'command_template': 'python -B -u BUNDLE/e10/run10.py --out OUTPUT/results',
        'manifest_files_verified': len(manifest['files']), 'comparisons': comparison,
        'newline_policy': args.newline_policy,
        'normalization': 'CRLF bytes to LF bytes only; no whitespace trimming, BOM removal, or JSON rewriting',
        'all_outputs_byte_identical': len(comparison) == 2 and all(r['byte_identical'] for r in comparison),
        'all_outputs_match': len(comparison) == 2 and all(r['match'] for r in comparison),
    }
    (out / 'reproduction.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    if returncode:
        raise SystemExit(returncode)
    if not receipt['all_outputs_match']:
        raise SystemExit('Reproduction differed; inspect results and receipt')


if __name__ == '__main__':
    main()
