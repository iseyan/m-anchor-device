"""File-based probes avoid Windows PowerShell 5.1 native -c quote handling."""
from __future__ import annotations

import argparse
import json
import struct
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('python', 'dependencies'))
    mode = parser.parse_args().mode
    if mode == 'python':
        print(json.dumps({
            'executable': sys.executable, 'major': sys.version_info.major,
            'minor': sys.version_info.minor, 'version': sys.version.split()[0],
            'bits': struct.calcsize('P') * 8,
        }, ensure_ascii=True))
        return 0
    try:
        import numpy as np
        if np.__version__ != '2.3.5':
            raise RuntimeError('NumPy 2.3.5 is required; found ' + np.__version__)
    except (ImportError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print('NumPy ' + np.__version__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
