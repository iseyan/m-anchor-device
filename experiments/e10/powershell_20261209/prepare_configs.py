"""Convert received complete probability CSVs into independent-runner inputs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


BUNDLE_SHA256 = '5ef03f2e4ffd0699c6dae2d597e4eb605aab6543087efd6803b995ea82fce4c2'
KEY_BITS = [0, 1, 2, 3, 4, 6, 8, 10, 12, 14, 16]


def prepare(bundle: Path, out: Path) -> None:
    if out.exists():
        raise ValueError('Refusing to overwrite an existing configuration directory')
    out.mkdir(parents=True)
    for name in ('D4', 'D4u', 'D6'):
        path = bundle / 'e10' / 'probability_tables' / (name + '.csv')
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        fields = [key for key in rows[0] if key != 'probability']
        probabilities = [float(row['probability']) for row in rows]
        labels = [json.dumps([row[key] for key in fields], ensure_ascii=False,
                             separators=(',', ':')) for row in rows]
        if len(set(labels)) != len(rows):
            raise ValueError('Repeated content in probability table: ' + name)
        if abs(math.fsum(probabilities) - 1) >= 1e-12:
            raise ValueError('Probability table does not sum to one: ' + name)
        config = {
            'experiment_id': f'E10-independent-{name}-received-bundle-20261209',
            'provenance': {
                'origin': 'ChatGPT independent count-model implementation with received complete probability CSV; not the original-code reproduction',
                'source_csv': f'e10/probability_tables/{name}.csv',
                'source_csv_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'source_bundle_sha256': BUNDLE_SHA256,
                'field_order': fields,
                'original_code_available': True,
                'original_trial_count_known': True,
                'original_seed_known': True,
                'sampling_plan': '20000 trials for each of the original 11 key-bit settings, chosen before this independent run; seed 20261209 retained from earlier independent uniform run',
            },
            'model': 'ideal_candidate_list', 'seed': 20261209, 'trials': 20000,
            'key_bits': KEY_BITS,
            'distribution': {'id': name, 'type': 'explicit', 'probabilities': probabilities,
                             'labels': labels},
        }
        output = out / (name + '.json')
        output.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n',
                          encoding='utf-8', newline='\n')
        print(name, len(rows), hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    prepare(args.bundle, args.out)
