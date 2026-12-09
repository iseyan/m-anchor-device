"""Verify the packaged artifacts against their recorded SHA-256 and byte sizes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "ARTIFACTS.json").read_text(encoding="utf-8"))
    failures = []
    for row in manifest["files"]:
        path = root / row["path"]
        if not path.is_file():
            failures.append({"file": row["path"], "error": "missing"})
            continue
        raw = path.read_bytes()
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            failures.append({"file": row["path"], "error": "checksum or byte size mismatch"})
    result = {"verified_files": len(manifest["files"]), "all_match": not failures, "failures": failures}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
