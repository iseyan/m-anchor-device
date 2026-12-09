#!/usr/bin/env python3
"""Read-only, exhaustive audit of received E8 v2 RA/RM expression tables.

Uses the received run8.read_fields without changing it. Exact public-table
inversion and the original lexical readback are reported as separate measures.
No LLM generation, semantic adjudication, or seven-attacker evaluation is run.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

SOURCE_FILES = (
    "e6/config.json", "e6/run.py", "e7/run7.py",
    "e8/config8.json", "e8/run8.py",
    "e8/tables_v2/RA.jsonl", "e8/tables_v2/RM.jsonl",
    "e10/run10.py",
)


def fingerprints(root):
    out = {}
    for relative in SOURCE_FILES:
        raw = (root / relative).read_bytes()
        out[relative] = {
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return out


def fraction_record(value):
    return {"fraction": str(value), "probability": float(value),
            "percent": 100 * float(value)}


def entry_ref(row):
    return {"line": row["_line"], "fields": row["fields"], "variant": row["v"]}


def collision_groups(rows):
    by_text = defaultdict(list)
    for row in rows:
        by_text[row["text"]].append(row)
    collisions = []
    for text, entries in by_text.items():
        fields = {tuple(row["fields"]) for row in entries}
        if len(fields) > 1:
            collisions.append({
                "text": text,
                "distinct_fields": [list(f) for f in sorted(fields)],
                "entries": [entry_ref(row) for row in entries],
            })
    return by_text, collisions


def audit_one(root, name, run8, c8, base, expected_fields, variants, joint):
    path = root / "e8" / "tables_v2" / f"{name}.jsonl"
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    expected = {(fields, v) for fields in expected_fields for v in variants}
    rows, errors, pairs = [], [], defaultdict(list)
    blank_lines = []
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            blank_lines.append(line_number)
            continue
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append({"line": line_number, "error": f"invalid JSON: {exc}"})
            continue
        if not isinstance(row, dict):
            errors.append({"line": line_number, "error": "row is not an object"})
            continue
        fields, v, text = row.get("fields"), row.get("v"), row.get("text")
        if not (isinstance(fields, list) and len(fields) == 4
                and all(isinstance(x, str) for x in fields)):
            errors.append({"line": line_number, "error": "invalid four-field input"})
            continue
        if type(v) is not int or (tuple(fields), v) not in expected:
            errors.append({"line": line_number, "error": "unknown field/variant pair",
                           "fields": fields, "variant": v})
            continue
        if row.get("case") is not None:
            errors.append({"line": line_number, "error": "non-null case in a public table"})
        if not isinstance(text, str) or not text:
            errors.append({"line": line_number, "error": "invalid or empty text"})
            continue
        if text.startswith("ERROR"):
            errors.append({"line": line_number, "error": "generation error entry"})
            continue
        row = dict(row, _line=line_number)
        rows.append(row)
        pairs[(tuple(fields), v)].append(line_number)
    missing = sorted(expected - pairs.keys())
    duplicates = [
        {"fields": list(fields), "variant": v, "lines": found}
        for (fields, v), found in pairs.items() if len(found) > 1
    ]
    complete = not errors and not missing and not duplicates and len(rows) == len(expected)

    all_inverse, global_collisions = collision_groups(rows)
    variant_indexes, by_variant = {}, {}
    for v in variants:
        selected = [row for row in rows if row["v"] == v]
        inverse, collisions = collision_groups(selected)
        variant_indexes[v] = inverse
        by_variant[str(v)] = {
            "row_count": len(selected),
            "distinct_fields": len({tuple(row["fields"]) for row in selected}),
            "distinct_texts": len(inverse),
            "different_fields_collision_group_count": len(collisions),
            "different_fields_collision_groups": collisions,
        }
    original_tables = {name: run8.load_table(path.parent, name)}
    original_inverse = run8.reverse_index(original_tables, name)
    mismatches, row_checks, weighted_failures = [], [], []
    weighted_failure_probability = Fraction(0)
    checked_pairs = set()
    for row in rows:
        fields, v, text = tuple(row["fields"]), row["v"], row["text"]
        decoded = run8.read_fields(c8, base, text)
        readback_ok = decoded == fields
        same_variant_fields = {
            tuple(r["fields"]) for r in variant_indexes[v][text]
        }
        all_variant_fields = {tuple(r["fields"]) for r in all_inverse[text]}
        original_to_fields = run8.to_fields(c8, base, text, original_inverse)
        check = {
            **entry_ref(row),
            "read_fields_output": list(decoded) if decoded is not None else None,
            "read_fields_matches_input": readback_ok,
            "unique_public_inverse_given_variant": same_variant_fields == {fields},
            "unique_public_inverse_without_variant": all_variant_fields == {fields},
            "run8_to_fields_matches_input": original_to_fields == fields,
        }
        row_checks.append(check)
        if not readback_ok:
            mismatches.append({
                **check, "text": text,
                "fix_attempts": row.get("fix_attempts"),
                "fixed": row.get("fixed"),
            })
            if (fields, v) not in checked_pairs:
                mass = joint[fields] / len(variants)
                weighted_failure_probability += mass
                weighted_failures.append({
                    **entry_ref(row),
                    "D4_content_probability": fraction_record(joint[fields]),
                    "uniform_variant_joint_probability": fraction_record(mass),
                })
        checked_pairs.add((fields, v))

    n = len(rows)
    exact_per_variant = sum(r["unique_public_inverse_given_variant"] for r in row_checks)
    exact_without_variant = sum(r["unique_public_inverse_without_variant"] for r in row_checks)
    weighted = {
        "status": "computed" if complete else "not_computed_for_incomplete_table",
        "basis": (
            "Independent e6/config.json slot weights; each variant has probability "
            "1/n_variants, as sampled in received e10/run10.py. This is not an "
            "assumption that the 1875 table entries are equally likely under D4."
        ),
    }
    if complete:
        weighted.update({
            "D4_content_mass_sum": str(sum(joint.values(), Fraction(0))),
            "lexical_failure_probability": fraction_record(weighted_failure_probability),
            "lexical_success_probability": fraction_record(1 - weighted_failure_probability),
            "failure_entries": weighted_failures,
        })
    repeated_same_content = [
        {"text": text, "entries": [entry_ref(row) for row in entries]}
        for text, entries in all_inverse.items()
        if len(entries) > 1 and len({tuple(r["fields"]) for r in entries}) == 1
    ]
    return {
        "source": str(path.relative_to(root)),
        "physical_line_count": len(lines),
        "blank_lines": blank_lines,
        "valid_row_count": n,
        "expected_pair_count": len(expected),
        "distinct_pair_count": len(pairs),
        "complete_cartesian_coverage": complete,
        "structural_errors": errors,
        "missing_pairs": [{"fields": list(f), "variant": v} for f, v in missing],
        "duplicate_pairs": duplicates,
        "original_run8_load_table_key_count": len(original_tables[name]),
        "public_inverse": {
            "by_variant": by_variant,
            "across_variants": {
                "distinct_texts": len(all_inverse),
                "different_fields_collision_group_count": len(global_collisions),
                "different_fields_collision_groups": global_collisions,
                "same_content_repeated_text_groups": len(repeated_same_content),
            },
            "recoverable_rows_given_variant": exact_per_variant,
            "recoverable_rows_without_variant": exact_without_variant,
            "all_inputs_recoverable_given_variant": complete and exact_per_variant == n,
            "all_inputs_recoverable_without_variant": complete and exact_without_variant == n,
            "original_run8_to_fields_correct_rows": sum(
                r["run8_to_fields_matches_input"] for r in row_checks
            ),
        },
        "lexical_readback": {
            "function": "received e8/run8.py: read_fields",
            "checked_rows": n,
            "correct_rows": n - len(mismatches),
            "mismatch_rows": len(mismatches),
            "uniform_entry_failure_rate": fraction_record(Fraction(len(mismatches), n)) if n else None,
            "uniform_entry_success_rate": fraction_record(Fraction(n - len(mismatches), n)) if n else None,
            "mismatches": mismatches,
            "independent_semantic_adjudication_performed": False,
        },
        "D4_uniform_variant_weighted_readback": weighted,
        "fix_metadata": {
            "entries_with_fix_attempts": sum("fix_attempts" in row for row in rows),
            "fixed_true": sum(row.get("fixed") is True for row in rows),
            "fixed_false": sum(row.get("fixed") is False for row in rows),
        },
        "row_checks": row_checks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root, out = args.bundle_root.resolve(), args.out.resolve()
    if out.is_relative_to(root):
        parser.error("--out must be outside the original bundle")
    before = fingerprints(root)
    spec = importlib.util.spec_from_file_location("received_run8_for_audit", root / "e8" / "run8.py")
    run8 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run8)
    if Path(run8.e6.__file__).resolve() != root / "e6" / "run.py":
        raise RuntimeError("run8 imported e6/run.py from an unexpected location")
    if Path(run8.e7.__file__).resolve() != root / "e7" / "run7.py":
        raise RuntimeError("run8 imported e7/run7.py from an unexpected location")
    c8, base = run8.load()
    choices = [[word for word, _ in slot["choices"]] for slot in base["slots"]]
    if len(choices) != 4 or any(len(set(words)) != len(words) for words in choices):
        raise ValueError("unexpected four-field domain")
    slot_probs = []
    for slot in base["slots"]:
        weights = [(word, Fraction(str(weight))) for word, weight in slot["choices"]]
        total = sum((weight for _, weight in weights), Fraction(0))
        if total <= 0 or any(weight < 0 for _, weight in weights):
            raise ValueError("invalid source weights")
        slot_probs.append({word: weight / total for word, weight in weights})
    fields = list(itertools.product(*choices))
    joint = {}
    for f in fields:
        probability = Fraction(1)
        for i, word in enumerate(f):
            probability *= slot_probs[i][word]
        joint[f] = probability
    variants = list(range(c8["n_variants"]))
    if not variants:
        raise ValueError("no configured variants")
    tables = {
        name: audit_one(root, name, run8, c8, base, fields, variants, joint)
        for name in ("RA", "RM")
    }
    after = fingerprints(root)
    report = {
        "schema_version": "1.0",
        "audit_kind": "received_E8_v2_exhaustive_read_only_table_audit",
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "bundle_root": str(root),
        "audit_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_files_before": before,
        "source_files_after": after,
        "consumed_sources_unchanged": before == after,
        "configured_domain": {
            "slot_names": [slot["name"] for slot in base["slots"]],
            "choices": choices, "content_count": len(fields), "variants": variants,
            "expected_rows_per_table": len(fields) * len(variants),
        },
        "interpretation": [
            "Exact text-to-input lookup is separate from lexical read_fields success.",
            "No independent human or model semantic assessment is performed.",
            "No original seven-attacker experiment is rerun by this audit.",
            "No quantum-security certification is implied.",
        ],
        "tables": tables,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    brief = {
        "report": str(out), "consumed_sources_unchanged": before == after,
        "tables": {
            name: {
                "rows": tab["valid_row_count"],
                "complete": tab["complete_cartesian_coverage"],
                "read_fields_correct": tab["lexical_readback"]["correct_rows"],
                "cross_variant_content_collisions": tab["public_inverse"]["across_variants"]["different_fields_collision_group_count"],
                "D4_variant_uniform_failure": tab["D4_uniform_variant_weighted_readback"].get("lexical_failure_probability"),
            }
            for name, tab in tables.items()
        },
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0 if before == after else 2


if __name__ == "__main__":
    raise SystemExit(main())
