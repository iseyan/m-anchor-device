#!/usr/bin/env python3
"""Audit a supplied public expression table; no LLM calls or semantic scoring."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys


def audit_table(table):
    """Check complete message/variant coverage and a public inverse per variant."""
    if not isinstance(table, dict) or table.get("schema_version") != "1.0":
        raise ValueError("table must be an object with schema_version '1.0'")
    messages = table.get("message_ids")
    variants = table.get("variants")
    rows = table.get("rows")
    if not isinstance(messages, list) or not messages:
        raise ValueError("message_ids must be a nonempty list")
    if not all(isinstance(m, str) and m for m in messages):
        raise ValueError("message_ids must contain nonempty strings")
    if len(set(messages)) != len(messages):
        raise ValueError("duplicate message_id")
    if not isinstance(variants, list) or not variants:
        raise ValueError("variants must be a nonempty list")
    if not all(type(v) in (str, int) and str(v) for v in variants):
        raise ValueError("variant identifiers must be strings or integers")
    variants = [str(v) for v in variants]
    if len(set(variants)) != len(variants):
        raise ValueError("duplicate variant identifier")
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    expected = {(m, v) for m in messages for v in variants}
    seen = set()
    inverses = {v: defaultdict(list) for v in variants}
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"row {i} must be an object")
        if not isinstance(row.get("message_id"), str):
            raise ValueError(f"row {i}: message_id must be a string")
        if type(row.get("variant")) not in (str, int):
            raise ValueError(f"row {i}: invalid variant")
        key = (row["message_id"], str(row["variant"]))
        if key not in expected:
            raise ValueError(f"row {i}: unknown message/variant pair")
        if key in seen:
            raise ValueError(f"row {i}: duplicate message/variant pair")
        text = row.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError(f"row {i}: text must be a nonempty string")
        seen.add(key)
        inverses[key[1]][text].append(key[0])
    missing = expected - seen
    if missing:
        raise ValueError(f"incomplete table: {len(missing)} missing message/variant pairs")
    collisions = [
        {"variant": v, "message_ids": ids, "text": text}
        for v, inverse in inverses.items()
        for text, ids in inverse.items()
        if len(ids) > 1
    ]
    by_variant = {
        v: all(len(ids) == 1 for ids in inverse.values())
        for v, inverse in inverses.items()
    }
    return {
        "status": "audit_completed",
        "message_count": len(messages),
        "variants": variants,
        "row_count": len(rows),
        "complete": True,
        "injective_by_variant": by_variant,
        "collision_groups": collisions,
        "lossless_public_inverse_given_variant": all(by_variant.values()),
        "conditional_conclusion": (
            "With a public table, a variant already known in the original observation "
            "at each candidate position, and "
            "identical processing of the true and decoy candidates, the original "
            "message at every position is recoverable. The ideal-model optimal "
            "content-guessing rate is then identical, candidate list by candidate list."
            if not collisions else
            "A lossless per-variant inverse is unavailable. This audit does not "
            "establish equality of optimal content-guessing rates."
        ),
        "semantic_readback_checked": False,
        "human_readability_checked": False,
        "original_e10_q3_attack_suite_rerun": False,
        "source_provenance_as_supplied": table.get("provenance"),
        "limitations": [
            "Injectivity is not a check that all four fields appear in the sentence.",
            "The original seven attackers are not reexecuted by this audit.",
            "This is not a quantum-security certification.",
        ],
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args(argv)
    try:
        raw = args.table.read_bytes()
        table = json.loads(raw.decode("utf-8-sig"))
        result = audit_table(table)
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        result["checked_at_utc"] = datetime.now(timezone.utc).isoformat()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
        print(json.dumps({
            "status": result["status"],
            "rows": result["row_count"],
            "lossless_public_inverse_given_variant":
                result["lossless_public_inverse_given_variant"],
            "semantic_readback_checked": False,
            "output": str(args.out),
        }, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
